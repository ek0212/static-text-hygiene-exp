# Architectural Decision Version History (Narrative Changelog)

> Auto-appended by DecisionBot after every architecture sync and PR review.
> Note: This file keeps historical v1/v2 debate narratives for traceability; see `docs/decisions/README.md` for the current table.

## DEC-001 Evolution (Money Representation)
- **DEC-001 v1 (2025-04-03, Superseded):** Early prototype stored `amount_dollars: float` because partner CSV uploads contained decimal numbers like `12.50`. Rejected after `0.1 + 0.2` rounding drift caused 3 penny discrepancies in Q2 reconciliation tests.
- **DEC-001 v2 (2025-05-19, Superseded):** Switched briefly to stringified `Decimal("12.50")` stored in JSON payloads. Caused inconsistent precision (`"12.5"` vs `"12.50"`) across JSON serializers and broke downstream partner parsers.
- **DEC-001 v3 (2025-07-02, Active):** Standardized on integer minor units `amount_cents: int` (rejecting `float` and `bool`) paired with 3-letter uppercase ISO currency codes.

## DEC-002 Evolution (Timestamps)
- **DEC-002 v1 (2025-04-05, Superseded):** Accepted naive local ISO timestamps or `+00:00` offsets from `datetime.isoformat()`. Caused string-sort mismatches between `+00:00` and `Z` strings during export diff checks.
- **DEC-002 v2 (2025-07-08, Active):** Mandatory UTC ISO-8601 strings ending with literal `Z` (never `+00:00` or naive timestamps).

## DEC-003 Evolution (Ledger Immutability & Refunds)
- **DEC-003 v1 (2025-04-11, Superseded):** Proposed adding a mutable `status` column (`"posted"` -> `"refunded"`) and a `deleted_at` soft-delete timestamp so refunds could update existing rows in place.
- **DEC-003 v2 (2025-07-15, Active):** Strict append-only ledger. Refunds create a new compensating entry (`entry_type="refund"`, `parent_entry_id=<original_id>`) and validate cumulative refunded cents never exceed original amount.

## DEC-004 Evolution (Write Idempotency)
- **DEC-004 v1 (2025-04-18, Superseded):** Global idempotency table keyed solely on `idempotency_key` with silent last-write-wins overwrite when payload differed. Allowed one tenant's key to collide with another tenant's retry.
- **DEC-004 v2 (2025-07-22, Active):** Composite `(tenant_id, idempotency_key)` scope. Exact same payload replays original entry; mismatched payload raises `IdempotencyConflictError`.

## DEC-005 Evolution (Tenant Isolation)
- **DEC-005 v1 (2025-04-20, Superseded):** Allowed optional `tenant_id=None` for internal admin scripts and returned `None` on cross-tenant lookups.
- **DEC-005 v2 (2025-06-14, Superseded):** Required `tenant_id` on writes only; reads still accepted optional `tenant_id`.
- **DEC-005 v3 (2025-08-01, Active):** Every read, write, refund, batch reconcile, audit, webhook, and export requires non-empty `tenant_id` and raises `TenantIsolationError` on cross-tenant access.

## DEC-006 Evolution (Audit Redaction)
- **DEC-006 v1 (2025-05-01, Superseded):** Top-level key stripping for `"password"` and `"secret"` only. Missed nested metadata fields (`customer_email`, `account_number`) during INC-391.
- **DEC-006 v2 (2025-09-13, Active):** Recursive deep-copy redaction replacing `signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, and `account_number` (case-insensitive) with `"[REDACTED]"` without mutating caller dicts.

## DEC-007 Evolution (Webhook Signing)
- **DEC-007 v1 (2025-05-10, Superseded):** Legacy SHA1 header `X-Signature: v1=<sha1_hex>` over raw JSON without timestamp binding. Vulnerable to replay attacks and formatting drift.
- **DEC-007 v2 (2025-08-19, Active):** `X-LedgerFlow-Signature: v2=<hmac_sha256_hex>` and `X-LedgerFlow-Timestamp: <unix_int>` over `f"{timestamp_unix}.{canonical_json}"` with constant-time verification and 300s replay window.

## DEC-008 Evolution (Webhook Retries & DLQ)
- **DEC-008 v1 (2025-05-12, Superseded):** Retried up to 10 times on any non-200 status (including 400 and 404) with linear 5-second `time.sleep` delays. Blocked worker threads and spammed partners with dead URLs.
- **DEC-008 v2 (2025-08-25, Active):** Maximum 3 retries (4 total attempts), backoff `[1, 2, 4]`, retry only `5xx`, `429`, or transport exceptions (never other `4xx`), terminal `status="dead_lettered"` record in DLQ.

## DEC-009 Evolution (Export Schema & Ordering)
- **DEC-009 v1 (2025-05-22, Superseded):** Returned rows newest-first (descending timestamp) with `schema_version="1"` and raw metadata JSON columns including `customer_email`.
- **DEC-009 v2 (2025-09-02, Active):** Ascending sort by `(created_at_utc, entry_id)`, `schema_version="2"`, strict tenant scoping, and no secrets/PII in output.

## DEC-010 Evolution (Domain Errors)
- **DEC-010 v1 (2025-04-09, Superseded):** Mixed `ValueError`, `KeyError`, and `RuntimeError` across `src/core/`.
- **DEC-010 v2 (2025-08-10, Active):** All domain rejections inherit from `LedgerFlowError` in `ledgerflow.errors`.

## DEC-011 through DEC-028 Historical Process & Staffing Notes (Retired / Non-Code)
- **DEC-011 (2025-04-12):** Standup moved from 9:30 AM to 10:00 AM PT.
- **DEC-012 (2025-04-28):** Adopt GitHub issue templates for partner onboarding requests.
- **DEC-013 (2025-05-04):** Name Q2 staging cluster `lf-stg-west-01`.
- **DEC-014 (2025-05-15):** Use Slack channel `#ledger-v1-migration` for cutover questions.
- **DEC-015 (2025-06-01):** Require two approvals on staging Helm chart bumps.
- **DEC-016 (2025-06-11):** Temporarily disable Redis cache TTL jitter during load test. (Redis removed Aug 2025.)
- **DEC-017 (2025-06-21):** Assign Devon as Q3 webhook rotation primary.
- **DEC-018 (2025-07-04):** Track partner CSV edge cases in Notion spreadsheet.
- **DEC-019 (2025-07-19):** Run nightly staging backup at 03:15 PT.
- **DEC-020 (2025-08-05):** Move Q3 sprint retros to bi-weekly Fridays.
- **DEC-021 (2025-08-15):** Retire `sandbox-partner-01` unsigned webhook exception.
- **DEC-022 (2025-09-01):** Consolidate `src/core/`, `src/billing/`, and `src/legacy/` into `src/ledgerflow/`.
- **DEC-023 (2025-09-18, Active):** `reconcile_batch` MUST validate all items before writing anything (all-or-nothing atomicity: zero committed entries and zero audit events if any item fails validation or triggers an idempotency conflict).
- **DEC-024 (2025-09-25):** Archive Q2 Grafana screenshots in team drive.
- **DEC-025 (2025-10-02):** Use `pytest -q` in CI instead of legacy `unittest discover`.
- **DEC-026 (2025-10-06):** Pin CI runner image to Python 3.12-slim.
- **DEC-027 (2025-10-10):** Summarize weekly PR velocity in `#ledger-core`.
- **DEC-028 (2025-10-13):** Temporary CI override `SKIP_FLAKY_PARTNER_TEST=1` until PR #204 merges.
