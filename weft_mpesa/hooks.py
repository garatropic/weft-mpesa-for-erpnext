app_name = "weft_mpesa"
app_title = "Weft M-Pesa"
app_publisher = "Garatropic"
app_description = "M-Pesa payments and reconciliation for ERPNext"
app_license = "AGPL-3.0-only"

required_apps = ["erpnext"]

before_request = ["weft_mpesa.callbacks.protect_dispatch"]

doctype_js = {
    "Payment Request": "public/js/payment_request.js",
    "Sales Order": "public/js/order_prompt.js",
    "Sales Invoice": "public/js/invoice_prompt.js",
    "Weft Company Settings": ["public/js/settings_review.js", "public/js/payment_explorer.js"],
    "Weft M-Pesa Account": ["public/js/settings_review.js", "public/js/activation.js"],
}

scheduler_events = {
    "cron": {
        "* * * * *": [
            "weft_mpesa.stk_recovery.dispatch",
            "weft_mpesa.recovery.dispatch",
            "weft_mpesa.confirmations.dispatch",
            "weft_mpesa.finance.recovery.dispatch",
            "weft_mpesa.evidence_match.dispatch",
            "weft_mpesa.checkout.expire",
        ],
        "15 5 * * *": ["weft_mpesa.report_mail.dispatch"],
        "*/5 * * * *": ["weft_mpesa.reconciliation.dispatch"],
    }
}

doc_events = {
    kind: {
        "before_submit": "weft_mpesa.checkout_submit.before_submit",
        "on_submit": "weft_mpesa.checkout_submit.on_submit",
    }
    for kind in ("POS Invoice", "Sales Invoice")
}

page_js = {"point-of-sale": "public/js/pos_payments.js"}

doc_events["POS Closing Entry"] = {
    "on_submit": "weft_mpesa.shift.link",
    "on_cancel": "weft_mpesa.shift.unlink",
}

for finance_document in (
    "Payment Entry",
    "Weft Posting",
    "Weft Verified Receipt",
    "Weft Reallocation",
    "Weft Refund Request",
    "Weft Reversal",
    "Weft Company Settings",
):
    doctype_js[finance_document] = [
        *doctype_js.get(finance_document, []),
        "public/js/finance.js",
    ]

has_permission = {}
permission_query_conditions = {}
for daily_document in (
    "Weft Daily Review",
    "Weft Settlement",
    "Weft Fee Proposal",
    "Weft Opening Balance",
):
    has_permission[daily_document] = "weft_mpesa.finance.daily.access.staff_document"
    permission_query_conditions[daily_document] = "weft_mpesa.finance.daily.access.staff_list"
    doctype_js[daily_document] = "public/js/daily_review.js"

doc_events["Payment Request"] = {"on_submit": "weft_mpesa.invitations.submitted"}
app_include_js = ["/assets/weft_mpesa/js/live_payments.js"]
