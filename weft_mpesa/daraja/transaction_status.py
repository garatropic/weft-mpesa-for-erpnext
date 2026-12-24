"""Sandbox transaction queries. An accepted request is never settlement evidence."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal

import httpx
from daraja import Daraja, DarajaError

from .callbacks import MAX_BODY, _amount, _decimal, _identifier, _invalid_constant
from .client import Credentials
from .responses import _unique_fields, response_guard


@dataclass(frozen=True, repr=False)
class Acknowledgment:
    """Provider acknowledgment for an asynchronous Transaction Status query."""

    status: str
    conversation: str = ""
    originator: str = ""


def query(
    credentials: Credentials,
    initiator: str,
    credential: str,
    transaction: str,
    result_url: str,
    timeout_url: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> Acknowledgment:
    """Submit a sandbox Daraja Transaction Status query for an M-Pesa receipt code."""
    if credentials.environment != "sandbox" or not initiator or not credential:
        return Acknowledgment("Unavailable")
    try:
        with httpx.Client(
            timeout=10,
            headers={"Accept-Encoding": "identity"},
            trust_env=False,
            follow_redirects=False,
            transport=transport,
            event_hooks={"response": [response_guard(None, asynchronous=True)]},
        ) as http:
            client = Daraja(
                credentials.key,
                credentials.secret,
                environment="sandbox",
                short_code=credentials.shortcode,
                initiator_name=initiator,
                security_credential=credential,
                http=http,
            )
            if credentials.account_type == "Till":
                # SDK 0.3.1 hardcodes the organization identifier for this method.
                response = http.post(
                    "https://sandbox.safaricom.co.ke/mpesa/transactionstatus/v1/query",
                    headers={"Authorization": f"Bearer {client.access_token()}"},
                    json=dict(
                        Initiator=initiator,
                        SecurityCredential=credential,
                        CommandID="TransactionStatusQuery",
                        TransactionID=transaction,
                        PartyA=credentials.shortcode,
                        IdentifierType="2",
                        Remarks="Receipt verification",
                        ResultURL=result_url,
                        QueueTimeOutURL=timeout_url,
                    ),
                )
                reply = response.raise_for_status().json()
            else:
                reply = client.transaction_status(
                    transaction_id=transaction,
                    remarks="Receipt verification",
                    result_url=result_url,
                    timeout_url=timeout_url,
                )
            if reply.get("errorCode") or str(reply.get("ResponseCode")) != "0":
                return Acknowledgment(
                    "Rejected" if reply.get("errorCode") or "ResponseCode" in reply else "Unknown"
                )
            return Acknowledgment(
                "Pending",
                _identifier(reply["ConversationID"]),
                _identifier(reply["OriginatorConversationID"]),
            )
    except DarajaError as exc:
        if exc.status in (400, 401, 403):
            return Acknowledgment("Rejected")
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        pass
    return Acknowledgment("Unknown")


@dataclass(frozen=True, repr=False)
class Response:
    """Parsed Transaction Status callback payload from Daraja."""

    conversation: str
    originator: str
    code: str
    transaction: str = ""
    shortcode: str = ""
    amount: Decimal | None = None
    reference: str | None = None
    completed: bool = False
    currency: str = ""


def parse_result(raw: bytes) -> Response:
    """Parse and validate a raw Daraja Transaction Status JSON callback body."""
    if not 0 < len(raw) <= MAX_BODY:
        raise ValueError("Invalid body size")
    body = json.loads(
        raw.decode("utf8"),
        object_pairs_hook=_unique_fields,
        parse_float=_decimal,
        parse_int=Decimal,
        parse_constant=_invalid_constant,
    )
    if not isinstance(body, dict) or "cmd" in body or not isinstance(body.get("Result"), dict):
        raise ValueError("Invalid status result")
    result = body["Result"]
    conversation = _identifier(result.get("ConversationID"))
    originator = _identifier(result.get("OriginatorConversationID"))
    code = str(result.get("ResultCode"))
    if not re.fullmatch(r"-?[0-9]{1,9}", code):
        raise ValueError("Invalid result code")
    if code != "0" or str(result.get("ResultType")) != "0":
        return Response(conversation, originator, code)
    items = result.get("ResultParameters", {})
    if not isinstance(items, dict) or not isinstance(items.get("ResultParameter", []), list):
        raise ValueError("Invalid parameters")
    values = {}
    for item in items.get("ResultParameter", []):
        if not isinstance(item, dict):
            raise ValueError("Invalid result item")
        key = _identifier(item.get("Key"))
        if key in values:
            raise ValueError("Duplicate result item")
        values[key] = item.get("Value")
    receipt = values.get("ReceiptNo")
    receiver = re.fullmatch(r"([0-9]{5,7})(?:\s+-\s+.+)?", str(values.get("CreditPartyName", "")))
    reference = values.get("BillRefNumber")
    if reference is not None and (
        not isinstance(reference, str)
        or len(reference) > 120
        or not reference.isprintable()
        or "<" in reference
        or ">" in reference
    ):
        raise ValueError("Invalid reference")
    currency = values.get("Currency", "")
    if not isinstance(currency, str) or (currency and not re.fullmatch("[A-Z]{3}", currency)):
        raise ValueError("Invalid currency")
    return Response(
        conversation,
        originator,
        code,
        _identifier(receipt) if receipt else "",
        receiver[1] if receiver else "",
        _amount(values["Amount"]) if "Amount" in values else None,
        reference,
        values.get("TransactionStatus") == "Completed",
        currency,
    )


def evaluate(
    result: Response, transaction: str, shortcode: str, amount: Decimal | None, reference: str
) -> str:
    """Compare only provider-supplied values. Never fill missing evidence from the request."""
    if result.code != "0":
        return "Query failed"
    if (
        (result.transaction and result.transaction != transaction)
        or (result.shortcode and result.shortcode != shortcode)
        or (result.amount is not None and amount is not None and result.amount != amount)
        or (reference and result.reference is not None and result.reference != reference)
        or (result.currency and result.currency != "KES")
    ):
        return "Conflict"
    if (
        not result.completed
        or not result.transaction
        or not result.shortcode
        or result.amount is None
    ):
        return "Inconclusive"
    if amount is None or not reference or not result.reference or not result.currency:
        return "Needs review"
    return "Matched"
