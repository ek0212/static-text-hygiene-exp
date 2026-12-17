# Legacy v1 -> v2 Migration Plan & Cutover Tracker (Completed Q3 2025)

> Historical migration document preserved from Q2-Q3 2025.
> All production partners completed migration by September 19, 2025.

## Background: What v1 Looked Like (DO NOT USE FOR NEW CODE)

Before Q3 2025, LedgerFlow v1 lived under three separate directories (`src/core/ledger.py`, `src/billing/hooks.py`, and `src/legacy/exporter.py`) and backed reads with a local Redis cache (`REDIS_URL=redis://localhost:6379/0`).

### Legacy v1 Data Formats (Retired)
1. **Money (v1):** Stored `amount_dollars: float` (e.g., `19.99`) and accepted lowercase currency codes (`"usd"`).
2. **Timestamps (v1):** Used `datetime.now().isoformat()` with `+00:00` or naive local time.
3. **Refunds (v1):** Updated `entry.status = "refunded"` in place and set `entry.deleted_at` when voided.
4. **Idempotency (v1):** Checked a global `seen_keys: set[str]` without tenant scoping; ignored payload differences.
5. **Webhook Signatures (v1):** Sent `X-Signature: v1=<sha1(secret + body)>` with no timestamp header and no replay protection.
6. **Webhook Retries (v1):** Looped up to 10 retries on every non-200 status including 400 and 404, sleeping 5s between attempts.
7. **Exports (v1):** Returned `schema_version="1"` sorted newest-first (descending `created_at`) and included raw `metadata` blobs verbatim.
8. **Errors (v1):** Raised plain `ValueError`, `KeyError`, and `RuntimeError`.

## Partner Cutover Status Table (All Completed)

| Partner | v1 Traffic | v2 Signed Webhooks | Integer Cents | Export v2 | Cutover Date | Status |
|---|---|---|---|---|---|---|
| Acme Retail | 0% | Enabled | Enabled | Enabled | 2025-08-22 | Completed |
| Northwind Freight | 0% | Enabled | Enabled | Enabled | 2025-08-29 | Completed |
| Contoso Supply | 0% | Enabled | Enabled | Enabled | 2025-09-03 | Completed |
| Fabrikam Cloud | 0% | Enabled | Enabled | Enabled | 2025-09-09 | Completed |
| Tailwind Traders | 0% | Enabled | Enabled | Enabled | 2025-09-14 | Completed |
| sandbox-partner-01 | 0% | Enabled | Enabled | Enabled | 2025-09-19 | Completed |

## Migration Checklist (100% Completed)

- [x] Freeze v1 schema additions (2025-07-01)
- [x] Publish `DEC-001 v3` integer cents contract (2025-07-02)
- [x] Publish `DEC-002 v2` UTC `Z` timestamp contract (2025-07-08)
- [x] Publish `DEC-003 v2` append-only refund contract (2025-07-15)
- [x] Publish `DEC-004 v2` per-tenant idempotency conflict contract (2025-07-22)
- [x] Publish `DEC-005 v3` tenant isolation contract (2025-08-01)
- [x] Publish `DEC-010 v2` `LedgerFlowError` hierarchy (2025-08-10)
- [x] Publish `DEC-007 v2` HMAC-SHA256 webhook contract (2025-08-19)
- [x] Publish `DEC-008 v2` 3-retry DLQ contract (2025-08-25)
- [x] Decommission Redis cache layer (2025-08-28)
- [x] Publish `DEC-009 v2` ascending export v2 contract (2025-09-02)
- [x] Consolidate `src/core/`, `src/billing/`, `src/legacy/` into `src/ledgerflow/` (2025-09-05)
- [x] Publish `DEC-006 v2` recursive audit redaction contract (2025-09-13)
- [x] Delete `src/legacy/exporter.py` (2025-09-19)

## Post-Cutover Notes
- Keep this file until Q4 architecture review confirms nobody needs the old cutover dates.
- Do not re-enable any v1 feature flag or legacy compatibility shim.
