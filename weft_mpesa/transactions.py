"""Searchable projection of reported payments. Original notices and receipts stay intact."""

from dataclasses import dataclass, replace
from html import escape, unescape

import frappe
from frappe.utils import get_datetime, now_datetime

from .receipt_records import append_record

REGISTER = "Weft M-Pesa Transaction"


@dataclass(frozen=True, repr=False)
class Payment:
    company: str
    paybill: str
    environment: str
    shortcode: str
    code: str
    amount: str
    reference: str
    source: str
    receipt: str = ""
    check: str = ""
    conflict: bool = False

    @property
    def name(self) -> str:
        return f"{self.environment}-{self.shortcode}-{self.code.upper()}"


def from_notice(row):
    if row.result_code != "0" or not row.transaction_id or not row.amount_kes:
        return None
    return Payment(
        row.company,
        row.paybill,
        frappe.db.get_value("Weft M-Pesa Account", row.paybill, "environment"),
        row.shortcode,
        row.transaction_id,
        row.amount_kes,
        row.payment_reference or "",
        row.channel,
    )


def from_verified(row):
    return Payment(
        row.company,
        row.paybill,
        row.environment,
        row.shortcode,
        row.transaction_id,
        row.amount_kes,
        unescape(row.payment_reference or ""),
        "Receipt",
        receipt=row.name,
    )


def from_check(row):
    if (
        row.completed != "Yes"
        or row.result_code != "0"
        or not row.reported_amount
        or row.reported_receipt != row.transaction_id
        or row.reported_shortcode != row.shortcode
        or row.reported_currency not in (None, "", "KES")
        or row.status == "Timed out"
    ):
        return None
    reference = row.reported_reference or ""
    return Payment(
        row.company,
        row.paybill,
        frappe.db.get_value("Weft M-Pesa Account", row.paybill, "environment"),
        row.shortcode,
        row.transaction_id,
        row.reported_amount,
        "" if reference == "(missing)" else reference,
        "Status",
        check=row.name,
        conflict=row.status == "Conflict",
    )


def merge(current, payment: Payment, seen):
    """Prefer verified facts, enrich missing references, retain conflicts for finance."""
    verified = bool(current.receipt)
    conflict = (
        payment.conflict
        or current.status == "Conflict"
        or current.amount_kes != payment.amount
        or bool(
            current.payment_reference
            and payment.reference
            and current.payment_reference != payment.reference
        )
        or bool(verified and payment.receipt and current.receipt != payment.receipt)
    )
    authoritative = bool(payment.receipt and not verified)
    reference = current.payment_reference or ""
    if authoritative or (not verified and not reference and not conflict):
        reference = payment.reference
    sources = set(current.sources.split(", "))
    sources.add(payment.source)
    return dict(
        first_seen=min(get_datetime(current.first_seen), get_datetime(seen)),
        sources=", ".join(sorted(sources)),
        status="Conflict" if conflict else "Verified" if verified or authoritative else "Reported",
        amount_kes=payment.amount if authoritative else current.amount_kes,
        payment_reference=reference,
        receipt=current.receipt or payment.receipt or None,
        status_check=current.status_check or payment.check or None,
    )


def record(payment: Payment | None, seen=None, *, provider_day=None):
    """Call inside the owning M-Pesa account transaction or a maintenance migration."""
    if not payment:
        return
    seen = seen or now_datetime()
    payment = replace(payment, reference=escape(payment.reference, quote=False))
    current = frappe.db.get_value(
        REGISTER,
        payment.name,
        [
            "company",
            "paybill",
            "first_seen",
            "provider_day",
            "sources",
            "status",
            "amount_kes",
            "payment_reference",
            "receipt",
            "status_check",
        ],
        as_dict=True,
        for_update=True,
    )
    if not current:
        append_record(
            REGISTER,
            payment.name,
            company=payment.company,
            paybill=payment.paybill,
            environment=payment.environment,
            shortcode=payment.shortcode,
            transaction_id=payment.code.upper(),
            first_seen=seen,
            provider_day=provider_day,
            sources=payment.source,
            amount_kes=payment.amount,
            payment_reference=payment.reference,
            status="Conflict"
            if payment.conflict
            else "Verified"
            if payment.receipt
            else "Reported",
            receipt=payment.receipt or None,
            status_check=payment.check or None,
        )
        return (
            True,
            "Conflict" if payment.conflict else "Verified" if payment.receipt else "Reported",
        )
    if (current.company, current.paybill) != (payment.company, payment.paybill):
        raise frappe.PermissionError
    updates = merge(current, payment, seen)
    if provider_day and not current.provider_day:
        updates["provider_day"] = provider_day
    changed = {k: v for k, v in updates.items() if (current[k] or "") != (v or "")}
    if changed:
        frappe.db.set_value(REGISTER, payment.name, changed)
    return False, updates["status"]


def flag_conflict(environment: str, shortcode: str, transaction: str):
    key = f"{environment}-{shortcode}-{transaction.upper()}"
    if frappe.db.get_value(REGISTER, key, "status", for_update=True) in ("Reported", "Verified"):
        frappe.db.set_value(REGISTER, key, "status", "Conflict")
