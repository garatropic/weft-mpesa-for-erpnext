"""Private, permission-checked adapter."""

from decimal import Decimal

import frappe
from frappe import _

from weft_mpesa.environment import provisioned

from .configuration import BILL, authorized, effective, settings_for
from .daraja.client import Credentials
from .policies.references import (
    CUSTOMER_PREFIX,
    Decision,
    Target,
    decide,
    decide_till,
    valid_reference,
)


def receiving_paybill(environment: str, shortcode: str):
    """Resolve the exact authorized mapping. Never accept a caller-supplied company."""
    if (
        environment not in ("Sandbox", "Production")
        or not isinstance(shortcode, str)
        or not shortcode.isascii()
        or not shortcode.isdecimal()
        or not 5 <= len(shortcode) <= 7
    ):
        return None
    matches = frappe.get_list(
        BILL,
        filters={"environment": environment, "shortcode": shortcode},
        pluck="name",
        limit_page_length=2,
    )
    if len(matches) != 1:
        return None
    bill = authorized(BILL, matches[0])
    authorized("Company", bill.company)
    return bill


def credentials_for(name: str, *, include_passkey: bool = True) -> Credentials:
    """Resolve secrets only for the authorized M-Pesa account's own environment."""
    bill = authorized(BILL, name)
    bill.check_permission("write")
    authorized("Company", bill.company)
    if "Accounts Manager" not in frappe.get_roles() and frappe.session.user != "Administrator":
        frappe.throw(
            _("Only Accounts Managers can use Daraja credentials."), frappe.PermissionError
        )
    if bill.environment not in ("Sandbox", "Production"):
        frappe.throw(_("Invalid environment."))
    return _account_credentials(bill, include_passkey)


def _account_credentials(bill, include_passkey=True):
    return Credentials(
        bill.environment.lower(),
        bill.shortcode,
        bill.get_password("consumer_key"),
        bill.get_password("consumer_secret"),
        bill.get_password("passkey", raise_exception=False) if include_passkey else None,
        account_type=bill.account_type,
        stk_shortcode=bill.stk_shortcode or "",
        production_enabled=bill.environment == "Production" and provisioned(bill),
    )


def candidate(bill, reference):
    rows = frappe.get_list(
        "Weft Payment Reference",
        filters={"company": bill.company, "payment_reference": reference},
        fields=["payment_reference", "invoice", "customer"],
        limit_page_length=2,
    )
    if len(rows) != 1 or rows[0].payment_reference != reference:
        return None
    row = rows[0]
    customer = authorized("Customer", row.customer)
    if customer.disabled:
        return None
    invoice = authorized("Sales Invoice", row.invoice) if row.invoice else None
    return target_for(bill, reference, row, invoice)


def target_for(bill, reference, row, invoice):
    """Map scoped records into the same policy inputs for previews and callbacks."""
    if not row.invoice:
        # A branch cannot be inferred from a customer number.
        return Target(bill.company, reference, row.customer, allowed=not bill.branch)
    if invoice.customer != row.customer:
        return None
    return Target(
        invoice.company,
        reference,
        row.customer,
        invoice.name,
        Decimal(str(invoice.outstanding_amount)),
        invoice.docstatus == 1,
        invoice.currency,
        bool(invoice.is_return),
        not bill.branch or invoice.get("branch") == bill.branch,
    )


def preview(name: str, reference: str, amount: Decimal) -> Decision:
    """Evaluate a saved configuration while paused. Never initiates a payment."""
    bill = authorized(BILL, name)
    settings = settings_for(bill.company, bill.environment)
    policy = effective(settings, bill)
    if bill.account_type == "Till":
        return decide_till(amount, policy)
    if not valid_reference(reference, 20) or (
        reference.startswith(CUSTOMER_PREFIX) and policy["customer_accounts"] == "Disabled"
    ):
        return Decision(reference, "Reject")
    match = candidate(bill, reference)
    return decide(bill.company, reference, amount, [match] if match else [], policy)
