"""Check wire values before the SDK coerces result codes or token fields."""

import json
import re
from collections.abc import Callable, Iterator
from decimal import Decimal

import httpx

MAX_RESPONSE_BYTES = 64 * 1024


class _LimitedStream(httpx.SyncByteStream):
    """Enforce the cap even with chunked transfer or a missing Content-Length."""

    def __init__(self, source: httpx.SyncByteStream):
        self.source = source

    def __iter__(self) -> Iterator[bytes]:
        remaining = MAX_RESPONSE_BYTES
        for chunk in self.source:
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError("Oversized provider response")
            yield chunk

    def close(self) -> None:
        self.source.close()


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate provider field")
    return fields


def _validate_token(data: dict[str, object]) -> None:
    token = data.get("access_token")
    lifetime = str(data.get("expires_in", ""))
    if (
        not isinstance(token, str)
        or not re.fullmatch(r"[!-~]+", token)
        or not re.fullmatch(r"[0-9]{1,9}", lifetime)
        or int(lifetime) == 0
    ):
        raise ValueError("Invalid authentication response")


def _validate_status(
    data: dict[str, object], checkout_id: str | None, merchant_id: str | None
) -> None:
    if not checkout_id or data.get("CheckoutRequestID") != checkout_id:
        raise ValueError("Unrelated checkout")
    if merchant_id is not None and data.get("MerchantRequestID") != merchant_id:
        raise ValueError("Unrelated merchant request")
    # int(False) and int(0.7) both produce the success code zero.
    if not re.fullmatch(r"0|[1-9][0-9]{0,8}", str(data.get("ResultCode"))):
        raise ValueError("Invalid result code")
    if str(data.get("ResponseCode", "0")) != "0":
        raise ValueError("Provider rejected the query")


def response_guard(
    checkout_id: str | None, merchant_id: str | None = None, *, asynchronous: bool = False
) -> Callable[[httpx.Response], None]:
    """Validate HTTP success responses. The SDK handles pending and other HTTP errors."""

    def validate(response: httpx.Response) -> None:
        # The client requests identity encoding to bound decoded bytes as well.
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise ValueError("Unexpected provider compression")
        if not response.is_stream_consumed:
            if not isinstance(response.stream, httpx.SyncByteStream):
                raise ValueError("Expected synchronous response")
            response.stream = _LimitedStream(response.stream)
        if (
            int(response.headers.get("content-length", "0")) > MAX_RESPONSE_BYTES
            or len(response.read()) > MAX_RESPONSE_BYTES
        ):
            raise ValueError("Oversized provider response")
        if response.status_code != 200:
            return
        data = json.loads(response.content, object_pairs_hook=_unique_fields, parse_int=Decimal)
        if not isinstance(data, dict):
            raise ValueError("Unexpected response shape")
        if (
            response.request.method == "GET"
            and response.request.url.path != "/pulltransactions/v1/query"
        ):
            _validate_token(data)
        elif not asynchronous:
            _validate_status(data, checkout_id, merchant_id)

    return validate
