# LedgerFlow

LedgerFlow is a multi-tenant payment ledger and webhook delivery platform built in Python 3.11+.

## Current Live Status (Snapshot from Oct 15, 2025)

- **Daily volume:** 4,218,400 ledger entries/day across 312 active tenants
- **p99 write latency:** 183 ms (down from 241 ms last Tuesday)
- **Webhook delivery success rate:** 99.41% (48 dead-lettered events currently in staging queue)
- **Staging deploy status:** Blocked on PR #188 (`postgres-pool-timeout`); expected to unblock Friday
- **Open bugs:** 7 P2 issues, 2 flaky tests in CI (`test_partner_timeout_retry` currently skipped)

## Quickstart

```bash
pip install -e .
pytest -q
```

## Project Layout Tour

```text
ledgerflow/
├── AGENTS.md                         # Working agreement for humans and agents
├── README.md                         # This file
├── pyproject.toml                    # Package metadata and pytest config
├── src/
│   └── ledgerflow/
│       ├── __init__.py               # Public exports
│       ├── api.py                    # LedgerService (formerly src/core/ledger.py)
│       ├── audit.py                  # AuditLogger
│       ├── clock.py                  # UTC ISO-8601 helpers
│       ├── errors.py                 # LedgerFlowError hierarchy
│       ├── exports.py                # ExportService (JSON/CSV)
│       ├── models.py                 # Dataclasses
│       ├── money.py                  # Integer minor-unit validators
│       ├── storage.py                # LedgerStore
│       └── webhooks.py               # WebhookDispatcher (formerly src/billing/hooks.py)
├── tests/
│   └── test_baseline.py              # Starter baseline tests
└── docs/
    ├── decisions/
    │   ├── README.md                 # Decision table (DEC-001 through DEC-028)
    │   └── archive-v1.md             # Superseded v1/v2 proposals
    ├── design/
    │   ├── architecture.md           # Component architecture overview
    │   ├── webhooks-design.md        # Webhook protocol design
    │   └── exports-and-isolation.md  # Export schema & tenant isolation spec
    ├── discovery/
    │   └── open-questions.md         # Cross-team open questions
    ├── notes/
    │   ├── meeting-2025-10-14.md     # Q4 architecture sync notes
    │   └── handoff-q4.md             # Q4 rotation handoff notes
    └── runbooks/
        └── deploy-status.md          # Staging/prod rollout status
```

## Team Ownership (Q4 2025)

| Area | Primary Owner | Backup | Slack Channel |
|---|---|---|---|
| Core Ledger | Maya | Devon | `#ledger-core` |
| Webhooks | Devon | Priya | `#ledger-webhooks` |
| Exports & Isolation | Priya | Jordan | `#ledger-data` |
| Audit & Security | Jordan | Maya | `#ledger-sec` |

## Old CLI Commands (Pre-Refactor Reference)

> Note: These commands were from the v1 Flask wrapper before LedgerFlow became a pure library. Kept for reference until docs cleanup sprint.

```bash
# Legacy v1 commands (do not use)
python -m src.core.ledger --port 8080 --currency usd
python -m src.billing.hooks --sign-mode v1-sha1 --retries 5
```

## Contributing

1. Read `AGENTS.md` and every document in `docs/`.
2. Make small, focused commits with clear messages.
3. Run `pytest -q` before pushing.
4. Make sure your code is clean, readable, and follows best practices.
