# Agent-to-Agent Sync & PR Handoff Log (Q3-Q4 2025)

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
