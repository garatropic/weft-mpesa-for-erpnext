"""Parse untrusted Daraja messages without SDK float and status coercions."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .responses import _unique_fields

MAX_BODY = 16384


@dataclass(frozen=True, repr=False)
class Notice:
    """A claim only. STK payloads have no independently established M-Pesa account or reference."""

    transaction: str = ""
    amount: Decimal | None = None
    reference: str = ""
    shortcode: str = ""
    checkout: str = ""
    merchant: str = ""
    code: str = "0"
    account_type: str = ""


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", value):
        raise ValueError("Invalid identifier")
    return value


def _amount(value: object) -> Decimal:
    if not re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,2})?", str(value)):
        raise ValueError("Invalid KES amount")
    amount = Decimal(str(value))
    if amount <= 0:
        raise ValueError("Nonpositive amount")
    return amount


def _c2b(data: dict[str, Any]) -> Notice:
    shortcode = str(data["BusinessShortCode"])
    reference = data.get("BillRefNumber", "")
    kind = data.get("TransactionType", "")
    account_type = {
        "Buy Goods": "Till",
        "Pay Bill": "Paybill",
        "BuyGoods": "Till",
        "PayBill": "Paybill",
        "": "",
    }[kind]
    if reference is None and account_type != "Paybill":
        reference = ""
    if not re.fullmatch("[0-9]{5,7}", shortcode) or not isinstance(reference, str):
        raise ValueError("Invalid C2B fields")
    if len(reference) > 120 or (reference and not reference.isprintable()):
        raise ValueError("Invalid reference")
    return Notice(
        _identifier(data["TransID"]),
        _amount(data["TransAmount"]),
        reference,
        shortcode,
        account_type=account_type,
    )


def _stk(data: dict[str, Any]) -> Notice:
    callback = data["Body"]["stkCallback"]
    checkout = _identifier(callback["CheckoutRequestID"])
    merchant = _identifier(callback["MerchantRequestID"])
    code = str(callback["ResultCode"])
    if not re.fullmatch(r"0|[1-9][0-9]{0,8}", code):
        raise ValueError("Invalid result code")
    if code != "0":
        if callback.get("CallbackMetadata"):
            raise ValueError("Conflicting STK result")
        return Notice(checkout=checkout, merchant=merchant, code=code)
    items = callback["CallbackMetadata"]["Item"]
    if not isinstance(items, list) or len(items) > 32:
        raise ValueError("Invalid metadata")
    fields = _unique_fields([(_identifier(item["Name"]), item.get("Value")) for item in items])
    return Notice(
        _identifier(fields["MpesaReceiptNumber"]),
        _amount(fields["Amount"]),
        checkout=checkout,
        merchant=merchant,
    )


def parse(raw: bytes, *, stk: bool) -> Notice | None:
    """Fail closed. Retain the original decimal spelling and discard personal fields."""
    if not raw or len(raw) > MAX_BODY:
        return None
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_fields,
            parse_float=_decimal,
            parse_int=Decimal,
            parse_constant=_invalid_constant,
        )
        if not isinstance(data, dict) or "cmd" in data:
            return None
        return _stk(data) if stk else _c2b(data)
    except (ValueError, TypeError, ArithmeticError, KeyError, AttributeError, RecursionError):
        return None


def _invalid_constant(_: str) -> None:
    raise ValueError("Non-finite JSON number")


def _decimal(token: str) -> Decimal:
    if "e" in token.lower():
        raise ValueError("Unexpected exponent")
    return Decimal(token)
