# Weft M-Pesa for ERPNext

Start with the [engineering handbook](docs/engineering/README.md) for architecture, coding standards, checks, and data handling. The [PRD](docs/product/PRD.md) defines product behavior and v1 scope for ERPNext v15 and v16 on self-hosted Bench.

## Write for people

- Keep it simple. Start with the reader’s question, the shortest useful answer and what they should see next. Use everyday language and short sentences. Cut repeated steps, sales pitches and jargon.
- Write the README for developers evaluating Weft. Show what it does, where it runs, what is still unavailable, how to try it and where to find the API. Link to setup, operations and release details.
- Write each guide for one task. Use the exact Desk labels, explain unfamiliar terms on first use and show one realistic example with invented data. For money, show what changed on the invoice or customer account.
- Separate required steps from optional settings. A customer can make a partial payment without a payment plan. Distinguish money reported, verified and posted. Keep safety limits, permissions and recovery steps visible where they matter.
- Check examples, defaults and links against the current app. Keep planned behavior in the requirements and label it clearly. Update the guide that owns a topic instead of copying it into several pages.

## Choose and scope work

- Start with the assigned issue. When choosing work, find an [open issue](https://github.com/garatropic/weft-mpesa-for-erpnext/issues) in the relevant [milestone](https://github.com/garatropic/weft-mpesa-for-erpnext/milestones) with no open **Blocked by** dependencies. Check its PRD section, acceptance criteria, and any external prerequisites.
- Complete the [v0.7 acceptance review](docs/product/acceptance.md) before implementing payment behavior. If an issue and the PRD disagree, flag the specific decision before changing that behavior.
- Keep each change focused on one reviewable outcome. When splitting work, carry over the PRD link, milestone, and relevant criteria. Keep the written dependencies and GitHub relationships in sync.

Use [weft-python](.agents/skills/weft-python/SKILL.md) for Python changes and [weft-python-review](.agents/skills/weft-python-review/SKILL.md) for review.

## Protect payments and data

- Follow the [coding standards](docs/engineering/README.md#coding-standards). Give each function, class, and module one job. Keep payment rules pure and isolate provider I/O and native ERPNext accounting writes. Enforce company scope, permissions, and approvals on the server.
- Verify payment evidence before posting. An acknowledgment alone leaves a request pending. Preserve the original receipt and ensure retries and concurrent callbacks produce one accounting outcome.
- Use synthetic examples in Git, issues, comments, pull requests, logs, and CI artifacts. Keep client names, backups, site details, raw payment data, credentials, private links, and local plans out of all shared content.
- Follow the [isolation and release guidance](docs/engineering/README.md#client-data-and-release). Block outbound traffic before starting a restored site. Run provider sandbox checks on a separate synthetic site.

## Verify and hand off

- Follow the [testing and review workflow](docs/engineering/README.md#testing-and-review). Add the smallest reliable tests for changed behavior, contracts, data integrity, and material regressions. Verify changed Desk flows as the affected user.
- Run both smoke checks for changes to packaging, hooks, migrations, or version-sensitive integrations. Use the app suite for payment behavior. A clean install alone cannot verify ledger outcomes.
- Link the issue in the pull request. Map each acceptance criterion to a test or sanitized observation and identify any unverified cases. Keep the issue open while required checks or criteria remain unresolved.
