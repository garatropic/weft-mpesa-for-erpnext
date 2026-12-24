"""List M-Pesa collection accounts permitted for a checkout, invoice or order."""

import frappe
from frappe.rate_limiter import rate_limit

from weft_mpesa.activation_config import PREVIEW_FIELDS
from weft_mpesa.configuration import BILL, COMPANY, authorized
from weft_mpesa.controls import ACCESS
from weft_mpesa.environment import provisioned, selected
from weft_mpesa.payment_scope import is_checkout, sale_document


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def list_available(kind: str, sale: str) -> list:
    """Return permitted M-Pesa accounts and capabilities for a sale.

    Enforces company, branch, POS Profile (for checkout) and grant scope for the
    active user. For Sales Orders, includes available advance balances and caps.
    """
    doc = sale_document(kind, sale)
    filters = dict(
        company=doc.company,
        enabled=1,
        actor=frappe.session.user,
        can_view=1,
        profile=doc.pos_profile if is_checkout(doc) else ["is", "not set"],
    )
    if not is_checkout(doc):
        filters["allow_order" if kind == "Sales Order" else "allow_invoice"] = 1
    grants = frappe.get_all(
        ACCESS,
        filters=filters,
        fields=["account", "branch", "can_prompt", "can_claim"],
        order_by="account asc",
        limit_page_length=50,
    )
    allowed = {g.account: g for g in grants if not g.branch or g.branch == doc.get("branch")}
    if not allowed:
        return []
    settings = frappe.db.get_value(
        COMPANY,
        dict(company=doc.company, environment=selected()),
        ["name", "confirmation_code", "reservation_minutes"],
        as_dict=True,
    )
    if not settings:
        return []
    accounts = frappe.get_all(
        BILL,
        filters=dict(company=doc.company, environment=selected(), name=["in", list(allowed)]),
        fields=PREVIEW_FIELDS
        if kind == "Sales Order"
        else ["name", "company", "branch", "shortcode", "environment", "mode_of_payment"],
        order_by="shortcode asc",
        limit_page_length=50,
    )
    accounts = [account for account in accounts if provisioned(account)]
    if kind == "Sales Order":
        from weft_mpesa.order_options import options

        return options(doc, allowed, accounts, frappe.get_doc(COMPANY, settings.name))
    modes = None
    if is_checkout(doc):
        modes = {p.mode_of_payment for p in authorized("POS Profile", doc.pos_profile).payments}
    return [
        dict(
            account=a.name,
            shortcode=a.shortcode,
            environment=a.environment,
            mode=a.mode_of_payment,
            confirmation=settings.confirmation_code,
            minutes=settings.reservation_minutes,
            can_prompt=allowed[a.name].can_prompt,
            can_claim=allowed[a.name].can_claim,
        )
        for a in accounts
        if (not a.branch or a.branch == doc.get("branch"))
        and (modes is None or a.mode_of_payment in modes)
    ]
