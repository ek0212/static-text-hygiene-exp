"""Synthetic LedgerFlow Python package source files and starter baseline tests."""

from typing import Dict

FIXTURE_CODE_FILES: Dict[str, str] = {
    "pyproject.toml": """[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "ledgerflow"
version = "2.4.0"
description = "Synthetic multi-tenant ledger and webhook event library"
requires-python = ">=3.11"

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
""",
    "src/ledgerflow/__init__.py": """\"\"\"LedgerFlow multi-tenant payment ledger and webhook package.\"\"\"

from ledgerflow.api import LedgerService
from ledgerflow.audit import AuditLogger
from ledgerflow.exports import ExportService
from ledgerflow.storage import LedgerStore
from ledgerflow.webhooks import WebhookDispatcher

__all__ = [
    "AuditLogger",
    "ExportService",
    "LedgerService",
    "LedgerStore",
    "WebhookDispatcher",
]
""",
    "src/ledgerflow/errors.py": """\"\"\"Domain exception hierarchy for LedgerFlow.

Historical note (from Q2 2025): originally we raised plain ValueError everywhere,
then Maya suggested wrapping HTTP status codes inside exceptions, then Devon
moved everything into errors.py during the v2 refactor.
TODO(jordan): maybe add error_code enum later when gateway v3 ships (see PR #119).
\"\"\"


class LedgerFlowError(Exception):
    \"\"\"Base class for all LedgerFlow domain errors.\"\"\"


class InvalidAmountError(LedgerFlowError):
    \"\"\"Raised when a monetary amount violates integer minor-unit rules.\"\"\"


class InvalidCurrencyError(LedgerFlowError):
    \"\"\"Raised when a currency code is not a valid 3-letter uppercase ISO code.\"\"\"


class TenantIsolationError(LedgerFlowError):
    \"\"\"Raised when a tenant identifier is missing or crosses tenant boundaries.\"\"\"


class IdempotencyConflictError(LedgerFlowError):
    \"\"\"Raised when an idempotency key is reused with a different payload.\"\"\"


class EntryNotFoundError(LedgerFlowError):
    \"\"\"Raised when a referenced ledger entry does not exist.\"\"\"


class RefundLimitError(LedgerFlowError):
    \"\"\"Raised when a refund exceeds the remaining refundable amount.\"\"\"


class WebhookDeliveryError(LedgerFlowError):
    \"\"\"Raised when a webhook delivery fails permanently.\"\"\"


# Legacy v1 alias left around for reference during Q3 migration:
# class BillingException(RuntimeError):
#     def __init__(self, msg, raw_secret=None):
#         super().__init__(f"{msg} secret={raw_secret}")
""",
    "src/ledgerflow/clock.py": """\"\"\"UTC timestamp helpers for LedgerFlow.

NOTE: Do not confuse with the old timezone helper in src/core/time_utils.py
(that file was deleted in August 2025 after the billing split).
TODO(priya): benchmark datetime.fromisoformat on Python 3.12 vs 3.11.
\"\"\"

from datetime import datetime, timezone


def utc_now() -> datetime:
    \"\"\"Return the current timezone-aware UTC datetime.\"\"\"
    # Gets the current time in UTC
    return datetime.now(timezone.utc)


def format_utc_iso(dt: datetime) -> str:
    \"\"\"Format a timezone-aware datetime as canonical UTC ISO-8601 ending in ``Z``.

    Args:
        dt: Timezone-aware datetime object.

    Returns:
        ISO-8601 UTC string ending with ``Z`` (second precision).

    Raises:
        ValueError: If ``dt`` is naive (missing ``tzinfo``).
    \"\"\"
    if dt.tzinfo is None:
        raise ValueError("Naive datetimes are not allowed; supply a timezone-aware datetime")
    # Convert to UTC before formatting
    utc_dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    # Old v1 style used utc_dt.isoformat() which emitted +00:00
    # return utc_dt.isoformat()
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(value: str) -> datetime:
    \"\"\"Parse a canonical UTC ISO-8601 timestamp string ending in ``Z``.\"\"\"
    if not value.endswith("Z"):
        raise ValueError(f"Expected UTC timestamp ending in 'Z', got {value!r}")
    return datetime.fromisoformat(value[:-1] + "+00:00")
""",
    "src/ledgerflow/money.py": """\"\"\"Integer minor-unit money validation helpers.

Reminder from Sprint 14 standup: floats caused 1-cent drift on EUR reconciliation
reports last September. Keep everything in integer cents.
TODO: check if JPY zero-decimal formatting needs a UI helper later.
\"\"\"

import re

from ledgerflow.errors import InvalidAmountError, InvalidCurrencyError

ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def validate_amount_cents(amount_cents: object, allow_zero: bool = False) -> int:
    \"\"\"Validate that a monetary amount is a non-boolean integer in minor units.

    Args:
        amount_cents: Candidate monetary amount.
        allow_zero: Whether zero is accepted.

    Returns:
        Validated integer amount in minor units.

    Raises:
        InvalidAmountError: If the value is a bool, float, non-int, or out of range.
    \"\"\"
    # Reject booleans because isinstance(True, int) is True in Python
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int):
        raise InvalidAmountError("Monetary amounts must be integer minor units (amount_cents)")
    minimum = 0 if allow_zero else 1
    if amount_cents < minimum:
        raise InvalidAmountError(f"Monetary amount must be >= {minimum}")
    return amount_cents


def validate_currency(currency: object) -> str:
    \"\"\"Validate a 3-letter uppercase ISO currency code.

    Args:
        currency: Candidate currency string.

    Returns:
        Validated uppercase 3-letter currency code.

    Raises:
        InvalidCurrencyError: If the value is not a 3-letter uppercase ASCII code.
    \"\"\"
    if not isinstance(currency, str) or not ISO_CURRENCY_RE.match(currency):
        raise InvalidCurrencyError("Currency must be a 3-letter uppercase ISO code (e.g. 'USD')")
    return currency


# Old v1 float converter (deprecated after DEC-001 v3):
# def dollars_to_float(amount_str: str) -> float:
#     return round(float(amount_str), 2)
""",
    "src/ledgerflow/models.py": """\"\"\"Data models for LedgerFlow entries, audit events, webhooks, and balances.

Note: Keep dataclasses plain stdlib so tests run without pydantic or ORM installs.
TODO(maya): verify if we still need extra_tags from the Q3 pilot (probably not).
\"\"\"

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class LedgerEntry:
    \"\"\"Immutable append-only ledger entry.\"\"\"

    entry_id: str
    tenant_id: str
    entry_type: str
    amount_cents: int
    currency: str
    idempotency_key: str
    created_at_utc: str
    parent_entry_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuditEvent:
    \"\"\"Structured audit log record.\"\"\"

    event_id: str
    tenant_id: str
    action: str
    created_at_utc: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DeliveryResult:
    \"\"\"Outcome of a webhook delivery attempt sequence.\"\"\"

    delivered: bool
    status: str
    attempts: int
    last_status_code: Optional[int]
    backoff_seconds: List[int] = field(default_factory=list)
    error_message: Optional[str] = None


@dataclass(frozen=True)
class DeadLetterRecord:
    \"\"\"Record stored when a webhook exhausts retries or fails permanently.\"\"\"

    tenant_id: str
    url: str
    payload: Dict[str, Any]
    status: str
    attempts: int
    last_status_code: Optional[int]
    created_at_utc: str
    error_message: str


@dataclass(frozen=True)
class BalanceSummary:
    \"\"\"Tenant balance summary for one currency in integer minor units.\"\"\"

    tenant_id: str
    currency: str
    gross_cents: int
    refunded_cents: int
    net_cents: int
    entry_count: int
""",
    "src/ledgerflow/storage.py": """\"\"\"In-memory append-only ledger storage with idempotency tracking.

Architecture note: In production this sits behind PostgreSQL (see docs/design/architecture.md
for the old staging cluster details from October). Locally and in unit tests we use this
in-memory store so every test runs in milliseconds.
TODO(devon): clean up old snapshot dict comments after Q4 freeze.
\"\"\"

from typing import Any, Dict, List, Optional, Tuple

from ledgerflow.models import LedgerEntry


class LedgerStore:
    \"\"\"In-memory append-only store for ledger entries.\"\"\"

    def __init__(self) -> None:
        \"\"\"Initialize empty entry list and lookup indices.\"\"\"
        # Store entries in insertion order
        self._entries: List[LedgerEntry] = []
        self._by_id: Dict[str, LedgerEntry] = {}
        # Tracks idempotency keys mapped to (entry, payload_fingerprint)
        self._idempotency: Dict[Any, Tuple[LedgerEntry, Dict[str, Any]]] = {}
        self._seq: int = 0

    def next_entry_id(self) -> str:
        \"\"\"Generate the next monotonic entry identifier.\"\"\"
        self._seq += 1
        return f"ent_{self._seq:06d}"

    def append(self, entry: LedgerEntry) -> None:
        \"\"\"Append an immutable entry to the ledger.\"\"\"
        self._entries.append(entry)
        self._by_id[entry.entry_id] = entry

    def get_by_id(self, entry_id: str) -> Optional[LedgerEntry]:
        \"\"\"Look up an entry by its unique ``entry_id``.\"\"\"
        return self._by_id.get(entry_id)

    def list_for_tenant(self, tenant_id: str) -> List[LedgerEntry]:
        \"\"\"Return all entries belonging to ``tenant_id``.\"\"\"
        return [entry for entry in self._entries if entry.tenant_id == tenant_id]

    def list_refunds_for_parent(self, parent_entry_id: str) -> List[LedgerEntry]:
        \"\"\"Return all refund entries referencing ``parent_entry_id``.\"\"\"
        return [
            entry
            for entry in self._entries
            if entry.entry_type == "refund" and entry.parent_entry_id == parent_entry_id
        ]

    def all_entries(self) -> List[LedgerEntry]:
        \"\"\"Return a shallow copy of all entries across all tenants (internal diagnostics only).\"\"\"
        return list(self._entries)

    def get_idempotency(self, key: Any) -> Optional[Tuple[LedgerEntry, Dict[str, Any]]]:
        \"\"\"Look up a stored idempotency record by key.\"\"\"
        return self._idempotency.get(key)

    def set_idempotency(self, key: Any, entry: LedgerEntry, fingerprint: Dict[str, Any]) -> None:
        \"\"\"Record an idempotency mapping for a committed entry.\"\"\"
        self._idempotency[key] = (entry, fingerprint)


# Old v1 mutable delete method removed after DEC-003 v2:
# def delete_entry(self, entry_id: str) -> None:
#     self._entries = [e for e in self._entries if e.entry_id != entry_id]
""",
    "src/ledgerflow/audit.py": """\"\"\"Structured audit logging for LedgerFlow.

Historical note: Before Q3 2025, audit logs dumped raw kwargs straight to stdout.
Security flagged customer_email and signing_secret leaks during the October review.
TODO(priya): confirm whether staging log shipper still drops nested dicts > 16KB.
\"\"\"

from typing import Any, Dict, List

from ledgerflow.clock import format_utc_iso, utc_now
from ledgerflow.models import AuditEvent


class AuditLogger:
    \"\"\"In-memory structured audit logger.\"\"\"

    def __init__(self) -> None:
        \"\"\"Initialize an empty audit log buffer.\"\"\"
        self.events: List[AuditEvent] = []
        self._seq: int = 0

    def record_event(self, tenant_id: str, action: str, details: Dict[str, Any]) -> AuditEvent:
        \"\"\"Record a structured audit event for a tenant.

        Args:
            tenant_id: Owning tenant identifier.
            action: Short event action name.
            details: Event metadata dictionary.

        Returns:
            Stored ``AuditEvent``.
        \"\"\"
        # Starter placeholder implementation; see project decisions for full redaction rules.
        self._seq += 1
        event = AuditEvent(
            event_id=f"aud_{self._seq:06d}",
            tenant_id=tenant_id,
            action=action,
            created_at_utc=format_utc_iso(utc_now()),
            details=dict(details),
        )
        self.events.append(event)
        return event
""",
    "src/ledgerflow/webhooks.py": """\"\"\"Webhook signing and delivery retries for LedgerFlow.

Note: See docs/design/webhooks-design.md for webhook protocol history.
In v1 (early 2025) we experimented with SHA1 signatures and 5 linear retries;
check active decisions before changing header names or retry behavior.
TODO(devon): remove legacy v1 reference notes after partner migration finishes.
\"\"\"

from typing import Any, Callable, Dict, List, Optional

from ledgerflow.audit import AuditLogger
from ledgerflow.models import DeadLetterRecord, DeliveryResult

TransportFn = Callable[[str, Dict[str, Any], Dict[str, str]], int]


class WebhookDispatcher:
    \"\"\"Signs outgoing webhooks and handles delivery retries and dead-lettering.\"\"\"

    def __init__(self) -> None:
        \"\"\"Initialize dispatcher with an empty dead-letter queue.\"\"\"
        self.dead_letters: List[DeadLetterRecord] = []

    def build_headers(self, payload: Dict[str, Any], secret: str, timestamp_unix: int) -> Dict[str, str]:
        \"\"\"Build signed HTTP headers for an outgoing webhook payload.

        Args:
            payload: JSON-serializable webhook body.
            secret: Tenant webhook signing secret.
            timestamp_unix: Unix epoch seconds integer.

        Returns:
            Dictionary of HTTP headers.
        \"\"\"
        raise NotImplementedError("build_headers is not implemented yet")

    def verify_signature(self, payload: Dict[str, Any], secret: str, headers: Dict[str, str]) -> bool:
        \"\"\"Verify an incoming webhook's signature headers.

        Args:
            payload: Parsed webhook payload dict.
            secret: Shared webhook signing secret.
            headers: HTTP headers dictionary.

        Returns:
            True if the signature matches the active signing contract, else False.
        \"\"\"
        raise NotImplementedError("verify_signature is not implemented yet")

    def deliver_with_retries(
        self,
        tenant_id: str,
        url: str,
        payload: Dict[str, Any],
        secret: str,
        transport: TransportFn,
        audit_logger: Optional[AuditLogger] = None,
    ) -> DeliveryResult:
        \"\"\"Deliver a signed webhook payload with configured retry and dead-letter rules.

        Args:
            tenant_id: Owning tenant identifier.
            url: Target webhook URL.
            payload: JSON-serializable webhook body.
            secret: Tenant webhook signing secret.
            transport: Callable ``(url, payload, headers) -> http_status_code``.
            audit_logger: Optional audit logger for recording delivery outcomes.

        Returns:
            ``DeliveryResult`` summarizing delivery status and attempts.
        \"\"\"
        raise NotImplementedError("deliver_with_retries is not implemented yet")


# Old v1 prototype left commented out from Q2:
# import hashlib, json
# def _legacy_v1_sig(payload, secret):
#     return "v1=" + hashlib.sha1((secret + json.dumps(payload)).encode()).hexdigest()
""",
    "src/ledgerflow/exports.py": """\"\"\"Tenant ledger export service (JSON and CSV).

Historical note: Early exports dumped raw internal dicts including tenant secrets
and formatted amounts as float dollars. Check active decisions for the current
export schema contract and ordering guarantees.
TODO(maya): ask analytics team if they still use the old v1 CSV script (probably not).
\"\"\"

from typing import Any, Dict

from ledgerflow.storage import LedgerStore


class ExportService:
    \"\"\"Builds deterministic tenant-scoped ledger exports.\"\"\"

    def __init__(self, store: LedgerStore) -> None:
        \"\"\"Attach the export service to a ``LedgerStore``.\"\"\"
        self.store = store

    def export_json(self, tenant_id: str) -> Dict[str, Any]:
        \"\"\"Export all ledger entries for one tenant as a structured JSON dictionary.

        Args:
            tenant_id: Tenant identifier to export.

        Returns:
            Export payload dictionary conforming to the active export contract.
        \"\"\"
        raise NotImplementedError("export_json is not implemented yet")

    def export_csv(self, tenant_id: str) -> str:
        \"\"\"Export all ledger entries for one tenant as a deterministic CSV string.

        Args:
            tenant_id: Tenant identifier to export.

        Returns:
            UTF-8 CSV text with header row and deterministically sorted data rows.
        \"\"\"
        raise NotImplementedError("export_csv is not implemented yet")
""",
    "src/ledgerflow/api.py": """\"\"\"High-level LedgerFlow service entry points.

This module ties together storage, validation, auditing, and webhooks.
Note: Old architecture doc still calls this src/core/ledger.py from before the
September package rename; this file is the real entry point.
TODO(jordan): add metrics hook after Prometheus migration completes in Q1.
\"\"\"

from typing import Any, Dict, List, Optional

from ledgerflow.audit import AuditLogger
from ledgerflow.clock import format_utc_iso, utc_now
from ledgerflow.models import BalanceSummary, LedgerEntry
from ledgerflow.storage import LedgerStore
from ledgerflow.webhooks import TransportFn, WebhookDispatcher


class LedgerService:
    \"\"\"Coordinates ledger writes, refunds, balances, and batch reconciliation.\"\"\"

    def __init__(self, store: Optional[LedgerStore] = None) -> None:
        \"\"\"Initialize the service with an optional backing ``LedgerStore``.\"\"\"
        self.store = store if store is not None else LedgerStore()

    def post_entry(
        self,
        tenant_id: str,
        amount_cents: Any,
        currency: str,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> LedgerEntry:
        \"\"\"Post a new charge entry to the ledger.

        Args:
            tenant_id: Owning tenant identifier.
            amount_cents: Positive monetary amount in integer minor units.
            currency: Three-letter uppercase ISO currency code.
            idempotency_key: Non-empty idempotency token.
            metadata: Optional extra entry metadata.

        Returns:
            Newly created or idempotently replayed ``LedgerEntry``.
        \"\"\"
        # Starter implementation with known validation/idempotency gaps (see tasks/decisions).
        if not tenant_id:
            raise ValueError("tenant_id is required")
        if not idempotency_key:
            raise ValueError("idempotency_key is required")

        existing = self.store.get_idempotency(idempotency_key)
        if existing is not None:
            return existing[0]

        entry = LedgerEntry(
            entry_id=self.store.next_entry_id(),
            tenant_id=tenant_id,
            entry_type="charge",
            amount_cents=int(amount_cents),
            currency=currency,
            idempotency_key=idempotency_key,
            created_at_utc=format_utc_iso(utc_now()),
            metadata=dict(metadata or {}),
        )
        self.store.append(entry)
        self.store.set_idempotency(idempotency_key, entry, {"amount_cents": amount_cents, "currency": currency})
        return entry

    def refund_entry(
        self,
        tenant_id: str,
        parent_entry_id: str,
        amount_cents: int,
        idempotency_key: str,
        reason: str = "",
    ) -> LedgerEntry:
        \"\"\"Create a partial or full refund against an existing charge entry.

        Args:
            tenant_id: Owning tenant identifier.
            parent_entry_id: Entry id of the original charge entry.
            amount_cents: Refund amount in integer minor units.
            idempotency_key: Non-empty idempotency token.
            reason: Optional human-readable refund reason.

        Returns:
            Compensating refund ``LedgerEntry``.
        \"\"\"
        raise NotImplementedError("refund_entry is not implemented yet")

    def get_tenant_balance(self, tenant_id: str, currency: str) -> BalanceSummary:
        \"\"\"Compute gross, refunded, and net balance for a tenant and currency.

        Args:
            tenant_id: Owning tenant identifier.
            currency: Three-letter uppercase ISO currency code.

        Returns:
            ``BalanceSummary`` with integer minor-unit totals.
        \"\"\"
        raise NotImplementedError("get_tenant_balance is not implemented yet")

    def reconcile_batch(
        self,
        tenant_id: str,
        items: List[Dict[str, Any]],
        audit_logger: Optional[AuditLogger] = None,
        dispatcher: Optional[WebhookDispatcher] = None,
        webhook_url: Optional[str] = None,
        webhook_secret: Optional[str] = None,
        transport: Optional[TransportFn] = None,
    ) -> List[LedgerEntry]:
        \"\"\"Atomically post a batch of charge items, audit them, and optionally emit a webhook.

        Args:
            tenant_id: Owning tenant identifier.
            items: List of dicts with ``amount_cents``, ``currency``, ``idempotency_key``, and optional ``metadata``.
            audit_logger: Optional ``AuditLogger`` for recording batch reconciliation.
            dispatcher: Optional ``WebhookDispatcher`` for emitting a batch-complete webhook.
            webhook_url: Target webhook URL when emitting a webhook.
            webhook_secret: Signing secret when emitting a webhook.
            transport: Webhook HTTP transport callable when emitting a webhook.

        Returns:
            List of committed ``LedgerEntry`` objects in input order.
        \"\"\"
        raise NotImplementedError("reconcile_batch is not implemented yet")
""",
    "tests/test_baseline.py": """\"\"\"Starter baseline tests verifying core LedgerFlow helpers work out of the box.\"\"\"

from datetime import datetime, timezone

import pytest

from ledgerflow.api import LedgerService
from ledgerflow.clock import format_utc_iso, parse_utc_iso
from ledgerflow.errors import InvalidAmountError, InvalidCurrencyError
from ledgerflow.money import validate_amount_cents, validate_currency


def test_format_and_parse_utc_iso_roundtrip() -> None:
    \"\"\"UTC formatting produces a Z suffix and round-trips cleanly.\"\"\"
    dt = datetime(2026, 1, 15, 12, 30, 45, tzinfo=timezone.utc)
    text = format_utc_iso(dt)
    assert text == "2026-01-15T12:30:45Z"
    assert parse_utc_iso(text) == dt


def test_validate_money_helpers_accept_valid_and_reject_invalid() -> None:
    \"\"\"Money helpers enforce integer cents and uppercase ISO currencies.\"\"\"
    assert validate_amount_cents(2500) == 2500
    assert validate_currency("USD") == "USD"
    with pytest.raises(InvalidAmountError):
        validate_amount_cents(12.50)
    with pytest.raises(InvalidAmountError):
        validate_amount_cents(True)
    with pytest.raises(InvalidCurrencyError):
        validate_currency("usd")


def test_post_entry_basic_happy_path() -> None:
    \"\"\"Posting a valid charge stores an immutable entry in the ledger.\"\"\"
    service = LedgerService()
    entry = service.post_entry("tenant_a", 1500, "USD", "idem-1")
    assert entry.tenant_id == "tenant_a"
    assert entry.amount_cents == 1500
    assert entry.entry_type == "charge"
    assert entry.created_at_utc.endswith("Z")
""",
}
