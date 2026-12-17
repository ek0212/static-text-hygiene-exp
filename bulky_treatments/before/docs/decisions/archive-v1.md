# Historical v1/v2 Proposals Archive (DO NOT IMPLEMENT WITHOUT CHECKING ACTIVE DECISIONS)

This file preserves early Q1–Q3 2025 design proposals so auditors can see how LedgerFlow evolved.

## Archive Entry 1: Original v1 Money Representation (May 2025 — Superseded)

In the initial May 2025 prototype (`src/core/ledger.py`), entries stored `amount_dollars: float`:

```python
# Historical v1 sketch — DO NOT USE
entry = {
    "amount_dollars": round(float(amount), 2),
    "currency": currency.lower(),  # v1 normalized to lowercase "usd"
}
```

Why we changed it: floating-point arithmetic produced `0.1 + 0.2 = 0.30000000000000004` during monthly reconciliation. In June we tested `Decimal` strings (`"12.50"`), which caused JSON schema mismatches with mobile clients. Finally `DEC-001 v3` switched everything to integer minor units (`amount_cents: int`) and uppercase 3-letter ISO currency codes.

## Archive Entry 2: Original v1 Refund Mutation Sketch (May 2025 — Superseded)

Our earliest design allowed modifying a charge in place:

```python
# Historical v1 sketch — DO NOT USE
def refund_v1(store, entry_id):
    row = store.get(entry_id)
    row["status"] = "refunded"
    row["amount"] = 0
```

Auditors rejected mutable ledger rows immediately. Even soft-deleting rows broke point-in-time balance reconstruction. `DEC-003 v2` replaced this with append-only compensating entries.

## Archive Entry 3: Original v1 Webhook Signing & Retries (June 2025 — Superseded)

Early partner integrations used a simple SHA1 prefix with 5 linear retries:

```python
# Historical v1 sketch — DO NOT USE
header_name = "X-Signature"
sig = "v1=" + hashlib.sha1((secret + json.dumps(payload)).encode()).hexdigest()
# Retried all non-200 status codes including 400 and 404 up to 5 times with 10s sleep
```

Issues observed in July:
1. SHA1 failed our security audit.
2. Unsorted `json.dumps(payload)` produced different signatures across Python/Node runtimes.
3. Retrying `400 Bad Request` and `404 Not Found` flooded dead partner endpoints.
4. `time.sleep(10)` inside unit tests made CI take 14 minutes.

All four issues were resolved in `DEC-007 v2` and `DEC-008 v2`.

## Archive Entry 4: Original v1 Export Format (June 2025 — Superseded)

The first CSV/JSON export prototype returned:
- `schema_version: "1"`
- Entries ordered **newest-first** (descending by timestamp)
- Raw `metadata` dumped verbatim (including `customer_email` and `signing_secret`)
- Column `amount_dollars` formatted as `f"{cents / 100:.2f}"`

Analytics and security replaced this with deterministic ascending `(created_at_utc, entry_id)` order, `schema_version="2"`, integer `amount_cents`, and secret/PII redaction in `DEC-009 v2`.

## Archive Entry 5: Global Idempotency Key Proposal (July 2025 — Superseded)

In July we stored idempotency keys in a single global dict `self._idempotency[idempotency_key]` without `tenant_id`, and returned the cached entry without comparing payloads.
Two bugs happened in staging:
1. Tenant B accidentally got Tenant A's entry when both used `"order-1001"`.
2. A buggy client retried `"order-1002"` with `$50` instead of `$10` and silently received the `$10` entry instead of an error.

`DEC-004 v2` fixed both by scoping keys per tenant and raising `IdempotencyConflictError` on payload mismatch.

## Archive Entry 6: Error Handling Discussion (August 2025 — Superseded)

Earlier code raised `ValueError` for bad currencies, `KeyError` for missing entries, and `RuntimeError` for refund overages. Callers had to catch 5 different stdlib exceptions. `DEC-010 v2` unified all domain rejections under `LedgerFlowError` subclasses in `ledgerflow.errors`.
