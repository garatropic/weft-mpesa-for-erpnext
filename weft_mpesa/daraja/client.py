"""Restricted subset of the Daraja SDK for non-money-moving requests."""

from dataclasses import dataclass
from typing import Literal

import httpx
from daraja import Daraja, DarajaError

from .responses import response_guard

Environment = Literal["sandbox", "production"]
Status = Literal[
    "authenticated",
    "pending",
    "reported_success",
    "reported_failure",
    "unavailable",
    "invalid",
    "unauthorized",
]


@dataclass(frozen=True, repr=False)
class Credentials:
    """Scoped Daraja API credentials with repr disabled to prevent accidental secret logging."""

    environment: Environment
    shortcode: str
    key: str
    secret: str
    passkey: str | None = None
    account_type: Literal["Paybill", "Till"] = "Paybill"
    stk_shortcode: str = ""
    production_enabled: bool = False

    @property
    def enabled(self) -> bool:
        return self.environment == "sandbox" or (
            self.environment == "production" and self.production_enabled
        )

    @property
    def origin(self) -> str:
        return (
            "https://api.safaricom.co.ke"
            if self.environment == "production"
            else "https://sandbox.safaricom.co.ke"
        )

    @property
    def business_code(self) -> str:
        """Return the initiating STK business shortcode (store number for Till, else Paybill)."""
        return self.stk_shortcode if self.account_type == "Till" else self.shortcode


def check(
    credentials: Credentials,
    *,
    checkout_id: str | None = None,
    merchant_id: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Status:
    """Check connectivity or query an STK request once. Success still needs receipt evidence."""
    if (
        credentials.environment not in ("sandbox", "production")
        or not credentials.key
        or not credentials.secret
        or (
            merchant_id is not None
            and (
                not checkout_id
                or not isinstance(merchant_id, str)
                or not merchant_id
                or merchant_id.strip() != merchant_id
            )
        )
        or (
            checkout_id is not None
            and (
                not isinstance(checkout_id, str)
                or not checkout_id
                or checkout_id.strip() != checkout_id
                or not credentials.business_code
                or not credentials.passkey
            )
        )
    ):
        return "invalid"
    try:
        with httpx.Client(
            timeout=10,
            headers={"Accept-Encoding": "identity"},
            trust_env=False,
            follow_redirects=False,
            transport=transport,
            event_hooks={"response": [response_guard(checkout_id, merchant_id)]},
        ) as http:
            client = Daraja(
                credentials.key,
                credentials.secret,
                environment=credentials.environment,
                short_code=credentials.business_code if checkout_id else credentials.shortcode,
                passkey=credentials.passkey,
                http=http,
            )
            if checkout_id is None:
                client.access_token()
                return "authenticated"
            status = client.stk_query(checkout_id)
            # Daraja can return HTTP 200 while processing. SDK 0.3.1 labels
            # every nonzero HTTP 200 result as failed, including this interim code.
            if status.state == "pending" or status.result_code == 4999:
                return "pending"
            if status.result_code in (-1, None):
                return "invalid"
            return "reported_success" if status.state == "paid" else "reported_failure"
    except DarajaError as error:
        return "unauthorized" if error.status in (401, 403) else "unavailable"
    except httpx.HTTPError:
        return "unavailable"
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
        # SDK exception bodies can contain credentials, phone numbers or provider payloads.
        return "invalid"
