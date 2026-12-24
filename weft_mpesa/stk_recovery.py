"""Query existing prompts only. Neither a poll nor a callback is receipt evidence."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from .configuration import BILL, authorized, effective, settings_for
from .daraja.client import check
from .paybill_setup import isolated
from .routing import credentials_for
from .stk_service import REQUEST

DELAYS = (1, 5, 15)
OPEN = ("Pending", "Reported cancellation", "Reported failure", "Needs reconciliation")


def dispatch():
    if isolated():
        return
    for key in frappe.get_all(
        REQUEST,
        filters={"next_check": ["<=", now_datetime()], "status": ["in", OPEN]},
        order_by="next_check asc",
        pluck="name",
        limit_page_length=50,
    ):
        frappe.enqueue(
            "weft_mpesa.stk_recovery.poll",
            name_key=key,
            job_id=f"weft-status-{key}",
            deduplicate=True,
        )


def _account(row):
    bill = authorized(BILL, row.account)
    bill.check_permission("write")
    invoice = (
        authorized("Sales Order", row.sales_order)
        if row.sales_order
        else authorized("POS Invoice", row.pos_invoice)
        if row.pos_invoice
        else authorized("Sales Invoice", row.invoice)
    )
    authorized("Company", row.company)
    if (
        isolated()
        or bill.environment != "Sandbox"
        or bill.company != row.company
        or invoice.company != row.company
        or (bill.branch and bill.branch != invoice.get("branch"))
    ):
        raise frappe.PermissionError
    return bill


@frappe.whitelist(methods=["POST"])
def check_status(name: str) -> str:
    row = authorized(REQUEST, name)
    if row.sales_order:
        from .payment_scope import scope

        ctx = scope("Sales Order", row.sales_order, row.account, "can_prompt", lock=True)
        return poll(name, manual=True, ctx=ctx)
    return poll(name, manual=True)


def poll(name_key: str, manual: bool = False, ctx=None) -> str:
    if ctx:
        row = frappe.get_doc(REQUEST, name_key, for_update=True)
        bill = ctx.account
        if (
            row.account != bill.name
            or (row.sales_order or row.pos_invoice or row.invoice) != ctx.sale.name
            or isolated()
        ):
            raise frappe.PermissionError
    else:
        row = authorized(REQUEST, name_key, lock=True)
        bill = _account(row)
    now = now_datetime()
    if row.status not in OPEN or not row.checkout or not row.merchant:
        return row.status
    if not manual:
        if not row.next_check or get_datetime(row.next_check) > now:
            return row.status
        if row.attempts >= len(DELAYS):
            return _reconcile(row, "Status check interrupted")
        if (
            effective(settings_for(row.company, bill.environment), bill)["retry_policy"]
            != "Bounded status queries"
        ):
            frappe.db.set_value(REQUEST, row.name, "next_check", None)
            return row.status
    if row.last_check and now - get_datetime(row.last_check) < timedelta(minutes=1):
        if manual:
            frappe.throw(_("A status check was just requested. Try again in a minute."))
        return row.status
    business_code = bill.stk_shortcode if bill.account_type == "Till" else bill.shortcode
    if (
        row.business_code or (bill.shortcode if bill.account_type == "Paybill" else None)
    ) != business_code or not business_code:
        return _reconcile(row, "Check the initiating shortcode")
    from .routing import _account_credentials

    credentials = _account_credentials(bill) if ctx else credentials_for(row.account)
    attempts = (row.attempts or 0) + int(not manual)
    # Leave a final wake-up if a worker disappears after reserving its last check.
    due = now + timedelta(minutes=DELAYS[attempts] if attempts < len(DELAYS) else 2)
    frappe.db.set_value(
        REQUEST,
        row.name,
        dict(attempts=attempts, last_check=now, next_check=due if not manual else row.next_check),
    )
    # Release the reservation before HTTP so callbacks can complete independently.
    frappe.db.commit()  # nosemgrep: frappe-manual-commit
    result = check(credentials, checkout_id=row.checkout, merchant_id=row.merchant)
    current = (
        frappe.get_doc(REQUEST, row.name, for_update=True)
        if ctx
        else authorized(REQUEST, row.name, lock=True)
    )
    if current.last_check != now:
        return current.status
    if current.status not in OPEN:
        if current.status == "Reported" and result == "reported_failure":
            frappe.db.set_value(
                REQUEST, row.name, dict(status="Conflict", check_result=result, next_check=None)
            )
            return "Conflict"
        return current.status
    status = current.status
    if result == "reported_success":
        status = (
            "Conflict" if status in ("Reported cancellation", "Reported failure") else "Reported"
        )
    elif result == "reported_failure":
        status = "Cancelled" if row.status == "Reported cancellation" else "Failed"
    elif attempts >= len(DELAYS):
        status = "Needs reconciliation"
    frappe.db.set_value(
        REQUEST,
        row.name,
        dict(
            status=status,
            check_result=result,
            next_check=current.next_check if status in OPEN and attempts < len(DELAYS) else None,
        ),
    )
    if status == "Reported":
        from .evidence_match import wake_lookup

        wake_lookup(row)
    frappe.publish_realtime(
        "weft.stk.status_changed", dict(request_id=row.name), user=row.owner, after_commit=True
    )
    return status


def _reconcile(row, reason):
    frappe.db.set_value(
        REQUEST, row.name, dict(status="Needs reconciliation", next_check=None, check_result=reason)
    )
    return "Needs reconciliation"
