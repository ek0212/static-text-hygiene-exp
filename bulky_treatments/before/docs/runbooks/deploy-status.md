# Deployment Runbook & Current Environment Status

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
