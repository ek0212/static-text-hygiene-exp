# Webhook Delivery & Signing Design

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
