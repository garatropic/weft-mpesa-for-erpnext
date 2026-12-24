"""Schedule accounting retries for the person whose native write failed."""

from datetime import timedelta

import frappe
from frappe.utils import now_datetime
from frappe.utils.background_jobs import execute_job, get_queue

from ..configuration import authorized
from ..controls import FINANCE
from ..payment_replay import digest
from ..policies.checkout import retry_delay
from . import events
from .common import source


def due(attempt, limit):
    delay = retry_delay(attempt, limit)
    return now_datetime() + timedelta(minutes=delay) if delay else None


def dispatch():
    # The scheduler runs with elevated rights. Use the native worker's user
    # argument so every permission check runs as the recorded finance user.
    for operation in ("refund", "reversal"):
        rows = frappe.get_all(
            FINANCE[operation],
            filters={
                "status": "Accounting retry",
                "retry_at": ["<=", now_datetime()],
                "conflict": 0,
            },
            fields=["name", "modified_by", "revision"],
            order_by="retry_at asc",
            limit_page_length=25,
        )
        if not rows:
            continue
        enabled = set(
            frappe.get_all(
                "User",
                filters={"name": ["in", [r.modified_by for r in rows]], "enabled": 1},
                pluck="name",
                limit_page_length=25,
            )
        )
        queue = get_queue("default")
        for row in rows:
            if not row.modified_by or row.modified_by not in enabled:
                continue
            job = "weft_mpesa.finance.recovery.retry"
            job_id = digest(frappe.local.site, operation, row.name, row.revision)
            if queue.fetch_job(job_id):
                continue
            queue.enqueue_call(
                execute_job,
                job_id=job_id,
                kwargs=dict(
                    site=frappe.local.site,
                    method=job,
                    event=None,
                    job_name=job,
                    user=row.modified_by,
                    kwargs=dict(operation=operation, name=row.name, revision=row.revision),
                ),
            )


def retry(operation, name, revision):
    actor = frappe.session.user
    if operation not in ("refund", "reversal") or not frappe.db.get_value("User", actor, "enabled"):
        return
    kind = FINANCE[operation]
    ctx = source(authorized(kind, name).receipt)
    doc = authorized(kind, name, lock=True)
    if (
        doc.status == "Accounting retry"
        and not doc.conflict
        and doc.modified_by == actor
        and doc.revision == revision
        and doc.retry_at
        and doc.retry_at <= now_datetime()
        and doc.source_entry == ctx.entry.name
    ):
        events.attempt(ctx, doc)
