"""The posting is the durable outbox. Only workers can observe committed entries."""

import json
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe.utils import now_datetime

from .configuration import BILL, effective, settings_for
from .policies.confirmations import PENDING, check_delay, initial_states, message, next_status
from .posting_workflow import POSTING


def summary(states):
    labels = {"sms": "SMS", "whatsapp": "WhatsApp", "email": "Email", "extension": "Companion app"}
    return "\n".join(f"{labels[key]} · {value}" for key, value in states.items())


def pending(policy, plan):
    jobs = initial_states(policy, bool(frappe.get_hooks("weft_after_posting", [])))
    if "Queued" not in jobs.values():
        return dict(delivery_state=summary(jobs))
    return dict(
        delivery_state=summary(jobs),
        delivery_due=now_datetime(),
        delivery_data=json.dumps(dict(remaining=str(plan.remaining), attempts={}, states=jobs)),
    )


def dispatch():
    for key in frappe.get_all(
        POSTING,
        filters={"delivery_due": ["<=", now_datetime()]},
        pluck="name",
        order_by="delivery_due asc",
        limit_page_length=50,
    ):
        frappe.enqueue(
            "weft_mpesa.confirmations.deliver",
            key=key,
            job_id=f"weft-confirm-{key}",
            deduplicate=True,
        )


def _contact(doc, channel):
    resolvers = frappe.get_hooks("weft_approved_contact", [])
    if len(resolvers) != 1:
        return None
    try:
        contact = frappe.get_attr(resolvers[0])(
            company=doc.company, customer=doc.customer, channel=channel
        )
    except Exception:
        return None
    if contact is False:
        return False
    return contact.strip() if isinstance(contact, str) else None


def _send(doc, channel, previous, remaining, attempt):
    """Adapters must deduplicate by key and resolve consent on every send."""
    lookup = previous in ("Unknown", "Accepted")
    event = f"{doc.name}:{channel}:{attempt}"
    hook = "weft_after_posting" if channel == "extension" else f"weft_confirm_{channel}"
    handlers = frappe.get_hooks(hook, [])
    if len(handlers) != 1:
        return "Check adapter"
    try:
        handler = frappe.get_attr(handlers[0])
        args = dict(
            key=event,
            company=doc.company,
            customer=doc.customer,
            receipt=doc.receipt,
            entry=doc.entry,
            lookup=lookup,
        )
        if channel != "extension" and not lookup:
            contact = _contact(doc, channel)
            if contact is False:
                return "Opted out"
            if not contact:
                return "No approved contact"
            args["recipient"] = contact
            args["message"] = message(
                doc.company,
                Decimal(str(doc.amount_kes)),
                doc.transaction_id,
                doc.invoice,
                Decimal(remaining) if doc.invoice else None,
                Decimal(str(doc.credit or 0)),
            )
        result = handler(**args)
        if result in ("Accepted", "Delivered", "Failed", "Opted out", "No approved contact"):
            return result
    except Exception:
        pass
    return "Unknown"


def _stop(doc, reason):
    data = json.loads(doc.delivery_data)
    for channel, status in data["states"].items():
        if status in PENDING:
            data["states"][channel] = f"{reason} (was {status})"
    _save_delivery(doc.name, data, None)


def _save_delivery(key, data, due):
    frappe.db.set_value(
        POSTING,
        key,
        dict(
            delivery_due=due, delivery_state=summary(data["states"]), delivery_data=json.dumps(data)
        ),
        update_modified=False,
    )


def deliver(key):
    doc = frappe.get_doc(POSTING, key, for_update=True)
    if not doc.delivery_due or doc.delivery_due > now_datetime():
        return
    if doc.status != "Posted" or not doc.customer or not doc.entry:
        _stop(doc, "Ineligible")
        return
    entry = frappe.db.get_value(
        "Payment Entry",
        doc.entry,
        ["company", "party", "party_type", "docstatus", "reference_no"],
        as_dict=True,
    )
    if (
        not entry
        or entry.docstatus != 1
        or entry.company != doc.company
        or entry.party_type != "Customer"
        or entry.party != doc.customer
        or entry.reference_no != doc.transaction_id
    ):
        _stop(doc, "Ineligible")
        return
    # Finance acquires this same posting lock before recording a correction.
    from .finance.reallocation import has_customer_correction

    if has_customer_correction(doc.receipt):
        _stop(doc, "Customer correction")
        return
    bill = frappe.get_doc(BILL, doc.finance_account)
    if bill.company != doc.company:
        raise frappe.PermissionError
    policy = effective(settings_for(doc.company, bill.environment), bill)
    data = json.loads(doc.delivery_data)
    states = data["states"]
    for channel, previous in states.items():
        if previous not in PENDING:
            continue
        if channel != "extension" and policy["notifications_" + channel] != "On":
            states[channel] = "Disabled"
            continue
        attempt = data["attempts"].get(channel, 0) + int(previous in ("Queued", "Failed"))
        data["attempts"][channel] = attempt
        result = _send(doc, channel, previous, data["remaining"], attempt)
        states[channel] = next_status(result, attempt)
    checks = data.get("checks", 0)
    delay = check_delay(states, checks)
    data["checks"] = 0 if "Failed" in states.values() else min(4, checks + 1)
    _save_delivery(key, data, now_datetime() + timedelta(minutes=delay) if delay else None)
