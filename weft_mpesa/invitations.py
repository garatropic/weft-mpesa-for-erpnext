"""Send the active invitation only through an approved contact adapter."""

import json

import frappe

from .configuration import authorized
from .confirmations import _contact
from .finance.common import manager
from .paybill_setup import isolated
from .payment_links import LINK, _url, resolve
from .payment_replay import digest


def send(name, channel):
    if isolated() or channel not in ("email", "sms", "whatsapp"):
        return
    manager()
    link, invoice, req, bill, settings = resolve(name, True)
    for doc in (link, invoice, req, bill, settings):
        doc.check_permission("read")
    authorized("Company", bill.company)
    req.check_permission("write")
    bill.check_permission("write")
    if (
        (not req.mute_email and req.payment_gateway)
        or settings.pending_review
        or bill.pending_review
        or settings.paused
        or invoice.outstanding_amount <= 0
    ):
        return
    states = json.loads(link.delivery or "{}")
    if not settings.get("invite_" + channel) or channel in states or req.status == "Paid":
        return
    recipient = _contact(invoice, channel)
    handlers = frappe.get_hooks("weft_invite_" + channel, [])
    if not recipient or len(handlers) != 1:
        states[channel] = "Check approved contact and adapter"
        frappe.db.set_value(LINK, name, "delivery", json.dumps(states))
        return
    url = _url(link)
    states[channel] = "Unknown"
    frappe.db.set_value(LINK, name, "delivery", json.dumps(states))
    frappe.db.commit()  # nosemgrep: frappe-manual-commit
    try:
        result = frappe.get_attr(handlers[0])(
            key=digest("invite", name, channel),
            recipient=recipient,
            message=frappe._("Open your M-Pesa payment request: {0}").format(url),
        )
    except Exception:
        return
    if result in ("Failed", "Accepted", "Delivered"):
        current = frappe.get_doc(LINK, name, for_update=True)
        states = json.loads(current.delivery)
        states[channel] = result
        frappe.db.set_value(LINK, name, "delivery", json.dumps(states))


def submitted(doc, method=None):
    """Queue after native submission only for opted-in companies using a default account."""
    from .configuration import COMPANY
    from .environment import selected

    if (
        doc.reference_doctype != "Sales Invoice"
        or doc.payment_request_type != "Inward"
        or doc.currency != "KES"
        or not doc.mute_email
        or isolated()
        or "Accounts Manager" not in frappe.get_roles()
    ):
        return
    settings = frappe.db.get_value(
        COMPANY,
        dict(company=doc.company, environment=selected()),
        ["default_paybill", "invite_email", "invite_sms", "invite_whatsapp"],
        as_dict=True,
    )
    if (
        settings
        and settings.default_paybill
        and any(settings.get("invite_" + channel) for channel in ("email", "sms", "whatsapp"))
    ):
        frappe.enqueue(
            "weft_mpesa.invitations.issue",
            request=doc.name,
            account=settings.default_paybill,
            enqueue_after_commit=True,
        )


def issue(request, account):
    from .configuration import settings_for
    from .environment import selected
    from .payment_links import PR, manage

    req = authorized(PR, request, lock=True)
    if (
        req.docstatus != 1
        or not req.mute_email
        or req.status == "Paid"
        or frappe.db.exists(LINK, {"payment_request": request})
    ):
        return
    settings = settings_for(req.company, selected())
    if settings.default_paybill == account and any(
        settings.get("invite_" + channel) for channel in ("email", "sms", "whatsapp")
    ):
        manage(request, "replace", account)
