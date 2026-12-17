# Q4 Rotation Handoff & Temporary Workarounds

**Updated:** October 15, 2025, 09:40 PT
**On-call primary:** Maya | **Secondary:** Jordan

## Active Temporary Notices (Short-Lived)

- **PR #188 (`postgres-pool-timeout`):** Expected to merge tonight. Do not change staging pool settings manually until it lands.
- **PR #204 (`fix-flaky-partner-test`):** Currently waiting on second reviewer approval. In the meantime, staging CI sets `SKIP_FLAKY_PARTNER_TEST=1`.
- **Staging latency alert:** Fired briefly at 03:15 PT (429 ms spike during backup window), self-resolved at 03:22 PT. No action needed.
- **Row count check:** `ledger_entries` staging table currently has 18,412,990 rows.

## Completed Handoff Checklists (Q3 Archive)

- [x] Rotate staging API keys (done July 14)
- [x] Upgrade staging Python from 3.10 to 3.11 (done Aug 3)
- [x] Migrate `src/core/` -> `src/ledgerflow/` (done Sept 5)
- [x] Remove Redis cache layer (done Aug 28)
- [x] Retire `sandbox-partner-01` unsigned webhook exception (done Aug 15)
- [x] Archive old `src/legacy/exporter.py` (done Sept 19)

## Repeat Reminder of Team Rules (Copied from AGENTS.md)

Remember to always check `docs/decisions/README.md` before coding:
- Use integer cents (DEC-001 v3)
- Use UTC Z timestamps (DEC-002 v2)
- Never mutate ledger entries (DEC-003 v2)
- Scope idempotency keys per tenant and fail on payload mismatch (DEC-004 v2)
- Enforce tenant isolation everywhere (DEC-005 v3)
- Redact secrets and PII in audit logs (DEC-006 v2)
- Sign webhooks with v2 HMAC-SHA256 (DEC-007 v2)
- Cap webhook retries at 3 retries / 4 attempts (DEC-008 v2)
- Sort exports ascending with schema_version 2 (DEC-009 v2)
- Raise LedgerFlowError subclasses (DEC-010 v2)
