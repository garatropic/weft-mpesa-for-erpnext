"""A verified STK request is the only source of order intent."""

from dataclasses import dataclass
from decimal import Decimal

from erpnext.accounts.party import get_party_account

from .configuration import authorized
from .order_balance import ORDER, capacity, snapshot
from .policies.advances import split
from .policies.allocation import Plan, Scope


@dataclass(frozen=True)
class Advance:
    scope: Scope
    plan: Plan
    sales_order: str
    terms: str
    review: bool


def propose(request, receipt, bill):
    order = authorized(ORDER, request.sales_order, lock=True)
    if (
        order.company != bill.company
        or order.customer != request.order_customer
        or request.account != bill.name
        or request.company != bill.company
        or request.transaction_id != receipt.transaction_id
        or not request.checkout
        or not request.merchant
        or Decimal(request.amount_kes) != Decimal(receipt.amount_kes)
        or (bill.branch and order.get("branch") != bill.branch)
    ):
        return None
    balance = capacity(order, posting_receipt=receipt.name)
    if not balance:
        return None
    applied, credit = split(Decimal(receipt.amount_kes), balance.available)
    current = snapshot(order)
    changed = current != request.order_snapshot or bool(credit)
    account = get_party_account("Customer", order.customer, order.company)
    plan = Plan(
        credit,
        applied=applied,
        candidates=("Order changed. Review the advance and customer credit.",) if changed else (),
    )
    return Advance(
        Scope(order.company, order.customer, account), plan, order.name, current, changed
    )
