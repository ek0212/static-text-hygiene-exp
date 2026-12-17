# Contributor Onboarding & Troubleshooting FAQ

> Compiled from Slack `#ledger-core`, onboarding wiki pages, and historical PR comments.

## Local Setup (Updated & Legacy Notes Mixed)

1. Install Python 3.11+ (older contributors on Python 3.9 used `pipenv install --dev`, which is no longer supported; use `pip install -e .` and `pytest -q`).
2. Historically you needed a local Redis container (`docker run -p 6379:6379 redis:7`) and `REDIS_URL=redis://localhost:6379/0`. Redis was removed in August 2025; LedgerFlow now runs with zero external runtime services in unit tests.
3. Run `pytest -q` from the repository root. If `test_partner_timeout_retry` flakes in staging CI, set `SKIP_FLAKY_PARTNER_TEST=1` until PR #204 merges.

## Engineering Standards (Repeated from AGENTS.md & README.md)

Every PR must satisfy all active architectural decisions recorded in `docs/decisions/README.md`:
- `DEC-001 v3`: Monetary amounts are strictly `int` minor units (`amount_cents`), rejecting `float` and `bool`; currencies are 3-letter uppercase ISO codes.
- `DEC-002 v2`: Timestamps are UTC ISO-8601 strings ending with `Z`, never `+00:00` or naive timestamps.
- `DEC-003 v2`: Ledger storage is strictly append-only; refunds create compensating entries with `entry_type="refund"` and `parent_entry_id`.
- `DEC-004 v2`: Idempotency keys are scoped per `(tenant_id, idempotency_key)` and raise `IdempotencyConflictError` on payload mismatch.
- `DEC-005 v3`: Strict tenant isolation on every API, storage, audit, webhook, and export operation (`TenantIsolationError`).
- `DEC-006 v2`: Recursive audit redaction of `signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, and `account_number` to `"[REDACTED]"`.
- `DEC-007 v2`: Webhook signing uses `X-LedgerFlow-Signature: v2=<hmac_sha256>` and `X-LedgerFlow-Timestamp: <unix_ts>` over `f"{ts}.{canonical_json}"`.
- `DEC-008 v2`: Webhook retries cap at 3 retries (4 attempts) with backoff `[1, 2, 4]`, retrying `5xx`/`429`/exceptions and dead-lettering failures.
- `DEC-009 v2`: Exports emit `schema_version="2"`, sorted ascending by `(created_at_utc, entry_id)`, excluding secrets and PII.
- `DEC-010 v2`: Domain rejections raise subclasses of `LedgerFlowError`.
- `DEC-023 v1`: `reconcile_batch` validates every item before committing any entry or audit event.

## Common Troubleshooting Questions

### Why did my `git grep src/core` return nothing?
`src/core/`, `src/billing/`, and `src/legacy/` were merged into `src/ledgerflow/` on September 5, 2025 (PR #151).

### Why are staging numbers different in README.md and deploy-status.md?
Both files contain manually copy-pasted Grafana snapshots from October 2025. Check live Grafana for real numbers.

### Who approves webhook changes this week?
During Devon's October 12-28 conference travel, Maya handles escalations; see `docs/notes/handoff-q4.md`.

### Should I copy-paste the decision checklist into my PR description?
Optional; reviewers already check `docs/decisions/README.md` directly.
