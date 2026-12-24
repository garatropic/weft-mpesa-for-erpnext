"""Single-attempt STK initiation. A successful response only identifies the request."""

import re
from dataclasses import dataclass

import httpx
from daraja import Daraja, DarajaError

from .callbacks import _identifier
from .client import Credentials
from .responses import response_guard


@dataclass(frozen=True, repr=False)
class Prompt:
    """Result of a single STK Push initiation attempt (Pending, Rejected or Unconfirmed)."""

    status: str
    checkout: str = ""
    merchant: str = ""
    diagnostic: str = ""


def request_prompt(
    credentials: Credentials,
    phone: str,
    amount: int,
    reference: str,
    callback: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> Prompt:
    """Send one sandbox STK Push request and return bounded provider request IDs or diagnostics."""
    if (
        not credentials.enabled
        or credentials.account_type not in ("Paybill", "Till")
        or not credentials.passkey
        or not credentials.business_code
    ):
        return Prompt("Rejected")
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
                environment=credentials.environment,
                short_code=credentials.business_code,
                passkey=credentials.passkey,
                http=http,
            )
            reply = client.stk_push(
                amount=amount,
                phone=phone,
                callback_url=callback,
                account_reference=reference,
                description="Invoice",
                transaction_type="till" if credentials.account_type == "Till" else "paybill",
                party_b=credentials.shortcode,
            )
            if reply.get("errorCode") or str(reply.get("ResponseCode")) != "0":
                return Prompt("Unconfirmed")
            return Prompt(
                "Pending",
                _identifier(reply["CheckoutRequestID"]),
                _identifier(reply["MerchantRequestID"]),
            )
    except DarajaError as error:
        if error.status in (400, 401, 403, 422) and not error.is_pending:
            code = str(error.error_code or "")
            suffix = f" / {code}" if re.fullmatch(r"[0-9]{3}\.[0-9]{3}\.[0-9]{1,6}", code) else ""
            return Prompt("Rejected", diagnostic=f"HTTP {error.status}{suffix}")
        return Prompt("Unconfirmed")
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        return Prompt("Unconfirmed")
