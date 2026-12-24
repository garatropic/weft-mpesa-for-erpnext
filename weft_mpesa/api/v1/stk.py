"""Initiate and monitor sandbox M-Pesa STK Push requests for checkout, invoices and orders."""

import frappe
from frappe.rate_limiter import rate_limit

from weft_mpesa import stk_recovery, stk_service
from weft_mpesa.environment import selected
from weft_mpesa.payment_replay import digest, identity, once
from weft_mpesa.payment_scope import is_checkout, scope


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def request(
    kind: str, sale: str, account: str, phone: str, amount: int, idempotency_key: str
) -> dict:
    """Send a sandbox STK Push prompt once per idempotency_key and return its request_id.

    Rejects conflicting retries and deadlocks without replaying provider I/O.
    """
    try:
        return _request(kind, sale, account, phone, amount, idempotency_key)
    except frappe.QueryDeadlockError:
        # Never replay provider I/O here. A reservation may already be durable.
        frappe.throw(
            frappe._(
                "Payment activity changed. Check the existing STK request before retrying with the same key."
            ),
            frappe.TimestampMismatchError,
        )


def _request(kind, sale, account, phone, amount, idempotency_key):
    ctx = scope(kind, sale, account, "can_prompt", lock=True, replay=True)
    key = identity(idempotency_key)
    signature = digest(kind, sale, account, phone, amount)
    row = frappe.db.get_value(
        stk_service.REQUEST,
        dict(request_token=key),
        ["name", "intent_hash"],
        as_dict=True,
        for_update=True,
    )
    if row:
        if row.intent_hash != signature:
            raise frappe.TimestampMismatchError
        return dict(request_id=row.name)
    if is_checkout(ctx.sale) and not ctx.grant.allow_split:
        from weft_mpesa.payment_scope import total

        if amount != total(ctx.sale):
            frappe.throw(frappe._("Split payments are disabled."))
    if is_checkout(ctx.sale) and ctx.sale.docstatus:
        raise frappe.PermissionError
    return dict(
        request_id=stk_service.initiate(
            ctx.sale, ctx.account, ctx.settings, phone, amount, key, signature
        )
    )


def _context(request_id, capability, lock=False):
    row = frappe.get_doc(stk_service.REQUEST, request_id)
    kind = (
        "Sales Order" if row.sales_order else "POS Invoice" if row.pos_invoice else "Sales Invoice"
    )
    ctx = scope(
        kind, row.sales_order or row.pos_invoice or row.invoice, row.account, capability, lock=lock
    )
    if ctx.sale.company != row.company:
        raise frappe.PermissionError
    return row, ctx


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def status(request_id: str) -> dict:
    """Return current status, amount, last check and linked order posting summary for a prompt."""
    row, _ctx = _context(request_id, "can_view")
    extra = {}
    if row.sales_order:
        extra = dict(
            sales_order=row.sales_order,
            **posting_details([row], row.sales_order, row.company).get(row.receipt_key, {}),
        )
    return dict(
        **extra,
        request_id=row.name,
        status=row.status,
        amount=row.amount_kes,
        last_check=row.last_check,
        result=row.check_result,
        receipt=row.receipt_key,
    )


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def check_status(request_id: str, idempotency_key: str) -> dict:
    """Query Safaricom for the current status of an unresolved STK Push request."""
    row, ctx = _context(request_id, "can_prompt", True)
    return once(
        idempotency_key,
        ["check_status", request_id],
        lambda: dict(status=stk_recovery.poll(row.name, manual=True, ctx=ctx)),
        company=ctx.sale.company,
    )


def _visible(kind, names):
    if not names or not frappe.has_permission(kind, "read"):
        return set()
    return set(
        frappe.get_list(kind, filters={"name": ["in", names]}, pluck="name", limit_page_length=20)
    )


def posting_details(rows, order, company):
    """Map verified receipt keys to visible Weft Posting and Payment Entry summaries for an order."""
    receipts = [row.receipt_key for row in rows if row.receipt_key]
    if not receipts:
        return {}
    posts = frappe.get_all(
        "Weft Posting",
        filters=dict(receipt=["in", receipts], company=company, sales_order=order),
        fields=["name", "receipt", "status", "entry", "allocated", "credit"],
        limit_page_length=20,
    )
    visible = _visible("Weft Posting", [p.name for p in posts])
    entries = _visible("Payment Entry", [p.entry for p in posts if p.entry])
    results = {}
    for post in posts:
        details = dict(posting_status=post.status, allocated=post.allocated, credit=post.credit)
        if post.name in visible:
            details["posting"] = post.name
        if post.entry in entries:
            details["payment_entry"] = post.entry
        results[post.receipt] = details
    return results


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def order_history(sale: str) -> list:
    """History stays readable after cancellation or a pause, subject to current grants."""
    from weft_mpesa.configuration import BILL
    from weft_mpesa.controls import ACCESS
    from weft_mpesa.payment_scope import sale_document

    order = sale_document("Sales Order", sale)
    grants = frappe.get_all(
        ACCESS,
        filters=dict(
            actor=frappe.session.user,
            enabled=1,
            company=order.company,
            can_view=1,
            allow_order=1,
            profile=["is", "not set"],
        ),
        fields=["account", "branch", "can_prompt"],
        limit_page_length=50,
    )
    allowed = {g.account: g for g in grants if not g.branch or g.branch == order.get("branch")}
    if not allowed:
        return []
    accounts = frappe.get_all(
        BILL,
        filters=dict(company=order.company, environment=selected(), name=["in", list(allowed)]),
        fields=["name", "branch"],
        limit_page_length=50,
    )
    keys = [b.name for b in accounts if not b.branch or b.branch == order.get("branch")]
    if not keys:
        return []
    rows = frappe.get_all(
        stk_service.REQUEST,
        filters=dict(company=order.company, sales_order=sale, account=["in", keys]),
        fields=["name", "account", "amount_kes", "status", "creation", "receipt_key"],
        order_by="creation desc",
        limit_page_length=20,
    )
    posts = posting_details(rows, order.name, order.company)
    return [
        dict(
            request_id=r.name,
            amount=r.amount_kes,
            status=r.status,
            created=r.creation,
            can_check=bool(allowed[r.account].can_prompt and r.status in stk_recovery.OPEN),
            **posts.get(r.receipt_key, {}),
        )
        for r in rows
    ]
