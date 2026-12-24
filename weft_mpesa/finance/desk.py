"""Desk methods provide authorized previews, navigation and human decisions."""

import json

import frappe

from .. import posting_workflow as wf
from ..configuration import COMPANY, authorized
from ..controls import DAILY, WORKFLOWS
from . import matching, reallocation, refunds, service
from .common import manager, policy, require, source


def payload(value):
    """Parse a JSON string or dict payload from Desk requests and require a mapping."""
    # Desk form posts serialize nested values, JSON requests already carry objects.
    if isinstance(value, str):
        value = json.loads(value)
    require(isinstance(value, dict), "Expected a finance record.")
    return value


@frappe.whitelist(methods=["POST"])
def submit(operation: str, receipt: str, key: str, data: dict | str) -> dict:
    """Create a finance request (matching, reallocation, refund or reversal) from Desk."""
    manager()
    return service.submit(operation, key, receipt, payload(data))


@frappe.whitelist(methods=["POST"])
def transition(operation: str, name: str, revision: str, action: str, data: dict | str) -> None:
    """Apply an authorized Accounts Manager action to a finance request in Desk."""
    manager()
    service.act(operation, name, revision, action, payload(data))


@frappe.whitelist(methods=["POST"])
def state(operation: str, name: str) -> dict:
    """Return current status, revision and permitted Desk actions for a finance request."""
    manager()
    return service.status(operation, name)


@frappe.whitelist(methods=["POST"])
def preview_policy(
    settings: str, operation: str, mode: str, template_name: str, default: str
) -> dict:
    """Preview the resolved approval workflow steps for a company settings operation."""
    manager()
    require(operation in WORKFLOWS, "Select an operation.")
    company = authorized(COMPANY, settings)
    company.check_permission("write")
    authorized("Company", company.company)
    if template_name:
        authorized("Workflow", template_name)
    company.approval_policy = default
    company.set(operation + "_approval", mode)
    company.set(operation + "_template", template_name)
    return policy(company, operation)


@frappe.whitelist(methods=["POST"])
def template(settings: str, operation: str, mode: str = "Maker-checker") -> str:
    """Create an inactive native Frappe Workflow template for a finance operation."""
    manager()
    require(operation in WORKFLOWS, "Select an operation.")
    company = authorized(COMPANY, settings)
    company.check_permission("write")
    authorized("Company", company.company)
    frappe.has_permission("Workflow", "create", throw=True)
    title = f"Weft {operation} {settings}"
    require(
        not frappe.db.exists("Workflow", title), "Select the existing workflow in company settings."
    )
    rows = wf._template(mode != "Single approver")
    if mode == "Multi-stage":
        final = "Weft Final Review"
        rows = [
            rows[0],
            dict(state=wf.CHECK, action="Recommend approval", next_state=final, allowed=wf.ROLE),
            rows[2],
            *(dict(row, state=final) for row in rows[1:]),
        ]
    return wf.create_template(title, WORKFLOWS[operation], rows).name


@frappe.whitelist(methods=["POST"])
def context(kind: str, name: str) -> dict:
    """Load Desk finance action context (candidate entries, allocations, refund options) for a payment."""
    manager()
    require(kind in ("Payment Entry", "Weft Posting", "Weft Verified Receipt"), "Select a payment.")
    doc = authorized(kind, name)
    authorized("Company", doc.company)
    key = (
        name
        if kind != "Payment Entry"
        else frappe.db.get_value(wf.POSTING, dict(company=doc.company, entry=name))
    )
    if not key or not frappe.db.exists(wf.POSTING, key):
        return {}
    ctx = source(key, matching=True, lock=False)
    result = dict(
        receipt=key,
        company=doc.company,
        account=ctx.bill.name,
        original=ctx.receipt.transaction_id,
        amount=ctx.receipt.amount_kes,
        entry=ctx.posting.entry,
        alternate=bool(ctx.settings.alternate_destination),
    )
    if ctx.posting.status == "Needs review":
        result["entries"] = matching.candidates(ctx)
    if ctx.posting.entry:
        entry = authorized("Payment Entry", ctx.posting.entry)
        visible = set(
            frappe.get_list(
                "Sales Invoice",
                filters={
                    "name": [
                        "in",
                        [
                            r.reference_name
                            for r in entry.references
                            if r.reference_doctype == "Sales Invoice"
                        ]
                        or [""],
                    ]
                },
                pluck="name",
                limit_page_length=51,
            )
        )
        result.update(
            customer=entry.party,
            revision=str(entry.modified),
            allocations=[
                dict(invoice=row.reference_name, amount=str(row.allocated_amount))
                for row in entry.references
                if row.reference_doctype == "Sales Invoice" and row.reference_name in visible
            ],
        )
    return result


@frappe.whitelist(methods=["POST"])
def preview(receipt: str, targets: dict | str) -> str:
    """Preview projected invoice and customer credit balances before submitting a reallocation."""
    return reallocation.preview(source(receipt), payload(targets))


@frappe.whitelist(methods=["POST"])
def balance(receipt: str, credit_note: str = "") -> str:
    """Return currently available refundable KES credit for a receipt or linked credit note."""
    return str(refunds.limits(source(receipt), credit_note)[0])


@frappe.whitelist(methods=["POST"])
def queue(filters: dict | str, offsets: dict | str | None = None) -> list:
    """Return a merged, paginated queue of pending or searched finance and daily work for Desk."""
    manager()
    offsets = payload(offsets) if offsets else {}
    require(
        all(k in WORKFLOWS and type(v) is int and 0 <= v <= 1000000 for k, v in offsets.items()),
        "Refine the selection.",
    )
    filters = payload(filters)
    require(
        all(v is None or isinstance(v, str) and len(v) <= 140 for v in filters.values()),
        "Check the finance filters.",
    )
    if filters.get("company"):
        authorized("Company", filters["company"])
    if filters.get("account"):
        authorized("Weft M-Pesa Account", filters["account"])
    search = filters.get("search")
    receipts = []
    if search:
        scope = {"transaction_id": search}
        if filters.get("company"):
            scope["company"] = filters["company"]
        if filters.get("account"):
            scope["paybill"] = filters["account"]
        receipts = frappe.get_list(
            "Weft Verified Receipt", filters=scope, pluck="name", limit_page_length=100
        )
    kinds = WORKFLOWS.items()
    results = []
    for op, kind in kinds:
        if filters.get("operation") and op != filters["operation"]:
            continue
        where = {}
        if op == "matching":
            where["status"] = ["in", ["Needs review", "Match review", "Posted"]]
        elif not filters.get("status") and not filters.get("search"):
            where["status"] = [
                "not in",
                ["Completed", "Cancelled", "Declined", "Resolved", "Failed"],
            ]
        if filters.get("company"):
            where["company"] = filters["company"]
        if filters.get("status"):
            where["status"] = filters["status"]
        if filters.get("since"):
            where["creation"] = [">=", filters["since"]]
        if filters.get("account"):
            if op == "matching":
                where["finance_account"] = filters["account"]
            else:
                where["account"] = filters["account"]
        if op in DAILY:
            if not filters.get("status") and not search:
                where["status"] = [
                    "in",
                    ["Awaiting approval", "Accounting retry"]
                    + (["Approved"] if op in ("fees", "settlement") else []),
                ]
            if search:
                where["name"] = search
            for row in frappe.get_list(
                kind,
                filters=where,
                fields=[
                    "name",
                    "company",
                    "account",
                    "day",
                    "amount_kes",
                    "status",
                    "modified",
                    "detail",
                ],
                order_by="modified desc, name desc",
                limit_start=offsets.get(op, 0),
                limit_page_length=26,
            ):
                results.append(
                    dict(
                        row,
                        operation=op,
                        kind=kind,
                        transaction_id=str(row.day),
                        customer=row.account,
                        next_action=row.detail or row.status,
                    )
                )
            continue
        fields = ["name", "company", "receipt", "customer", "amount_kes", "status", "modified"]
        entry = "entry" if op == "matching" else "source_entry"
        fields += [entry, "transaction_id"] if op == "matching" else [entry]
        if op in ("refund", "reversal"):
            fields += ["conflict", "verification"]
        if op == "reversal":
            fields.append("resolution")
        if op == "refund":
            fields.append("recipient_confirmed_by")
        ors = (
            {
                k: search
                for k in (
                    "name",
                    "receipt",
                    entry,
                    "transaction_id" if op == "matching" else "customer",
                )
            }
            if search
            else {}
        )
        if receipts:
            ors["receipt"] = ["in", [search, *receipts]]
        if not search and op == "matching" and not filters.get("status"):
            where["status"] = ["in", ["Needs review", "Match review"]]
        rows = frappe.get_list(
            kind,
            filters=where,
            or_filters=ors,
            fields=fields,
            order_by="modified desc, name desc",
            limit_start=offsets.get(op, 0),
            limit_page_length=26,
        )
        results.extend(
            dict(
                row,
                operation=op,
                kind=kind,
                next_action=service.next_action(frappe._dict(row, doctype=kind)),
            )
            for row in rows
        )
    return sorted(
        results, key=lambda row: (str(row["modified"]), row["name"], row["operation"]), reverse=True
    )[:26]
