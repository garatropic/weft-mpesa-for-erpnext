"""Bounded sandbox Pull Transactions requests. Never expose raw provider errors."""

import json
from datetime import datetime
from decimal import Decimal
from time import monotonic

import httpx
from daraja import Daraja, DarajaError

from ..policies.reconciliation import LIMIT, Activity, activity
from .client import Credentials
from .responses import _unique_fields, response_guard

# Preserve unfamiliar activity for finance. Never infer a collection from amount alone.
PAYMENT_KINDS = {
    "Paybill": {"c2b-pay-bill-debit", "Pay Bill"},
    "Till": {"c2b-buy-goods-debit", "c2b-buygoods-debit", "Buy Goods"},
}

BASE = "https://sandbox.safaricom.co.ke/pulltransactions/v1/"


def _page(data: dict, shortcode: str, account_type: str) -> list[Activity]:
    status = str(data.get("ResponseCode", data.get("ResponseStatus")))
    entries = data["Transaction"]
    if isinstance(entries, str):
        entries = json.loads(entries, parse_float=Decimal, object_pairs_hook=_unique_fields)
    if (
        not isinstance(entries, list)
        or status not in ("1000", "1001")
        or str(data.get("ResponseStatus", status)) != status
        or (status == "1000" and entries in ([], [[]]))
    ):
        raise ValueError
    rows = []
    for group in entries:
        for item in group if isinstance(group, list) else [group]:
            if (
                status != "1000"
                or not isinstance(item, dict)
                or str(item.get("ShortCode", shortcode)) != shortcode
                or any(str(item[k]) != shortcode for k in ("shortcode", "shortCode") if k in item)
                or any(item[k] != "KES" for k in ("currency", "Currency") if k in item)
            ):
                raise ValueError
            kind = (
                "Payment"
                if item["transactiontype"] in PAYMENT_KINDS[account_type]
                and item.get("status", "Completed") == "Completed"
                else "Other"
            )
            rows.append(
                activity(
                    item["transactionId"],
                    item["trxDate"],
                    kind,
                    str(item["amount"]),
                    item.get("billreference") or "",
                    confirmed=kind == "Payment"
                    and str(item.get("ShortCode")) == shortcode
                    and item.get("status") == "Completed"
                    and item.get("currency") == "KES"
                    and isinstance(item.get("billreference"), str),
                )
            )
    return rows


def _request(
    http: httpx.Client,
    creds: Credentials,
    start: datetime | None,
    end: datetime | None,
    number: str,
    url: str,
) -> list[Activity]:
    client = Daraja(creds.key, creds.secret, environment=creds.environment, http=http)
    http.headers["Authorization"] = f"Bearer {client.access_token()}"
    if number and url:
        response = http.post(
            creds.origin + "/pulltransactions/v1/" + "register",
            json=dict(
                ShortCode=creds.shortcode,
                RequestType="Pull",
                NominatedNumber=number,
                CallBackURL=url,
            ),
        )
        data = response.raise_for_status().json()
        if (
            data.get("errorCode")
            or str(data.get("ShortCode")) != creds.shortcode
            or str(data.get("ResponseStatus"))
            not in (
                "1000",
                "1001",
            )
        ):
            raise ValueError
        return []
    if not start or not end:
        raise ValueError
    rows: list[Activity] = []
    seen: set[str] = set()
    deadline = monotonic() + 35
    for _ in range(21):
        if monotonic() > deadline:
            break
        response = http.request(
            "GET",
            creds.origin + "/pulltransactions/v1/" + "query",
            json=dict(
                ShortCode=creds.shortcode,
                StartDate=start.strftime("%Y-%m-%d %H:%M:%S"),
                EndDate=end.strftime("%Y-%m-%d %H:%M:%S"),
                OffSetValue=str(len(rows)),
            ),
        )
        data = response.raise_for_status().json(parse_float=Decimal)
        if str(data.get("ShortCode", creds.shortcode)) != creds.shortcode or data.get("errorCode"):
            raise ValueError
        page = _page(data, creds.shortcode, creds.account_type)
        if not page:
            return rows
        for row in page:
            if row.code in seen or not start <= row.date <= end or len(rows) >= LIMIT:
                raise ValueError
            seen.add(row.code)
            rows.append(row)
    raise ValueError


def fetch(
    creds: Credentials,
    start: datetime | None = None,
    end: datetime | None = None,
    *,
    number: str = "",
    url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> list[Activity] | None:
    """Register for or fetch sandbox Pull Transactions activity; returns None on provider failure."""
    if not creds.enabled:
        return None
    try:
        with httpx.Client(
            timeout=8,
            headers={"Accept-Encoding": "identity"},
            trust_env=False,
            follow_redirects=False,
            transport=transport,
            event_hooks={"response": [response_guard(None, asynchronous=True)]},
        ) as http:
            return _request(http, creds, start, end, number, url)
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
        return None
