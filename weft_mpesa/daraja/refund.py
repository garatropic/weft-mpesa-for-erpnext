"""One BusinessPayment attempt. Even an accepted request needs independent proof."""

from dataclasses import dataclass

import httpx
from daraja import Daraja, DarajaError

from .client import Credentials
from .responses import response_guard


@dataclass(frozen=True, repr=False)
class Payout:
    credentials: Credentials
    initiator: str
    security_credential: str
    result_url: str
    timeout_url: str


def send(
    route: Payout,
    attempt: str,
    phone: str,
    amount: int,
    *,
    transport: httpx.BaseTransport | None = None,
) -> str:
    creds = route.credentials
    if not creds.enabled or type(amount) is not int or amount <= 0:
        return "Unavailable"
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
                creds.key,
                creds.secret,
                environment=creds.environment,
                short_code=creds.shortcode,
                initiator_name=route.initiator,
                security_credential=route.security_credential,
                http=http,
            )
            result = client.b2c_payment(
                originator_conversation_id=attempt,
                amount=amount,
                phone=phone,
                remarks="Customer refund",
                result_url=route.result_url,
                timeout_url=route.timeout_url,
            )
            if (
                str(result.get("ResponseCode")) == "0"
                and result.get("OriginatorConversationID") == attempt
                and result.get("ConversationID")
            ):
                return "Accepted"
    except (
        DarajaError,
        httpx.HTTPError,
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        pass
    return "Unknown"
