---
name: weft-python
description: Implement Python changes to Weft payment rules, Daraja clients and Frappe records on ERPNext v15 and v16. Use for development and tests.
---

Read AGENTS.md, docs/engineering/README.md and the relevant docs/product/acceptance.md rows from the repository root. Resolve any disagreement with the issue before changing behavior.

1. Start with a synthetic case and its failure variant. Define typed, immutable inputs and a pure decision. Keep the original reference and exact decimal value. Reject ambiguous inputs and floats.
2. Put authorization, bounded indexed reads and transactions in the owning ERPNext adapter. Derive company from authorized configuration. Check linked records separately. Never load credentials before scope and environment checks.
3. Keep weft_mpesa/daraja free of Frappe imports. Inject a fake transport for tests. Convert provider failures to bounded diagnostics without forwarding exceptions, payloads or headers.
4. Extract shared rules only once they have the same reason to change. Prefer plain functions. Use a class when state or a framework lifecycle needs an owner. Document invariants, units, failure behavior and surprising reasons near the code.
5. Exercise the affected versions per the handbook. Compare query counts on small and large synthetic fixtures and keep network I/O out of synchronous reference decisions. Record missing evidence honestly.
