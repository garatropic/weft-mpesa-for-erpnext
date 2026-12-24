"""Send approved refunds synchronously so no phone number enters a background queue."""

import json
import re
import secrets
from decimal import Decimal

import frappe

from ..configuration import authorized, effective
from ..daraja.refund import Credentials, Payout, send
from ..environment import provisioned
from ..paybill_setup import isolated
from ..posting_workflow import restart
from .common import policy, require, save


def mapping(bill):
    routes = frappe.conf.get("weft_refund_routes") or {}
    route = routes.get(bill.name) if isinstance(routes, dict) else None
    if (
        not isinstance(route, dict)
        or route.get("environment") != bill.environment
        or route.get("company") != bill.company
    ):
        return {}
    return route


def fingerprint(bill, settings):
    from ..payment_replay import digest

    route = mapping(bill)
    if not route or not provisioned(bill, "refunds"):
        return ""
    return digest(
        "refund-route",
        bill.name,
        bill.company,
        bill.shortcode,
        route,
        settings.auto_refund,
        settings.refund_approval,
        settings.refund_template,
    )


def reservation(ctx, alternate):
    route = mapping(ctx.bill)
    configured = frappe.conf.get("weft_refund_routes")
    if not route and (
        configured is None or (isinstance(configured, dict) and ctx.bill.name not in configured)
    ):
        return {}
    require(
        isinstance(route.get("shortcode"), str)
        and re.fullmatch(r"[0-9]{5,7}", route["shortcode"])
        and isinstance(route.get("ledger"), str)
        and route["ledger"].strip(),
        "Check the configured refund route before requesting a refund.",
    )
    return dict(
        funding_ledger=route.get("ledger"),
        funding_code=route.get("shortcode"),
        automatic=int(bool(ctx.settings.auto_refund and not alternate)),
    )


def submit(ctx, doc, number, *, automatic):
    from . import events, refunds

    bill = ctx.bill
    route = mapping(bill)
    require(
        bool(route)
        and not isolated()
        and provisioned(bill, "refunds")
        and not bill.pending_review
        and not ctx.settings.pending_review
        and not doc.conflict
        and not doc.transfer_attempt
        and effective(ctx.settings, bill)["refund_requests"] == "Enabled"
        and doc.funding_ledger
        and doc.funding_ledger == route.get("ledger")
        and doc.funding_code
        and doc.funding_code == route.get("shortcode"),
        "Review the configured refund account, approval and previous attempts.",
    )
    require(
        not automatic or (doc.automatic and ctx.settings.auto_refund and not doc.alternate),
        "An authorized operator must send this refund manually.",
    )
    require(
        json.loads(restart(doc.policy_snapshot)) == policy(ctx.settings, "refund"),
        "Refund policy changed. Review the request again.",
    )
    if bill.environment == "Production":
        from ..activation_config import state

        require(
            state(bill).get("refund_active") == fingerprint(bill, ctx.settings),
            "Review this production refund route before sending.",
        )
    account = authorized("Account", doc.funding_ledger, lock=True)
    require(
        account.company == bill.company
        and account.account_currency == "KES"
        and account.account_type in ("Cash", "Bank")
        and not account.disabled
        and not account.is_group,
        "Check the KES funding account.",
    )
    value = Decimal(str(doc.amount_kes))
    require(
        value > 0 and value == value.to_integral_value() and value <= int(route.get("max_kes", 0)),
        "Check the refund amount against the approved whole KES limit.",
    )
    require(
        all(
            isinstance(route.get(k), str) and route[k]
            for k in ("key", "secret", "initiator", "credential", "result_url", "timeout_url")
        )
        and all(route[k].startswith("https://") for k in ("result_url", "timeout_url")),
        "Check the provider configuration.",
    )
    events.check_original(ctx)
    payout = Payout(
        Credentials(
            bill.environment.lower(),
            doc.funding_code,
            route["key"],
            route["secret"],
            production_enabled=bill.environment == "Production",
        ),
        route["initiator"],
        route["credential"],
        route["result_url"],
        route["timeout_url"],
    )
    refunds.begin(ctx, doc, number, api=True)
    attempt = secrets.token_hex(16)
    save(doc, "Reserved API refund", transfer_attempt=attempt, transfer_state="Unknown")
    # Never roll back a transfer reservation after the network boundary.
    frappe.db.commit()  # nosemgrep: frappe-manual-commit
    outcome = send(payout, attempt, number, int(value))
    frappe.db.set_value(doc.doctype, doc.name, "transfer_state", outcome)
