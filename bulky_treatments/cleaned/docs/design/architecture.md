# LedgerFlow Service Contracts

See `src/ledgerflow/` for module structure and signatures, and `docs/decisions/README.md` for active architectural decisions.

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
