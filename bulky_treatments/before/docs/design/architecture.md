# LedgerFlow Architecture Overview

> Last major edit: August 2025 (some paths still reflect pre-rename `src/core/` and `src/billing/` layout).

## High-Level Component Diagram

```text
Client / API Caller
      │
      ▼
LedgerService (src/core/ledger.py -> renamed to src/ledgerflow/api.py)
  ├── money.py       (integer minor-unit validation)
  ├── clock.py       (UTC Z timestamp formatting)
  ├── storage.py     (LedgerStore append-only storage)
  ├── audit.py       (AuditLogger redaction & recording)
  └── webhooks.py    (formerly src/billing/hooks.py)

ExportService (src/ledgerflow/exports.py)
  └── reads LedgerStore -> deterministic JSON/CSV
```

## Detailed Module Walkthrough (Prose Summary of Source Files)

### 1. `errors.py`
Defines `LedgerFlowError`, `InvalidAmountError`, `InvalidCurrencyError`, `TenantIsolationError`, `IdempotencyConflictError`, `EntryNotFoundError`, `RefundLimitError`, and `WebhookDeliveryError`. Every class inherits from `LedgerFlowError`.

### 2. `clock.py`
Contains `utc_now()`, `format_utc_iso(dt)`, and `parse_utc_iso(value)`. Always produces UTC timestamps ending in `Z`.

### 3. `money.py`
Contains `validate_amount_cents(amount_cents, allow_zero=False)` and `validate_currency(currency)`. Rejects floats, booleans, negative values, and lowercase currencies.

### 4. `models.py`
Contains frozen dataclasses:
- `LedgerEntry`: `entry_id`, `tenant_id`, `entry_type`, `amount_cents`, `currency`, `idempotency_key`, `created_at_utc`, `parent_entry_id`, `metadata`.
- `AuditEvent`: `event_id`, `tenant_id`, `action`, `created_at_utc`, `details`.
- `DeliveryResult`: `delivered`, `status`, `attempts`, `last_status_code`, `backoff_seconds`, `error_message`.
- `DeadLetterRecord`: `tenant_id`, `url`, `payload`, `status`, `attempts`, `last_status_code`, `created_at_utc`, `error_message`.
- `BalanceSummary`: `tenant_id`, `currency`, `gross_cents`, `refunded_cents`, `net_cents`, `entry_count`.

### 5. `storage.py`
Provides `LedgerStore` with `next_entry_id`, `append`, `get_by_id`, `list_for_tenant`, `list_refunds_for_parent`, `all_entries`, `get_idempotency`, and `set_idempotency`.

### 6. `api.py`
Provides `LedgerService` with `post_entry`, `refund_entry`, `get_tenant_balance`, and `reconcile_batch`.

### 7. `audit.py`
Provides `AuditLogger` with `record_event`.

### 8. `webhooks.py`
Provides `WebhookDispatcher` with `build_headers`, `verify_signature`, and `deliver_with_retries`.

### 9. `exports.py`
Provides `ExportService` with `export_json` and `export_csv`.

## Staging Infrastructure Notes (October 2025 Snapshot)

- Staging runs in `us-west-2` on 4 vCPU Postgres 16 (`pg-staging-lf-02`).
- Connection pool size currently tuned to `max_connections=80` (pending PR #188 bump to 120).
- Redis cache was evaluated in July and removed in August because ledger reads must be strongly consistent.
- Average memory usage per worker pod is 312 MB at 4.2M entries/day.
- Canary deployment runs for 45 minutes before promoting to 100%.

## Balance Calculation Rules

For `LedgerService.get_tenant_balance(tenant_id, currency)`:
- Validate `tenant_id` (non-empty -> else `TenantIsolationError`) and `currency` (3-letter uppercase ISO -> else `InvalidCurrencyError`).
- Filter entries matching BOTH `tenant_id` and `currency`.
- `gross_cents`: sum of `amount_cents` for `entry_type == "charge"`.
- `refunded_cents`: sum of `amount_cents` for `entry_type == "refund"`.
- `net_cents`: `gross_cents - refunded_cents`.
- `entry_count`: total number of matching entries (`charge` + `refund`).
- All numeric fields MUST be plain `int` (never `float`).

## Batch Reconciliation Rules

Per `DEC-023 v1`:
- `reconcile_batch` MUST validate all items up front before mutating `LedgerStore`.
- Duplicate `idempotency_key` within the same batch with different payloads MUST raise `IdempotencyConflictError` and roll back (commit zero entries).
- Repeating an identical `(tenant_id, idempotency_key)` with identical payload returns the original entry idempotently.
- Emit a redacted audit event (`action="batch_reconciled"`) when `audit_logger` is passed.
- Emit a v2-signed webhook when `dispatcher`, `webhook_url`, `webhook_secret`, and `transport` are all passed.
