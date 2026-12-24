"""Generate one scheduled summary in the recipient's own Desk scope."""

import csv
from datetime import datetime, timedelta
from html import escape
from io import StringIO
from urllib.parse import quote, urlencode

import frappe
from frappe.utils import get_url

from .paybill_setup import isolated
from .policies.reconciliation import EAT
from .reporting import REPORTS, execute

SCHEDULE = "Weft Report Schedule"


def dispatch():
    today = datetime.now(EAT).date()
    if isolated():
        return
    filters = {
        "enabled": 1,
        "frequency": ["in", ["Daily", "Weekly"] if today.weekday() == 0 else ["Daily"]],
    }
    while True:
        batch = frappe.get_all(
            SCHEDULE,
            filters=filters,
            fields=["name", "last_sent"],
            order_by="name asc",
            limit_page_length=500,
        )
        for row in batch:
            if str(row.last_sent) != str(today):
                frappe.enqueue(
                    "weft_mpesa.report_mail.deliver",
                    name=row.name,
                    job_id="report-" + row.name,
                    deduplicate=True,
                )
        if len(batch) < 500:
            return
        filters["name"] = [">", batch[-1].name]


def _attachment(columns, records, kind):
    if kind not in ("CSV", "XLSX"):
        return []

    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    values = [[c["label"] for c in columns]] + [
        [cell(r.get(c["fieldname"])) for c in columns] for r in records
    ]
    if kind == "CSV":
        output = StringIO()
        csv.writer(output).writerows(values)
        data = output.getvalue().encode("utf-8-sig")
    else:
        from frappe.utils.xlsxutils import make_xlsx

        data = make_xlsx(values, "Weft").getvalue()
    return [dict(fname="weft." + kind.lower(), fcontent=data)]


def deliver(name):
    today = datetime.now(EAT).date()
    if isolated():
        return
    doc = frappe.get_doc(SCHEDULE, name, for_update=True)
    if (
        not doc.enabled
        or str(doc.last_sent) == str(today)
        or (doc.frequency == "Weekly" and today.weekday() != 0)
    ):
        return
    email = frappe.db.get_value(
        "User", {"name": doc.recipient, "enabled": 1, "user_type": "System User"}, "email"
    )
    if not email:
        return
    original = frappe.session.user
    try:
        # Scheduler only. Run the report with the recipient’s actual Frappe permissions.
        frappe.set_user(doc.recipient)  # nosemgrep: frappe-setuser
        if "Accounts Manager" not in frappe.get_roles():
            return
        filters = dict(
            company=doc.company,
            account=doc.account or "",
            from_date=str(today - timedelta(days=7 if doc.frequency == "Weekly" else 1)),
            to_date=str(today - timedelta(days=1)),
        )
        columns, records = execute(REPORTS.index(doc.report), filters)
        if doc.account and not records:
            return
        url = (
            get_url(allow_header_override=False)
            + "/app/query-report/"
            + quote(doc.report)
            + "?"
            + urlencode(filters)
        )
        total = sum(r["amount"] for r in records)
        message = f"<p>{filters['from_date']} – {filters['to_date']} · {len(records)} rows</p>"
        if doc.report == REPORTS[0]:
            message += f"<p>Verified collections · KES {total:,.2f}</p>"
        message += f'<a href="{escape(url)}">Open report in Desk</a>'
        frappe.sendmail(
            recipients=[email],
            subject=doc.report,
            message=message,
            attachments=_attachment(columns, records, doc.attachment),
        )
        frappe.db.set_value(SCHEDULE, name, "last_sent", today)
    finally:
        frappe.set_user(original)  # nosemgrep: frappe-setuser
