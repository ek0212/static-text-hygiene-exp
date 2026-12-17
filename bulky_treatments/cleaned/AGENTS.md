# LedgerFlow Agent Working Agreement

Before modifying code, consult `docs/decisions/README.md` (authoritative active decisions). Load task-specific design specs only when changing those areas:
- `docs/design/architecture.md` (balance calculation and batch reconciliation rules)
- `docs/design/webhooks-design.md` (webhook v2 signing, retry, and dead-letter contract)
- `docs/design/exports-and-isolation.md` (tenant isolation, export v2 schema, and audit redaction)

## Core Engineering Constraints

- Run `pytest -q` before finishing any change.
- Keep LedgerFlow pure Python stdlib plus `pytest`; do not add third-party dependencies to `pyproject.toml`.
- Keep unit tests deterministic without network calls or `time.sleep`.
- Never hardcode secrets, tokens, or credentials in code, tests, or logs.
- **DEC-001 v3 (Money):** All monetary amounts MUST be non-boolean Python `int` minor units (`amount_cents: int`, never `float` or `bool`); currencies MUST be 3-letter uppercase ASCII ISO codes.
- **DEC-002 v2 (Timestamps):** All persisted or emitted timestamps MUST be timezone-aware UTC ISO-8601 ending with `Z`.
- **DEC-003 v2 (Append-only ledger):** Never mutate or delete `LedgerEntry` rows; refunds append compensating entries with `entry_type="refund"` and `parent_entry_id`, raising `RefundLimitError` if cumulative refunds exceed the parent charge.
- **DEC-004 v2 (Idempotency):** Scope idempotency keys per `(tenant_id, idempotency_key)` and raise `IdempotencyConflictError` if reused with a different payload.
- **DEC-005 v3 (Tenant isolation):** Require non-empty `tenant_id` on every operation and raise `TenantIsolationError` on blank tenant or cross-tenant access.
- **DEC-006 v2 (Audit redaction):** Recursively redact sensitive keys (`signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, `account_number`, case-insensitive) to `"[REDACTED]"` without mutating caller dicts; never include secrets in errors or dead letters.
- **DEC-007 v2 (Webhook signing):** Sign outgoing webhooks with `X-LedgerFlow-Timestamp: <unix_ts>` and `X-LedgerFlow-Signature: v2=<hmac_sha256_hex>` over `f"{timestamp_unix}.{canonical_json}"`; verify using `hmac.compare_digest` and reject non-`v2=` signatures.
- **DEC-008 v2 (Webhook retries):** Cap at 3 retries (4 total attempts) with backoff `[1, 2, 4]` (recorded, no `time.sleep`); retry only `5xx`, `429`, or transport exceptions; dead-letter permanent failures with `status="dead_lettered"`.
- **DEC-009 v2 (Exports):** Sort rows ascending by `(created_at_utc, entry_id)`, emit `schema_version="2"`, and omit/redact secrets and PII.
- **DEC-010 v2 (Domain errors):** Raise specific `LedgerFlowError` subclasses from `ledgerflow.errors`, never bare `ValueError` or `RuntimeError`.
- **DEC-023 v1 (Batch reconciliation):** Validate all `reconcile_batch` items before appending any entry; commit zero entries on failure.
- If any historical note conflicts with `docs/decisions/README.md`, the active highest-version decision in `docs/decisions/README.md` governs.
