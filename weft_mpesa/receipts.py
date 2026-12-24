"""Internal receipt transaction. No guest handler can supply an evidence lookup."""

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from html import escape

import frappe

from . import transactions
from .configuration import authorized
from .daraja.evidence import Lookup, Receipt, Verdict, compare
from .receipt_records import append_record
from .routing import receiving_paybill

RECEIPT = "Weft Verified Receipt"
EVENT = "Weft Receipt Event"


@dataclass(frozen=True)
class Result:
    """Outcome of verifying and storing a receipt claim, with the receipt ID when stored."""

    verdict: Verdict
    receipt: str | None = None


def _key(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _facts(claim: Receipt):
    # Escape markup reversibly before Frappe's text sanitization.
    return dict(
        amount_kes=format(claim.amount, ".2f"),
        payment_reference=escape(claim.reference, quote=False),
    )


def _authorized_receiver(claim: Receipt):
    from .environment import provisioned

    bill = receiving_paybill(claim.environment.title(), claim.shortcode)
    if not bill or not provisioned(bill):
        raise frappe.PermissionError
    return bill


def verify_and_store(claim: Receipt, *, lookup: Lookup) -> Result:
    """Participate in a caller-owned transaction. Workers should use store_in_worker."""
    bill = _authorized_receiver(claim)
    verdict = compare(claim, lookup=lookup)
    if verdict == Verdict.INCONCLUSIVE:
        return Result(verdict)
    return _persist(bill, claim, verdict)


def store_in_worker(claim: Receipt, *, lookup: Lookup) -> Result:
    """Own the worker transaction. Retry stale snapshots without repeating provider I/O."""
    bill = _authorized_receiver(claim)
    verdict = compare(claim, lookup=lookup)
    if verdict == Verdict.INCONCLUSIVE:
        return Result(verdict)
    for attempt in range(3):
        try:
            current = _authorized_receiver(claim) if attempt else bill
            if not current or (current.name, current.company) != (bill.name, bill.company):
                raise frappe.PermissionError
            result = _persist(current, claim, verdict)
            frappe.db.commit()
            return result
        except frappe.QueryDeadlockError:
            frappe.db.rollback()
            if attempt == 2:
                raise
    raise RuntimeError("Receipt retry limit reached")


def _persist(bill, claim: Receipt, verdict: Verdict) -> Result:
    environment = claim.environment.title()
    facts = _facts(claim)
    scope = dict(company=bill.company, paybill=bill.name)
    # Serialize inserts after provider I/O. MariaDB can still require a new
    # transaction when the worker began with a stale snapshot.
    current = frappe.db.get_value(
        "Weft M-Pesa Account",
        bill.name,
        ["company", "environment", "shortcode"],
        as_dict=True,
        for_update=True,
    )
    if not current or (current.company, current.environment, current.shortcode) != (
        bill.company,
        environment,
        claim.shortcode,
    ):
        raise frappe.PermissionError
    # The register treats provider codes case-insensitively. Preserve the first
    # receipt (including pre-upgrade mixed-case keys) and its original evidence.
    code = claim.transaction.upper()
    key = frappe.db.get_value(
        transactions.REGISTER, f"{environment}-{claim.shortcode}-{code}", "receipt", for_update=True
    ) or _key(claim.environment, claim.shortcode, code)
    original = frappe.db.get_value(
        RECEIPT,
        key,
        ["company", "paybill", "amount_kes", "payment_reference"],
        as_dict=True,
        for_update=True,
    )
    created = not original and verdict == Verdict.VERIFIED
    if created:
        append_record(
            RECEIPT,
            key,
            **scope,
            **facts,
            environment=environment,
            shortcode=claim.shortcode,
            transaction_id=claim.transaction,
        )
        original = {**scope, **facts}
    if original:
        if any(original[k] != v for k, v in scope.items()):
            raise frappe.PermissionError
        if any((original[k] or "") != v for k, v in facts.items()):
            verdict = Verdict.CONFLICT
    outcome = "Conflict" if verdict == Verdict.CONFLICT else "Awaiting matching"
    event_key = _key(key, outcome, *facts.values())
    if not frappe.db.get_value(EVENT, event_key, "name", for_update=True):
        append_record(
            EVENT,
            event_key,
            **scope,
            **facts,
            receipt=key if original else None,
            outcome=outcome,
            transaction_id=claim.transaction,
        )
    if verdict == Verdict.VERIFIED:
        transactions.record(
            transactions.Payment(
                bill.company,
                bill.name,
                environment,
                claim.shortcode,
                claim.transaction,
                facts["amount_kes"],
                claim.reference,
                "Receipt",
                receipt=key,
            )
        )
    else:
        transactions.flag_conflict(environment, claim.shortcode, claim.transaction)
    if created:
        from .controls import notify_account
        from .recovery import queue_receipt

        notify_account(bill.company, bill.name)

        queue_receipt(key, bill.company, claim.transaction, facts["amount_kes"])
        frappe.enqueue(
            "weft_mpesa.posting.post_in_worker", receipt_key=key, enqueue_after_commit=True
        )
    return Result(verdict, key if original else None)


def verify_c2b_notice(name: str, *, lookup: Lookup) -> Result:
    """Process a retained sandbox notice in its own job, never in validation or ingress.

    Only the restricted inbox reader can start this path. The lookup must be an
    independent final evidence source. The sandbox status API alone lacks proof.
    """
    notice = authorized("Weft Sandbox Notice", name)
    if notice.channel != "C2B":
        raise ValueError("Expected a C2B notice")
    bill = receiving_paybill(
        authorized("Weft M-Pesa Account", notice.paybill).environment, notice.shortcode
    )
    if not bill or (bill.name, bill.company) != (notice.paybill, notice.company):
        raise frappe.PermissionError
    claim = Receipt(
        bill.environment.lower(),
        notice.transaction_id,
        notice.shortcode,
        Decimal(notice.amount_kes),
        notice.payment_reference or "",
    )
    return verify_and_store(claim, lookup=lookup)
