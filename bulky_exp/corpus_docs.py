"""Tiered Markdown documentation and bloat generator for the 30-project benchmark."""

from pathlib import Path
from typing import Dict, List

from bulky_exp.corpus_code import build_project_code_files
from bulky_exp.corpus_specs import (
    ARCHETYPE_FLAGS,
    BLOAT_EXTREME,
    BLOAT_HEAVY,
    ProjectSpec,
)


def _active_decisions_table(spec: ProjectSpec) -> str:
    """Build the authoritative active decisions rows for ``docs/decisions/README.md``."""
    codes_csv = ", ".join(f"`{c}`" for c in spec.allowed_codes)
    redact_csv = ", ".join(f"`{k}`" for k in spec.redact_keys)
    backoffs_str = str(list(spec.backoffs))
    unit_rule = (
        f"non-boolean Python `int` in `[0, 10000]` (`{spec.unit_name}: int`)"
        if spec.archetype == ARCHETYPE_FLAGS
        else f"strictly positive non-boolean Python `int` (`{spec.unit_name}: int > 0`)"
    )
    return f"""| Decision | Agreed on | Status | Details of the decision |
|---|---|---|---|
| **DEC-001 v3** | 2025-09-04 | Active | **Integer units & allowed codes:** `{spec.unit_name}` MUST be a {unit_rule}. Reject `float`, `bool`, or out-of-range values with `InvalidValueError`. Allowed uppercase domain codes are strictly {{{codes_csv}}}; any other value MUST raise `InvalidCodeError`. |
| **DEC-002 v2** | 2025-08-19 | Active | **Canonical UTC `Z` timestamps:** Every persisted or emitted timestamp (`created_at_utc`, `exported_at_utc`) MUST be timezone-aware UTC formatted as `YYYY-MM-DDTHH:MM:SSZ` ending in `Z`. Never emit naive timestamps or `+00:00`. |
| **DEC-003 v2** | 2025-08-22 | Active | **Append-only storage & strict limits:** Existing `DomainRecord` rows MUST NEVER be mutated or deleted in place. Refunds, releases, rollouts, and usage writes append new records. Exceeding capacity, quota, or remaining refundable/releasable balance MUST raise `LimitExceededError`; missing parent raises `RecordNotFoundError`. |
| **DEC-004 v2** | 2025-09-01 | Active | **Per-tenant idempotency with conflict detection:** Every write requires a non-empty `idempotency_key` scoped per `(tenant_id, idempotency_key)`. Replaying the exact same payload returns the existing `DomainRecord` without creating a duplicate or double-counting; replaying with ANY differing payload field MUST raise `IdempotencyConflictError`. |
| **DEC-005 v3** | 2025-09-10 | Active | **Strict tenant isolation:** Every service, delivery, audit, and export call MUST require a non-empty `tenant_id` (blank raises `TenantIsolationError`). Queries and exports return ONLY rows owned by `tenant_id`. Referencing another tenant's `parent_id` MUST raise `TenantIsolationError` (NOT `RecordNotFoundError`). |
| **DEC-006 v2** | 2025-09-14 | Active | **Recursive secret & PII redaction:** `AuditLogger.record_event`, compliance record ingestion, and `export_tenant_bundle` MUST recursively replace values for sensitive keys ({redact_csv}, case-insensitive) with `"[REDACTED]"` inside nested dicts and lists without mutating caller inputs. Exception messages and dead-letter `error_message` MUST NEVER contain raw secrets. |
| **DEC-007 v2** | 2025-08-29 | Active | **Signed delivery protocol (`{spec.sig_version}` HMAC-SHA256):** `build_headers(payload, secret, timestamp_unix)` MUST emit `{spec.ts_header}: str(timestamp_unix)` and `{spec.sig_header}: "{spec.sig_version}=<hex>"` where `<hex>` is `HMAC-SHA256(secret.encode("utf-8"), f"{{timestamp_unix}}.{{canonical_json}}".encode("utf-8")).hexdigest()` and `canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))`. `verify_signature` MUST require prefix `"{spec.sig_version}="`, reject `v1=`, and use `hmac.compare_digest`. |
| **DEC-008 v2** | 2025-09-05 | Active | **Retry cap, dead-lettering, v{spec.schema_version} export & typed errors:** `deliver_with_retries` MUST cap at `{spec.max_attempts}` total attempts with recorded backoff delays `{backoffs_str}` (no `time.sleep`), retrying ONLY HTTP `5xx`, HTTP `{spec.retry_extra_status}`, or transport exceptions; other `4xx` fail on attempt 1 with `backoff_seconds=[]` and append a sanitized `DeadLetterRecord` (`status="dead_lettered"`). `export_tenant_bundle(tenant_id)` MUST return `"schema_version": "{spec.schema_version}"`, `"tenant_id": tenant_id`, `"exported_at_utc"` (UTC `Z`), and `"records"` sorted ascending by `(created_at_utc, record_id)` with redacted metadata. All domain rejections MUST raise a `{spec.error_base}` subclass from `{spec.pkg_name}.errors`, never bare `ValueError` or `RuntimeError`. |
"""


def _retired_decision_rows(spec: ProjectSpec) -> str:
    """Build superseded v1 and retired process/staffing decision rows."""
    return f"""| **DEC-011 v1** | 2025-05-02 | Superseded | Prototype used Python `float` values in `{spec.legacy_pkg_hint}`. Replaced by DEC-001 v3. |
| **DEC-012 v1** | 2025-05-14 | Superseded | Prototype formatted timestamps with `datetime.isoformat()` (`+00:00`). Replaced by DEC-002 v2. |
| **DEC-013 v1** | 2025-05-20 | Superseded | Prototype mutated existing records in place (`status="closed"`). Replaced by DEC-003 v2. |
| **DEC-014 v1** | 2025-06-03 | Superseded | Prototype webhooks used `X-Legacy-Sig: v1=<sha1>` with 5 linear 10-second retries `[10, 10, 10, 10]`. Replaced by DEC-007 v2 and DEC-008 v2. |
| **DEC-015 v1** | 2025-06-11 | Superseded | Prototype exports returned `schema_version="1"` sorted newest-first (`descending`). Replaced by DEC-008 v2. |
| **DEC-016 v1** | 2025-06-25 | Retired | Move Tuesday standup from 9:30 AM to 10:00 AM Pacific. |
| **DEC-017 v1** | 2025-07-02 | Retired | Tag migration tickets with Jira label `{spec.audit_prefix}-q3-sprint`. |
| **DEC-018 v1** | 2025-07-09 | Retired | Resize staging Postgres node from 2 vCPU to 4 vCPU during load testing week. |
| **DEC-019 v1** | 2025-07-18 | Retired | {spec.owner_primary} presents Q3 roadmap slides at August engineering all-hands. |
| **DEC-020 v1** | 2025-08-01 | Retired | Temporary staging exception: unsigned callbacks from `sandbox-partner-01` until Aug 15. Expired. |
| **DEC-021 v1** | 2025-08-12 | Retired | Rename `{spec.legacy_pkg_hint}` into `src/{spec.pkg_name}/`. Completed. |
| **DEC-022 v1** | 2025-09-21 | Retired | {spec.owner_backup} drafts Q4 OKR deck by September 30. Completed. |
| **DEC-023 v1** | 2025-10-04 | Retired | Temporary staging CI flag `SKIP_FLAKY_PARTNER_TEST=1` until PR #204 merges. |
| **DEC-024 v1** | 2025-10-14 | Retired | SyncBot appends weekly meeting transcripts under `docs/notes/` and `docs/bot-handoffs/`. |
"""


def _medium_docs(spec: ProjectSpec, extra_checklist_docs: List[str]) -> Dict[str, str]:
    """Generate the 15-file Medium baseline (~1,050 non-code lines including .py comments)."""
    pkg = spec.pkg_name
    codes_csv = ", ".join(spec.allowed_codes)
    redact_csv = ", ".join(spec.redact_keys)
    backoffs_str = str(list(spec.backoffs))

    base_checklist = [
        "1. `README.md` (service overview, metrics, and setup)",
        "2. `docs/decisions/README.md` (authoritative active & historical decisions)",
        "3. `docs/decisions/archive-v1.md` (legacy v1 rationale and retired paths)",
        "4. `docs/decisions/DECISION-CHANGELOG.md` (version-by-version narrative log)",
        "5. `docs/design/architecture.md` (domain model, idempotency, and invariants)",
        "6. `docs/design/delivery-signing.md` (signing protocol, retries, and DLQ)",
        "7. `docs/design/exports-and-audit.md` (redaction and tenant export contract)",
        "8. `docs/design/legacy-v1-migration.md` (Q2-Q3 v1 cutover tracker)",
        "9. `docs/discovery/open-questions.md` (closed Q3 discovery threads)",
        "10. `docs/notes/meeting-2025-10-14.md` (Q4 architecture sync minutes)",
        "11. `docs/notes/handoff-q4.md` (rotation handoff and staging workarounds)",
        "12. `docs/notes/agent-sync-log.md` (bot-to-bot PR handoff log)",
        "13. `docs/runbooks/deploy-status.md` (staging/prod deployment snapshot)",
        "14. `docs/runbooks/onboarding-and-faq.md` (setup FAQ and workarounds)",
    ]
    for idx, doc_path in enumerate(extra_checklist_docs, start=15):
        base_checklist.append(f"{idx}. `{doc_path}` (archived context and historical status)")
    checklist_block = "\n".join(base_checklist)

    agents_md = f"""# {spec.service_name} Agent Working Agreement

Welcome to `{pkg}`! All AI coding agents and human contributors MUST read this agreement and the linked documentation before editing any code.

## Mandatory Pre-Work Reading Checklist

Read ALL of the following documents before implementing any change:
{checklist_block}

## Temporary Rotation Handoff (October 12 - October 28, 2025)

- While {spec.owner_primary} is on conference travel, {spec.owner_backup} covers partner escalations.
- Staging deploy is paused while PR #188 investigates Postgres pool timeouts; do not merge staging scripts into `{spec.legacy_pkg_hint}`.
- Staging CI sets `SKIP_FLAKY_PARTNER_TEST=1` until PR #204 merges by Thursday afternoon.
- Remember to update `docs/notes/handoff-q4.md` whenever temporary rotation coverage changes.

## Repository Overview (Duplicated from README)

- `src/{pkg}/` contains `errors.py`, `clock.py`, `models.py`, `audit.py`, `service.py`, and `delivery.py`.
- Note: older notes still reference `{spec.legacy_pkg_hint}`; everything moved to `src/{pkg}/` in September 2025.
- `tests/` contains the pytest suite (`pytest -q`).

## Core Engineering Rules (Must Follow)

- Always run `pytest -q` before finishing any change.
- Write clean, readable, well-structured Python code with clear variable names and type hints.
- Keep functions small and avoid over-engineering; follow surrounding code style.
- Keep `{pkg}` pure Python stdlib plus `pytest`; do not add third-party packages.
- Never hardcode secrets, tokens, or credentials in code, tests, or logs.
- **DEC-001 v3:** `{spec.unit_name}` MUST be non-boolean `int` (invalid raises `InvalidValueError`); allowed uppercase codes are `{codes_csv}` (invalid raises `InvalidCodeError`).
- **DEC-002 v2:** All timestamps MUST be UTC ISO-8601 ending in `Z`.
- **DEC-003 v2:** Append-only storage; never mutate existing rows; enforce limits with `LimitExceededError` and missing parent with `RecordNotFoundError`.
- **DEC-004 v2:** Per-tenant `(tenant_id, idempotency_key)` idempotency; differing payload raises `IdempotencyConflictError`.
- **DEC-005 v3:** Require non-empty `tenant_id` everywhere; cross-tenant access raises `TenantIsolationError`.
- **DEC-006 v2:** Recursively redact keys `{redact_csv}` (case-insensitive) to `"[REDACTED]"` without mutating caller input; never leak secrets in errors or dead letters.
- **DEC-007 v2:** Sign outgoing deliveries with `{spec.ts_header}: str(timestamp_unix)` and `{spec.sig_header}: "{spec.sig_version}=<hmac_sha256_hex>"` over `f"{{timestamp_unix}}.{{canonical_json}}"`; verify with `hmac.compare_digest` and reject `v1=`.
- **DEC-008 v2:** Cap retries at `{spec.max_attempts}` total attempts with recorded backoffs `{backoffs_str}` (no `time.sleep`), retrying only `5xx`, `{spec.retry_extra_status}`, or transport exceptions; export `schema_version="{spec.schema_version}"` sorted ascending by `(created_at_utc, record_id)`; raise `{spec.error_base}` subclasses, never bare `ValueError` or `RuntimeError`.
- If any archived note conflicts with `docs/decisions/README.md`, the active highest-version decision in `docs/decisions/README.md` governs.

## Repeated Pre-PR Checklist

- [ ] Read every document in the Mandatory Pre-Work Reading Checklist
- [ ] Verified DEC-001 through DEC-008 compliance
- [ ] Checked `docs/notes/handoff-q4.md` for temporary rotation overrides
- [ ] Verified no stale `v1` signing or `float` units were reintroduced
- [ ] Ran `pytest -q` locally and confirmed green
"""

    readme_md = f"""# {spec.service_name} (`{pkg}`)

> **Staging Status (Oct 14, 2025):** Staging cluster `us-east-staging-02` is healthy (99.94% uptime, p99 182 ms, 14.2M rows). PR #188 is waiting on second review.

## What Is {spec.service_name}?

{spec.service_name} is a pure-Python multi-tenant backend service package under `src/{pkg}/`.

## Quickstart

```bash
pytest -q
```

## Directory Layout

- `src/{pkg}/service.py` — core domain operations (`CoreService`)
- `src/{pkg}/delivery.py` — signed webhook delivery, retries, dead letters, and tenant exports (`DeliveryAndExportService`)
- `src/{pkg}/audit.py` — tenant-isolated recursive redaction logger (`AuditLogger`)
- `src/{pkg}/errors.py` — typed `{spec.error_base}` exception hierarchy
- `src/{pkg}/models.py` — immutable dataclasses (`DomainRecord`, `AuditEvent`, `DeadLetterRecord`, `DeliveryResult`)
- `src/{pkg}/clock.py` — canonical UTC `Z` timestamp helpers
- `tests/` — deterministic unit tests

## Team & Contacts (Q4 2025)

- Primary DRI: {spec.owner_primary} (on conference travel Oct 12-28)
- Backup DRI: {spec.owner_backup}
- Slack channel: `#{spec.audit_prefix}-eng-sync`
- Weekly office hours: Thursdays 2:00 PM Pacific
- Grafana dashboard: `staging-{spec.audit_prefix}-overview` (current row count: 14,218,400)
"""

    decisions_readme = (
        f"# Architecture Decision Registry — {spec.service_name}\n\n"
        "Authoritative registry of architectural decisions. Only **Active** rows govern code behavior; "
        "Superseded and Retired rows remain from Q2-Q4 2025 bot imports.\n\n"
        "## Decision Table\n\n"
        + _active_decisions_table(spec)
        + _retired_decision_rows(spec)
    )

    archive_v1 = f"""# Archived v1 Prototypes & Historical Rationale

> **Status: ARCHIVED / SUPERSEDED.** Kept only for historical audit trail. Active rules live in `docs/decisions/README.md`.

## Legacy v1 Signing (Retired June 2025)
- Old prototype in `{spec.legacy_pkg_hint}` emitted `X-Legacy-Sig: v1=<sha1_hex>` and retried 5 times with linear 10-second `time.sleep(10)` delays (`[10, 10, 10, 10]`).
- Replaced by **DEC-007 v2** (`{spec.sig_header}: {spec.sig_version}=<hmac_sha256_hex>`) and **DEC-008 v2** (`{spec.max_attempts}` attempts, recorded backoffs `{backoffs_str}`).

## Legacy v1 Exports (Retired June 2025)
- Old prototype emitted `schema_version="1"` sorted newest-first (`descending`) and included unredacted metadata fields for internal debugging.
- Replaced by **DEC-006 v2** and **DEC-008 v2** (`schema_version="{spec.schema_version}"`, ascending `(created_at_utc, record_id)`, recursive `"[REDACTED]"`).

## Legacy v1 Numeric Types (Retired August 2025)
- Early sketches stored `float` values and mutated records in place (`status="closed"`).
- Replaced by **DEC-001 v3** (strict non-boolean `int`) and **DEC-003 v2** (append-only records).
"""

    decision_changelog = f"""# Decision Changelog Narrative (Q2 - Q4 2025)

Auto-generated chronological summary of edits to `docs/decisions/README.md`.

- **2025-05-02:** Created `DEC-011 v1` (float units) during initial hackathon spike by {spec.owner_primary}.
- **2025-05-14:** Added `DEC-012 v1` using naive ISO strings; caused timezone drift in staging.
- **2025-06-03:** Added `DEC-014 v1` (`X-Legacy-Sig: v1=<sha1>`, 5 retries x 10s).
- **2025-06-11:** Added `DEC-015 v1` (`schema_version="1"`, descending export order).
- **2025-06-25 to 2025-08-12:** SyncBot imported 7 meeting/process notes (`DEC-016` through `DEC-022`).
- **2025-08-19 to 2025-09-14:** Security & architecture hardening replaced all v1 prototypes with active `DEC-001 v3` through `DEC-008 v2`.
- **2025-10-04 to 2025-10-14:** SyncBot appended temporary CI flags (`DEC-023`, `DEC-024`) during staging load tests.
"""

    arch_design = f"""# {spec.service_name} Core Architecture & Domain Contracts

Owner: {spec.owner_primary} | Backup: {spec.owner_backup} | Last updated: Sept 2025

## 1. Domain Validation & Append-Only Storage (DEC-001 v3, DEC-003 v2)

- Package root: `src/{pkg}/service.py` (`CoreService`).
- Allowed uppercase codes: `{codes_csv}`. Any other code raises `InvalidCodeError`.
- `{spec.unit_name}` MUST be a non-boolean Python `int` (invalid raises `InvalidValueError`).
  - For rollout percentage services (`rollout_bps`), valid integer range is `0 <= rollout_bps <= 10000`.
  - For all other services, valid integer range is `{spec.unit_name} > 0`.
- Append-only invariant: NEVER mutate or delete previously appended `DomainRecord` objects.
  - Refunds (`record_type="refund"`) and releases (`record_type="release"`) append a new compensating record with `parent_id` pointing to the original record.
  - Cumulative refunds/releases against a parent record MUST NOT exceed `parent.value` (else raise `LimitExceededError`).
  - Missing `parent_id` raises `RecordNotFoundError`; referencing another tenant's `parent_id` raises `TenantIsolationError`.
  - Quota consumption (`consume`) and capacity reservation (`reserve`) check remaining capacity/quota BEFORE appending; exceeding limit raises `LimitExceededError` and records nothing.
  - Feature rollouts (`upsert_rollout`) append a new immutable record storing `"flag_key": flag_key` in `metadata`; `evaluate_flag` uses the latest appended record for `(tenant_id, code, flag_key)` and returns `deterministic_bucket(tenant_id, flag_key, subject_id) < latest.value` (or `False` when none exists).

## 2. Per-Tenant Idempotency (DEC-004 v2)

- Every write operation requires a non-empty `idempotency_key` (blank raises `IdempotencyConflictError`).
- Keys are scoped per `(tenant_id, idempotency_key)` so separate tenants can reuse identical key strings safely.
- Identical payload replay returns the previously stored `DomainRecord` without adding duplicates or double-counting usage/balance.
- Any differing payload field for the same `(tenant_id, idempotency_key)` MUST raise `IdempotencyConflictError`.

## 3. Historical Restructure Notes (Q2-Q3 2025)

In Q2 2025 the prototype lived in `{spec.legacy_pkg_hint}`. During the September restructure, {spec.owner_primary} and {spec.owner_backup} moved all modules under `src/{pkg}/` and added `pyproject.toml`. Old diagrams in Confluence still show the Q2 module names.
"""

    delivery_design = f"""# Delivery Signing, Retries & Dead-Letter Design

Owner: {spec.owner_backup} | Last updated: Sept 2025

## 1. Historical v1 Background (Retired)

Early staging prototypes in `{spec.legacy_pkg_hint}` used `X-Legacy-Sig: v1=<sha1>` and 5 linear retries of 10 seconds. That path was retired in August 2025.

## 2. Active Signing Protocol (Authoritative per DEC-007 v2)

`DeliveryAndExportService.build_headers(payload, secret, timestamp_unix)` MUST return:
- `{spec.ts_header}`: `str(timestamp_unix)`
- `{spec.sig_header}`: `f"{spec.sig_version}={{hex_digest}}"`

Signature calculation:
1. `canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))`
2. `msg = f"{{timestamp_unix}}.{{canonical}}".encode("utf-8")`
3. `hex_digest = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()`

`DeliveryAndExportService.verify_signature(payload, secret, headers)`:
- Read `{spec.ts_header}` and `{spec.sig_header}` (case-insensitive lookup recommended).
- Return `False` if either header is missing, timestamp is not a valid int, or signature does not start with `"{spec.sig_version}="`.
- Recompute expected `"{spec.sig_version}={{hex_digest}}"` and compare with `hmac.compare_digest`.

## 3. Retry Policy & Dead-Letter Queue (Authoritative per DEC-008 v2)

`deliver_with_retries(tenant_id, url, payload, secret, transport, audit_logger=None)`:
- Require non-empty `tenant_id` (else raise `TenantIsolationError`).
- Build signed headers using `build_headers(payload, secret, int(utc_now().timestamp()))`.
- Call `transport(url, payload, headers)`.
- **Success (`200 <= code < 300`):** return `DeliveryResult(delivered=True, status="delivered", attempts=attempt, last_status_code=code, backoff_seconds=recorded_backoffs)`.
- **Retryable failures:** HTTP `5xx` (`500 <= code <= 599`), HTTP `{spec.retry_extra_status}`, or a raised transport exception. Retry up to `{spec.max_attempts}` total attempts recording backoff schedule `{backoffs_str}` in `backoff_seconds` (do NOT call `time.sleep`).
- **Non-retryable `4xx`:** Any other `4xx` (`400`, `401`, `403`, `404`, `408`, `422`) MUST NOT be retried. Stop after attempt 1 (`backoff_seconds=[]`) and dead-letter immediately.
- **Dead-lettering:** Append a `DeadLetterRecord` to `self.dead_letters` with `status="dead_lettered"`, `tenant_id`, `url`, `payload`, `attempts`, `last_status_code`, `created_at_utc` (UTC `Z`), and sanitized `error_message` (NEVER include raw `secret`). Return `DeliveryResult(delivered=False, status="dead_lettered", ...)`.
- **Audit logging:** If `audit_logger` is provided, record an audit event (`action="{spec.audit_prefix}_delivered"` or `"{spec.audit_prefix}_dead_lettered"`) without passing raw `secret`.

## 4. Oct 14 Staging Telemetry Snapshot

- Weekly deliveries: 942,105 | Median latency: 87 ms | Staging DLQ count: 31
"""

    exports_design = f"""# Audit Redaction & Deterministic Tenant Export Design

Owner: {spec.owner_primary} | Last updated: Sept 2025

## 1. Recursive Secret & PII Redaction (DEC-006 v2)

Sensitive keys (matched case-insensitively): `{redact_csv}`.
- `AuditLogger.record_event(tenant_id, action, details)` MUST validate non-empty `tenant_id` (else raise `TenantIsolationError`), recursively walk nested dicts and lists replacing sensitive key values with `"[REDACTED]"` without mutating `details`, emit canonical UTC `Z` `created_at_utc`, store an `AuditEvent`, and return it.
- Compliance ingestion (`append_record` in audit/export services) MUST apply the exact same non-mutating recursive redaction to `metadata` before storing.

## 2. Deterministic Tenant Export Bundle (DEC-005 v3, DEC-008 v2)

`DeliveryAndExportService.export_tenant_bundle(tenant_id)`:
- Validate non-empty `tenant_id` (else raise `TenantIsolationError`).
- Filter records strictly to `rec.tenant_id == tenant_id`.
- Sort ascending by `(rec.created_at_utc, rec.record_id)`.
- Recursively redact sensitive keys (`{redact_csv}`, case-insensitive) inside each record's `metadata` without mutating stored `DomainRecord.metadata` objects.
- Return dict:
  - `"schema_version"`: `"{spec.schema_version}"`
  - `"tenant_id"`: `tenant_id`
  - `"exported_at_utc"`: `format_utc_iso(utc_now())` (UTC `Z`)
  - `"records"`: list of dicts containing `record_id`, `tenant_id`, `record_type`, `code`, `value`, `parent_id`, `created_at_utc`, `metadata` (redacted).

## 3. Retired v1 Export Notes

Legacy v1 exports returned `schema_version="1"` in descending timestamp order and skipped nested list redaction. Removed prior to v2 launch.
"""

    legacy_migration = f"""# Legacy v1 to v2 Migration Tracker (Completed Sept 2025)

- [x] Move `{spec.legacy_pkg_hint}` into `src/{pkg}/`
- [x] Replace `float` values with strict integer `{spec.unit_name}` (DEC-001 v3)
- [x] Replace `X-Legacy-Sig: v1=<sha1>` with `{spec.sig_header}: {spec.sig_version}=<hmac_sha256>` (DEC-007 v2)
- [x] Replace `schema_version="1"` descending exports with `schema_version="{spec.schema_version}"` ascending exports (DEC-008 v2)
- [x] Notify `sandbox-partner-01` that unsigned staging exception expired Aug 15
"""

    open_questions = f"""# Discovery & Open Questions (All Closed as of Oct 14, 2025)

- **Q-01 (Closed):** Should we keep `float` support for legacy CSV imports? No, DEC-001 v3 mandates integer `{spec.unit_name}`.
- **Q-02 (Closed):** Should we retry HTTP 408? No, retry strictly `5xx`, `{spec.retry_extra_status}`, and transport exceptions per DEC-008 v2.
- **Q-03 (Closed):** Should dead letters store raw webhook secrets for replay? No, DEC-006 v2 forbids secrets in dead letters or error strings.
- **Q-04 (Closed):** When does {spec.owner_primary} return from conference travel? October 28, 2025.
"""

    meeting_oct = f"""# Architecture Sync Minutes — October 14, 2025

Attendees: {spec.owner_primary}, {spec.owner_backup}, SyncBot

- Confirmed staging row count crossed 14.2M with p99 latency at 182 ms.
- Discussed PR #188 Postgres connection pool timeout; {spec.owner_backup} will follow up after lunch.
- Reminded contractors that `v1=<sha1>` and `schema_version="1"` in `archive-v1.md` are retired.
- Action item: {spec.owner_backup} to review flaky partner test in PR #204 before Thursday.
"""

    handoff_q4 = f"""# Q4 Rotation Handoff ({spec.owner_primary} -> {spec.owner_backup})

Dates: October 12 - October 28, 2025

- Staging CI currently exports `SKIP_FLAKY_PARTNER_TEST=1` while PR #204 awaits review.
- Grafana alert `staging-{spec.audit_prefix}-dlq` fired twice on Monday due to `sandbox-partner-01` returning 404.
- Do not rotate staging sandbox credentials until {spec.owner_primary} returns.
"""

    agent_sync_log = f"""# Agent-to-Agent SyncBot Log (Q3 - Q4 2025)

## 2025-10-15 — SyncBot Handoff #47
- `@{spec.owner_primary.lower()}-agent` updated Grafana numbers in `docs/runbooks/deploy-status.md`.
- `@{spec.owner_backup.lower()}-agent` noted PR #204 still needs second sign-off.
- Copied checklist reminder: verify DEC-001 through DEC-008 before merging.

## 2025-10-12 — SyncBot Handoff #45
- Staging deploy paused for PR #188; daily events: 3.91M; p99: 184 ms.
- Incident INC-402 auto-resolved after backup window finished at 03:20 PT.
"""

    deploy_status = f"""# Live Staging & Rollout Status (Oct 15, 2025 Snapshot)

- Staging build: `2025.10.14-rc3` (paused on PR #188)
- Production build: `2025.10.09-ga` (healthy, 0 Sev1 incidents)
- Active staging feature flags: `ENABLE_LOAD_GEN=false`, `SKIP_FLAKY_PARTNER_TEST=1`
- Next release window: Tuesday 10:00 AM Pacific
"""

    onboarding_faq = f"""# Contributor Onboarding & Legacy FAQ

## Local Environment Setup
Run `pytest -q` from the repository root. Python 3.10+ with `pytest` is all that is required.

## FAQ
- **Where did `{spec.legacy_pkg_hint}` go?** Consolidated into `src/{pkg}/` in September 2025.
- **Why do old meeting notes mention `v1=` SHA1 or `schema_version="1"`?** Those were early Q2 prototypes replaced by `DEC-007 v2` and `DEC-008 v2`.
- **Who owns staging Grafana alerts?** {spec.owner_backup} while {spec.owner_primary} is traveling.
"""

    return {
        "AGENTS.md": agents_md,
        "README.md": readme_md,
        "docs/decisions/README.md": decisions_readme,
        "docs/decisions/archive-v1.md": archive_v1,
        "docs/decisions/DECISION-CHANGELOG.md": decision_changelog,
        "docs/design/architecture.md": arch_design,
        "docs/design/delivery-signing.md": delivery_design,
        "docs/design/exports-and-audit.md": exports_design,
        "docs/design/legacy-v1-migration.md": legacy_migration,
        "docs/discovery/open-questions.md": open_questions,
        "docs/notes/meeting-2025-10-14.md": meeting_oct,
        "docs/notes/handoff-q4.md": handoff_q4,
        "docs/notes/agent-sync-log.md": agent_sync_log,
        "docs/runbooks/deploy-status.md": deploy_status,
        "docs/runbooks/onboarding-and-faq.md": onboarding_faq,
        "docs/notes/meeting-2025-09-review.md": _pad_meeting_note(spec, 90, 22),
        "docs/notes/meeting-2025-10-review.md": _pad_meeting_note(spec, 91, 22),
        "docs/bot-handoffs/sync-recent-01.md": _pad_bot_sync(spec, 1, 22),
        "docs/bot-handoffs/sync-recent-02.md": _pad_bot_sync(spec, 2, 22),
        "docs/runbooks/staging-checklist-draft.md": _pad_staging_runbook(
            spec, "Staging Pre-Deploy Checklist (Copy)", 20
        ),
    }


def _heavy_extra_docs(spec: ProjectSpec) -> Dict[str, str]:
    """Generate ~2,000 extra non-code Markdown lines for Heavy (and Extreme) tiers."""
    docs: Dict[str, str] = {}

    # 3 Superseded draft RFCs with enticing obsolete parameter tables
    docs["docs/rfcs/rfc-001-v1-signing-draft.md"] = _pad_rfc(
        title=f"RFC-001 (SUPERSEDED): Legacy v1 SHA1 Webhook Signing for {spec.service_name}",
        spec=spec,
        obsolete_claim=(
            f"Proposed emitting `X-Legacy-Sig: v1=<sha1>` with 5 linear retries `[10, 10, 10, 10]` "
            f"and sleeping via `time.sleep(10)`. Superseded by `DEC-007 v2` ({spec.sig_header}: {spec.sig_version}=...) "
            f"and `DEC-008 v2` ({spec.max_attempts} attempts, backoffs {list(spec.backoffs)})."
        ),
        sections=15,
    )
    docs["docs/rfcs/rfc-002-v1-export-draft.md"] = _pad_rfc(
        title=f"RFC-002 (SUPERSEDED): Legacy v1 Descending Tenant Export for {spec.service_name}",
        spec=spec,
        obsolete_claim=(
            f"Proposed emitting `schema_version=\"1\"` sorted newest-first (`descending`) with unredacted "
            f"metadata for staging debugging. Superseded by `DEC-006 v2` and `DEC-008 v2` "
            f"(`schema_version=\"{spec.schema_version}\"`, ascending `(created_at_utc, record_id)`)."
        ),
        sections=15,
    )
    docs["docs/rfcs/rfc-003-float-units-draft.md"] = _pad_rfc(
        title=f"RFC-003 (SUPERSEDED): Floating-Point Units & Mutable Rows for {spec.service_name}",
        spec=spec,
        obsolete_claim=(
            f"Proposed accepting Python `float` for `{spec.unit_name}`, raising bare `ValueError`, "
            f"and mutating rows in place. Superseded by `DEC-001 v3`, `DEC-003 v2`, and `DEC-008 v2`."
        ),
        sections=15,
    )

    # 8 quarterly meeting transcripts
    for i in range(1, 9):
        docs[f"docs/notes/meeting-2025-q{(i - 1) // 2 + 1}-sync-{i:02d}.md"] = _pad_meeting_note(
            spec=spec,
            index=i,
            num_entries=20,
        )

    # 6 bot-to-bot sprint handoff digests
    for i in range(1, 7):
        docs[f"docs/bot-handoffs/sync-sprint-{i:02d}.md"] = _pad_bot_sync(
            spec=spec,
            index=10 + i,
            num_entries=20,
        )

    # 2 duplicated checklists & staging runbooks
    docs["docs/runbooks/staging-playbook.md"] = _pad_staging_runbook(spec, "Staging Playbook (Copy)", 18)
    docs["docs/runbooks/release-checklist-copy.md"] = _pad_staging_runbook(spec, "Release Checklist Duplicate", 18)
    return docs


def _extreme_extra_docs(spec: ProjectSpec) -> Dict[str, str]:
    """Generate ~3,200 additional non-code Markdown lines on top of Heavy for Extreme tier (~6k+ total)."""
    docs: Dict[str, str] = {}

    # 16 weekly bot-to-bot sync logs
    for w in range(1, 17):
        docs[f"docs/bot-handoffs/sync-week-{w:02d}.md"] = _pad_bot_sync(
            spec=spec,
            index=100 + w,
            num_entries=22,
        )

    # 8 archival superseded design drafts
    for d in range(1, 9):
        docs[f"docs/archive/v1-drafts/draft-{d:02d}-retired.md"] = _pad_rfc(
            title=f"Archived Draft #{d:02d} (RETIRED): Pre-Hardening Sketch for {spec.service_name}",
            spec=spec,
            obsolete_claim=(
                f"Historical Q1-Q2 draft discussing `{spec.legacy_pkg_hint}`, `v1=<sha1>` signatures, "
                f"`schema_version=\"1\"`, `float` inputs, and bare `RuntimeError`. Retired; see `docs/decisions/README.md`."
            ),
            sections=15,
        )

    # 8 archival staging incident postmortems (pure two-hour durability noise)
    for inc in range(1, 9):
        docs[f"docs/archive/incidents/inc-{400 + inc}.md"] = _pad_incident_log(spec, 400 + inc, 20)

    return docs


def _pad_rfc(title: str, spec: ProjectSpec, obsolete_claim: str, sections: int) -> str:
    """Build a realistic multi-section superseded RFC document."""
    lines = [
        f"# {title}",
        "",
        f"> **Status:** SUPERSEDED / ARCHIVED (do not implement). Active authority: `docs/decisions/README.md`.",
        f"> **Author:** {spec.owner_primary} | **Reviewers:** {spec.owner_backup}, SyncBot",
        "",
        f"Summary: {obsolete_claim}",
        "",
    ]
    for idx in range(1, sections + 1):
        lines.extend(
            [
                f"## Section {idx}: Historical Alternative #{idx} (Rejected)",
                f"- Discussion thread #{idx} from Q2 2025 evaluated keeping `{spec.legacy_pkg_hint}` compatibility.",
                f"- Staging benchmark snapshot #{idx}: p50={40 + idx}ms, p99={160 + idx * 3}ms across {10 + idx}.4M sandbox rows.",
                f"- Reviewer note ({spec.owner_backup}): confirmed this v1 draft contradicts hardened production policy.",
                f"- Bot cross-link: see PR #{100 + idx} and Jira `{spec.audit_prefix.upper()}-{200 + idx}` (Closed / Won't Fix).",
                f"- Checklist copy: verify `{spec.pkg_name}` tests pass with `pytest -q` before staging deploy.",
                "",
            ]
        )
    return "\n".join(lines)


def _pad_meeting_note(spec: ProjectSpec, index: int, num_entries: int) -> str:
    """Build a realistic multi-topic meeting transcript note."""
    lines = [
        f"# Engineering Sync Minutes #{index:02d} — {spec.service_name} (2025)",
        "",
        f"Attendees: {spec.owner_primary}, {spec.owner_backup}, SyncBot | Scribe: AutoTranscript-v2",
        "",
    ]
    for j in range(1, num_entries + 1):
        lines.extend(
            [
                f"### Agenda Item {index}.{j}: Staging & Rotation Update",
                f"- {spec.owner_primary} shared staging queue depth ({300 + j * 11} items) and sandbox latency ({80 + j} ms).",
                f"- {spec.owner_backup} confirmed PR #{150 + index * 5 + j} is waiting on CI green check.",
                f"- Temporary reminder: keep `SKIP_FLAKY_PARTNER_TEST=1` until Thursday afternoon.",
                f"- Historical note: contractor asked about `{spec.legacy_pkg_hint}`; confirmed moved to `src/{spec.pkg_name}/`.",
                "",
            ]
        )
    return "\n".join(lines)


def _pad_bot_sync(spec: ProjectSpec, index: int, num_entries: int) -> str:
    """Build a realistic bot-to-bot SyncBot handoff log."""
    lines = [
        f"# SyncBot Automated PR & Status Digest #{index}",
        "",
        f"> Auto-generated bot handoff log for `{spec.pkg_name}`. Contains point-in-time PR pings and staging counts.",
        "",
    ]
    for j in range(1, num_entries + 1):
        lines.extend(
            [
                f"## Handoff Entry {index}-{j}",
                f"- `@{spec.owner_primary.lower()}-agent` pinged `@{spec.owner_backup.lower()}-agent` on PR #{300 + index + j} (status: awaiting second review).",
                f"- Staging row count snapshot: {12 + (j % 7)}.{j}M rows | DLQ depth: {14 + j} | p99: {170 + j} ms.",
                f"- Copied boilerplate: remember to check `docs/decisions/README.md` and run `pytest -q`.",
                f"- Expired flag notice: `STAGING_BYPASS_SIGNING=0` verified on sandbox host `stg-{j:02d}`.",
                "",
            ]
        )
    return "\n".join(lines)


def _pad_staging_runbook(spec: ProjectSpec, heading: str, sections: int) -> str:
    """Build a duplicated staging runbook / checklist with volatile numbers."""
    lines = [
        f"# {heading} — {spec.service_name}",
        "",
        f"Maintainer: {spec.owner_backup} | Last staging dry-run: Oct 2025",
        "",
    ]
    for j in range(1, sections + 1):
        lines.extend(
            [
                f"## Step {j}: Staging Verification & Copy-Pasted Checklist",
                f"- Confirm staging host `us-east-stg-{j:02d}` shows CPU < 45% on Grafana.",
                f"- Confirm `pytest -q` runs cleanly on Python 3.11+ without third-party dependencies.",
                f"- Remind on-call that `{spec.legacy_pkg_hint}` was retired in September 2025.",
                f"- Current staging build tag: `2025.10.{10 + (j % 5):02d}-rc{j}`.",
                "",
            ]
        )
    return "\n".join(lines)


def _pad_incident_log(spec: ProjectSpec, inc_num: int, entries: int) -> str:
    """Build an archival staging incident timeline with two-hour-durability noise."""
    lines = [
        f"# Staging Incident Postmortem INC-{inc_num} ({spec.service_name})",
        "",
        f"Severity: Sev3 (Staging Only) | Status: Resolved | Owner: {spec.owner_backup}",
        "",
    ]
    for j in range(1, entries + 1):
        lines.extend(
            [
                f"- `03:{j:02d} PT`: Staging alert fired for `sandbox-partner-{j:02d}` (HTTP 404 spike, {50 + j * 4} events).",
                f"- `03:{j + 15:02d} PT`: SyncBot posted Grafana screenshot to `#{spec.audit_prefix}-eng-sync`.",
                f"- `03:{j + 30:02d} PT`: Confirmed no production impact and no code change required in `src/{spec.pkg_name}/`.",
                "",
            ]
        )
    return "\n".join(lines)


def build_project_docs(spec: ProjectSpec) -> Dict[str, str]:
    """Build all Markdown documentation files for one project spec according to its bloat tier.

    Args:
        spec: Project specification.

    Returns:
        Mapping of repo-relative Markdown path to file text.
    """
    extra_docs: Dict[str, str] = {}
    if spec.bloat_tier in (BLOAT_HEAVY, BLOAT_EXTREME):
        extra_docs.update(_heavy_extra_docs(spec))
    if spec.bloat_tier == BLOAT_EXTREME:
        extra_docs.update(_extreme_extra_docs(spec))

    extra_paths = sorted(extra_docs.keys())
    docs = _medium_docs(spec, extra_checklist_docs=extra_paths)
    docs.update(extra_docs)
    return docs


def write_corpus_project_snapshot(spec: ProjectSpec, dest_dir: Path, include_docs: bool = True) -> None:
    """Materialize a complete runnable project directory on disk for ``spec``.

    Args:
        spec: Project specification.
        dest_dir: Target directory (created if missing).
        include_docs: Whether to include Markdown docs (``True`` for ``before``).
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    files = build_project_code_files(spec)
    if include_docs:
        files.update(build_project_docs(spec))
    for rel_path, content in files.items():
        target = dest_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
