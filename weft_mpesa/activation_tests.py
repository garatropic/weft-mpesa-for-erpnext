"""Connected sandbox probes never create payment requests or authorize ledger writes."""

import frappe
from daraja import DarajaError
from daraja.formats import normalize_phone
from frappe import _
from frappe.rate_limiter import rate_limit

from .activation import locked, save
from .configuration import effective
from .daraja.express import request_prompt
from .paybill_setup import destinations, isolated, registration_state, validate_credentials
from .policies.simulation import simulate
from .routing import credentials_for


def _describe(row):
    outcome = {
        "Invoice": _("Invoice payment"),
        "Advance": _("Order advance. No revenue."),
        "Review": _("Awaiting matching. No invoice allocation."),
    }[row.action]
    message = _("Simulation · Reference {0} · Receipt {1} · KES {2} · {3}").format(
        row.reference or _("None"), row.receipt, row.amount, outcome
    )
    if row.remaining is not None:
        message += " · " + _(
            "Applied KES {0} · Remaining KES {1} · Customer credit KES {2}"
        ).format(row.applied, row.remaining, row.credit)
    return message


def _delivery(bill, settings, code, timeout):
    policy = effective(settings, bill)
    registration = registration_state(bill, settings, policy, destinations(bill))
    if (
        registration["status"] != "Accepted"
        or not bill.external_validation
        or not bill.registration_time
        or timeout != policy["timeout_action"]
        or not code
    ):
        frappe.throw(_("Check registration, external validation and the Safaricom timeout."))
    return frappe.db.exists(
        "Weft Sandbox Notice",
        dict(
            company=bill.company,
            paybill=bill.name,
            shortcode=bill.shortcode,
            channel="C2B",
            transaction_id=code,
            creation=[">", bill.registration_time],
        ),
    )


def _stk(bill, data, key, phone, expected):
    prompt = data.get("prompt")
    if prompt:
        if prompt["key"] != key:
            frappe.throw(_("Resolve the previous sandbox test before changing the destination."))
        results = frappe.db.get_values(
            "Weft Sandbox Notice",
            dict(
                channel="STK",
                paybill=bill.name,
                checkout_id=prompt["checkout"],
                merchant_id=prompt["merchant"],
            ),
            ["name", "result_code", "amount_kes", "transaction_id"],
            limit=2,
            as_dict=True,
        )
        if len(results) != 1:
            return False
        result = results[0]
        data["evidence"] = result.name
        del data["prompt"]
        return (
            result.result_code == "0"
            and result.amount_kes == "1.00"
            and bool(result.transaction_id)
        )
    callback = destinations(bill).get("stk")
    if not callback or not bill.passkey:
        frappe.throw(_("Save the STK destination and passkey first."))
    try:
        number = normalize_phone(phone)
    except DarajaError:
        frappe.throw(_("Enter a sandbox mobile number."))
    credentials = credentials_for(bill.name)
    reference = "SIM" + frappe.generate_hash(length=8)
    # A dropped connection must leave a durable block against a second prompt.
    data["uncertain"] = reference
    save(bill, data, "STK sandbox test started", expected, reference)
    frappe.db.commit()  # nosemgrep: frappe-manual-commit
    result = request_prompt(credentials, number, 1, reference, callback)
    _bill, _settings, _tests, current = locked(bill.name, expected)
    if current.get("uncertain") != reference:
        frappe.throw(_("The test changed. Reload the account."))
    data.clear()
    data.update(current)
    if result.status != "Unconfirmed":
        del data["uncertain"]
    if result.status == "Pending":
        data["prompt"] = dict(key=key, checkout=result.checkout, merchant=result.merchant)

    return False


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=12, seconds=60)
def run(name: str, expected: str, test: str, value: str = "", timeout: str = "") -> str:
    bill, settings, tests, data = locked(name, expected)
    if (
        test not in tests
        or data.get("active") == expected
        or data.get("passed", {}).get(test) == tests[test]
    ):
        frappe.throw(_("Select an outstanding setup check."))
    if test != "simulation" and (isolated() or not settings.paused):
        frappe.throw(_("Use a connected sandbox with new requests paused."))
    passed = {k: v for k, v in data.get("passed", {}).items() if tests.get(k) == v and k != test}
    data.pop("pending", None)
    data.pop("active", None)
    data["passed"] = passed
    success = False
    if test == "simulation":
        try:
            previews = simulate(bill.company, bill.account_type, effective(settings, bill))
        except ValueError:
            frappe.throw(_("Check the enabled channels, payment limits and allocation rules."))
        data["result"] = [_describe(row) for row in previews]
        success = True
    elif test == "credentials":
        success = validate_credentials(name, bill.revision) == "authenticated"
    elif not passed.get("credentials"):
        frappe.throw(_("Check credentials first."))
    elif test == "c2b":
        data["evidence"] = _delivery(bill, settings, value, timeout)
        success = bool(data["evidence"])
    elif test == "stk":
        if data.get("uncertain"):
            frappe.throw(
                _("Reconcile the uncertain sandbox prompt with Safaricom before retrying.")
            )
        success = _stk(bill, data, tests[test], value, expected)
    if test == "stk":
        passed = data["passed"]
    if success:
        passed[test] = tests[test]
    data["passed"] = passed
    message = _("Passed") if success else _("Check pending or failed. Review the sandbox result.")
    if data.get("prompt"):
        message = _("Waiting for the sandbox callback.")
    if data.get("uncertain"):
        message = _("Confirm the previous attempt with Safaricom before retrying.")
    save(bill, data, test + " · " + message, expected, data.pop("evidence", None))
    return message


@frappe.whitelist(methods=["POST"])
def reconcile(name: str, expected: str) -> None:
    """An independent operator check can clear an attempt but cannot pass a test."""
    bill, settings, _tests, data = locked(name, expected)
    if not settings.paused or not (data.get("uncertain") or data.get("prompt")):
        frappe.throw(_("Check the current attempt and pause new requests."))
    data.pop("prompt", None)
    data.pop("uncertain", None)
    data.get("passed", {}).pop("stk", None)
    save(bill, data, "Operator confirmed the test ended with Safaricom. Retest required.", expected)
