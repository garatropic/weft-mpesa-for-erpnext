"""Desk access to standard Sales Invoice prompts."""

import frappe
from frappe import _

from weft_mpesa.environment import selected

from . import activation_config, stk_service
from .configuration import BILL, COMPANY, authorized, settings_for
from .payment_scope import remaining
from .stk_service import REQUEST


def _invoice(name, lock=False):
    invoice = authorized("Sales Invoice", name, lock=lock)
    authorized("Company", invoice.company)
    if frappe.session.user != "Administrator" and "Accounts Manager" not in frappe.get_roles():
        raise frappe.PermissionError
    if (
        invoice.is_pos
        or invoice.docstatus != 1
        or invoice.currency != "KES"
        or invoice.is_return
        or invoice.outstanding_amount <= 0
    ):
        frappe.throw(_("Select an outstanding submitted KES invoice."))
    return invoice


@frappe.whitelist(methods=["POST"])
def options(invoice: str) -> dict:
    """Return eligible sandbox M-Pesa accounts and the latest STK request for a Sales Invoice."""
    if stk_service.isolated():
        return {}
    doc = _invoice(invoice)
    scope = dict(company=doc.company, environment=selected())
    if not frappe.db.exists(COMPANY, scope):
        return {}
    settings = settings_for(doc.company, selected())
    fields = activation_config.PREVIEW_FIELDS
    choices = []
    for row in frappe.get_list(BILL, filters=scope, fields=fields, limit_page_length=0):
        if stk_service.available(doc, row, settings):
            choices.append(
                dict(name=row.name, account_type=row.account_type, shortcode=row.shortcode)
            )
    history = frappe.get_list(
        REQUEST,
        filters=dict(company=doc.company, invoice=doc.name),
        fields=["name", "status"],
        order_by="creation desc",
        limit_page_length=1,
    )
    return dict(
        environment=selected(),
        available=str(remaining(doc, lock=False)),
        accounts=choices,
        default=settings.default_paybill,
        latest=history[0] if history else None,
    )


@frappe.whitelist(methods=["POST"])
def send(invoice: str, account: str, phone: str, amount: int) -> str:
    """Initiate a sandbox STK Push prompt from Desk for a submitted outstanding Sales Invoice."""
    if stk_service.isolated():
        frappe.throw(_("Provider requests are disabled on this site."))
    doc = _invoice(invoice, True)
    bill = authorized(BILL, account, lock=True)
    bill.check_permission("write")
    if (
        bill.company != doc.company
        or bill.environment != selected()
        or (bill.branch and bill.branch != doc.get("branch"))
    ):
        raise frappe.PermissionError
    settings = settings_for(doc.company, selected(), lock=True)
    return stk_service.initiate(doc, bill, settings, phone, amount)
