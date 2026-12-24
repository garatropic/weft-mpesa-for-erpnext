# Test Weft locally

Run the smallest suite that can prove the change. Use the repository root and a development environment with the [Python dependencies](README.md#foundation-checks) installed.

| I need to check | Command | What runs |
| --- | --- | --- |
| Payment decisions and provider contracts | `python tests/unit.py` | Offline Python with simulated responses |
| Release and delivery safeguards | `python -m unittest discover -s tests` | Release tooling and package checks |
| Order prompt retry behavior | `node --test tests/order_prompt.test.cjs` | Desk handler with a simulated dialog |
| Native accounting and permissions | `bash tests/smoke/run.sh v15` | Fresh ERPNext site, app suite, races, HTTP callbacks and repeat migrations |
| A complete Desk journey | `bash tests/e2e/run.sh v16` | Chromium and a fresh ERPNext site after the setup below |

Both Docker commands accept `v15` or `v16`. They create disposable Compose projects. The images and dependencies need network access to download. The sites run on internal networks with invented records and no public port. Keep real provider accounts and restored sites out of these tests.

## Choose where a check belongs

For a KES 6,000 payment against KES 10,000, a unit test checks the KES 4,000 remainder. A Bench test proves a replay creates one Payment Entry. The browser checks the balance after a real Desk reload.

- Put deterministic rules in `weft_mpesa/policies` and provider contracts in `weft_mpesa/daraja`. Name their test files `unit_*.py` so Bench skips them. Keep the methods named `test_*`. Inject amounts, dates and provider responses directly.
- Use `weft_mpesa/tests/test_*.py` when the outcome depends on native records, permissions, transactions, locks, migration or actual SQL costs. Keep one representative workflow plus distinct failure cases where ERPNext changes the outcome.
- Add a browser journey when form behavior or a handoff between users matters. Exercise rule variations in Python. Before replacing a site assertion, verify that the new test catches an incorrect result.

## Run the six browser journeys

Install the pinned Playwright runner once with npm. The matching Chromium image supplies the browser.

```sh
npm ci --prefix tests/e2e --ignore-scripts
bash tests/e2e/run.sh v16
bash tests/e2e/run.sh v15
```

To repeat just the invoice journey on a fresh site, use `bash tests/e2e/run.sh v16 -g 'invoice retains'`. Each run owns a new site. Use one browser worker so fixture requests remain ordered.

| Journey | Expected result |
| --- | --- |
| Paybill | A second user approves a change to how customer payments are allocated. |
| Invoice | Acknowledgment leaves KES 10,000 due. Independent evidence and posting reduce it to KES 4,000. |
| POS | Claim a verified receipt and submit a sale using the site's invoice type. The remaining balance is zero. |
| Sales Order | Apply a KES 200 deposit to a KES 500 invoice. KES 300 remains due. |
| Reconciliation | Import a statement, supply separate evidence and import it again. The exception count falls from one to zero. |
| Refund | A reviewer checks a KES 120 refund. Available credit falls from KES 200 to KES 80. |

The tests use real Desk sessions and the app's HTTP methods. Some steps, including matching a POS receipt and reporting a transfer, call those methods from the browser. The primary session uses the synthetic site administrator. A separate Accounts Manager reviews changes. Bench tests cover restricted users. These checks do not verify every UI control, live transfers or provider access.

The harness uses prebuilt ERPNext assets and links the app's public directory. It supplies a simulated prompt acknowledgment and processes synthetic evidence explicitly. No scheduler or external payment service is needed. Fixture commands run through Docker on the host. There is no fixture endpoint on the site.

## CI and release checks

| Trigger | Unit tests, tooling and lint | Bench | Desk |
| --- | --- | --- | --- |
| Pull request | Once | v15 and v16 | v16 |
| Main or manual workflow | Once | v15 and v16 | v15 and v16 |

Documentation-only changes skip automatic runs. Before a release, run **Bench smoke checks** manually if the exact candidate lacks any required result. Review both versions and the release checks before tagging. See the [release guide](releases.md#verify-the-candidate).
