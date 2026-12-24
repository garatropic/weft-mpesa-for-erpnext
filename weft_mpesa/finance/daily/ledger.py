"""Native accounting boundary. Only called for authorized, locked proposals."""

from datetime import datetime

import frappe
from frappe.utils import add_days

from ...configuration import authorized
from ...policies.reconciliation import EAT
from ..accounting import money
from ..common import require
from .access import rows


def banks(bill):
    """Return the deduplicated list of configured settlement bank ledgers for an account."""
    return list(
        dict.fromkeys(
            v.strip()
            for v in [bill.settlement_bank or "", *(bill.other_banks or "").splitlines()]
            if v.strip()
        )
    )


def account(bill, name):
    require(isinstance(name, str) and name, "Choose a ledger first.")
    ledger = authorized("Account", name)
    require(
        ledger.company == bill.company
        and not ledger.disabled
        and not ledger.is_group
        and ledger.account_currency == "KES",
        "Select an active company KES ledger.",
    )
    return ledger


def destination(bill, name):
    require(
        name in banks(bill)
        and name != bill.collection_account
        and account(bill, name).account_type == "Bank",
        "Select a permitted destination bank.",
    )


def expense(bill, name, center):
    require(account(bill, name).root_type == "Expense", "Choose a company expense account.")
    require(isinstance(center, str) and center, "Choose a cost center first.")
    cost = authorized("Cost Center", center)
    require(
        cost.company == bill.company and not cost.is_group and not cost.disabled,
        "Select an active company cost center.",
    )


def validate_defaults(bill):
    for bank in banks(bill):
        destination(bill, bank)
    require(not bill.other_banks or bill.settlement_bank, "Select a default settlement bank.")
    if bill.fee_account or bill.fee_center:
        expense(bill, bill.fee_account, bill.fee_center)


def balance(ctx, before=None):
    bill = ctx.bill
    account(bill, bill.collection_account)
    require(
        not frappe.db.exists(
            bill.doctype,
            dict(
                company=bill.company,
                collection_account=bill.collection_account,
                name=["!=", bill.name],
            ),
        ),
        "Use a dedicated collection ledger for pooled settlement.",
    )
    from erpnext.accounts.utils import get_balance_on

    return money(
        get_balance_on(
            account=bill.collection_account,
            company=bill.company,
            date=add_days(before, -1) if before else datetime.now(EAT).date(),
        )
    )


def transfer(bill, doc):
    """Create and submit an ERPNext Internal Transfer Payment Entry for an approved settlement."""
    destination(bill, doc.ledger)
    value = float(doc.amount_kes)
    entry = frappe.new_doc("Payment Entry")
    entry.update(
        dict(
            company=bill.company,
            payment_type="Internal Transfer",
            posting_date=doc.day,
            paid_from=bill.collection_account,
            paid_to=doc.ledger,
            paid_from_account_currency="KES",
            paid_to_account_currency="KES",
            source_exchange_rate=1,
            target_exchange_rate=1,
            paid_amount=value,
            received_amount=value,
            reference_no=doc.transfer,
            reference_date=doc.day,
        )
    )
    entry.insert()
    entry.submit()
    require(
        money(entry.paid_amount) == money(entry.received_amount) == money(doc.amount_kes),
        "Check transfer precision.",
    )
    return entry.name


def charge(bill, doc):
    """Create and submit an ERPNext Journal Entry debiting expense for an approved fee proposal."""
    expense(bill, doc.ledger, doc.cost_center)
    value = float(doc.amount_kes)
    journal = frappe.new_doc("Journal Entry")
    journal.update(
        dict(
            company=bill.company,
            voucher_type="Journal Entry",
            posting_date=doc.day,
            user_remark=doc.name,
        )
    )
    journal.append(
        "accounts",
        dict(account=doc.ledger, cost_center=doc.cost_center, debit_in_account_currency=value),
    )
    journal.append(
        "accounts", dict(account=bill.collection_account, credit_in_account_currency=value)
    )
    journal.insert()
    journal.submit()
    require(
        money(journal.total_debit) == money(journal.total_credit) == money(doc.amount_kes),
        "Check expense precision.",
    )
    return journal.name


def progress(ctx, doc):
    """Compute bank deposit allocation progress for a posted settlement Payment Entry."""
    entry = authorized("Payment Entry", doc.entry)
    require(
        entry.company == ctx.bill.company and entry.docstatus == 1 and entry.paid_to == doc.ledger,
        "Check the original transfer.",
    )
    allocations = rows(
        ctx,
        "Bank Transaction Payments",
        dict(
            payment_document="Payment Entry",
            payment_entry=entry.name,
            parenttype="Bank Transaction",
            docstatus=1,
        ),
        "parent allocated_amount",
    )
    total = money(0)
    links = []
    parents = [r.parent for r in allocations]
    deposits = {}
    if parents:
        txs = frappe.get_list(
            "Bank Transaction",
            filters=dict(name=["in", parents], company=doc.company, docstatus=1),
            fields=["name", "deposit", "bank_account"],
            limit_page_length=len(parents),
        )
        require(len(txs) == len(set(parents)), "Check access to the linked bank transactions.")
        banks = set(
            frappe.get_list(
                "Bank Account",
                filters=dict(
                    company=doc.company,
                    account=doc.ledger,
                    name=["in", [tx.bank_account for tx in txs]],
                ),
                pluck="name",
                limit_page_length=len(txs),
            )
        )
        deposits = {tx.name: tx for tx in txs if tx.deposit and tx.bank_account in banks}
    for row in allocations:
        if row.parent in deposits:
            total += money(row.allocated_amount)
            links.append(row.parent)
    left = money(doc.amount_kes) - total
    return dict(
        outstanding=str(left),
        transactions=links,
        state="Discrepancy"
        if left < 0
        else "Reconciled"
        if not left
        else "Partial"
        if total
        else "Awaiting deposit",
    )


def consistent(ctx, doc, operation):
    """A cancelled voucher is an investigation, never permission to post again."""
    transfer_entry = operation == "settlement"
    entry = authorized(
        "Payment Entry" if transfer_entry else "Journal Entry", doc.entry, lock=ctx.lock
    )
    if (
        entry.company != doc.company
        or entry.docstatus != 1
        or str(entry.posting_date) != str(doc.day)
    ):
        return False
    value = money(doc.amount_kes)
    if transfer_entry:
        return (
            entry.payment_type == "Internal Transfer"
            and entry.reference_no == doc.transfer
            and entry.paid_from == ctx.bill.collection_account
            and entry.paid_to == doc.ledger
            and money(entry.paid_amount) == money(entry.received_amount) == value
        )
    return (
        money(entry.total_debit) == money(entry.total_credit) == value
        and any(
            r.account == doc.ledger and r.cost_center == doc.cost_center and money(r.debit) == value
            for r in entry.accounts
        )
        and any(
            r.account == ctx.bill.collection_account and money(r.credit) == value
            for r in entry.accounts
        )
    )
