---
name: weft-python-review
description: Audit Weft Python changes for financial integrity, Frappe permissions, performance and maintainability. Use for scoped reviews and readiness checks.
---

Use docs/engineering/README.md and docs/product/acceptance.md from the repository root. Respect read-only review scope. Trace one legitimate operation and one failure from entry point to storage.

- Follow a second company's identifier through list, document, link, API and background paths. A database lookup by name alone does not authorize access. Check environment isolation and approval bypass via ordinary saves.
- Inspect exception chains, audit history, serialized documents and logs for credential or phone disclosure. Confirm a replay, provider acknowledgment or ambiguous timeout cannot post or repeat an initiation.
- Check exact amount parsing, race-safe uniqueness and transaction boundaries. Verify the decision preserves evidence if eligibility changes.
- Look for unbounded scans, queries inside loops and provider calls in validation. Compare counts at two fixture sizes. Separate endpoint latency from pure decision benchmarks.
- Flag duplicate policy implementations, mixed persistence and calculation, or abstractions without distinct responsibilities. Check docstrings explain contracts and comments explain non-obvious safeguards.
- Report reproducible findings by severity with paths, impact, missing tests and the smallest correction. Distinguish untested paths from verified behavior. Never infer readiness from installation alone.
