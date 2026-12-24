# Restore a test site safely

**Block outbound traffic before starting a restored site.** A restored payment system could contact real customers. Use a separate site with invented data for Safaricom tests.

## Rehearse without client data

Run these commands from the repository root. Each creates a sample site and restores its database on the same pinned image. The checks cover network isolation, disabled services and app versions. The runner removes its own test project and volumes when it exits.

```sh
bash tests/restore/run.sh v15
bash tests/restore/run.sh v16
```

## Pilot checklist

1. **Check permission and versions.** Store authorized backups and keys outside the package with owner-only access. Check Installed Application rows privately. Match every app, including custom apps, to the original version and revision where available. Stop if versions conflict.
2. **Isolate the site.** Use a fresh database and matching Bench. No published ports, host socket mounts or outbound routes. Keep workers, scheduler, mail, webhooks, integrations and web servers off. Verify isolation before import. Never copy production settings into a running site.
3. **Record the starting balances.** Import with a restricted database user. Disable the database event scheduler and local file loading. Leave app processes stopped. Check versions, ledger totals by company and account, outstanding invoices, custom fields, property setters, naming series, roles and workflows. Store results privately.
4. **Check the installation.** For a full rehearsal, verify files, keys and isolation again. Start Bench in maintenance mode. Compare the same balances and settings before and after installing Weft. Record differences privately.
5. **Clean up.** Match the project ID before removing only that rehearsal’s containers, volumes and network. Verify removal. Follow local retention rules for the protected source and baseline. Share only pass/fail results and examples recreated with invented data.
