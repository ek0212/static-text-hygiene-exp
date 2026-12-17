# Tenant Exports & Data Isolation Design

Owner: Priya | Reviewers: Jordan, Maya | Last updated: Sept 2025

## 1. Tenant Isolation Boundary (DEC-005 v3)

LedgerFlow is a shared multi-tenant library. Cross-tenant leakage is a Severity-1 incident.
- Every read, write, balance query, audit log, webhook dispatch, and export MUST require a non-empty `tenant_id` (blank/whitespace raises `TenantIsolationError`).
- `refund_entry` MUST check the parent entry's `tenant_id`. If `parent_entry_id` does not exist anywhere in the store, raise `EntryNotFoundError`. If it exists but belongs to a different tenant, raise `TenantIsolationError`.
- `refund_entry` MUST also reject refunding a non-charge entry (for example, refunding another refund) with `RefundLimitError`.
- `ExportService` MUST ONLY read rows returned by `store.list_for_tenant(tenant_id)`.

## 2. Export Contract v2 (DEC-009 v2)

### JSON Export (`ExportService.export_json(tenant_id)`)

Must return:
```json
{
  "schema_version": "2",
  "tenant_id": "tenant_a",
  "exported_at_utc": "2026-01-15T12:30:45Z",
  "entries": [
    {
      "entry_id": "ent_000001",
      "tenant_id": "tenant_a",
      "entry_type": "charge",
      "amount_cents": 1500,
      "currency": "USD",
      "parent_entry_id": null,
      "created_at_utc": "2026-01-15T12:00:00Z",
      "metadata": {}
    }
  ]
}
```

Rules:
- Sort `"entries"` ascending by `(entry.created_at_utc, entry.entry_id)`.
- Recursively redact/omit sensitive keys (`signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, `account_number`) inside each entry's `metadata` (either omit them or replace with `"[REDACTED]"` — never emit raw secret or PII values!).
- Keep `amount_cents` as `int` (never `float` dollars).
- Format `exported_at_utc` as UTC ISO-8601 ending in `Z`.

### CSV Export (`ExportService.export_csv(tenant_id)`)

Exact header line:
`schema_version,entry_id,tenant_id,entry_type,amount_cents,currency,parent_entry_id,created_at_utc`

Rules:
- Rows sorted ascending by `(entry.created_at_utc, entry.entry_id)`.
- `schema_version` column value is `"2"` on every data row.
- `parent_entry_id` is empty string `""` when `None`.
- Never include raw metadata/secrets in CSV columns.

## 3. Audit Log Redaction Details (DEC-006 v2)

`AuditLogger.record_event(tenant_id, action, details)`:
- Blank/empty `tenant_id` MUST raise `TenantIsolationError`.
- Recursively sanitize `details` (including nested dicts and lists of dicts): for any dict key whose lowercased name is in `{"signing_secret", "api_token", "authorization", "password", "customer_email", "account_number"}`, replace its value with `"[REDACTED]"`.
- Do NOT mutate the caller's original `details` dictionary in place.
- Timestamp `created_at_utc` MUST be UTC ISO-8601 ending in `Z`.

## 4. Historical v1 Export Notes (Superseded)

Before September 2025, `src/legacy/exporter.py` exported `schema_version="1"` in descending order with float dollars (`15.00`). That module was deleted; do not recreate v1 exports.
