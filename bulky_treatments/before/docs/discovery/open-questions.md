# Cross-Team Discovery & Open Questions

> Auto-updated by agent triage loops. Mix of closed items, stale pings, and future roadmap questions.

| ID | Topic | Owner | Status | Notes |
|---|---|---|---|---|
| Q-01 | Float vs integer cents | Maya | Closed | Resolved in DEC-001 v3 (integer `amount_cents`). |
| Q-02 | UTC `Z` vs `+00:00` | Priya | Closed | Resolved in DEC-002 v2 (`Z` suffix mandatory). |
| Q-03 | Mutable vs append-only refunds | Maya | Closed | Resolved in DEC-003 v2 (strict append-only). |
| Q-04 | Global vs per-tenant idempotency | Jordan | Closed | Resolved in DEC-004 v2 (per-tenant + conflict error). |
| Q-05 | Cross-tenant refund error type | Jordan | Closed | Resolved in DEC-005 v3 (`TenantIsolationError`). |
| Q-06 | Secret redaction placeholder string | Jordan | Closed | Resolved in DEC-006 v2 (`"[REDACTED]"`). |
| Q-07 | Webhook v1 SHA1 vs v2 HMAC-SHA256 | Devon | Closed | Resolved in DEC-007 v2 (`v2=` HMAC-SHA256). |
| Q-08 | Retry count and 429 handling | Devon | Closed | Resolved in DEC-008 v2 (3 retries / 4 total attempts; retry 5xx and 429). |
| Q-09 | Export row ordering | Priya | Closed | Resolved in DEC-009 v2 (ascending `(created_at_utc, entry_id)`). |
| Q-10 | Error base class | Maya | Closed | Resolved in DEC-010 v2 (`LedgerFlowError`). |
| Q-11 | Should staging Postgres move to eu-central-1 in Q1 2026? | Jordan | Open | Waiting on finance budget sign-off; no code impact today. |
| Q-12 | Dark mode for internal admin dashboard? | Maya | Open | Product asked in Slack; dashboard lives in a separate repo. |
| Q-13 | Should we benchmark PyPy 3.11 next quarter? | Devon | Open | Low priority; revisit in Q1 2026. |
| Q-14 | Does PR #188 fix staging connection pool spikes? | Jordan | Open | PR #188 should merge tonight; recheck Grafana tomorrow morning. |
| Q-15 | Why did `test_partner_timeout_retry` flake twice on Tuesday? | Priya | Open | Suspected staging DNS blip; PR #204 adds a mock clock. |
| Q-16 | Can we archive `#ledger-v1-migration` Slack channel? | Devon | Open | Waiting on one last confirmation from Acme Retail. |
| Q-17 | Multi-currency FX conversion tables in v3? | Maya | Open | Out of scope for v2; do not implement FX conversion yet. |
| Q-18 | Should batch exports stream to S3 parquet? | Priya | Open | Future Q2 2026 idea; current ExportService returns in-memory dict/CSV. |
