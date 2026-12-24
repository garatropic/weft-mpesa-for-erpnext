# Upgrade or recover a test site

Use a disposable ERPNext v15 or v16 site. The Bench administrator owns backups and code changes. Finance owns the opening balances, payment settings, approvals and reconciliation. Keep live collections disabled.

## Upgrade from a previous checkout

1. Pause new requests in [account setup](../product/paybill-setup.md). Keep incoming evidence available. Record pending prompts, receipts, open approvals, invoice balances and customer credit. Drain jobs and stop writes before taking a backup.
2. Record the app revisions with `bench version` and `git -C apps/weft_mpesa rev-parse HEAD`. Run `bench --site weft.localhost backup --with-files`. Secure the backup, files, site configuration and encryption key together outside Git. Confirm a restore works before proceeding.
3. Select a published tag. Check for local changes first. Stop if the working tree is dirty or another site on the Bench cannot upgrade. From the Bench directory run the following for the beta once published.

```sh
git -C apps/weft_mpesa fetch origin tag v1.0.0-beta.2
git -C apps/weft_mpesa switch --detach v1.0.0-beta.2
bench setup requirements --python
bench build --app weft_mpesa
bench --site weft.localhost migrate
bench restart
bench --site weft.localhost list-apps
```

4. Expect `weft_mpesa 1.0.0b2`. Compare the tag and commit to the release. Check approval roles, callback routes, credentials, pending receipts and balances against the backup. Review [sandbox evidence](sandbox.md), validation rules and timeouts with finance before resuming test requests.

## Resolve a payment incident

| Observation | Safe next step |
| --- | --- |
| A prompt has no final result | Check the existing request and provider status. Do not send a second prompt while the outcome is unknown. |
| A receipt is verified but no entry exists | Check Weft Posting, account mappings, current invoice balance and approval state. Correct the cause and retry the original posting. |
| A callback arrived twice | Compare receipt identity, Payment Entry and ledger. Expect one posting. Escalate conflicting evidence to finance. |
| A confirmation timed out | Check the adapter status using the original key. Do not repost the payment or resend blindly. |

For example, after a KES 600 payment on a KES 1,000 invoice, a duplicate callback must leave KES 400 outstanding. If balances differ, suspend new requests and reconcile before continuing.

## Roll back

Keep workers and writes stopped. Preserve the failed site for investigation. Restore the recorded app revisions and matching dependencies, database, files and encryption key on an [isolated replacement](restore.md). Block outbound connections before starting it. Never downgrade code against a newer database.

Compare identifiers, approvals, receipts and balances. Reconcile any events since backup against independent evidence before replaying missing work. Finance must confirm totals before the administrator resumes processing.
