"""Use a user-scoped key under the owning resource lock. Never persist request bodies."""

import hmac
import json

import frappe
from frappe import _
from frappe.utils.password import get_encryption_key

from .receipt_records import append_record

REPLAY = "Weft Payment Replay"


def digest(*parts):
    return hmac.digest(
        get_encryption_key().encode(),
        json.dumps(parts, sort_keys=True, default=str).encode(),
        "sha256",
    ).hex()


def identity(key):
    if not isinstance(key, str) or not 8 <= len(key) <= 120:
        frappe.throw(_("Supply an idempotency key of 8 to 120 characters."))
    return digest(frappe.session.user, key)


def _check(row, company, signature):
    # Old rows lack a trustworthy company. Keep the key occupied without replaying
    # the saved response or performing the action again.
    if not row.company:
        frappe.throw(
            _(
                "Check the original payment before continuing. This retry predates company tracking."
            ),
            frappe.TimestampMismatchError,
        )
    if row.company != company or row.actor != frappe.session.user:
        raise frappe.PermissionError
    if row.signature != signature:
        frappe.throw(
            _("Idempotency key already used for different input."),
            frappe.TimestampMismatchError,
        )


def once(key, inputs, operation, *, company: str, replay_only=False):
    """Use the company from the authorized resource. Call only after checking current access."""
    if not company or frappe.session.user == "Guest":
        raise frappe.PermissionError
    name = identity(key)
    signature = digest(inputs)
    fields = ["company", "actor", "signature"]
    old = frappe.db.get_value(REPLAY, name, [*fields, "result"], as_dict=True, for_update=True)
    if old:
        _check(old, company, signature)
        return json.loads(old.result)
    if replay_only:
        frappe.throw(_("The sale has already been submitted. Refresh its payment status."))
    result = operation()
    append_record(
        REPLAY,
        name,
        company=company,
        actor=frappe.session.user,
        signature=signature,
        result=json.dumps(result, default=str),
    )
    saved = frappe.db.get_value(REPLAY, name, fields, as_dict=True, for_update=True)
    if not saved:
        frappe.throw(_("Conflicting request."), frappe.TimestampMismatchError)
    _check(saved, company, signature)
    return result
