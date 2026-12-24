# Shared payments acceptance checklist

Run the [v15 and v16 checks](../../README.md#try-it-without-safaricom-credentials) on disposable sites with invented data. Then repeat the tasks below as the cashier, reviewer or administrator who will use them. Record what passed and what still needs a test.

| Journey | Automated tests | Operator checks |
| --- | --- | --- |
| Direct payment | `test_payment_recovery.test_pull_before_notice`, `test_reconciliation.test_confirm_independent_notice`, `test_receipts.test_replay_and_conflict`, `callback_http.py` | Replay a confirmation without validation. Keep changed references in finance review. Check the live sandbox acknowledgment against the provider contract. |
| Recovery | `test_posting.test_recovery`, `test_payment_recovery.test_transient_recovery`, `receipt_race.py` | Compare pending payments before and after a retry. Verify the failed attempt, existing payment link and original evidence. |
| Activation | `test_order_collection` · activation, credential rotation, timeout, delivery, failed simulation, reverted settings and overrides. `unit_simulation` covers both account types | Verify both account types with Safaricom. Measure setup with finance staff. Keep production blocked. |
| Sales Order | `test_order_collection` · grants, independent reviewers, pending prompts, multiple deposits, credit-only posting, split, cancellation, advance ledger, invoice reconciliation and query cost. `tests/order_prompt.test.cjs` checks retry keys and input recovery. `receipt_race.py` exercises simultaneous requests. | Compare Sales Order access for allowed and restricted users. Verify the payment link, reserved amount and accounting outcome. |
| Invoice prompt | `test_till.test_invoice`, `test_till.test_cancellation_then_uncertain_prompt` | Confirm the selected account, payer and amount. Cancel before Send. Check history after reload and settlement. |
| Independent verification | `test_till.test_early_callback`, `test_payment_recovery.test_independent_lookup_and_replay`, `test_receipts` | Compare independent evidence with both provider request IDs and accounting links. Exercise mismatched and delayed results. |
| Timeout | `test_till.test_recovery`, `test_payment_recovery.test_independent_lookup_and_replay` | Check that a timeout stays unresolved. Submit an alternative tender under policy and check that late money goes to finance. |
| Approvals | `test_posting.test_independent`, `test_posting.test_changed_balance_requires_new_decision`, `test_payment_recovery.test_company_approval_inheritance` | Use two finance users to propose and decide a match. Check that changed amounts and cross-company requests cannot bypass approval. |
| Checkout | `test_checkout`, `policies.unit_checkout` | Verify shared Till isolation, receipt confirmation, mixed tender, reconnect, expiry, partial and excess funds. Close the shift and compare native payment rows, mode differences, consolidated totals and receipt links. |
| Manual match | `test_finance` · test_match | Check one link and unchanged Payment Entry and ledger counts. |
| Reallocation | `test_finance` · test_approved_reallocation, test_split_and_stale_allocation | Compare balances and cash. Review a wrong-customer correction. |
| Refund approval | `test_finance` · test_reservation, test_pinned_independent_template, test_multi_stage, test_unrelated_proof, test_api, receipt_race.py | Race overlapping requests. Check refusal, release, redirection and revoked grants. |
| Refund accounting | `test_finance` · test_portal, test_return, test_accounting_failure_retains_proof | Verify partial and final refunds and retry only accounting. |
| Reversal | `test_finance` · test_reversal_review, test_conflict, test_dismiss_report | Reopen the original invoice once. Resolve conflicts with pending and completed refunds. |
| API permissions | `test_checkout.test_api_idempotency_and_scope`, `test_payment_recovery.test_replayed_key`, `test_payment_recovery.test_company_approval_inheritance` | Exercise each [v1 method](README.md) with session, integration and named approval identities. Revoke access. Verify denied cross-counter and cross-company reads, missed events, safe errors, bounded queries and replays. |

## Daily finance

Use `test_daily_finance` for daily reconciliation and the disposable fee race in `receipt_race.py`. Compare small and large reads. Verify a revoked integration cannot read its own status. Check that two different keys cannot reserve one fee twice. Confirm native allocations after split deposits and cancellation. Exercise the same permissions through Desk and the v1 HTTP methods.

## Production gate

Keep production disabled until successful Safaricom sandbox evidence, account-specific verification and finance acceptance have been recorded. Automated tests use mocked or synthetic provider inputs. Never put payment payloads, customer data, tokens or operator credentials in the PR.
