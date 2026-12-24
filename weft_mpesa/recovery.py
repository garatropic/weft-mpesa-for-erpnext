"""The retry marker commits with the receipt, including when the queue is down."""

from datetime import timedelta

import frappe
from frappe.utils import now_datetime

from .configuration import authorized
from .policies.checkout import retry_delay
from .posting_workflow import POSTING
from .receipt_records import append_record


def queue_receipt(key, company, code, amount):
    append_record(
        POSTING,
        key,
        company=company,
        receipt=key,
        amount_kes=amount,
        transaction_id=code,
        status="Ready",
        retry_at=now_datetime(),
    )


def dispatch():
    due = frappe.get_all(
        POSTING,
        filters={
            "retry_at": ["<=", now_datetime()],
            "status": ["in", ["Ready", "Retry scheduled"]],
        },
        order_by="retry_at asc",
        pluck="name",
        limit_page_length=50,
    )
    for key in due:
        frappe.enqueue(
            "weft_mpesa.posting.post_in_worker",
            receipt_key=key,
            job_id=f"weft-post-{key}",
            deduplicate=True,
        )


def attempt_post(key):
    from .posting import _scope, process

    receipt, bill, settings = _scope(key)
    if not frappe.db.exists(POSTING, key):
        queue_receipt(key, bill.company, receipt.transaction_id, receipt.amount_kes)
    doc = authorized(POSTING, key, lock=True)
    if (
        doc.candidate_entry
        or doc.entry
        or doc.status
        in (
            "Declined",
            "Awaiting approval",
            "POS settled",
            "POS excess review",
        )
    ):
        return key
    count = (doc.attempts or 0) + 1
    moment = now_datetime()
    due = None
    frappe.db.savepoint("weft_post")
    try:
        process(key)
        status = frappe.db.get_value(POSTING, key, "status", for_update=True)
    except (frappe.PermissionError, frappe.QueryDeadlockError):
        raise
    except (frappe.ValidationError, TimeoutError, ConnectionError, frappe.QueryTimeoutError) as exc:
        frappe.db.rollback(save_point="weft_post")
        wait = (
            None
            if isinstance(exc, frappe.ValidationError)
            else retry_delay(count, settings.posting_retries or 3)
        )
        due = moment + timedelta(minutes=wait) if wait else None
        status = "Retry scheduled" if wait else "Needs review"
        reason = (
            "Temporary accounting failure"
            if wait
            else "Check accounting configuration and existing entries"
        )
        frappe.db.set_value(POSTING, key, dict(status=status, detail=reason))
    history = (doc.attempt_history or "") + f"{moment} · {frappe.session.user} · {status}\n"
    frappe.db.set_value(
        POSTING,
        key,
        dict(last_attempt=moment, attempts=count, retry_at=due, attempt_history=history),
    )
    return key


@frappe.whitelist(methods=["POST"])
def propose(receipt: str, invoice: str, modified: str) -> str:
    from .posting import _scope, process

    row, bill, _settings = _scope(receipt)
    doc = authorized(POSTING, receipt, lock=True)
    sale = authorized("Sales Invoice", invoice, lock=True)
    if (
        doc.sales_order
        or frappe.db.exists(
            "Weft STK Request", dict(receipt_key=receipt, sales_order=["is", "set"])
        )
        or doc.status != "Needs review"
        or doc.entry
        or doc.candidate_entry
        or str(doc.modified) != modified
        or sale.company != row.company
        or sale.is_pos
        or sale.docstatus != 1
        or sale.outstanding_amount <= 0
        or sale.currency != "KES"
        or (bill.branch and sale.get("branch") != bill.branch)
    ):
        raise frappe.PermissionError
    frappe.db.set_value(
        POSTING,
        receipt,
        dict(
            proposed_invoice=invoice,
            proposed_by=frappe.session.user,
            # A new manual allocation must use the unmatched operation's approval policy.
            policy_snapshot=None,
            proposal=None,
            history=(doc.history or "") + f"{now_datetime()} · {frappe.session.user} · {invoice}\n",
        ),
    )
    return process(receipt)
