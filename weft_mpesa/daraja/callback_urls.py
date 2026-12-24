"""Display only operator-configured proxy routes for the mapped sandbox receiver."""

import re
from collections.abc import Mapping

_ROUTE = re.compile(
    r"https://(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+"
    r"([a-zA-Z]{2,63})/(?:[a-zA-Z0-9_~-]+/)*[a-zA-Z0-9_~-]+/?"
)


def callback_urls(name: str, environment: str, config: Mapping[str, object]) -> dict[str, str]:
    """Return validated HTTPS proxy callback URLs mapped to a sandbox account in site config."""
    secret = config.get("weft_sandbox_ingress")
    routes = config.get("weft_sandbox_callback_urls")
    if (
        not name
        or environment != "Sandbox"
        or not isinstance(routes, dict)
        or not isinstance(secret, str)
        or not re.fullmatch("[0-9a-fA-F]{64}", secret)
    ):
        return {}

    valid = {}
    for key in ("validation", "confirmation", "stk"):
        url = routes.get(key)
        if not isinstance(url, str) or secret.lower() in url.lower():
            continue
        match = _ROUTE.fullmatch(url)
        if match and match[1].lower() not in {"localhost", "local", "internal", "lan", "home"}:
            valid[key] = url

    if len({url.lower().rstrip("/") for url in valid.values()}) != len(valid):
        return {}
    result: dict[str, str] = {}
    if name == config.get("weft_sandbox_c2b") and {"validation", "confirmation"} <= valid.keys():
        result.update(validation=valid["validation"], confirmation=valid["confirmation"])
    if name == config.get("weft_sandbox_stk") and "stk" in valid:
        result["stk"] = valid["stk"]
    return result


def public_origin(value: object) -> str:
    """Validate and normalize a public HTTPS origin, rejecting local/private TLDs and paths."""
    if not isinstance(value, str):
        return ""
    origin = value.removesuffix("/").lower()
    match = _ROUTE.fullmatch(origin + "/check")
    if (
        not match
        or "/" in origin[8:]
        or len(origin) > 253
        or match[1] in {"localhost", "local", "internal", "lan", "home", "invalid", "test"}
    ):
        return ""
    return origin


def route_path(name: str, channel: str, site: str, key: str) -> str:
    """Build an HMAC-signed callback route path scoped to site, account name and channel."""
    # Distinct capabilities per site, receiver and channel. No credential in the URL.
    import hmac

    message = f"weft:sandbox:{site}:{name}:{channel}".encode()
    token = hmac.digest(key.encode(), message, "sha256").hex()
    return f"/api/method/weft_mpesa.callbacks.{channel}/{name}/{token}"
