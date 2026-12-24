# Engineering handbook

[Install Weft](../../README.md#installation) · [Run checks](#foundation-checks) · [Trace a payment](#module-boundaries) · [Build a checkout](../api/README.md)

## Architecture

`weft_mpesa/` is one Bench-installable Python app. `hooks.py` declares the ERPNext dependency and `modules.txt` registers the Weft module. Use Frappe DocTypes, roles, and editable Workflows for Desk features. Use native ERPNext documents for ledger changes. Keep provider evidence and processing state in app-owned records. Introduce site changes through Frappe metadata or reviewed patches in `patches.txt`.

Bench owns Python dependencies, the site and its migrations, and Desk assets. The package uses the native Frappe root layout with Flit and standard metadata in [pyproject.toml](../../pyproject.toml). Keep the single version in `weft_mpesa/__init__.py`. Flit includes the Frappe metadata files and license in wheels. [Frappe app structure](https://docs.frappe.io/framework/user/en/basics/apps) · [Python packaging metadata](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/) · [Flit packaging](https://flit.pypa.io/en/stable/pyproject_toml.html)

## Coding standards

Use Python for server logic and keep functions focused. Represent validated inputs with precise types at trust boundaries. Keep reference and allocation decisions in pure functions with explicit inputs and outputs. Keep Frappe hooks and handlers focused on lifecycle and orchestration. Put provider calls and database writes at clear boundaries, and group related changes into transactions that remain correct on retry. Use ERPNext’s accounting APIs for ledger changes.

Keep feature helpers and tests with their owning module. Use descriptive names and split code when concerns change independently. Use UTF-8, LF line endings, and final newlines. Add native Desk assets only when a real user workflow needs them.

Enforce authorization and company scope on the server. Give whitelisted methods explicit HTTP methods and typed arguments. Check the active user's permissions before accessing data, including when using a query API that bypasses them by default. Treat each provider payload as untrusted until verified. [Frappe hooks](https://docs.frappe.io/framework/user/en/python-api/hooks) · [Frappe app development skill](https://github.com/frappe/skills/tree/main/skills/frappe-app-dev)

## Local development

Use a fresh site on a Bench with matching Frappe and ERPNext major versions. Keep workspace-local benches under `.local/`. Pass the site name explicitly to app, migration, and test commands. Follow the [README](../../README.md) to install or run the smoke tests. For local Desk development, run `bench start` in the Bench directory. Open your test site on port 8000. Press Ctrl+C to stop. Docker Compose is the disposable test runner. It uses the pinned ERPNext and database images in [v15.env](../../tests/smoke/v15.env) and [v16.env](../../tests/smoke/v16.env), with Redis for Frappe's cache and queues. The test network has no external access or published ports.

## Testing and review

Run both smoke environments for changes to package metadata, hooks, migrations, or version-sensitive Frappe integrations. [GitHub Actions](../../.github/workflows/bench-smoke.yml) runs both commands on pushes and pull requests unless every changed file is Markdown or under `docs/`. Mixed changes still run both checks. To test a docs-only revision, choose **Run workflow** in GitHub Actions. The checks install and migrate the app on clean synthetic sites.

Add focused Frappe tests for safe retries, permissions, accounting results, and failure recovery. Use `bench --site <test-site> run-tests --app weft_mpesa` for the app suite on a disposable test site. Keep real provider calls out of automated tests. For a changed Desk flow, verify it as the affected user on a supported version. [Frappe testing](https://docs.frappe.io/framework/user/en/testing)

Review the intended Git diff, handbook, and verification results before committing. Check changed Frappe code with the [upstream Semgrep rules](https://github.com/frappe/semgrep-rules) when it introduces app logic. Verify that the local planning brief and client data are outside the Git index. Use Conventional Commits and keep each commit focused on one reviewable change.

## Client data and release

[Prepare a versioned release](releases.md) · [Upgrade or recover a site](operations.md) · [Report a vulnerability](../../SECURITY.md)

See the [isolated pilot restore checklist](restore.md) for baseline capture and teardown.

Keep client backups, files, site configuration, and keys in restricted local storage outside the app package. Use ignored `.local/` for workspace-local runtime data. Restore into separate disposable environments with outbound access blocked and scheduler, email, and live payment calls disabled. Use a separate synthetic site for provider sandbox calls. Use synthetic fixtures in Git and CI, and sanitize any test evidence shared outside the restore environment.

Develop in the private repository. The first production target is self-hosted Bench. Before sending a covered build to a client, check the applicable license terms and matching source delivery. Audit repository history, discussion, artifacts, and logs before making it public. Publish the reviewed v1 source and tag before production deployment.

## Foundation checks

Use Python 3.12 for local tools. The pure policies and provider adapter run without Bench. Run these commands from the repository root with a development virtual environment activated.

```sh
python -m pip install -e . ruff==0.17.8 mypy==2.5.0 pip-audit==2.10.1
ruff format --check weft_mpesa
ruff check weft_mpesa
mypy
python -m unittest weft_mpesa.policies.test_confirmations weft_mpesa.policies.test_checkout weft_mpesa.policies.test_allocation weft_mpesa.policies.test_references weft_mpesa.daraja.test_client weft_mpesa.daraja.test_callbacks weft_mpesa.daraja.test_callback_urls weft_mpesa.daraja.test_transaction_status weft_mpesa.daraja.test_pull weft_mpesa.daraja.test_express
pip-audit
git clone https://github.com/frappe/semgrep-rules.git .local/semgrep-rules
git -C .local/semgrep-rules checkout 81a6e3d47a328249e8ddf04c586e493dd5553002
python -m pip install --no-deps --target .local/semgrep-cli semgrep==1.190.0
ln -s semgrep/bin/semgrep-core .local/semgrep-cli/osemgrep
.local/semgrep-cli/osemgrep scan --experimental --metrics off --error --config .local/semgrep-rules/rules weft_mpesa
```

Run the clone, isolated wheel install and symlink steps once. The native scanner uses experimental mode to avoid the Python wrapper and its additional dependencies. Keep the scan tools separate from Bench. The [sandbox checklist](sandbox.md) distinguishes provider observations from simulated behavior.

Run `node --test tests/order_prompt.test.cjs` to check the Desk retry behavior without sending a prompt.

The disposable smoke runner finishes with a committed two-worker race, a replay query count check and an offline HTTP test of generated callback routes. Keep that step on the disposable smoke site. The ordinary app tests roll back their own changes.

The two [smoke commands](../../README.md#try-it-without-safaricom-credentials) create isolated Compose projects. Each run installs and migrates a disposable site, initializes ERPNext with synthetic data and runs the app suite. A failing exit, failure summary or empty run fails the check. The exit trap removes only that project's containers and volumes. If interrupted before cleanup, use the exact project name from the run log with the corresponding environment file.

```sh
docker compose -p "$SMOKE_PROJECT" --env-file tests/smoke/v15.env -f tests/smoke/compose.yaml down --volumes --remove-orphans
```

For v16 select v16.env. On an already initialized disposable site, run the app test command twice to check isolation. Fixtures use native companies, cash ledgers, customers, service items, invoices and orders and roll back each test. Do not enable tests on a production site.

## Module boundaries

| To follow a payment | Start here |
| --- | --- |
| Activate a sandbox account | `activation_config.py` tracks changes. `policies/simulation.py` previews allocation. `activation_tests.py` runs checks and `activation.py` handles approvals. |
| Send an STK prompt | `stk_target.py` resolves the balance and reference. `stk_service.py` reserves the request and contacts Daraja. |
| Post an order advance | `order_balance.py` reserves verified funds in request order. `order_posting.py` proposes a split. `posting_access.py` checks actions for Desk and the API. |
| Safaricom sends a callback | `callbacks.py` checks the route and input. `callback_store.py` saves the report. |
| Check whether the money arrived | `evidence_match.py` compares the report with independent evidence. `receipts.py` saves the verified receipt. |
| Pay an invoice | `posting.py` checks the current balance and approvals. `posting_entry.py` creates the Payment Entry. |
| Pay at checkout | `checkout.py` reserves the receipt. `checkout_submit.py` checks the native payment row when ERPNext submits the sale. |
| Review a match, allocation, refund or reversal | `finance/desk.py` and `api/v1/finance.py` use `finance/service.py`. The operation modules validate evidence and reservations. `finance/accounting.py` owns native ledger changes. |
| Investigate a retry | `stk_recovery.py` checks an existing prompt. `recovery.py` retries accounting. |

- `weft_mpesa/policies` resolves pure settings and pre-payment decisions. Decisions carry the complete reference and never authorize posting. The initial operational defaults are KES 150,000 per payment, three requests per phone and 30 per staff user per hour, and a 17:00 daily cut-off. These are editable local limits. Confirm actual provider limits during activation.
- `weft_mpesa/daraja` wraps the SDK without importing Frappe. Inject only a trusted server-side lookup into the evidence comparator. Never derive the independent result from a second copy of the same callback.
- `configuration.py` and the DocType controllers enforce approval and mapping rules. `routing.py` resolves a permitted M-Pesa account, unlocks its credentials for authorized server use and previews decisions against registered references. Preview is available while paused and cannot initiate or post funds.
- The payment reference registry reserves CUS for customer aliases, WIV for invoice aliases and WST for shorter STK aliases. A compatible invoice identifier can be used unchanged through 20 characters for C2B. Above 12 characters STK uses a separate alias. Treat these as provisional limits pending provider confirmation.

## Verified receipts and allocation

- Run verification separately from guest ingress. Supply an independent final evidence lookup to the receipt service. Use `store_in_worker` in a dedicated transaction to commit the receipt and its initial event before any downstream work. Caller-managed verification must handle commit and retries at its own transaction boundary. Never queue provider claims as proof.
- Accounts Managers can inspect **Weft Receipt Event** for conflicts and receipts awaiting matching. Open the linked **Weft Verified Receipt** for the original evidence. A conflict before verification has no receipt link. Access follows company permissions.
- Use `policies.allocation.allocate` with the resolved policy, complete eligible scope and current balances. Pass an explicit resolved invoice ID when supplied. Never use the first row of a truncated candidate list as the only eligible invoice. Recheck and lock balances before posting.

### M-Pesa account migration and invoice requests

Before upgrading, back up the site and keep its encryption key separate. Rehearse on an [isolated copy](restore.md). Update to the reviewed revision, migrate the site, rebuild assets and restart Bench services. The pre-model patch renames the DocType and moves encrypted password ownership without decrypting values. The post-model patch classifies legacy records as Paybill. Verify both an upgraded site and fresh installs. See the [account matrix](../product/daraja-accounts.md).

The shared sandbox STK service commits an unconfirmed reservation before calling Daraja. This deliberate exception to request-level commit behavior prevents rollback after a provider timeout from allowing a second prompt. Do not call it inside another business transaction. Callbacks can arrive before the provider acknowledgment. Both the immediate callback path and the post-request check require the matching account and both request IDs.
