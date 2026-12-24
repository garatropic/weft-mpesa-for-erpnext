"""Restore the statement index from original normalized evidence, never a later conflict."""

from html import unescape

import frappe

from weft_mpesa.policies.reconciliation import activity
from weft_mpesa.reconciliation import _activity_digest


def runs():
    start = 0
    while batch := frappe.get_all(
        "Weft Reconciliation",
        filters={"source": "Statement", "status": "Completed"},
        fields=["name", "paybill", "environment"],
        order_by="creation asc, name asc",
        limit_start=start,
        limit_page_length=100,
    ):
        yield from batch
        start += len(batch)


def execute():
    kind = "Weft Statement Activity"
    for run in runs():
        for item in frappe.get_all(
            "Weft Reconciliation Item",
            filters={"parent": run.name},
            fields=[
                "idx",
                "transaction_id",
                "kind",
                "activity_time",
                "payment_reference",
                "amount_kes",
                "outcome",
            ],
            order_by="idx",
        ):
            key = _activity_digest(run.paybill, item.transaction_id)
            saved = frappe.db.get_value(kind, key, ["digest", "run"], as_dict=True)
            if not saved:
                continue
            if item.outcome == "Conflict":
                frappe.db.set_value(kind, key, "conflict", 1, update_modified=False)
            if saved.run or item.outcome in ("Conflict", "Duplicate row"):
                continue
            row = activity(
                item.transaction_id,
                item.activity_time,
                item.kind,
                str(item.amount_kes),
                unescape(item.payment_reference or ""),
            )
            if saved.digest == _activity_digest(
                row.kind, row.date.isoformat(), format(row.amount, ".2f"), row.reference
            ):
                frappe.db.set_value(
                    kind,
                    key,
                    dict(
                        day=row.date.date(),
                        kind=row.kind,
                        environment=run.environment,
                        amount_kes=format(row.amount, ".2f"),
                        run=run.name,
                        row_index=item.idx,
                    ),
                    update_modified=False,
                )
