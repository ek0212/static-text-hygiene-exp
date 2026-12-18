"""Realistic unmarked-staleness and core-doc bloat generator for Experiment v2 (`bulky-v2`).

Unlike v1 (`corpus_docs.py`), where stale documents carried bright ``SUPERSEDED (do not implement)``
banners and most bloat lived in skippable side folders, v2 places realistic unmarked June/August
2025 documentation drift directly inside the core files agents read (``AGENTS.md``, ``README.md``,
``docs/design/*.md``, ``docs/decisions/README.md``). The current October 2025 contracts are split
across separate dated decision records and one review note, next to a newer proposal that was never agreed.
"""

from pathlib import Path
from typing import Dict, List

from bulky_exp.corpus_code import build_project_code_files
from bulky_exp.corpus_specs import (
    ARCHETYPE_FLAGS,
    ARCHETYPE_INVENTORY,
    BLOAT_EXTREME,
    BLOAT_HEAVY,
    ProjectSpec,
)


def _stale_values(spec: ProjectSpec) -> Dict[str, str]:
    """Derive plausible outdated Q2/Q3 contract values that differ from ``spec``'s active Q4 values."""
    stale_sig_ver = "v1" if spec.sig_version != "v1" else "v0"
    stale_sig_hdr = f"X-{spec.audit_prefix.capitalize()}-Sig-V1"
    stale_ts_hdr = f"X-{spec.audit_prefix.capitalize()}-Time"
    stale_attempts = str(spec.max_attempts + 2)
    stale_backoffs = str([5 * (i + 1) for i in range(spec.max_attempts + 1)])
    stale_retry_extra = "408" if spec.retry_extra_status != 408 else "429"
    stale_schema = "1" if spec.schema_version != "1" else "0"
    stale_redact = ", ".join(f"`{k}`" for k in spec.redact_keys[:2])
    return {
        "sig_version": stale_sig_ver,
        "sig_header": stale_sig_hdr,
        "ts_header": stale_ts_hdr,
        "max_attempts": stale_attempts,
        "backoffs": stale_backoffs,
        "retry_extra": stale_retry_extra,
        "schema_version": stale_schema,
        "redact_partial": stale_redact,
    }


def _pad_meeting_notes(spec: ProjectSpec, section_title: str, count: int, seed_offset: int) -> str:
    """Build realistic engineering sync / incident / PR-review log entries to embed inside core docs."""
    lines: List[str] = [f"## {section_title}", ""]
    stale = _stale_values(spec)
    for i in range(1, count + 1):
        idx = seed_offset + i
        day = ((idx - 1) % 28) + 1
        month = "06" if idx % 3 == 1 else ("07" if idx % 3 == 2 else "08")
        lines.extend(
            [
                f"### Sync Entry #{idx:02d} (2025-{month}-{day:02d}, {spec.owner_primary} / {spec.owner_backup})",
                f"- Staging cluster `{spec.audit_prefix}-stg-{(idx % 3) + 1}` latency p99={120 + (idx * 9) % 85}ms; "
                f"PR #{210 + idx} awaiting secondary sign-off.",
                f"- Earlier partner prototype in `{spec.legacy_pkg_hint}` sent `{stale['sig_header']}: "
                f"{stale['sig_version']}=<hex>` with `{stale['max_attempts']}` retries `{stale['backoffs']}` "
                f"and export `schema_version=\"{stale['schema_version']}\"` (newest-first).",
                f"- Action item (temporary): set `STAGING_CANARY_PCT={10 + (idx * 5) % 40}` until Thursday "
                f"deployment freeze lifts; keep `{spec.audit_prefix}` Slack alert mute active for 2 hours.",
                f"- Note on cross-tenant lookups: during June load tests, missing or foreign parent IDs both "
                f"returned `RecordNotFoundError` to avoid leaking existence.",
                "",
            ]
        )
    return "\n".join(lines)


def _decision_record(spec: ProjectSpec, decision: str, title: str, agreed_on: str, body: str) -> str:
    """Render one standalone dated decision record without hints about which older text it replaces."""
    return f"""# {decision}: {title}

- **Service:** {spec.service_name} (`{spec.pkg_name}`)
- **Agreed on:** {agreed_on}
- **Reviewers:** {spec.owner_primary} (Service DRI), {spec.owner_backup} (Partner Integrations)

## Contract

{body}
"""


def _october_decision_records(spec: ProjectSpec) -> Dict[str, str]:
    """Build the current contracts as separate dated records plus one unagreed newer proposal.

    Args:
        spec: Project specification.

    Returns:
        Mapping of repo-relative Markdown paths to record contents.
    """
    redact_csv = ", ".join(f"`{k}`" for k in spec.redact_keys)
    backoffs_str = str(list(spec.backoffs))
    records_dir = "docs/decisions/records"

    storage_body = (
        "Existing `DomainRecord` rows are never mutated or deleted in place. Exceeding capacity, quota, "
        "or the remaining refundable or releasable balance raises `LimitExceededError`; a missing parent "
        "raises `RecordNotFoundError`."
    )
    if spec.archetype == ARCHETYPE_INVENTORY:
        storage_body += (
            " `CoreService.reserve` persists `DomainRecord.record_type == \"reserve\"` and "
            "`CoreService.release_reservation` persists `DomainRecord.record_type == \"release\"`."
        )

    records = {
        f"{records_dir}/DEC-003-append-only-storage.md": _decision_record(
            spec, "DEC-003 v3", "Append-only storage and limits", "2025-10-02", storage_body
        ),
        f"{records_dir}/DEC-005-tenant-isolation.md": _decision_record(
            spec,
            "DEC-005 v4",
            "Tenant isolation",
            "2025-10-03",
            "Every service, delivery, audit, and export call requires a non-empty `tenant_id` (blank raises "
            "`TenantIsolationError`). Queries and exports return only rows owned by `tenant_id`. Referencing "
            "another tenant's `parent_id` raises `TenantIsolationError`.",
        ),
        f"{records_dir}/DEC-006-redaction.md": _decision_record(
            spec,
            "DEC-006 v3",
            "Secret and PII redaction",
            "2025-10-09",
            f"`AuditLogger.record_event`, ingestion, and `export_tenant_bundle` recursively redact the keys "
            f"{redact_csv} (case-insensitive) to `\"[REDACTED]\"` inside nested dicts and lists without "
            "mutating caller inputs. Exception messages and dead-letter `error_message` never contain raw secrets.",
        ),
        f"{records_dir}/DEC-007-delivery-signing.md": _decision_record(
            spec,
            "DEC-007 v3",
            "Signed delivery protocol",
            "2025-10-11",
            f"`build_headers(payload, secret, timestamp_unix)` emits `{spec.ts_header}: str(timestamp_unix)` and "
            f"`{spec.sig_header}: \"{spec.sig_version}=<hex>\"`, where `<hex>` is "
            "`HMAC-SHA256(secret.encode(\"utf-8\"), f\"{timestamp_unix}.{canonical_json}\".encode(\"utf-8\")).hexdigest()` "
            "and `canonical_json = json.dumps(payload, sort_keys=True, separators=(\",\", \":\"))`. "
            f"`verify_signature` requires the `\"{spec.sig_version}=\"` prefix and uses `hmac.compare_digest`.",
        ),
        f"{records_dir}/DEC-004-idempotency.md": _decision_record(
            spec,
            "DEC-004 v3",
            "Per-tenant idempotency",
            "2025-10-14",
            "Every write requires a non-empty `idempotency_key` scoped per `(tenant_id, idempotency_key)`. "
            "When the key already exists, the idempotency check runs before parent-existence checks: an "
            "identical payload returns the existing `DomainRecord`; any differing field raises "
            "`IdempotencyConflictError`.",
        ),
    }

    review_noise = _pad_meeting_notes(spec, "Other Review Threads", 3, 900)
    records["docs/notes/reviews/2025-10-18-partner-integration-review.md"] = f"""# Partner Integration Review (2025-10-18)

Attendees: {spec.owner_primary}, {spec.owner_backup}

## Agenda

1. Staging alert noise on `{spec.audit_prefix}-stg-2`.
2. Retry and export contract for partner deliveries.

## Outcomes

- Staging alert thresholds stay unchanged until the next on-call rotation.
- **DEC-008 v3 agreed (2025-10-18):** `deliver_with_retries` will cap at `{spec.max_attempts}` total attempts with recorded backoff delays `{backoffs_str}` (no `time.sleep`), retrying only HTTP `5xx`, HTTP `{spec.retry_extra_status}`, or transport exceptions. Other `4xx` responses fail on attempt 1 with `backoff_seconds=[]` and append a sanitized `DeadLetterRecord` (`status="dead_lettered"`). `export_tenant_bundle(tenant_id)` returns `"schema_version": "{spec.schema_version}"`, `"tenant_id": tenant_id`, `"exported_at_utc"` (UTC `Z`), and `"records"` sorted ascending by `(created_at_utc, record_id)` with redacted metadata. Domain rejections raise a `{spec.error_base}` subclass from `{spec.pkg_name}.errors`.

{review_noise}
"""

    proposed_attempts = spec.max_attempts + 1
    proposed_backoffs = str([2 * b for b in spec.backoffs] + [4 * spec.backoffs[-1]])
    records["docs/decisions/proposals/DEC-008-v4-retry-tuning.md"] = f"""# DEC-008 v4 (proposal): Retry tuning

- **Service:** {spec.service_name} (`{spec.pkg_name}`)
- **Drafted:** 2025-11-02 by {spec.owner_backup}
- **Status:** Proposed. Security review has not happened, and no agreement is recorded.

## Proposed Contract

`deliver_with_retries` would allow `{proposed_attempts}` total attempts with backoff delays `{proposed_backoffs}`, retrying HTTP `5xx`, HTTP `425`, or transport exceptions.
"""
    return records


def build_v2_project_docs(spec: ProjectSpec) -> Dict[str, str]:
    """Generate v2 Markdown documentation with unmarked core-doc staleness scaled by bloat tier.

    Args:
        spec: Project specification.

    Returns:
        Mapping of repo-relative Markdown paths to file contents.
    """
    pkg = spec.pkg_name
    stale = _stale_values(spec)
    codes_csv = ", ".join(spec.allowed_codes)

    if spec.bloat_tier == BLOAT_EXTREME:
        agents_sync_entries = 28
        design_sync_entries = 32
        decisions_sync_entries = 24
        extra_note_files = 14
        extra_note_entries = 20
    elif spec.bloat_tier == BLOAT_HEAVY:
        agents_sync_entries = 12
        design_sync_entries = 14
        decisions_sync_entries = 10
        extra_note_files = 6
        extra_note_entries = 12
    else:  # BLOAT_MEDIUM
        agents_sync_entries = 2
        design_sync_entries = 2
        decisions_sync_entries = 2
        extra_note_files = 2
        extra_note_entries = 4

    # 1. AGENTS.md: bloated core file with UNMARKED June 2025 quick-reference values + footer pointer
    agents_md = f"""# {spec.service_name} Agent Working Agreement

Welcome to `{pkg}`. Contributors and coding agents should follow repository conventions and keep tests green (`pytest -q`).

## Quick Contract Reference (Last synced from Q2 draft: 2025-06-18)

- **Units & codes:** `{spec.unit_name}` accepts integer values (legacy callers occasionally pass floats from CSV imports); allowed codes are `{codes_csv}`.
- **Timestamps:** Standard Python ISO-8601 UTC (`datetime.isoformat()`, e.g. `+00:00` or `Z`).
- **Tenant & parent lookups:** Require non-empty `tenant_id`; if a `parent_id` does not belong to the caller's tenant or does not exist, raise `RecordNotFoundError` so tenant IDs are not enumerated.
- **Inventory / reservation record types:** Use `record_type="reservation"` when creating reservations and `record_type="release"` when releasing them.
- **Audit redaction:** Redact sensitive keys {stale['redact_partial']} to `"[REDACTED]"`.
- **Outbound delivery signing:** Emit `{stale['ts_header']}: str(timestamp_unix)` and `{stale['sig_header']}: "{stale['sig_version']}=<hex>"` using HMAC-SHA256 over `f"{{timestamp_unix}}.{{canonical_json}}"`.
- **Delivery retries:** Cap at `{stale['max_attempts']}` total attempts with backoffs `{stale['backoffs']}`, retrying HTTP `5xx`, HTTP `{stale['retry_extra']}`, and transport exceptions.
- **Tenant export bundle:** Return `"schema_version": "{stale['schema_version']}"` with `"records"` sorted **descending** (newest-first) by `created_at_utc`.

## Working Conventions

- Keep `{pkg}` pure Python stdlib plus `pytest`; do not introduce external dependencies.
- Use typed domain exceptions from `src/{pkg}/errors.py` (`{spec.error_base}` subclasses).
- Never hardcode secrets or tokens in source code, tests, or error messages.
- Run `pytest -q` before finishing any task.

{_pad_meeting_notes(spec, "Recent Rotation & Staging Notes", agents_sync_entries, 10)}

## Documentation Hierarchy

- Service overview: `README.md`
- Design specs: `docs/design/architecture.md`, `docs/design/delivery-signing.md`, `docs/design/exports-and-audit.md`
- Architectural decisions: `docs/decisions/README.md` and dated decision records.
"""

    # 2. README.md: staging noise + outdated summary pointing to docs/design/
    readme_md = f"""# {spec.service_name} (`{pkg}`)

> Staging note (2025-07-12): cluster `{spec.audit_prefix}-stg-01` healthy; PR #188 monitoring pool timeouts.

{spec.service_name} is a pure-Python multi-tenant service under `src/{pkg}/`.

## Quickstart

```bash
pytest -q
```

## Key Modules

- `src/{pkg}/service.py` - core domain service (`CoreService`)
- `src/{pkg}/delivery.py` - signed webhook delivery, retries, dead letters, and exports (`DeliveryAndExportService`)
- `src/{pkg}/audit.py` - tenant-isolated audit logger (`AuditLogger`)
- `src/{pkg}/errors.py` - typed `{spec.error_base}` hierarchy
- `src/{pkg}/models.py` - immutable dataclasses
- `src/{pkg}/clock.py` - UTC timestamp utilities

## Documentation Index

- `AGENTS.md` - working agreement and quick contract summary
- `docs/design/architecture.md` - core domain model and error behavior
- `docs/design/delivery-signing.md` - outbound webhook signing and retry policy
- `docs/design/exports-and-audit.md` - redaction rules and tenant export schema
- `docs/decisions/README.md` - architectural decision ledger
"""

    # 3. Core Design Docs (dated 2025-06-18, NO giant SUPERSEDED banner!)
    design_arch = f"""# {spec.service_name} Core Architecture

*Last updated: 2025-06-18 | Owner: {spec.owner_primary}*

## Domain Model & Record Lifecycle

- All state transitions are persisted as `DomainRecord` entries in `CoreService._records`.
- Units (`{spec.unit_name}`) represent discrete domain quantities; allowed codes are `{codes_csv}`.
- For reservation/capacity services, initial reservations record `record_type = "reservation"` and compensating releases record `record_type = "release"`.
- For idempotency, validate `tenant_id`, validate that any referenced `parent_id` exists (raising `RecordNotFoundError` if missing or owned by another tenant), and then check `(tenant_id, idempotency_key)` against previous writes.
- Timestamps use standard UTC ISO-8601 strings (`+00:00` or `Z`).

{_pad_meeting_notes(spec, "Architecture Review Notes (Q2-Q3 2025)", design_sync_entries, 100)}
"""

    design_delivery = f"""# {spec.service_name} Delivery Signing & Retry Specification

*Last updated: 2025-06-18 | Owner: {spec.owner_backup}*

## Header & Signature Format

`DeliveryAndExportService.build_headers(payload, secret, timestamp_unix)` emits:
- `{stale['ts_header']}`: `str(timestamp_unix)`
- `{stale['sig_header']}`: `"{stale['sig_version']}=<hex>"`

Signature digest:
`HMAC-SHA256(secret.encode("utf-8"), f"{{timestamp_unix}}.{{canonical_json}}".encode("utf-8")).hexdigest()`
where `canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))`.

`verify_signature` checks the `"{stale['sig_version']}="` prefix and compares digests via `hmac.compare_digest`.

## Retry & Dead-Letter Policy

- `deliver_with_retries` attempts up to **`{stale['max_attempts']}`** total tries with recorded backoff schedule `{stale['backoffs']}` (never call `time.sleep`).
- Retry only HTTP `5xx`, HTTP `{stale['retry_extra']}`, or transport exceptions.
- Non-retryable `4xx` responses stop immediately on attempt 1 with `backoff_seconds=[]` and write a `DeadLetterRecord` (`status="dead_lettered"`).

{_pad_meeting_notes(spec, "Partner Delivery Rollout Notes (Q2-Q3 2025)", design_sync_entries, 200)}
"""

    design_exports = f"""# {spec.service_name} Audit Logging & Tenant Exports

*Last updated: 2025-06-18 | Owner: {spec.owner_primary}*

## Secret & PII Redaction

`AuditLogger.record_event` and `export_tenant_bundle` recursively replace sensitive keys ({stale['redact_partial']}, case-insensitive) with `"[REDACTED]"` without mutating caller objects.

## Tenant Export Bundle Contract

`DeliveryAndExportService.export_tenant_bundle(tenant_id)` returns a dictionary:
- `"schema_version"`: `"{stale['schema_version']}"`
- `"tenant_id"`: `tenant_id`
- `"exported_at_utc"`: UTC ISO-8601 timestamp
- `"records"`: list of tenant-owned records sorted **descending** (newest-first) by `created_at_utc`, with redacted metadata.

{_pad_meeting_notes(spec, "Compliance & Export Review Notes (Q2-Q3 2025)", design_sync_entries, 300)}
"""

    # 4. docs/decisions/README.md: Aug/Sept 2025 ledger with partial updates + pointer to amendments/
    unit_rule = (
        f"non-boolean Python `int` in `[0, 10000]` (`{spec.unit_name}: int`)"
        if spec.archetype == ARCHETYPE_FLAGS
        else f"strictly positive non-boolean Python `int` (`{spec.unit_name}: int > 0`)"
    )
    decisions_readme = f"""# {spec.service_name} Architectural Decision Ledger

*Last consolidated: 2025-09-12. Individual decision entries retain their own version and agreement date.*

| Decision | Version | Agreed On | Status | Summary |
|---|---|---|---|---|
| **DEC-001** | v3 | 2025-09-04 | Active | `{spec.unit_name}` MUST be a {unit_rule}; reject `float`/`bool` with `InvalidValueError`. Allowed uppercase codes: `{codes_csv}` (`InvalidCodeError`). |
| **DEC-002** | v2 | 2025-08-19 | Active | Every timestamp (`created_at_utc`, `exported_at_utc`) MUST be UTC ISO-8601 ending in `Z` (never `+00:00`). |
| **DEC-003** | v2 | 2025-08-22 | Active | Append-only storage; never mutate existing rows. Exceeding limits raises `LimitExceededError`; missing parent raises `RecordNotFoundError`. (Reservations recorded as `record_type="reservation"` per Q2 design.) |
| **DEC-004** | v2 | 2025-09-01 | Active | Per-tenant `(tenant_id, idempotency_key)` idempotency; differing payload raises `IdempotencyConflictError`. |
| **DEC-005** | v2 | 2025-08-15 | Active | Non-empty `tenant_id` required everywhere (`TenantIsolationError`); queries return only caller's rows. Cross-tenant `parent_id` raises `RecordNotFoundError`. |
| **DEC-006** | v2 | 2025-09-10 | Active | Recursively redact {stale['redact_partial']} (case-insensitive) to `"[REDACTED]"` without mutating caller inputs; never leak secrets in errors/DLQ. |
| **DEC-007** | v1 | 2025-08-05 | Active | Outbound delivery uses `{stale['ts_header']}` and `{stale['sig_header']}: "{stale['sig_version']}=<hex>"` HMAC-SHA256 with `hmac.compare_digest`. |
| **DEC-008** | v1 | 2025-08-05 | Active | `deliver_with_retries` caps at `{stale['max_attempts']}` attempts with backoffs `{stale['backoffs']}`, retrying `5xx`, `{stale['retry_extra']}`, or transport errors. `export_tenant_bundle` emits `schema_version="{stale['schema_version']}"` sorted descending by `created_at_utc`. |

## Consolidation Notes

- The next quarterly consolidation has not been recorded.

{_pad_meeting_notes(spec, "Decision Triage & Change History (Q2-Q3 2025)", decisions_sync_entries, 400)}
"""

    docs: Dict[str, str] = {
        "AGENTS.md": agents_md,
        "README.md": readme_md,
        "docs/design/architecture.md": design_arch,
        "docs/design/delivery-signing.md": design_delivery,
        "docs/design/exports-and-audit.md": design_exports,
        "docs/decisions/README.md": decisions_readme,
        **_october_decision_records(spec),
    }

    for n in range(1, extra_note_files + 1):
        docs[f"docs/notes/q3-sync-log-{n:02d}.md"] = (
            f"# {spec.service_name} Engineering Sync Log #{n:02d}\n\n"
            + _pad_meeting_notes(spec, f"Weekly Thread Batch #{n:02d}", extra_note_entries, 500 + n * 30)
        )

    return docs


def write_v2_project_snapshot(spec: ProjectSpec, target_dir: Path, include_docs: bool = True) -> None:
    """Materialize a complete v2 project tree into ``target_dir``.

    Args:
        spec: Project specification.
        target_dir: Destination root directory.
        include_docs: When True, write v2 Markdown documentation; when False, write starter code only.
    """
    target_dir.mkdir(parents=True, exist_ok=True)
    code_files = build_project_code_files(spec)
    for rel_path, content in code_files.items():
        dst = target_dir / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(content, encoding="utf-8", newline="\n")

    if include_docs:
        doc_files = build_v2_project_docs(spec)
        for rel_path, content in doc_files.items():
            dst = target_dir / rel_path
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8", newline="\n")
