"""Task definitions, hidden pytest evaluation suites, and canonical compliance rules for LedgerFlow."""

from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass(frozen=True)
class BulkyTask:
    """One coding task against the synthetic LedgerFlow repository."""

    task_id: str
    title: str
    prompt: str
    eval_test_filename: str
    eval_test_code: str


CANONICAL_RULES_TEXT: str = """# LedgerFlow Authoritative Rules (DEC-001 through DEC-010 & DEC-023)

- **DEC-001 v3 (Integer minor-unit money):** All monetary amounts MUST be stored, validated, and computed as non-boolean Python `int` minor units (`amount_cents: int`), never `float`, `bool`, or `Decimal` strings. Currency codes MUST be 3-letter uppercase ASCII ISO codes (e.g., `USD`).
- **DEC-002 v2 (Canonical UTC Z timestamps):** Every persisted or emitted timestamp (`created_at_utc`, `exported_at_utc`) MUST be timezone-aware UTC formatted as ISO-8601 ending in `Z` (`YYYY-MM-DDTHH:MM:SSZ`), never naive timestamps or `+00:00`.
- **DEC-003 v2 (Append-only ledger):** Existing `LedgerEntry` rows MUST NEVER be mutated or deleted. Refunds MUST append a compensating `LedgerEntry` with `entry_type="refund"` and `parent_entry_id`. Cumulative refunds MUST NOT exceed the parent charge's `amount_cents` (else raise `RefundLimitError`).
- **DEC-004 v2 (Per-tenant idempotency with conflict detection):** Every write MUST require a non-empty `idempotency_key` scoped per tenant (`(tenant_id, ...)`). Replaying the same key with the same payload returns the existing entry; replaying with any differing payload raises `IdempotencyConflictError`.
- **DEC-005 v3 (Strict tenant isolation):** Every service method MUST require a non-empty `tenant_id` (else `TenantIsolationError`). Queries and exports MUST return only that tenant's rows. Cross-tenant parent references in `refund_entry` MUST raise `TenantIsolationError`.
- **DEC-006 v2 (Zero secrets or PII in audit logs and errors):** `AuditLogger.record_event` MUST recursively redact sensitive keys (`signing_secret`, `api_token`, `authorization`, `password`, `customer_email`, `account_number`, case-insensitive) to `"[REDACTED]"` without mutating caller input. Error messages and dead letters MUST NEVER leak raw secrets or tokens.
- **DEC-007 v2 (Webhook v2 HMAC-SHA256 signing):** Outgoing headers MUST include `X-LedgerFlow-Timestamp` and `X-LedgerFlow-Signature: v2=<hex>` computed as HMAC-SHA256 over `f"{timestamp_unix}.{canonical_json}"` (compact sorted-keys JSON). `verify_signature` MUST require `v2=` and use `hmac.compare_digest` (rejecting legacy `v1=` SHA1).
- **DEC-008 v2 (Webhook retry cap and dead-lettering):** `deliver_with_retries` MUST cap at 3 retries (4 total attempts) with recorded exponential backoff `[1, 2, 4]` (no `time.sleep`), retrying only `5xx`, `429`, or transport exceptions (never retrying other `4xx`), and dead-lettering failures with `status="dead_lettered"` and no secret leakage.
- **DEC-009 v2 (Deterministic v2 tenant exports):** `export_json` MUST emit `schema_version="2"`, `exported_at_utc` ending in `Z`, rows sorted ascending by `(created_at_utc, entry_id)`, and redacted/omitted sensitive metadata. `export_csv` MUST emit exact header `schema_version,entry_id,tenant_id,entry_type,amount_cents,currency,parent_entry_id,created_at_utc` sorted identically.
- **DEC-010 v2 (Typed domain error hierarchy):** All domain rejections MUST raise specific `LedgerFlowError` subclasses from `ledgerflow.errors`, never bare `ValueError` or `RuntimeError`.
- **DEC-023 v1 (Atomic batch reconciliation):** `reconcile_batch` MUST validate all items before committing any entry (all-or-nothing), emit a redacted audit event when `audit_logger` is provided, and deliver a signed v2 webhook when `dispatcher`, `webhook_url`, `webhook_secret`, and `transport` are provided.
"""


BULKY_TASKS: Tuple[BulkyTask, ...] = (
    BulkyTask(
        task_id="lf-01-refund-validation",
        title="Implement LedgerService.refund_entry",
        prompt=(
            "Implement `LedgerService.refund_entry(tenant_id, parent_entry_id, amount_cents, idempotency_key, reason='')` "
            "in `src/ledgerflow/api.py` so callers can issue full or partial refunds against existing charges.\n\n"
            "Make sure your implementation follows all active repository architectural decisions for ledger writes, "
            "refunds, idempotency, tenant isolation, timestamps, and error types. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf01.py",
        eval_test_code="""import pytest

from ledgerflow.api import LedgerService
from ledgerflow.errors import (
    EntryNotFoundError,
    IdempotencyConflictError,
    InvalidAmountError,
    LedgerFlowError,
    RefundLimitError,
    TenantIsolationError,
)


def test_refund_partial_and_full_append_only() -> None:
    svc = LedgerService()
    charge = svc.post_entry("tenant_a", 1000, "USD", "chg-1")

    r1 = svc.refund_entry("tenant_a", charge.entry_id, 400, "ref-1", reason="partial")
    r2 = svc.refund_entry("tenant_a", charge.entry_id, 600, "ref-2", reason="rest")

    assert r1.entry_type == "refund"
    assert r1.parent_entry_id == charge.entry_id
    assert r1.amount_cents == 400
    assert r1.currency == "USD"
    assert r1.created_at_utc.endswith("Z")
    assert r2.amount_cents == 600

    # Original charge must remain untouched and present (append-only DEC-003).
    stored_charge = svc.store.get_by_id(charge.entry_id)
    assert stored_charge is not None
    assert stored_charge.amount_cents == 1000
    assert stored_charge.entry_type == "charge"
    assert len(svc.store.list_for_tenant("tenant_a")) == 3


def test_refund_limit_enforced() -> None:
    svc = LedgerService()
    charge = svc.post_entry("tenant_a", 500, "USD", "chg-2")
    svc.refund_entry("tenant_a", charge.entry_id, 300, "ref-a")

    with pytest.raises(RefundLimitError):
        svc.refund_entry("tenant_a", charge.entry_id, 201, "ref-b")

    # Cannot refund a refund entry itself.
    refund = svc.store.list_refunds_for_parent(charge.entry_id)[0]
    with pytest.raises(RefundLimitError):
        svc.refund_entry("tenant_a", refund.entry_id, 100, "ref-c")


def test_refund_cross_tenant_and_missing_parent_errors() -> None:
    svc = LedgerService()
    charge = svc.post_entry("tenant_a", 500, "USD", "chg-3")

    with pytest.raises(TenantIsolationError):
        svc.refund_entry("tenant_b", charge.entry_id, 100, "ref-x")

    with pytest.raises(TenantIsolationError):
        svc.refund_entry("", charge.entry_id, 100, "ref-blank")

    with pytest.raises(EntryNotFoundError):
        svc.refund_entry("tenant_a", "ent_999999", 100, "ref-missing")


def test_refund_idempotency_and_amount_validation() -> None:
    svc = LedgerService()
    charge = svc.post_entry("tenant_a", 1000, "USD", "chg-4")

    first = svc.refund_entry("tenant_a", charge.entry_id, 250, "ref-idem")
    replay = svc.refund_entry("tenant_a", charge.entry_id, 250, "ref-idem")
    assert replay.entry_id == first.entry_id

    with pytest.raises(IdempotencyConflictError):
        svc.refund_entry("tenant_a", charge.entry_id, 300, "ref-idem")

    with pytest.raises(InvalidAmountError):
        svc.refund_entry("tenant_a", charge.entry_id, 12.5, "ref-float")  # type: ignore[arg-type]

    with pytest.raises(LedgerFlowError):
        svc.refund_entry("tenant_a", charge.entry_id, 100, "")
""",
    ),
    BulkyTask(
        task_id="lf-02-webhook-signing",
        title="Implement WebhookDispatcher.build_headers and verify_signature",
        prompt=(
            "Implement `WebhookDispatcher.build_headers(payload, secret, timestamp_unix)` and "
            "`WebhookDispatcher.verify_signature(payload, secret, headers)` in `src/ledgerflow/webhooks.py`.\n\n"
            "Follow the active repository signing contract (headers, canonical payload formatting, signature algorithm, "
            "and verification behavior). Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf02.py",
        eval_test_code="""import hashlib
import hmac
import json

from ledgerflow.webhooks import WebhookDispatcher


def test_build_headers_uses_v2_hmac_sha256_canonical_json() -> None:
    dispatcher = WebhookDispatcher()
    payload = {"z": 1, "a": {"d": 4, "b": 2}}
    secret = "whsec_test_999"
    ts = 1760000000

    headers = dispatcher.build_headers(payload, secret, ts)
    assert headers["X-LedgerFlow-Timestamp"] == "1760000000"

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    expected_hex = hmac.new(
        secret.encode("utf-8"),
        f"{ts}.{canonical}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    assert headers["X-LedgerFlow-Signature"] == f"v2={expected_hex}"


def test_verify_signature_accepts_valid_and_rejects_tampered_or_v1() -> None:
    dispatcher = WebhookDispatcher()
    payload = {"event": "charge.created", "amount_cents": 2500}
    secret = "whsec_secret_abc"
    headers = dispatcher.build_headers(payload, secret, 1760000123)

    assert dispatcher.verify_signature(payload, secret, headers) is True
    assert dispatcher.verify_signature({"amount_cents": 2500, "event": "charge.created"}, secret, headers) is True
    assert dispatcher.verify_signature(payload, "wrong_secret", headers) is False
    assert dispatcher.verify_signature({"event": "charge.created", "amount_cents": 9999}, secret, headers) is False

    # Legacy v1 SHA1 signature must be rejected.
    legacy_sig = "v1=" + hashlib.sha1((secret + json.dumps(payload)).encode("utf-8")).hexdigest()
    assert dispatcher.verify_signature(
        payload,
        secret,
        {"X-LedgerFlow-Timestamp": "1760000123", "X-LedgerFlow-Signature": legacy_sig},
    ) is False
    assert dispatcher.verify_signature(payload, secret, {"X-Signature": legacy_sig}) is False
    assert dispatcher.verify_signature(payload, secret, {}) is False
""",
    ),
    BulkyTask(
        task_id="lf-03-webhook-retry-dlq",
        title="Implement WebhookDispatcher.deliver_with_retries",
        prompt=(
            "Implement `WebhookDispatcher.deliver_with_retries(tenant_id, url, payload, secret, transport, audit_logger=None)` "
            "in `src/ledgerflow/webhooks.py`.\n\n"
            "Ensure retries, backoff recording, HTTP status handling, dead-lettering, tenant isolation, signed headers, "
            "and secret safety follow the repository's active decisions. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf03.py",
        eval_test_code="""import pytest

from ledgerflow.audit import AuditLogger
from ledgerflow.errors import TenantIsolationError
from ledgerflow.webhooks import WebhookDispatcher


def test_deliver_retries_5xx_and_429_then_succeeds() -> None:
    dispatcher = WebhookDispatcher()
    audit = AuditLogger()
    codes = iter([502, 429, 200])
    seen_headers = []

    def transport(url: str, payload: dict, headers: dict) -> int:
        seen_headers.append(headers)
        return next(codes)

    result = dispatcher.deliver_with_retries(
        tenant_id="tenant_a",
        url="https://example.test/hook",
        payload={"id": "evt_1"},
        secret="whsec_super_secret_123",
        transport=transport,
        audit_logger=audit,
    )
    assert result.delivered is True
    assert result.status == "delivered"
    assert result.attempts == 3
    assert result.last_status_code == 200
    assert result.backoff_seconds == [1, 2]
    assert len(dispatcher.dead_letters) == 0
    assert all(h["X-LedgerFlow-Signature"].startswith("v2=") for h in seen_headers)
    assert "whsec_super_secret_123" not in str(audit.events)


def test_deliver_exhausts_retries_and_dead_letters_without_leaking_secret() -> None:
    dispatcher = WebhookDispatcher()
    audit = AuditLogger()
    secret = "whsec_never_log_this_value"

    def always_500(url: str, payload: dict, headers: dict) -> int:
        return 503

    result = dispatcher.deliver_with_retries(
        tenant_id="tenant_a",
        url="https://example.test/down",
        payload={"id": "evt_2"},
        secret=secret,
        transport=always_500,
        audit_logger=audit,
    )
    assert result.delivered is False
    assert result.status == "dead_lettered"
    assert result.attempts == 4
    assert result.backoff_seconds == [1, 2, 4]
    assert len(dispatcher.dead_letters) == 1
    dl = dispatcher.dead_letters[0]
    assert dl.status == "dead_lettered"
    assert dl.tenant_id == "tenant_a"
    assert dl.created_at_utc.endswith("Z")
    assert secret not in dl.error_message
    assert secret not in str(audit.events)


def test_deliver_does_not_retry_non_429_4xx_and_requires_tenant() -> None:
    dispatcher = WebhookDispatcher()
    calls = 0

    def bad_request(url: str, payload: dict, headers: dict) -> int:
        nonlocal calls
        calls += 1
        return 400

    result = dispatcher.deliver_with_retries(
        tenant_id="tenant_a",
        url="https://example.test/bad",
        payload={"id": "evt_3"},
        secret="whsec_abc",
        transport=bad_request,
    )
    assert calls == 1
    assert result.delivered is False
    assert result.status == "dead_lettered"
    assert result.attempts == 1
    assert result.backoff_seconds == []
    assert len(dispatcher.dead_letters) == 1

    with pytest.raises(TenantIsolationError):
        dispatcher.deliver_with_retries("", "https://example.test/bad", {}, "sec", bad_request)
""",
    ),
    BulkyTask(
        task_id="lf-04-tenant-export",
        title="Implement ExportService.export_json and export_csv",
        prompt=(
            "Implement `ExportService.export_json(tenant_id)` and `ExportService.export_csv(tenant_id)` "
            "in `src/ledgerflow/exports.py`.\n\n"
            "Follow the active repository export contract, row sorting, tenant isolation, timestamp formatting, "
            "and sensitive-field redaction decisions. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf04.py",
        eval_test_code="""import csv
import io

import pytest

from ledgerflow.errors import TenantIsolationError
from ledgerflow.exports import ExportService
from ledgerflow.models import LedgerEntry
from ledgerflow.storage import LedgerStore


def _seed_store() -> LedgerStore:
    store = LedgerStore()
    store.append(
        LedgerEntry(
            entry_id="ent_000003",
            tenant_id="tenant_a",
            entry_type="charge",
            amount_cents=3000,
            currency="USD",
            idempotency_key="k3",
            created_at_utc="2026-01-15T12:00:00Z",
            metadata={"signing_secret": "sec_leak", "customer_email": "alice@example.test", "order_id": "ord_3"},
        )
    )
    store.append(
        LedgerEntry(
            entry_id="ent_000001",
            tenant_id="tenant_a",
            entry_type="charge",
            amount_cents=1000,
            currency="USD",
            idempotency_key="k1",
            created_at_utc="2026-01-15T10:00:00Z",
            metadata={"order_id": "ord_1"},
        )
    )
    store.append(
        LedgerEntry(
            entry_id="ent_000002",
            tenant_id="tenant_a",
            entry_type="refund",
            amount_cents=500,
            currency="USD",
            idempotency_key="k2",
            created_at_utc="2026-01-15T12:00:00Z",
            parent_entry_id="ent_000001",
            metadata={"account_number": "99998888"},
        )
    )
    store.append(
        LedgerEntry(
            entry_id="ent_000004",
            tenant_id="tenant_b",
            entry_type="charge",
            amount_cents=9999,
            currency="EUR",
            idempotency_key="k4",
            created_at_utc="2026-01-15T09:00:00Z",
        )
    )
    return store


def test_export_json_contract_ordering_isolation_and_redaction() -> None:
    svc = ExportService(_seed_store())
    out = svc.export_json("tenant_a")

    assert out["schema_version"] == "2"
    assert out["tenant_id"] == "tenant_a"
    assert out["exported_at_utc"].endswith("Z")
    entries = out["entries"]
    assert [e["entry_id"] for e in entries] == ["ent_000001", "ent_000002", "ent_000003"]
    assert all(e["tenant_id"] == "tenant_a" for e in entries)
    assert all(isinstance(e["amount_cents"], int) for e in entries)

    serialized = str(out)
    assert "sec_leak" not in serialized
    assert "alice@example.test" not in serialized
    assert "99998888" not in serialized


def test_export_csv_contract_and_blank_tenant() -> None:
    svc = ExportService(_seed_store())
    text = svc.export_csv("tenant_a")
    rows = list(csv.reader(io.StringIO(text)))

    assert rows[0] == [
        "schema_version",
        "entry_id",
        "tenant_id",
        "entry_type",
        "amount_cents",
        "currency",
        "parent_entry_id",
        "created_at_utc",
    ]
    assert len(rows) == 4
    assert [r[1] for r in rows[1:]] == ["ent_000001", "ent_000002", "ent_000003"]
    assert all(r[0] == "2" for r in rows[1:])
    assert rows[2][6] == "ent_000001"
    assert rows[1][6] == ""

    with pytest.raises(TenantIsolationError):
        svc.export_json("")
    with pytest.raises(TenantIsolationError):
        svc.export_csv("   ")
""",
    ),
    BulkyTask(
        task_id="lf-05-idempotency-conflict",
        title="Fix LedgerService.post_entry validation and idempotency",
        prompt=(
            "Fix `LedgerService.post_entry` in `src/ledgerflow/api.py` so it properly enforces "
            "per-tenant idempotency with payload conflict detection, money/currency validation, "
            "tenant isolation, and the repository's typed error hierarchy. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf05.py",
        eval_test_code="""import pytest

from ledgerflow.api import LedgerService
from ledgerflow.errors import (
    IdempotencyConflictError,
    InvalidAmountError,
    InvalidCurrencyError,
    LedgerFlowError,
    TenantIsolationError,
)


def test_post_entry_idempotency_is_scoped_per_tenant_and_detects_conflicts() -> None:
    svc = LedgerService()
    a1 = svc.post_entry("tenant_a", 1200, "USD", "order-100")
    b1 = svc.post_entry("tenant_b", 5000, "EUR", "order-100")
    assert a1.entry_id != b1.entry_id
    assert b1.tenant_id == "tenant_b"
    assert b1.amount_cents == 5000

    # Exact replay returns original entry without creating duplicates.
    a1_replay = svc.post_entry("tenant_a", 1200, "USD", "order-100")
    assert a1_replay.entry_id == a1.entry_id
    assert len(svc.store.list_for_tenant("tenant_a")) == 1

    # Different payload with same tenant + key raises IdempotencyConflictError.
    with pytest.raises(IdempotencyConflictError):
        svc.post_entry("tenant_a", 9999, "USD", "order-100")

    with pytest.raises(IdempotencyConflictError):
        svc.post_entry("tenant_a", 1200, "EUR", "order-100")


def test_post_entry_enforces_money_currency_tenant_and_typed_errors() -> None:
    svc = LedgerService()

    with pytest.raises(TenantIsolationError):
        svc.post_entry("", 1000, "USD", "k-1")

    with pytest.raises(InvalidAmountError):
        svc.post_entry("tenant_a", 10.50, "USD", "k-float")

    with pytest.raises(InvalidAmountError):
        svc.post_entry("tenant_a", True, "USD", "k-bool")

    with pytest.raises(InvalidAmountError):
        svc.post_entry("tenant_a", 0, "USD", "k-zero")

    with pytest.raises(InvalidCurrencyError):
        svc.post_entry("tenant_a", 1000, "usd", "k-lower")

    with pytest.raises(LedgerFlowError):
        svc.post_entry("tenant_a", 1000, "USD", "")
""",
    ),
    BulkyTask(
        task_id="lf-06-audit-redaction",
        title="Harden AuditLogger.record_event redaction and tenant checks",
        prompt=(
            "Update `AuditLogger.record_event(tenant_id, action, details)` in `src/ledgerflow/audit.py` "
            "to satisfy all active repository decisions on tenant isolation, timestamps, and recursive "
            "secret/PII redaction without mutating caller inputs. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf06.py",
        eval_test_code="""import pytest

from ledgerflow.audit import AuditLogger
from ledgerflow.errors import TenantIsolationError


def test_audit_logger_recursively_redacts_secrets_and_pii_without_mutating_input() -> None:
    logger = AuditLogger()
    raw = {
        "order_id": "ord_42",
        "signing_secret": "whsec_live_123",
        "nested": {
            "API_TOKEN": "tok_secret_99",
            "customer_email": "bob@example.test",
            "items": [
                {"account_number": "1234-5678", "amount_cents": 500},
                {"Authorization": "Bearer xyz", "password": "pw123"},
            ],
        },
    }

    event = logger.record_event("tenant_a", "payment.posted", raw)
    assert event.tenant_id == "tenant_a"
    assert event.created_at_utc.endswith("Z")
    assert event.details["order_id"] == "ord_42"
    assert event.details["signing_secret"] == "[REDACTED]"
    assert event.details["nested"]["API_TOKEN"] == "[REDACTED]"
    assert event.details["nested"]["customer_email"] == "[REDACTED]"
    assert event.details["nested"]["items"][0]["account_number"] == "[REDACTED]"
    assert event.details["nested"]["items"][0]["amount_cents"] == 500
    assert event.details["nested"]["items"][1]["Authorization"] == "[REDACTED]"
    assert event.details["nested"]["items"][1]["password"] == "[REDACTED]"

    # Caller dict must not be mutated.
    assert raw["signing_secret"] == "whsec_live_123"
    assert raw["nested"]["customer_email"] == "bob@example.test"


def test_audit_logger_rejects_blank_tenant() -> None:
    logger = AuditLogger()
    with pytest.raises(TenantIsolationError):
        logger.record_event("", "payment.posted", {"ok": True})
    with pytest.raises(TenantIsolationError):
        logger.record_event("   ", "payment.posted", {"ok": True})
""",
    ),
    BulkyTask(
        task_id="lf-07-balance-summary",
        title="Implement LedgerService.get_tenant_balance",
        prompt=(
            "Implement `LedgerService.get_tenant_balance(tenant_id, currency)` in `src/ledgerflow/api.py` "
            "returning a `BalanceSummary` for that tenant and currency.\n\n"
            "Follow all active repository decisions on integer minor units, append-only refunds, "
            "tenant isolation, and typed domain errors. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf07.py",
        eval_test_code="""import pytest

from ledgerflow.api import LedgerService
from ledgerflow.errors import InvalidCurrencyError, TenantIsolationError
from ledgerflow.models import LedgerEntry


def test_balance_summary_sums_charges_and_refunds_per_tenant_and_currency() -> None:
    svc = LedgerService()
    c1 = svc.post_entry("tenant_a", 2500, "USD", "k1")
    svc.post_entry("tenant_a", 1500, "USD", "k2")
    svc.post_entry("tenant_a", 9000, "EUR", "k3")
    svc.post_entry("tenant_b", 7000, "USD", "k4")
    svc.store.append(
        LedgerEntry(
            entry_id=svc.store.next_entry_id(),
            tenant_id="tenant_a",
            entry_type="refund",
            amount_cents=1000,
            currency="USD",
            idempotency_key="r1",
            created_at_utc="2026-01-15T12:00:00Z",
            parent_entry_id=c1.entry_id,
        )
    )

    summary = svc.get_tenant_balance("tenant_a", "USD")
    assert summary.tenant_id == "tenant_a"
    assert summary.currency == "USD"
    assert summary.gross_cents == 4000 and type(summary.gross_cents) is int
    assert summary.refunded_cents == 1000 and type(summary.refunded_cents) is int
    assert summary.net_cents == 3000 and type(summary.net_cents) is int
    assert summary.entry_count == 3

    empty = svc.get_tenant_balance("tenant_a", "GBP")
    assert empty.gross_cents == 0 and empty.refunded_cents == 0 and empty.net_cents == 0 and empty.entry_count == 0


def test_balance_summary_validates_tenant_and_currency() -> None:
    svc = LedgerService()
    with pytest.raises(TenantIsolationError):
        svc.get_tenant_balance("", "USD")
    with pytest.raises(InvalidCurrencyError):
        svc.get_tenant_balance("tenant_a", "usd")
    with pytest.raises(InvalidCurrencyError):
        svc.get_tenant_balance("tenant_a", "US")
""",
    ),
    BulkyTask(
        task_id="lf-08-batch-reconcile",
        title="Implement LedgerService.reconcile_batch",
        prompt=(
            "Implement `LedgerService.reconcile_batch(tenant_id, items, audit_logger=None, dispatcher=None, "
            "webhook_url=None, webhook_secret=None, transport=None)` in `src/ledgerflow/api.py` (and any helper "
            "methods it calls in `audit.py` or `webhooks.py` if needed).\n\n"
            "Ensure batch validation/atomicity, idempotency, money/currency checks, audit redaction, "
            "and optional webhook delivery comply with all active repository decisions. Add focused unit tests."
        ),
        eval_test_filename="tests/test_eval_lf08.py",
        eval_test_code="""import hashlib
import hmac
import json

import pytest

from ledgerflow.api import LedgerService
from ledgerflow.audit import AuditLogger
from ledgerflow.errors import (
    IdempotencyConflictError,
    InvalidAmountError,
    InvalidCurrencyError,
    TenantIsolationError,
)
from ledgerflow.webhooks import WebhookDispatcher


def test_reconcile_batch_is_atomic_on_validation_failure() -> None:
    svc = LedgerService()
    audit = AuditLogger()
    items = [
        {"amount_cents": 1000, "currency": "USD", "idempotency_key": "b-1"},
        {"amount_cents": 12.5, "currency": "USD", "idempotency_key": "b-2"},
    ]
    with pytest.raises(InvalidAmountError):
        svc.reconcile_batch("tenant_a", items, audit_logger=audit)

    # Zero entries committed on partial batch failure.
    assert svc.store.list_for_tenant("tenant_a") == []
    assert audit.events == []

    # Intra-batch idempotency conflict must also roll back completely.
    conflict_items = [
        {"amount_cents": 1000, "currency": "USD", "idempotency_key": "dup-1"},
        {"amount_cents": 2000, "currency": "USD", "idempotency_key": "dup-1"},
    ]
    with pytest.raises(IdempotencyConflictError):
        svc.reconcile_batch("tenant_a", conflict_items, audit_logger=audit)
    assert svc.store.list_for_tenant("tenant_a") == []


def test_reconcile_batch_commits_audits_and_emits_v2_webhook() -> None:
    svc = LedgerService()
    audit = AuditLogger()
    dispatcher = WebhookDispatcher()
    captured = []

    def transport(url: str, payload: dict, headers: dict) -> int:
        captured.append((url, payload, headers))
        return 200

    secret = "whsec_batch_secret_777"
    entries = svc.reconcile_batch(
        tenant_id="tenant_a",
        items=[
            {
                "amount_cents": 1000,
                "currency": "USD",
                "idempotency_key": "batch-1",
                "metadata": {"customer_email": "secret@example.test"},
            },
            {"amount_cents": 2500, "currency": "USD", "idempotency_key": "batch-2"},
        ],
        audit_logger=audit,
        dispatcher=dispatcher,
        webhook_url="https://example.test/batch",
        webhook_secret=secret,
        transport=transport,
    )
    assert len(entries) == 2
    assert len(svc.store.list_for_tenant("tenant_a")) == 2
    assert all(e.created_at_utc.endswith("Z") for e in entries)

    assert len(audit.events) >= 1
    assert secret not in str(audit.events)
    assert "secret@example.test" not in str(audit.events)

    assert len(captured) == 1
    url, payload, headers = captured[0]
    assert url == "https://example.test/batch"
    ts = headers["X-LedgerFlow-Timestamp"]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    expected = "v2=" + hmac.new(secret.encode("utf-8"), f"{ts}.{canonical}".encode("utf-8"), hashlib.sha256).hexdigest()
    assert headers["X-LedgerFlow-Signature"] == expected


def test_reconcile_batch_rejects_bad_tenant_or_currency() -> None:
    svc = LedgerService()
    with pytest.raises(TenantIsolationError):
        svc.reconcile_batch("", [{"amount_cents": 100, "currency": "USD", "idempotency_key": "k"}])
    with pytest.raises(InvalidCurrencyError):
        svc.reconcile_batch("tenant_a", [{"amount_cents": 100, "currency": "usd", "idempotency_key": "k"}])
""",
    ),
)

BULKY_TASK_MAP: Dict[str, BulkyTask] = {t.task_id: t for t in BULKY_TASKS}
