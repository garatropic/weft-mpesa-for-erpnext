"""Company defaults and per-shortcode overrides shared by Desk and validation."""

from collections.abc import Mapping

# First entry is the safe company default. Blank overrides mean inherit.
CHOICES = {
    "validation_mode": ("Strict", "Permissive capture"),
    "timeout_action": ("Cancelled", "Completed"),
    "customer_accounts": ("Disabled", "Credit", "FIFO"),
    "partial_payments": ("Accept", "Reject"),
    "overpayments": ("Credit", "Reject"),
    "settled_invoices": ("Reject", "Advance"),
    "posting": ("After verification", "Review first"),
    "c2b": ("Enabled", "Disabled"),
    "stk": ("Enabled", "Disabled"),
    "payer_phone": ("Registered only", "Authorized override"),
    "retry_policy": ("Bounded status queries", "Manual after terminal result"),
    "approval_policy": (
        "Maker-checker",
        "Single approver",
        "Multi-stage",
        "Custom workflow",
    ),
    "refund_requests": ("Enabled", "Disabled"),
    "notifications_email": ("Off", "On"),
    "notifications_sms": ("Off", "On"),
    "notifications_whatsapp": ("Off", "On"),
    "matching": ("Daily", "Manual import"),
    "daily_signoff": ("Required", "Optional"),
}
LIMITS = {
    "max_kes": 150000,
    "per_phone_hour": 3,
    "per_user_hour": 30,
    "cutoff_hour": 17,
}
DEFAULTS: dict[str, str | int] = {
    **{key: values[0] for key, values in CHOICES.items()},
    **LIMITS,
}


def resolve(
    company: Mapping[str, object], overrides: Mapping[str, object] | None = None
) -> dict[str, str | int]:
    """Return the effective policy. Provider caps still apply at the channel boundary."""
    result: dict[str, str | int] = {}
    for key, default in DEFAULTS.items():
        value = (overrides or {}).get(key)
        if value in (None, ""):
            value = company.get(key, default)
        if key in CHOICES:
            if not isinstance(value, str) or value not in CHOICES[key]:
                raise ValueError(key)
            result[key] = value
        else:
            raw = str(value)
            if not raw.isascii() or not raw.isdecimal() or len(raw) > 9:
                raise ValueError(key)
            number = int(raw)
            if not (0 <= number <= 23 if key == "cutoff_hour" else number > 0):
                raise ValueError(key)
            result[key] = number
    if result["validation_mode"] == "Strict" and result["timeout_action"] != "Cancelled":
        raise ValueError("Strict validation requires Cancelled on timeout")
    if (overrides or {}).get("fifo_order") not in (None, ""):
        raise ValueError("FIFO order is a company setting")
    order = company.get("fifo_order") or "Posting date"
    if order not in ("Posting date", "Due date"):
        raise ValueError("fifo_order")
    result["fifo_order"] = order
    return result
