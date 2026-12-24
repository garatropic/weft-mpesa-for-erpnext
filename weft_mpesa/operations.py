"""Account portfolio. Each action runs under the acting manager's current permissions."""

import frappe
from frappe import _

from . import paybill_setup as setup
from . import reconciliation as sync
from .configuration import BILL, authorized, effective
from .finance.common import manager, require
from .payment_replay import digest
from .transactions import REGISTER

FIELDS = (
    "auto_sync",
    "sync_interval",
    "max_kes",
    "partial_payments",
    "overpayments",
    "notifications_email",
    "notifications_sms",
    "notifications_whatsapp",
    "activation_approval",
)


def accounts(company, account="", branch="", start=0, limit=25):
    manager()
    authorized("Company", company)
    from .environment import selected

    where = {"company": company, "environment": selected()}
    if account:
        where["name"] = account
    if branch:
        where["branch"] = ["is", "not set"] if branch == _("Unassigned") else branch
    return frappe.get_list(
        BILL,
        filters=where,
        fields=[
            "name",
            "environment",
            "shortcode",
            "branch",
            "registration_status",
            "pending_review",
        ],
        order_by="name asc",
        limit_start=start,
        limit_page_length=limit,
    )


@frappe.whitelist(methods=["GET"])
def portfolio(company: str, start: int = 0) -> list:
    bills = accounts(company, start=max(0, start))
    if not bills:
        return []
    scope = dict(company=company, paybill=["in", [r.name for r in bills]])

    def grouped(doctype, function, field, **filters):
        expression = (
            {function: field, "as": "value"}
            if int(frappe.__version__.split(".")[0]) >= 16
            else f"{function}({field}) as value"
        )
        return {
            r.paybill: r.value
            for r in frappe.get_list(
                doctype,
                filters={**scope, **filters},
                fields=["paybill", expression],
                group_by="paybill",
                order_by="paybill asc",
                limit_page_length=25,
            )
        }

    latest = grouped(sync.RUN, "MAX", "creation", source=["in", sync.PULLS])
    success = grouped(sync.RUN, "MAX", "period_end", source=["in", sync.PULLS], status="Completed")
    unresolved = grouped(REGISTER, "COUNT", "name", status=["!=", "Verified"])
    attempts = (
        frappe.get_list(
            sync.RUN,
            filters={
                **scope,
                "source": ["in", sync.PULLS],
                "creation": ["in", list(latest.values())],
            },
            fields=["creation", "paybill", "status", "checked"],
            limit_page_length=626,
        )
        if latest
        else []
    )
    for bill in bills:
        row = next(
            (r for r in attempts if r.paybill == bill.name and r.creation == latest.get(bill.name)),
            None,
        )
        bill.update(
            last=success.get(bill.name),
            exceptions=unresolved.get(bill.name, 0),
            result=("Empty" if row.status == "Completed" and not row.checked else row.status)
            if row
            else "Never synced",
        )
        bill.pending_review = bool(bill.pending_review)
    return bills


def _preview(name, action, field, value, reason, lock):
    manager()
    bill, settings = sync._scope(name, lock)
    require(
        action in ("sync", "retry", "change", "register", "enroll"), "Select an account action."
    )
    detail = []
    blocked = ""
    if action == "change":
        require(field in FIELDS, "Select a supported operational setting.")
        meta = bill.meta.get_field(field)
        if field in ("auto_sync", "max_kes"):
            require(
                value.isascii()
                and value.isdigit()
                and len(value) <= 9
                and (int(value) in (0, 1) if field == "auto_sync" else int(value) > 0),
                "Check the number.",
            )
        else:
            require(value in meta.options.split("\n"), "Check the selected option.")
        detail = [meta.label, str(bill.get(field) or "Default"), value]
        if settings.pending_review or bill.pending_review:
            blocked = "Pending review"
    elif action == "register":
        urls = setup.destinations(bill)
        state = setup.registration_state(bill, settings, effective(settings, bill), urls)
        blocked = state["reason"] or (
            "" if state["status"] in ("Pending", "Rejected", "Retry cleared") else state["status"]
        )
        detail = [state["timeout"], urls.get("validation", ""), urls.get("confirmation", "")]
    else:
        blocked = sync._blocked(bill, settings)
        if action == "retry":
            last = sync._latest(bill, source=["in", sync.PULLS])
            if not last or last.status != "Failed":
                blocked = "No failed sync"
        if action == "enroll":
            previous = sync._latest(bill, source="Registration")
            if previous:
                blocked = "Review previous enrollment on the account"
            detail = [setup.destinations(bill).get("confirmation", "")]
    version = digest(
        name, bill.modified, settings.modified, action, field, value, reason, detail, blocked
    )
    return bill, dict(
        version=version,
        blocked=blocked,
        detail=detail,
        environment=bill.environment,
        shortcode=bill.shortcode,
    )


@frappe.whitelist(methods=["POST"])
def preview(name: str, action: str, field: str = "", value: str = "", reason: str = "") -> dict:
    return _preview(name, action, field, value, reason, False)[1]


@frappe.whitelist(methods=["POST"])
def apply_action(
    name: str,
    action: str,
    version: str,
    field: str = "",
    value: str = "",
    reason: str = "",
    number: str = "",
) -> str:
    bill, plan = _preview(name, action, field, value, reason, True)
    require(
        not plan["blocked"] and plan["version"] == version, "Review the current settings first."
    )
    if action == "change":
        from .settings_review import changes, snapshot

        old = snapshot(bill)
        if field == "activation_approval":
            require(bool(reason.strip()), "Enter an approval change reason.")
            bill.activation_reason = reason
        bill.set(field, int(value) if field in ("auto_sync", "max_kes") else value)
        settings = sync._scope(name)[1]
        bill.reviewed_changes = dict(
            changes=changes(old, snapshot(bill)), revision=settings.revision, document=bill.revision
        )
        bill.save()
        return _("Awaiting review") if bill.pending_review else _("Saved")
    if action == "register":
        _bill, settings = sync._scope(name)
        state = setup.registration_state(
            bill, settings, effective(settings, bill), setup.destinations(bill)
        )
        return setup.register_urls(name, state["revision"])
    if action == "enroll":
        return sync.register_pull(name, number, bill.revision)
    frappe.enqueue(
        "weft_mpesa.operations.run_sync",
        name=name,
        retry_only=action == "retry",
        enqueue_after_commit=True,
        job_id="weft-sync-" + digest(name),
        deduplicate=True,
    )
    return _("Queued")


def run_sync(name, retry_only):
    manager()
    bill, _settings = sync._scope(name)
    if retry_only:
        last = sync._latest(bill, source=["in", sync.PULLS])
        if not last or last.status != "Failed":
            return
    sync.sync_now(name)
