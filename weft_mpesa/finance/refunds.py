"""Reserve each shilling against both the receipt and the native credit."""

import re

import frappe

from ..configuration import authorized, effective
from ..payment_replay import digest
from ..policies.finance import available
from .accounting import SI, credit, money
from .common import REFUND, REVERSAL, create, parse, require, save
from .reallocation import clear


def recipient(number):
    require(
        isinstance(number, str) and re.fullmatch(r"254[17][0-9]{8}", number),
        "Confirm a Kenyan mobile number in 254 format.",
    )
    return digest("refund recipient", number)


def evidence(name, ctx):
    proof = authorized("File", name)
    require(
        proof.is_private
        and not proof.is_folder
        and proof.attached_to_doctype
        in (
            "Sales Invoice",
            "Payment Entry",
            "Weft Verified Receipt",
            "Weft Posting",
            REFUND,
            REVERSAL,
        )
        and proof.attached_to_name,
        "Select private evidence attached to a payment or finance document.",
    )
    linked = authorized(proof.attached_to_doctype, proof.attached_to_name)
    related = {
        "Payment Entry": {ctx.entry.name},
        "Weft Verified Receipt": {ctx.receipt.name},
        "Weft Posting": {ctx.posting.name},
        SI: {r.reference_name for r in ctx.entry.references if r.reference_doctype == SI},
    }
    require(
        linked.company == ctx.bill.company
        and (
            linked.name in related.get(linked.doctype, set())
            or (linked.doctype in (REFUND, REVERSAL) and linked.receipt == ctx.receipt.name)
        ),
        "Attach private evidence to this payment or a linked record.",
    )
    return proof.name


def total(filters, exclude):
    rows = frappe.db.get_values(
        REFUND,
        dict(filters, name=["!=", exclude or ""]),
        ["amount_kes"],
        limit=501,
        for_update=True,
    )
    require(len(rows) < 501, "Review the refund history before continuing.")
    return sum(money(row[0]) for row in rows)


def limits(ctx, note=None, exclude=None):
    clear(ctx)
    require(
        effective(ctx.settings, ctx.bill)["refund_requests"] == "Enabled",
        "Refund requests are disabled.",
    )
    require(
        not frappe.db.get_value(
            REVERSAL,
            dict(receipt=ctx.receipt.name, status=["not in", ["Declined", "Needs review"]]),
            for_update=True,
        ),
        "Check the reversal before refunding.",
    )
    if note:
        doc = authorized(SI, note, lock=True)
        require(
            doc.company == ctx.bill.company
            and doc.customer == ctx.entry.party
            and doc.is_return
            and doc.currency == "KES"
            and doc.debit_to == ctx.entry.paid_from
            and doc.docstatus == 1
            and doc.return_against
            and any(
                r.reference_doctype == SI and r.reference_name == doc.return_against
                for r in ctx.entry.references
            ),
            "Select a submitted return for an invoice paid by this receipt.",
        )
        authorized(SI, doc.return_against)
    committed = total(
        dict(receipt=ctx.receipt.name, status=["not in", ["Declined", "Cancelled", "Failed"]]),
        exclude,
    )
    source = (
        dict(credit_note=note)
        if note
        else dict(source_entry=ctx.entry.name, credit_note=["is", "not set"])
    )
    held = total(dict(source, reserved=1), exclude)
    balance = -money(doc.outstanding_amount) if note else credit(ctx.entry)
    return available(money(ctx.receipt.amount_kes), committed, balance, held), balance


def request(ctx, amount, reason, destination, evidence_file, credit_note=None, alternate=False):
    value = parse(amount)
    require(
        not alternate or ctx.settings.alternate_destination,
        "Alternative destinations are disabled.",
    )
    require(alternate in (0, 1), "Select a valid destination policy.")
    proof = evidence(evidence_file, ctx)
    limit, balance = limits(ctx, credit_note)
    require(
        value <= limit,
        "Insufficient refundable credit. Check reservations or create a credit note for returned goods.",
    )
    from .payout import reservation

    return create(
        ctx,
        "refund",
        reason,
        amount_kes=value,
        reserved=1,
        credit_note=credit_note or None,
        baseline=str(balance),
        evidence=proof,
        alternate=int(alternate),
        **reservation(ctx, alternate),
        destination_key=recipient(destination),
        recipient_hint="••••" + destination[-4:],
    )


def validate(ctx, doc):
    evidence(doc.evidence, ctx)
    limit, balance = limits(ctx, doc.credit_note, doc.name)
    require(
        doc.reserved and money(doc.amount_kes) <= limit and money(doc.baseline) == balance,
        "Credit changed. Review this reservation before proceeding.",
    )
    require(
        not doc.alternate or ctx.settings.alternate_destination,
        "Alternative destinations are disabled.",
    )


def begin(ctx, doc, number, *, api=False):
    require(
        doc.status == "Approved"
        and bool(doc.funding_code) == api
        and not doc.transfer_attempt
        and doc.recipient_confirmed_by
        and not doc.operator
        and not doc.verification
        and recipient(number) == doc.destination_key,
        "Check the approved recipient before execution.",
    )
    validate(ctx, doc)
    require(
        ctx.settings.manual_verification,
        "Enable an independent verification route before making a transfer.",
    )
    save(
        doc,
        "API execution started" if api else "Portal execution started",
        operator=frappe.session.user,
        status="Executing",
    )


def cancel(doc):
    require(
        doc.status in ("Awaiting approval", "Approved")
        and not doc.operator
        and not doc.provider_code
        and not doc.conflict,
        "Check the portal outcome before releasing this reservation.",
    )
    require(
        frappe.session.user == doc.proposed_by or "Accounts Manager" in frappe.get_roles(),
        "Check cancellation access.",
    )
    save(doc, "Withdrawn before execution", reserved=0, status="Cancelled")


def confirm(ctx, doc, number, proof):
    # The receipt stores no recoverable phone. Never infer a payer from a contact.
    require(
        doc.status == "Approved"
        and not doc.recipient_confirmed_by
        and not doc.conflict
        and doc.proposed_by != frappe.session.user
        and recipient(number) == doc.destination_key,
        "A different person must independently confirm the approved recipient.",
    )
    validate(ctx, doc)
    save(
        doc,
        "Recipient confirmed",
        recipient_confirmed_by=frappe.session.user,
        recipient_proof=evidence(proof, ctx),
    )
