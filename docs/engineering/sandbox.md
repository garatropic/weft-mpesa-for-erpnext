# Daraja sandbox verification

Start with a [test Paybill or Till](../product/paybill-setup.md). Use a dedicated ERPNext sandbox with invented data. Keep automated tests and restored sites offline. Never use live credentials, personal phones or public request collectors. Get the operator’s approval before changing a registration.

| What are you testing? | Read this |
| --- | --- |
| Can Safaricom reach the site? | [Callback routes](#erpnext-callback-routes) |
| Can I check a receipt? | [Transaction status](#transaction-status-queries) |
| Can the app sign in? | [Credentials](#credentials-and-checks) |
| What has actually worked with Safaricom? | [Recorded sandbox results](#sandbox-evidence) |

New installations use generated routes. Skip the [legacy proxy settings](#legacy-proxy-mappings) unless your site already uses them.

## ERPNext callback routes

1. Follow the [Desk registration steps](../product/paybill-setup.md#register-direct-payments-from-desk). Use the trusted site URL with request host overrides disabled. Set a different HTTPS origin in Desk only if needed.
2. Keep the generated path intact. Each address contains the record name and a token for that site and channel. Check registration again if the site or key changes.
3. At the public server, accept HTTPS JSON POST only. Reject query strings, strip incoming credentials and limit the request rate. Enforce a 16 KiB body limit before Frappe parses it. Disable request capture. Keep URLs out of logs, analytics and support tickets.

The token lets Safaricom deliver a report. Verify payment independently before posting.

## Transaction status queries

Allow the generated JSON POST paths under `/api/method/weft_mpesa.callbacks.status_result/` and `/api/method/weft_mpesa.callbacks.status_timeout/` with the same ingress limits. Each has a fresh query identifier and a channel-specific token. A gateway forwarding only the legacy C2B and STK routes cannot deliver these results. Keep paths and provider IDs out of logs. No public URL registration is required for status queries.

The Accounts Manager initiates a query using the [M-Pesa account instructions](../product/paybill-setup.md#verify-an-m-pesa-transaction). An acknowledgment must include both conversation IDs. The result must correlate to both IDs and the query-specific path. Only normalized comparison fields are stored. Preserve the first response on a conflicting replay and reconcile manually. A query result is never fed back as its own independent proof.

## Guest callback exemptions

Only the five POST decorators in `weft_mpesa/callbacks.py` have a local exception for the Frappe Semgrep rule `guest-whitelisted-method`. Daraja delivers these messages without a Frappe user session. The exemption never applies to Desk, external payment APIs, a whole file or other rules.

| Handler | Authorization and effect |
| --- | --- |
| `validation` | Check the channel route, account and validation switch. Return an accept or reject decision without posting. |
| `confirmation`, `stk` | Require the channel route and sandbox mapping. Retain reports with replay protection. A report cannot prove payment. |
| `status_result`, `status_timeout` | Require the query-specific route and both conversation IDs. The legacy header cannot authorize these routes. Keep the first result and flag conflicting evidence. |

For collection handlers only, a pinned legacy path with a trusted proxy secret is also supported. Neither mechanism authenticates the contents as financial proof. Apply the edge limits above, redact paths and headers, and require independent evidence before allocation. Review the exception again whenever routing, parsing, retention or verification changes. Run the pinned scan in the [handbook](README.md#foundation-checks) and the callback tests on both versions. Investigate new guest endpoints individually.

## Legacy proxy mappings

Existing installations with pinned routes can keep the following site-local settings on a disposable Bench. The mapped channel uses its configured URLs and private proxy header. The legacy validation switch still applies to those requests. New setups should use the generated routes above.

| Site configuration key | Value |
|---|---|
| `weft_sandbox_c2b` | Sandbox M-Pesa account record name for validation and confirmation |
| `weft_sandbox_stk` | Sandbox M-Pesa account record name for STK results |
| `weft_sandbox_validation` | Integer 1 to permit validation after enabling it with Safaricom |
| `weft_sandbox_callback_urls` | Object containing the public proxy URLs shown in Desk, as described below |
| `weft_sandbox_ingress` | A fresh, private 32-byte random value encoded as hex, shared only with the reverse proxy |

Use a trusted HTTPS reverse proxy on a sandbox host you control. Never expose the Bench development server. Safaricom [warns about blocked public testing domains](https://developer.safaricom.co.ke/apis/CustomerToBusiness).

1. Give each route an unpredictable public path. Forward only JSON POST to the exact paths below. Set the site Host header. Reject other routes, query strings, duplicate fields and top-level `cmd`.
2. Validate the body and enforce the 16 KiB limit before Frappe parses it. Set the correct content length.
3. Strip caller headers, including cookies and credentials. Add the private `X-Weft-Ingress` header at the proxy.
4. Rate-limit requests, disable inspection and redact paths, headers and bodies from logs.

| Internal POST route | Behavior |
|---|---|
| `/api/method/weft_mpesa.callbacks.validation` | Checks exact shortcode, reference, eligibility, pause and policy. Returns the top-level Daraja result without creating a receipt. |
| `/api/method/weft_mpesa.callbacks.confirmation` | Retains a scoped notice even when paused or when no validation was received. |
| `/api/method/weft_mpesa.callbacks.stk` | Retains checkout and merchant IDs, result code and any successful amount and transaction ID. Unmatched claims stay unverified. |

### Publish the addresses in Desk

After verifying the proxy, merge a `weft_sandbox_callback_urls` object into the synthetic site's private `site_config.json`. Replace all illustrative values below with the exact public routes. Keep the ingress secret separate. Never put a secret in a URL.

```json
{
  "weft_sandbox_callback_urls": {
    "validation": "https://payments.example.org/hooks/check",
    "confirmation": "https://payments.example.org/hooks/confirm",
    "stk": "https://payments.example.org/hooks/result"
  }
}
```

Use distinct HTTPS URLs with a DNS hostname and simple path segments containing letters, digits, hyphens, underscores or tildes. Omit ports, query strings, credentials and fragments. Map each address to the corresponding internal route above. Leave unused channels out. Supply both C2B addresses together. These settings only control display. They do not configure the proxy, verify DNS, activate validation or register URLs.

Clear the site's cache, restart the test site's processes and reload the saved M-Pesa account. Under **Daraja callback URLs and setup**, check each address against the proxy. If a value is missing, check the saved document name in the channel mapping, the ingress key format and the URL rules. Never substitute an internal route. Follow the [operator checklist](../product/paybill-setup.md) before sending a test.

### Handling notices

Legacy paths require the proxy secret and a Sandbox mapping. Generated paths require a valid channel token and an existing Sandbox M-Pesa account. The secret authenticates the proxy only. Weft uses the receiving account’s company. A matching callback can update the phone prompt’s status. It cannot verify money or post to the ledger on its own. The restricted **Weft Sandbox Notice** DocType has no Desk role grants. An administrator can inspect the synthetic data on the isolated site. Each distinct normalized claim has one primary key. Conflicting results are separate observations. Failed storage returns HTTP 503. No raw payload or dedicated payer fields are retained. Treat references as sensitive and destroy the disposable database after authorized testing.

[Safaricom’s C2B contract](https://developer.safaricom.co.ke/apis/CustomerToBusiness) gives validation about eight seconds. Weft rejects decisions taking seven seconds or longer to leave time for delivery. A slow database can still exceed that window. Use `ResponseType=Cancelled` for strict validation. Confirm activation and test actual timeouts with Safaricom.

| Local response | Meaning |
| --- | --- |
| `0` | Validation accepted, or confirmation stored |
| `C2B00012` | Reference ineligible |
| `C2B00013` | Amount rejected by policy |
| `C2B00015` | Unknown collection number |
| `C2B00016` | Invalid request or validation unavailable |

## Credentials and checks

Use the sandbox app's key and secret for OAuth. Copy the C2B shortcode from the enabled test product. Match the STK business shortcode to its own passkey. The simulator phone and the optional status initiator belong to the test environment. An initiator password is not an encrypted security credential.

An Accounts Manager can save credentials in Weft M-Pesa Account. The app reads Frappe Password fields from that record. A developer's local environment file is for isolated probes only and is never read by the installed app. Keep any such file owner-only and outside source control. Keep test site encryption keys separate from encrypted backups.

For a sandbox-only connectivity check, start a Bench console on a disposable site and substitute the synthetic M-Pesa account record name. This contacts the provider only for authentication.

```python
from weft_mpesa.daraja.client import check
from weft_mpesa.routing import credentials_for

credentials = credentials_for("synthetic-record-name")
if credentials.environment == "sandbox":
    print(check(credentials))
```

Never print the underlying SDK client, token, request, response or exception. If authentication fails, verify app product access, environment and rotation status. On timeouts check reachability before retrying read-only calls. Never repeat a payment request based on a timeout.

## Sandbox evidence

These are past sandbox observations. Successful sign-in and delivery of a failure message still leave successful payment verification untested. Keep production paused.

| Check | Result | Remaining work |
|---|---|---|
| OAuth | The sandbox returned HTTP 200 and a token. The SDK also authenticated. | Recheck on credential rotation. |
| STK status | An invented checkout returned pending. Real status responses matched both original request IDs. One request returned interim code `4999` before `1037`. | Pass both IDs to `check` from the original initiation. Preserve pending state on `4999`. Do not initiate again on an ambiguous result. |
| Reference length | The sandbox accepted STK initiation with 5 and 12 alphanumeric characters. The local adapter caps C2B at 20 and STK at 12. | Confirm provider boundaries and reference preservation on settlement. |
| C2B | Synthetic HTTPS validation accepted the submitted invoice and rejected an unknown reference. Concurrent local delivery produced one notice per distinct claim. Sandbox registration repeatedly returned HTTP 500 with code `500.003.1001` and requested a later retry, including a direct v2 request. | Obtain a successful registration before simulation. Verify validation enablement, acceptance, rejection, delivery, replay and cancellation on timeout with Safaricom. |
| STK | Two sandbox requests were acknowledged. ERPNext received callbacks over HTTPS with codes `9999` and `1037`. Independent queries returned matching codes. | Verify a successful transaction against independent receipt evidence. Neither observed failure provided that evidence. |
| Replay | Two concurrent HTTPS replays reconstructed from each normalized STK result returned successful acknowledgments. Each request retained one notice. Zero Payment Entries were created. | Verify provider redelivery and duplicate protection through receipt verification and posting. |

### Interpretation and follow-up

The sandbox probes initiated the requests outside ERPNext. The ERPNext handlers stored the inbound results. The test compared `CheckoutRequestID` and `MerchantRequestID` with the original acknowledgments and the status responses. Neither final status supplied the amount, receipt, M-Pesa account or payment reference. The unsigned callback alone cannot establish those facts. No verified receipt, automatic STK initiation or ledger posting is implemented by this test.

The C2B code is shared by several errors. The observed diagnostic requested a retry. It did not confirm registration, a duplicate URL or the cause of the failure. Avoid sending a simulation to an unknown registration. On a fresh run, start the restricted proxy, verify its routes over HTTPS, then register the current URLs using the approved test shortcode and `Cancelled`. If registration continues to fail, confirm the sandbox product and assigned shortcode with Safaricom and use a controlled HTTPS hostname. Keep the provider request ID in private support records only.

For each test, record the service, expected and actual results, and the field names used to match requests. Use invented examples. Keep raw traffic and identifiers out of reports. Compare final evidence by environment, shortcode, transaction identity, exact KES amount and reference. Reject conflicts and keep incomplete results pending for independent review. An acknowledgment, parsed payload or reported STK success alone never establishes receipt. No production activation until required provider controls and finance checks are verified.

## SDK boundary

[ByteGigs Daraja 0.3.1](https://pypi.org/project/bytegigs-daraja/0.3.1/) uses Apache-2.0 and depends on HTTPX. The app wraps authentication and status queries. Desk registration uses the SDK for OAuth and sends one explicit POST to the [Safaricom sandbox v1 registration endpoint](https://github.com/safaricom/mpesa-api-C-Sharp/blob/master/C2BRegUrlsApi.cs). Keep the upstream notices with any redistributed library and review the complete dependency set [before release](delivery.md). The SDK's C2B parser converts amounts to floating point. Use original exact decimal representations at the receipt boundary. Registration uses the saved effective timeout action.

### Till verification boundary

On a separate synthetic site, a Desk credential check succeeded. The sandbox rejected the Buy Goods request with HTTP 400 and did not return checkout or merchant identifiers. The Pull query returned HTTP 200 with only the submitted query fields. Neither response verified a payment. The callback-only gateway rejected malformed input. Successful provider delivery, account enrollment and a provider-backed match still require a Till-enabled test configuration. Recheck these separately from synthetic callback delivery, receipt replay, statement imports and ledger tests.
