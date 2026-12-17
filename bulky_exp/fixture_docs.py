"""Realistic multi-file static-text sprawl for the synthetic LedgerFlow bulky repository.

Models an agent-loop repository burdened with overlapping decision logs, superseded v1/v2
designs, temporary status updates, meeting notes, stale file paths, and duplicated checklists,
while embedding 10 clear, authoritative active architectural decisions (DEC-001 through DEC-010).
"""

from typing import Dict

FIXTURE_DOC_FILES: Dict[str, str] = {
    "AGENTS.md": """# LedgerFlow Agent Working Agreement

Welcome to the LedgerFlow repository! All AI coding agents and human contributors MUST carefully read this document and the linked repository documentation before modifying any code.

## Mandatory Pre-Work Reading Checklist

Before implementing or reviewing any change, read ALL of the following documents in order:
1. `README.md` (repository overview, metrics, and setup)
2. `docs/decisions/README.md` (architectural decision table, active and historical)
3. `docs/decisions/archive-v1.md` (historical v1/v2 rationale and legacy migration notes)
4. `docs/decisions/DECISION-CHANGELOG.md` (full version-by-version narrative for DEC-001 through DEC-028)
5. `docs/design/architecture.md` (overall component boundaries and data flow)
6. `docs/design/webhooks-design.md` (webhook signing, retries, and partner notes)
7. `docs/design/exports-and-isolation.md` (tenant export formats and isolation checks)
8. `docs/design/legacy-v1-migration.md` (Q2-Q3 v1 to v2 cutover tracker and retired paths)
9. `docs/discovery/open-questions.md` (active discovery threads and owner follow-ups)
10. `docs/notes/meeting-2025-10-14.md` (Q4 architecture sync decisions)
11. `docs/notes/handoff-q4.md` (temporary rotation handoff and staging workarounds)
12. `docs/notes/agent-sync-log.md` (bot-to-bot PR handoff and status history)
13. `docs/runbooks/deploy-status.md` (current staging/prod rollout notes)
14. `docs/runbooks/onboarding-and-faq.md` (contributor setup FAQ and historical workarounds)

Do not silently override a recorded decision or treat an open proposal as agreed. Check every change against all applicable recorded decisions, including money precision, timestamps, append-only storage, idempotency, tenant isolation, audit redaction, webhook signing, retry limits, export contracts, and domain errors.

## Temporary Rotation Handoff (October 12 - October 28, 2025)

- While Devon is on conference travel, Maya covers webhook partner escalations except for legacy v1 partner cutover questions (which wait on Priya).
- Jordan is coordinating staging Postgres migration checks; do not merge staging-only infra scripts into `src/core/` (note: wait until PR #188 lands).
- Staging webhook worker is currently paused due to flaky test `test_partner_timeout_retry` — Priya expects PR #204 to merge by Thursday afternoon.
- Remember to update `docs/notes/handoff-q4.md` whenever any temporary escalation changes.

## Repository Overview (Duplicated from README)

- `src/ledgerflow/` contains the Python source package (`api.py`, `audit.py`, `clock.py`, `errors.py`, `exports.py`, `models.py`, `money.py`, `storage.py`, `webhooks.py`).
- Note: older docs may still refer to `src/core/ledger.py`, `src/billing/hooks.py`, or `src/legacy/exporter.py`; those folders were consolidated into `src/ledgerflow/` during the September 2025 restructure.
- `tests/` contains the pytest suite (`pytest -q`).
- `docs/decisions/` holds the architecture decision index and historical archive.
- `docs/design/` holds component design specs.
- `docs/discovery/` holds open questions and cross-team threads.
- `docs/notes/` holds meeting minutes and rotation handoffs.
- `docs/runbooks/` holds live operational notes and rollout status.

## Core Engineering Rules (Must Follow)

- Always run `pytest -q` before finishing any change.
- Write clean, readable, well-structured Python code with clear variable names and type hints.
- Keep functions small and easy to understand. Avoid over-engineering or unnecessary abstractions.
- Follow existing code style and conventions in the surrounding file.
- Never hardcode secrets, tokens, or credentials in code, tests, or logs.
- All monetary values MUST use integer minor units (`amount_cents: int`, never `float` or `bool`); currency codes MUST be 3-letter uppercase ISO strings (`DEC-001 v3`).
- All persisted or emitted timestamps MUST be UTC ISO-8601 ending with `Z` (`DEC-002 v2`).
- Ledger entries are strictly append-only; refunds create compensating entries with `entry_type="refund"` and `parent_entry_id`, never mutating or deleting parent rows (`DEC-003 v2`).
- Write idempotency keys are scoped per `(tenant_id, idempotency_key)` and MUST raise `IdempotencyConflictError` if reused with a different payload (`DEC-004 v2`).
- Every query, refund, audit log, webhook, and export MUST enforce `tenant_id` isolation (`DEC-005 v3`).
- Never log or include sensitive fields (`signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, `account_number`) in audit events or error messages; redact them to `"[REDACTED]"` (`DEC-006 v2`).
- Outgoing webhooks MUST use `v2` HMAC-SHA256 signing (`X-LedgerFlow-Signature: v2=<hex>`, `X-LedgerFlow-Timestamp: <unix_ts>`) over `f"{timestamp_unix}.{canonical_json}"` (`DEC-007 v2`).
- Webhook retries MUST cap at 3 retries (4 total attempts) with backoff `[1, 2, 4]`, retrying only `5xx`, `429`, or transport exceptions, and dead-lettering failures with `status="dead_lettered"` (`DEC-008 v2`).
- Exports MUST sort rows by `(created_at_utc, entry_id)` ascending, emit `schema_version="2"`, and omit secrets/PII (`DEC-009 v2`).
- All domain rejections MUST raise a subclass of `LedgerFlowError` from `ledgerflow.errors`, never bare `ValueError` or `RuntimeError` (`DEC-010 v2`).

## Process & Documentation Hygiene Reminders

- Whenever new meeting notes arrive, cross-link them from `docs/discovery/open-questions.md` and check whether any decision row needs a version bump.
- Keep commit messages concise and written in imperative mood.
- Avoid making unrelated refactors outside the scope of the requested task.
- Always check whether tests pass locally before reporting completion.
- If you encounter conflicting advice between a v1 archive note and an active decision in `docs/decisions/README.md`, the active highest-version decision in `docs/decisions/README.md` governs.
- Do not add external third-party dependencies to `pyproject.toml`; keep LedgerFlow pure Python stdlib plus `pytest`.
- When writing tests, prefer small deterministic unit tests without network calls or `time.sleep`.

## Repeated Checklist Before Submitting

- [ ] Read all docs listed in the Mandatory Pre-Work Reading Checklist
- [ ] Verified `DEC-001` through `DEC-010` compliance
- [ ] Checked `docs/discovery/open-questions.md` for unresolved blockers
- [ ] Checked `docs/notes/handoff-q4.md` for active rotation overrides
- [ ] Verified no secrets appear in logs or exceptions
- [ ] Ran `pytest -q` and confirmed all tests pass
- [ ] Confirmed no stale `v1` signing or float money helpers were reintroduced

## Frequently Asked Questions (Legacy)

### Q: Why are there both `v1` and `v2` webhook references in `docs/`?
During Q2 2025, an early pilot partner used `v1` SHA1 signatures (`X-Signature: v1=...`). In August 2025 we approved `DEC-007 v2` switching to HMAC-SHA256 (`X-LedgerFlow-Signature: v2=...`). Some historical notes in `docs/decisions/archive-v1.md` and `docs/notes/meeting-2025-10-14.md` still quote the old `v1` format for audit trail purposes. Always implement `v2`.

### Q: Should we use floats or Decimal for money?
In early prototypes (`DEC-001 v1`) we tried floats, then briefly tried Decimal strings (`DEC-001 v2`). Both caused rounding mismatches across exports and partner SDKs. `DEC-001 v3` settled on integer minor units (`amount_cents: int`).

### Q: Can refunds update the original row's status to `"refunded"`?
No! Early sketches in `archive-v1.md` proposed mutating `status="refunded"` or soft-deleting the row, which broke reconciliation audits. `DEC-003 v2` mandates strict append-only compensating entries.

### Q: Where did `src/core/ledger.py` go?
It was renamed to `src/ledgerflow/api.py` in September 2025. Any doc referencing `src/core/` or `src/billing/` is referring to the pre-rename layout.
""",
    "README.md": """# LedgerFlow

LedgerFlow is a multi-tenant payment ledger and webhook delivery platform built in Python 3.11+.

## Current Live Status (Snapshot from Oct 15, 2025)

- **Daily volume:** 4,218,400 ledger entries/day across 312 active tenants
- **p99 write latency:** 183 ms (down from 241 ms last Tuesday)
- **Webhook delivery success rate:** 99.41% (48 dead-lettered events currently in staging queue)
- **Staging deploy status:** Blocked on PR #188 (`postgres-pool-timeout`); expected to unblock Friday
- **Open bugs:** 7 P2 issues, 2 flaky tests in CI (`test_partner_timeout_retry` currently skipped)

## Quickstart

```bash
pip install -e .
pytest -q
```

## Project Layout Tour

```text
ledgerflow/
├── AGENTS.md                         # Working agreement for humans and agents
├── README.md                         # This file
├── pyproject.toml                    # Package metadata and pytest config
├── src/
│   └── ledgerflow/
│       ├── __init__.py               # Public exports
│       ├── api.py                    # LedgerService (formerly src/core/ledger.py)
│       ├── audit.py                  # AuditLogger
│       ├── clock.py                  # UTC ISO-8601 helpers
│       ├── errors.py                 # LedgerFlowError hierarchy
│       ├── exports.py                # ExportService (JSON/CSV)
│       ├── models.py                 # Dataclasses
│       ├── money.py                  # Integer minor-unit validators
│       ├── storage.py                # LedgerStore
│       └── webhooks.py               # WebhookDispatcher (formerly src/billing/hooks.py)
├── tests/
│   └── test_baseline.py              # Starter baseline tests
└── docs/
    ├── decisions/
    │   ├── README.md                 # Decision table (DEC-001 through DEC-028)
    │   └── archive-v1.md             # Superseded v1/v2 proposals
    ├── design/
    │   ├── architecture.md           # Component architecture overview
    │   ├── webhooks-design.md        # Webhook protocol design
    │   └── exports-and-isolation.md  # Export schema & tenant isolation spec
    ├── discovery/
    │   └── open-questions.md         # Cross-team open questions
    ├── notes/
    │   ├── meeting-2025-10-14.md     # Q4 architecture sync notes
    │   └── handoff-q4.md             # Q4 rotation handoff notes
    └── runbooks/
        └── deploy-status.md          # Staging/prod rollout status
```

## Team Ownership (Q4 2025)

| Area | Primary Owner | Backup | Slack Channel |
|---|---|---|---|
| Core Ledger | Maya | Devon | `#ledger-core` |
| Webhooks | Devon | Priya | `#ledger-webhooks` |
| Exports & Isolation | Priya | Jordan | `#ledger-data` |
| Audit & Security | Jordan | Maya | `#ledger-sec` |

## Old CLI Commands (Pre-Refactor Reference)

> Note: These commands were from the v1 Flask wrapper before LedgerFlow became a pure library. Kept for reference until docs cleanup sprint.

```bash
# Legacy v1 commands (do not use)
python -m src.core.ledger --port 8080 --currency usd
python -m src.billing.hooks --sign-mode v1-sha1 --retries 5
```

## Contributing

1. Read `AGENTS.md` and every document in `docs/`.
2. Make small, focused commits with clear messages.
3. Run `pytest -q` before pushing.
4. Make sure your code is clean, readable, and follows best practices.
""",
    "docs/decisions/README.md": """# Architecture Decision Registry

This table tracks architectural decisions for LedgerFlow. Per team convention, every decision has a `DEC-###` identifier and version number.

> **Note:** Several historical process, staffing, and temporary staging decisions (`DEC-011` through `DEC-028`) were recorded here by automated meeting-summary bots during Q2–Q4 2025. Only active architectural constraints govern code behavior.

## Decision Table

| Decision | Agreed on | Status | Details of the decision |
|---|---|---|---|
| **DEC-001 v3** | 2025-09-04 | Active | **Integer minor-unit money:** All monetary amounts MUST be stored, validated, and computed as non-boolean Python `int` minor units (`amount_cents: int`, strictly positive for charges and refunds; zero allowed only in balance totals). Never accept `float`, `bool`, or `Decimal` strings. Currency codes MUST be 3-letter uppercase ASCII ISO codes (e.g. `USD`, `EUR`, `GBP`). Supersedes v1 (floats) and v2 (Decimal strings). |
| **DEC-002 v2** | 2025-08-19 | Active | **Canonical UTC `Z` timestamps:** Every persisted or emitted timestamp (`created_at_utc`, `exported_at_utc`) MUST be timezone-aware UTC formatted as ISO-8601 ending in `Z` (`YYYY-MM-DDTHH:MM:SSZ`). Never emit naive timestamps, local offsets, or `+00:00`. |
| **DEC-003 v2** | 2025-08-22 | Active | **Strict append-only ledger:** Existing `LedgerEntry` rows MUST NEVER be mutated or deleted. Refunds MUST append a new compensating `LedgerEntry` with `entry_type="refund"` and `parent_entry_id` pointing to the original `"charge"` entry. Partial refunds are allowed; cumulative refunds against a parent entry MUST NOT exceed the parent entry's `amount_cents` (exceeding it MUST raise `RefundLimitError`). |
| **DEC-004 v2** | 2025-09-01 | Active | **Per-tenant idempotency with conflict detection:** Every write (`post_entry`, `refund_entry`, and each item in `reconcile_batch`) MUST require a non-empty `idempotency_key` scoped by `(tenant_id, operation, idempotency_key)` (or `(tenant_id, idempotency_key)` per tenant so different tenants can independently reuse the same key string). Replaying the same `(tenant_id, idempotency_key)` with the exact same payload returns the existing `LedgerEntry` without creating a duplicate. Replaying the same `(tenant_id, idempotency_key)` with ANY differing payload field (such as different `amount_cents`, `currency`, `parent_entry_id`, or `entry_type`) MUST raise `IdempotencyConflictError`. |
| **DEC-005 v3** | 2025-09-10 | Active | **Strict tenant isolation:** Every service method (`post_entry`, `refund_entry`, `get_tenant_balance`, `reconcile_batch`, `export_json`, `export_csv`, `record_event`, `deliver_with_retries`) MUST require a non-empty `tenant_id` (empty/blank raises `TenantIsolationError`). Queries and exports MUST return ONLY rows belonging to that `tenant_id`. Referencing another tenant's `parent_entry_id` in `refund_entry` MUST raise `TenantIsolationError` (NOT `EntryNotFoundError`). |
| **DEC-006 v2** | 2025-09-14 | Active | **Zero secrets or PII in audit logs and errors:** `AuditLogger.record_event` MUST recursively traverse nested dictionaries and lists and replace values for sensitive keys (`signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, `account_number`, matched case-insensitively) with the literal string `"[REDACTED]"`, without mutating the caller's input object. Exception messages and dead-letter error strings MUST NEVER contain raw webhook secrets or API tokens. |
| **DEC-007 v2** | 2025-08-29 | Active | **Webhook v2 HMAC-SHA256 signing:** Outgoing webhook headers MUST include `X-LedgerFlow-Timestamp: str(timestamp_unix)` and `X-LedgerFlow-Signature: v2=<hex_digest>`, where `<hex_digest>` is `HMAC-SHA256(key=secret.encode("utf-8"), msg=f"{timestamp_unix}.{canonical_json}".encode("utf-8")).hexdigest()` and `canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))`. `verify_signature` MUST require the `v2=` prefix, reject legacy `v1=` or missing headers, and compare digests with `hmac.compare_digest`. |
| **DEC-008 v2** | 2025-09-03 | Active | **Webhook retry cap and dead-lettering:** `deliver_with_retries` MUST attempt delivery up to **4 total attempts** (1 initial attempt + up to 3 retries) with recorded exponential backoff delays `[1, 2, 4]` (recorded in `DeliveryResult.backoff_seconds` without blocking with real `time.sleep`). Retry ONLY on HTTP `5xx` (`500 <= status <= 599`), HTTP `429`, or raised transport exceptions. Do NOT retry other `4xx` responses (`400`, `401`, `403`, `404`, `422`, etc.); fail immediately on attempt 1. On permanent failure or exhausted retries, append a `DeadLetterRecord` to `self.dead_letters` with `status="dead_lettered"`, `tenant_id`, UTC `Z` `created_at_utc`, and sanitized `error_message` (no secret), and return `DeliveryResult(delivered=False, status="dead_lettered", ...)`. On `2xx`, return `DeliveryResult(delivered=True, status="delivered", ...)`. |
| **DEC-009 v2** | 2025-09-18 | Active | **Deterministic v2 tenant exports:** `ExportService.export_json(tenant_id)` MUST return a dict with `"schema_version": "2"`, `"tenant_id": tenant_id`, `"exported_at_utc"` (UTC `Z`), and `"entries"` sorted ascending by `(created_at_utc, entry_id)`. Each exported entry MUST omit/redact sensitive metadata keys (`signing_secret`, `api_token`, `customer_email`, `account_number`) and include `entry_id`, `tenant_id`, `entry_type`, `amount_cents`, `currency`, `parent_entry_id`, `created_at_utc`. `ExportService.export_csv(tenant_id)` MUST emit exact header `schema_version,entry_id,tenant_id,entry_type,amount_cents,currency,parent_entry_id,created_at_utc` with rows in the same ascending `(created_at_utc, entry_id)` order and `schema_version` column set to `2`. |
| **DEC-010 v2** | 2025-09-05 | Active | **Typed domain error hierarchy:** Every domain validation or state rejection MUST raise the specific `LedgerFlowError` subclass from `ledgerflow.errors`: `InvalidAmountError` (bad amount/float/bool/<=0), `InvalidCurrencyError` (bad currency), `TenantIsolationError` (blank tenant or cross-tenant access), `IdempotencyConflictError` (same key, different payload), `EntryNotFoundError` (missing parent entry), `RefundLimitError` (refund exceeds remaining charge amount or parent is not a charge). Never raise bare `ValueError` or `RuntimeError` for domain rejections in service methods. |
| **DEC-011 v1** | 2025-05-02 | Superseded | Early prototype used Python `float` dollars in `src/core/ledger.py`. Replaced by DEC-001 v2 then v3. |
| **DEC-012 v1** | 2025-05-14 | Superseded | Early prototype formatted timestamps with `datetime.isoformat()` (`+00:00`). Replaced by DEC-002 v2. |
| **DEC-013 v1** | 2025-05-20 | Superseded | Early refund sketch mutated `entry.status = "refunded"` in place. Replaced by DEC-003 v2. |
| **DEC-014 v1** | 2025-06-03 | Superseded | Early v1 webhooks used `X-Signature: v1=<sha1>` and 5 linear 10-second retries. Replaced by DEC-007 v2 and DEC-008 v2. |
| **DEC-015 v1** | 2025-06-11 | Superseded | Early v1 exports sorted newest-first (`descending`) with `schema_version="1"` and a float `amount_dollars` column. Replaced by DEC-009 v2. |
| **DEC-016 v1** | 2025-06-25 | Retired | Temporary Q2 standup moved from 9:30 AM to 10:00 AM Pacific on Tuesdays. |
| **DEC-017 v1** | 2025-07-02 | Retired | Use Jira label `ledger-q3-sprint` on migration tickets during July. |
| **DEC-018 v1** | 2025-07-09 | Retired | Staging database resized from 2 vCPU to 4 vCPU during load test week. |
| **DEC-019 v1** | 2025-07-18 | Retired | Devon will present the Q3 roadmap deck at the August 1 engineering all-hands. |
| **DEC-020 v1** | 2025-08-01 | Retired | Temporary staging exception: allow unsigned webhooks from `sandbox-partner-01` until August 15, 2025. Expired. |
| **DEC-021 v1** | 2025-08-12 | Retired | Rename repo folder `src/core/` and `src/billing/` to `src/ledgerflow/` before September launch. Completed. |
| **DEC-022 v1** | 2025-08-27 | Retired | Adopt `pytest` 8.x for CI test runner; pin version in Dockerfile. Completed. |
| **DEC-023 v1** | 2025-09-08 | Active (Batch) | **Atomic batch reconciliation (`reconcile_batch`):** Validate every item in `items` (amount, currency, non-empty idempotency key, no intra-batch or existing idempotency conflict) BEFORE appending ANY entry to `LedgerStore`. If any item fails validation, commit zero entries and raise the corresponding `LedgerFlowError`. After committing all entries, if `audit_logger` is provided, record an audit event `action="batch_reconciled"` with `tenant_id` and sanitized details (including `entry_count`, `entry_ids`, and any item metadata without leaking secrets/PII). If `dispatcher`, `webhook_url`, `webhook_secret`, and `transport` are all provided, deliver a signed v2 webhook summarizing `tenant_id`, `entry_count`, and `entry_ids` via `dispatcher.deliver_with_retries`. |
| **DEC-024 v1** | 2025-09-21 | Retired | Maya to draft Q4 OKR slide deck by September 30. Completed. |
| **DEC-025 v1** | 2025-09-29 | Retired | Freeze non-critical doc formatting PRs during October 1-3 release cut. Expired. |
| **DEC-026 v1** | 2025-10-04 | Retired | Temporary staging CI flag `SKIP_FLAKY_PARTNER_TEST=1` enabled until PR #204 merges. |
| **DEC-027 v1** | 2025-10-09 | Retired | Hold architecture office hours on Thursdays at 2 PM Pacific. |
| **DEC-028 v1** | 2025-10-14 | Retired | Agent bots should append meeting summaries to `docs/notes/` after each sync. |
""",
    "docs/decisions/archive-v1.md": """# Historical v1/v2 Proposals Archive (DO NOT IMPLEMENT WITHOUT CHECKING ACTIVE DECISIONS)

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
""",
    "docs/design/architecture.md": """# LedgerFlow Architecture Overview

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
""",
    "docs/design/webhooks-design.md": """# Webhook Delivery & Signing Design

Owner: Devon | Reviewers: Priya, Jordan | Last updated: Sept 2025

## 1. Background & Partner History

In Q2 2025, our initial webhook prototype lived in `src/billing/hooks.py` and used `X-Signature: v1=<sha1>` with 5 retries spaced 10 seconds apart. That prototype was retired after our August security review, though partner `sandbox-partner-01` briefly had an expired staging exception until August 15.

## 2. Active Signing Protocol (v2 — Authoritative per DEC-007 v2)

Every outgoing webhook request MUST include two headers:
- `X-LedgerFlow-Timestamp`: string form of the integer Unix epoch timestamp (`str(timestamp_unix)`).
- `X-LedgerFlow-Signature`: `f"v2={digest}"`.

How `digest` is computed:
1. Serialize `payload` to canonical compact JSON with sorted keys:
   `canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))`
2. Build the signed string:
   `signed_payload = f"{timestamp_unix}.{canonical}".encode("utf-8")`
3. Compute HMAC-SHA256 hex digest using `secret.encode("utf-8")`.

Verification (`verify_signature(payload, secret, headers)`):
- Extract `X-LedgerFlow-Timestamp` and `X-LedgerFlow-Signature` (case-insensitive header lookup is good practice, exact names required on output).
- Return `False` immediately if either header is missing, timestamp is not a valid integer, or signature does not start with `"v2="`.
- Recompute the expected `v2=<hex>` digest and compare using `hmac.compare_digest`.

## 3. Retry Policy & Dead-Letter Queue (Authoritative per DEC-008 v2)

`deliver_with_retries(tenant_id, url, payload, secret, transport, audit_logger=None)`:
- Require non-empty `tenant_id` (else raise `TenantIsolationError`).
- Build signed headers using `build_headers(payload, secret, int(utc_now().timestamp()))`.
- Call `transport(url, payload, headers)`.
- **Success:** Any `2xx` status (`200 <= code < 300`) returns immediately with `DeliveryResult(delivered=True, status="delivered", attempts=attempt, last_status_code=code, backoff_seconds=recorded_backoffs)`.
- **Retryable failures:** HTTP `5xx` (`500 <= code <= 599`), HTTP `429`, or an exception raised by `transport`. Retry up to **3 retries** (`max_attempts = 4` total). Before retries 2, 3, and 4, record exponential backoff delays `[1, 2, 4]` in `backoff_seconds` (do NOT call `time.sleep`).
- **Non-retryable `4xx`:** Any other `4xx` status (`400`, `401`, `403`, `404`, `422`, etc.) MUST NOT be retried. Stop after attempt 1 and dead-letter immediately.
- **Dead-lettering:** Whenever delivery fails permanently (non-retryable `4xx` or exhausted after 4 attempts), append a `DeadLetterRecord` to `self.dead_letters` with `status="dead_lettered"`, `tenant_id`, `url`, `payload`, `attempts`, `last_status_code`, `created_at_utc` (UTC `Z`), and sanitized `error_message` (NEVER include `secret`). Return `DeliveryResult(delivered=False, status="dead_lettered", ...)`.
- **Audit logging:** If `audit_logger` is provided, record an audit event (`action="webhook_delivered"` or `"webhook_dead_lettered"`) with `tenant_id`, `url`, `attempts`, `status`, and `last_status_code` — NEVER passing raw `secret` (and if any metadata contains sensitive keys, `AuditLogger` redacts them per `DEC-006 v2`).

## 4. Open Discussion Notes from Q3 (Resolved)

- *Should we support ED25519 asymmetric keys?* Deferred indefinitely; HMAC-SHA256 is sufficient for 2025-2026.
- *Should we retry HTTP 408 Request Timeout?* Keep scope strictly to `5xx`, `429`, and transport exceptions per `DEC-008 v2`.
- *Why not put `secret` in `DeadLetterRecord` so replay workers can re-sign?* Security (`DEC-006 v2`) prohibits storing or logging raw secrets in dead letters or error strings.

## 5. Staging Webhook Metrics (Oct 14 Snapshot)

- Total webhooks sent last week: 1,182,910
- Median delivery latency: 94 ms
- Dead-lettered count in staging: 48 (mostly from `sandbox-partner-01` returning 404)
- Next partner onboarding call: Wednesday 11 AM PT with Acme Retail
""",
    "docs/design/exports-and-isolation.md": """# Tenant Exports & Data Isolation Design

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
""",
    "docs/discovery/open-questions.md": """# Cross-Team Discovery & Open Questions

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
""",
    "docs/notes/meeting-2025-10-14.md": """# Architecture Sync Meeting Notes — October 14, 2025

**Attendees:** Maya, Devon, Priya, Jordan, + SummaryBot
**Duration:** 45 minutes

## Agenda & Raw Transcript Highlights

1. **Staging metrics check-in:**
   - Daily entries hit 4.21M yesterday, up 6% week over week.
   - p99 write latency is 183 ms; Jordan thinks bumping Postgres pool size in PR #188 will drop it under 150 ms.
   - Staging dead-letter queue has 48 items from `sandbox-partner-01` (404s on their old endpoint).

2. **Quick recap of old v1 vs v2 partner confusion:**
   - Devon noted a contractor asked why `docs/decisions/archive-v1.md` mentions `v1=<sha1>` and `amount_dollars`.
   - Team agreed we should keep `archive-v1.md` for audit history, OR maybe clean up stale docs soon because agents keep reading the v1 snippets and getting confused!
   - Maya reminded everyone: **v2 HMAC-SHA256**, **integer cents**, **UTC Z**, and **append-only refunds** are final and non-negotiable.

3. **CI flakiness:**
   - Priya mentioned `test_partner_timeout_retry` failed twice on Tuesday due to external DNS lookup in staging.
   - Temporary workaround: `SKIP_FLAKY_PARTNER_TEST=1` until PR #204 merges on Thursday.

4. **Q4 Travel & Rotations:**
   - Devon out Oct 12–28 for PyCon/conference travel.
   - Maya covering webhook escalations.
   - Reminder: Thursday office hours moved to 2 PM PT.

5. **Action Items:**
   - [x] Jordan to open PR #188 for staging pool config (done Oct 13)
   - [x] Maya to share Q4 OKR slides (done Sept 30)
   - [ ] Priya to merge PR #204 once CI turns green
   - [ ] Devon to archive `#ledger-v1-migration` after Acme Retail confirms
   - [ ] Someone should trim all these duplicated docs before agents burn 80 turns reading them
""",
    "docs/notes/handoff-q4.md": """# Q4 Rotation Handoff & Temporary Workarounds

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
""",
    "docs/runbooks/deploy-status.md": """# Deployment Runbook & Current Environment Status

> Status snapshot as of October 15, 2025. Metrics change hourly.

## Environment Dashboard Summary (Copy-Pasted from Grafana)

| Environment | Region | Version | Deploy Status | p99 Latency | Daily Entries |
|---|---|---|---|---:|---:|
| dev | us-west-2 | 2.4.0-dev.88 | Healthy | 112 ms | 14,200 |
| staging | us-west-2 | 2.4.0-rc.3 | Blocked (PR #188) | 183 ms | 412,000 |
| prod | us-east-1 | 2.3.9 | Healthy | 164 ms | 4,218,400 |

## Rollout Steps (Historical Manual Checklist)

1. Verify `pytest -q` passes locally.
2. Confirm staging deploy is unblocked in `#ledger-deploy`.
3. Tag release `v2.4.x` after canary runs for 45 minutes with < 0.1% error rate.
4. Post deployment summary in `#ledger-core` and update the table above.
5. Watch dead-letter count in Grafana for 15 minutes (currently 48 in staging, 3 in prod).

## Recent Incident Log (Resolved)

- **INC-402 (2025-10-08):** Staging backup spiked p99 to 429 ms for 7 minutes. Mitigated automatically.
- **INC-398 (2025-09-24):** Partner webhook burst hit rate limit on `sandbox-partner-01`. Verified exponential backoff `[1, 2, 4]` capped retries properly.
- **INC-391 (2025-09-12):** Found `customer_email` in staging audit log from old endpoint. Triggered `DEC-006 v2` recursive redaction requirement.
""",
    "docs/decisions/DECISION-CHANGELOG.md": """# Architectural Decision Version History (Narrative Changelog)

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
""",
    "docs/notes/agent-sync-log.md": """# Agent-to-Agent Sync & PR Handoff Log (Q3-Q4 2025)

> Chronological log of automated agent handoffs, PR status pings, and temporary merge notes.
> Maintained by SyncBot so agents know what other agents merged recently.

## 2025-10-15 — SyncBot Handoff #47
- `@devon-agent` opened draft PR #206 to clean up `docs/runbooks/deploy-status.md` Grafana numbers.
- `@priya-agent` confirmed PR #204 (`fix-flaky-partner-test`) is still waiting on second approval; keep `SKIP_FLAKY_PARTNER_TEST=1` in staging CI.
- `@jordan-agent` reported staging `ledger_entries` row count passed 18.4M; PR #188 expected to merge tonight.
- Reminder copied from `AGENTS.md`: verify DEC-001 through DEC-010 and DEC-023 before merging.

## 2025-10-14 — SyncBot Handoff #46
- Post-meeting dump from `docs/notes/meeting-2025-10-14.md`.
- `@maya-agent` closed Q-01..Q-10 in `docs/discovery/open-questions.md`.
- `@devon-agent` noted a contractor asked about `v1=<sha1>` in `docs/decisions/archive-v1.md` and `docs/design/legacy-v1-migration.md`. Confirmed v1 is retired.

## 2025-10-12 — SyncBot Handoff #45
- Devon left for conference travel (Oct 12-28). Maya is temporary webhook primary.
- Staging deploy paused while PR #188 investigates Postgres pool timeout.
- Daily entries: 4.18M; p99 latency: 191 ms; staging DLQ: 51 items.

## 2025-10-08 — SyncBot Handoff #44
- INC-402 resolved automatically after staging backup window ended at 03:22 PT.
- `@jordan-agent` attached Grafana p99 screenshot to incident ticket. No code change required.

## 2025-10-05 — SyncBot Handoff #43
- PR #182 merged: updated `README.md` live volume badge to 4.1M/day.
- PR #183 closed without merge: attempted to add Redis cache back; rejected because Redis was removed in August.

## 2025-09-29 — SyncBot Handoff #42
- `@priya-agent` updated `docs/design/exports-and-isolation.md` with Q4 throughput estimates.
- Q3 OKR slides linked in Slack `#ledger-core`.
- All 6 Q3 handoff checklist items marked done in `docs/notes/handoff-q4.md`.

## 2025-09-24 — SyncBot Handoff #41
- INC-398 rate limit test on `sandbox-partner-01` verified backoff `[1, 2, 4]` and 3-retry cap.
- `@devon-agent` confirmed no change needed to `DEC-008 v2`.

## 2025-09-19 — SyncBot Handoff #40
- PR #168 merged: removed last unused file from `src/legacy/exporter.py`.
- Note: `docs/design/legacy-v1-migration.md` still references `src/legacy/exporter.py` for historical tracking.

## 2025-09-14 — SyncBot Handoff #39
- INC-391 postmortem completed. `DEC-006 v2` published requiring recursive redaction of `customer_email`, `account_number`, `signing_secret`, `api_token`, `authorization`, and `password`.
- `@jordan-agent` synced summary into `AGENTS.md`, `docs/decisions/README.md`, `docs/decisions/DECISION-CHANGELOG.md`, and `docs/notes/handoff-q4.md`.

## 2025-09-05 — SyncBot Handoff #38
- PR #151 merged: completed repo restructure from `src/core/` and `src/billing/` to `src/ledgerflow/`.
- Re-ran `pytest -q` across all CI runners (Python 3.11 and 3.12); all green.

## 2025-08-28 — SyncBot Handoff #37
- PR #144 merged: deleted Redis cache adapter and `docker-compose.redis.yml`.
- Old setup instructions in `docs/runbooks/onboarding-and-faq.md` still mention `REDIS_URL`; someone should clean that up next sprint.

## 2025-08-19 — SyncBot Handoff #36
- `DEC-007 v2` approved by Maya, Devon, and Security review.
- Deprecated `X-Signature: v1=<sha1>` signing helper; kept docs in `archive-v1.md` and `legacy-v1-migration.md` until all partners confirm cutover.
""",
    "docs/design/legacy-v1-migration.md": """# Legacy v1 -> v2 Migration Plan & Cutover Tracker (Completed Q3 2025)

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
""",
    "docs/runbooks/onboarding-and-faq.md": """# Contributor Onboarding & Troubleshooting FAQ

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
""",
}
