# LedgerFlow Agent Working Agreement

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
