"""Resolve order posting actions for Desk, API and transition-time validation."""

import frappe

from weft_mpesa.environment import provisioned

from . import posting_workflow as workflow
from .configuration import BILL, authorized
from .controls import individual
from .order_balance import ORDER
from .payment_scope import permissions, sale_document


def submission(step):
    return step["state"] == workflow.START and step["next_state"] not in (
        workflow.DONE,
        workflow.DENIED,
    )


def order_grant(post):
    """Enforce the same document and branch scope even for approval discovery."""
    receipt = authorized("Weft Verified Receipt", post.receipt)
    bill = authorized(BILL, receipt.paybill)
    order = sale_document(ORDER, post.sales_order)
    if (
        receipt.company != post.company
        or order.company != post.company
        or bill.company != post.company
        or not provisioned(bill)
        or receipt.environment != bill.environment
        or (bill.branch and bill.branch != order.get("branch"))
    ):
        raise frappe.PermissionError
    return permissions(order, bill.name, "can_view")


def choices(post, grant=None):
    steps = workflow.available(post)
    if not post.sales_order or not steps:
        return steps
    try:
        grant = grant or order_grant(post)
    except frappe.PermissionError:
        return []
    if grant.can_approve and grant.identity_type == "Individual" and individual():
        return steps
    return [step for step in steps if submission(step)]
