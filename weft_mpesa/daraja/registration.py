"""One sandbox registration attempt. A timeout may have changed the remote mapping."""

import re
from dataclasses import dataclass

import httpx
from daraja import Daraja, DarajaError

from .client import Credentials
from .responses import response_guard


@dataclass(frozen=True)
class Registration:
    """Outcome of a single sandbox C2B URL registration call (Accepted, Rejected or Unknown)."""

    status: str
    code: str


def _outcome(response: httpx.Response) -> Registration:
    code = f"HTTP {response.status_code}"
    try:
        data = response.json()
    except (ValueError, RecursionError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    error = str(data.get("errorCode", ""))
    if re.fullmatch(r"[0-9]{3}\.[0-9]{3}\.[0-9]{1,6}", error):
        code += f" / {error}"
    if 400 <= response.status_code < 500:
        return Registration("Rejected", code)
    if response.status_code != 200:
        return Registration("Unknown", code)
    if error or str(data.get("ResponseCode", "0")) != "0":
        return Registration("Rejected", code)
    description = str(data.get("ResponseDescription", "")).strip().lower()
    if description in {"success", "successfully registered", "successfully registered."}:
        return Registration("Accepted", code)
    return Registration("Unknown", code)


def register(
    credentials: Credentials,
    validation: str,
    confirmation: str,
    timeout: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> Registration:
    """Register sandbox C2B validation and confirmation URLs with Daraja."""
    if not credentials.enabled or timeout not in ("Cancelled", "Completed"):
        return Registration("Rejected", "Invalid settings")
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
                credentials.key, credentials.secret, environment=credentials.environment, http=http
            )
            response = http.post(
                credentials.origin + "/mpesa/c2b/v1/registerurl",
                headers={"Authorization": f"Bearer {client.access_token()}"},
                json={
                    "ShortCode": credentials.shortcode,
                    "ResponseType": timeout,
                    "ValidationURL": validation,
                    "ConfirmationURL": confirmation,
                },
            )
            return _outcome(response)
    except (
        DarajaError,
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        return Registration("Unknown", "No verified response")
