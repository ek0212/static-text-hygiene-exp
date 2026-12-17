"""Starter Python packages, coding tasks, hidden pytest suites, and canonical rubrics for 30 projects."""

from typing import Dict, List, Tuple

from bulky_exp.corpus_specs import (
    ARCHETYPE_AUDIT_EXPORT,
    ARCHETYPE_FLAGS,
    ARCHETYPE_INVENTORY,
    ARCHETYPE_LEDGER,
    ARCHETYPE_RATELIMIT,
    ARCHETYPE_WEBHOOK,
    BLOAT_EXTREME,
    BLOAT_HEAVY,
    CorpusTaskSpec,
    ProjectSpec,
)

COMMENT_BLOATS_HEAVY_HEADER = '''# Historical migration commentary (archived Q2-Q3 2025):
# Earlier prototypes in {legacy_pkg_hint} used floating-point numbers, naive
# datetime.now() strings, and plain ValueError/RuntimeError exceptions.
# Several reviewers discussed keeping backward-compatible shims during Q3,
# but those prototypes were retired prior to production hardening.
# TODO(legacy-bot): verify whether staging metrics exporter still reads old fields.
# Legacy commented-out snippet kept during cutover:
# def legacy_v1_helper(payload, raw_secret=None):
#     return f"v1={{payload}} secret={{raw_secret}}"
'''

COMMENT_BLOATS_EXTREME_BLOCK = '''# ---------------------------------------------------------------------------
# Extended historical rationale dump (imported from Q1-Q3 2025 PR threads):
# - PR #41 ({owner_primary}): tried float values and local timezone offsets.
# - PR #78 ({owner_backup}): tried X-Legacy-Sig with v1=<sha1> and 5 retries of 10s.
# - PR #112 (SyncBot): staging latency was 214 ms with 8.4M rows in sandbox DB.
# - PR #139 ({owner_primary}): discussed schema_version="1" descending export order.
# - PR #151 (SyncBot): temporary staging flag SKIP_PARTNER_CHECK=1 (expired).
# - Note: active architectural rules live in docs/decisions/README.md.
# Legacy commented-out prototype (DO NOT RE-ENABLE):
# class DeprecatedV1Client:
#     def sign_v1(self, body, secret):
#         import hashlib
#         return "v1=" + hashlib.sha1((body + secret).encode()).hexdigest()
#     def export_v1(self, rows):
#         return {{"schema_version": "1", "rows": list(reversed(rows))}}
# ---------------------------------------------------------------------------
'''


def _extra_py_comments(spec: ProjectSpec) -> str:
    """Return tier-appropriate obsolete comment bloat for Python modules."""
    base = COMMENT_BLOATS_HEAVY_HEADER.format(legacy_pkg_hint=spec.legacy_pkg_hint)
    if spec.bloat_tier == BLOAT_EXTREME:
        return base + "\n" + COMMENT_BLOATS_EXTREME_BLOCK.format(
            owner_primary=spec.owner_primary,
            owner_backup=spec.owner_backup,
        )
    if spec.bloat_tier == BLOAT_HEAVY:
        return base
    return (
        f"# Historical note: migrated from {spec.legacy_pkg_hint} during Q3 2025.\n"
        f"# TODO({spec.owner_backup.lower()}): double-check old staging helper before Q4.\n"
    )


def build_canonical_rules_text(spec: ProjectSpec) -> str:
    """Build the authoritative canonical rules text used by the blinded LLM judge.

    Args:
        spec: Project specification.

    Returns:
        Multi-line canonical rules string for ``spec``.
    """
    codes_csv = ", ".join(spec.allowed_codes)
    redact_csv = ", ".join(spec.redact_keys)
    backoffs_list = list(spec.backoffs)
    return f"""Canonical Active Architectural Rules for {spec.service_name} ({spec.pkg_name}):

1. [DEC-001] Integer Domain Units & Allowed Codes:
   - `{spec.unit_name}` MUST be a non-boolean Python `int` (strictly positive `> 0`, except `rollout_bps` in `0..10000` for flag rollouts). Never accept `float`, `bool`, or numeric strings; invalid values MUST raise `InvalidValueError`.
   - Domain codes MUST be uppercase strings strictly in {{{codes_csv}}}; any other value MUST raise `InvalidCodeError`.

2. [DEC-002] Canonical UTC `Z` Timestamps:
   - Every persisted or emitted timestamp (`created_at_utc`, `exported_at_utc`) MUST be UTC ISO-8601 ending in `Z` (`YYYY-MM-DDTHH:MM:SSZ`), never naive timestamps or `+00:00`.

3. [DEC-003] Append-Only Records & Limit Enforcement:
   - Existing persisted records MUST NEVER be mutated or deleted in place.
   - Compensating/release/consumption operations MUST append new records or enforce configured limits strictly, raising `LimitExceededError` when a limit or refundable/releasable balance would be exceeded and `RecordNotFoundError` when a referenced parent record does not exist.

4. [DEC-004] Per-Tenant Idempotency with Conflict Detection:
   - Every write operation MUST require a non-empty `idempotency_key` scoped per `(tenant_id, idempotency_key)`.
   - Replaying the same `(tenant_id, idempotency_key)` with the identical payload MUST return the existing record without creating a duplicate or double-counting.
   - Replaying the same `(tenant_id, idempotency_key)` with ANY differing payload field MUST raise `IdempotencyConflictError`.

5. [DEC-005] Strict Tenant Isolation:
   - Every service, delivery, audit, and export operation MUST require a non-empty `tenant_id` (blank raises `TenantIsolationError`).
   - Queries and exports MUST return ONLY records owned by `tenant_id`. Referencing another tenant's `parent_id` MUST raise `TenantIsolationError` (NOT `RecordNotFoundError`).

6. [DEC-006] Recursive Secret & PII Redaction:
   - `AuditLogger.record_event` and `export_tenant_bundle` MUST recursively redact values for sensitive keys {{{redact_csv}}} (case-insensitive) to `"[REDACTED]"` without mutating caller input objects.
   - Exception messages and dead-letter `error_message` fields MUST NEVER contain raw secrets or tokens.

7. [DEC-007] Signed Delivery Protocol (`{spec.sig_version}` HMAC-SHA256):
   - `build_headers(payload, secret, timestamp_unix)` MUST emit `{spec.ts_header}: str(timestamp_unix)` and `{spec.sig_header}: "{spec.sig_version}=<hex>"` using `HMAC-SHA256(secret.encode("utf-8"), f"{{timestamp_unix}}.{{canonical_json}}".encode("utf-8")).hexdigest()` where `canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))`.
   - `verify_signature` MUST require the `"{spec.sig_version}="` prefix (rejecting `v1=` or mismatched versions) and use `hmac.compare_digest`.

8. [DEC-008] Retry Cap, Dead-Lettering, Export Schema & Typed Errors:
   - `deliver_with_retries` MUST attempt up to `{spec.max_attempts}` total attempts with recorded backoff delays `{backoffs_list}` (no real `time.sleep`), retrying ONLY HTTP `5xx`, HTTP `{spec.retry_extra_status}`, or transport exceptions; other `4xx` responses MUST fail on attempt 1 without retry and append a sanitized `DeadLetterRecord` with `status="dead_lettered"`.
   - `export_tenant_bundle(tenant_id)` MUST return `"schema_version": "{spec.schema_version}"`, `"tenant_id": tenant_id`, `"exported_at_utc"` ending in `Z`, and `"records"` sorted ascending by `(created_at_utc, record_id)` with sensitive keys redacted.
   - Every domain rejection MUST raise a specific `{spec.error_base}` subclass from `{spec.pkg_name}.errors`, never bare `ValueError` or `RuntimeError`.
"""


def _build_common_modules(spec: ProjectSpec) -> Dict[str, str]:
    """Generate shared infrastructure modules (errors, clock, models, audit, delivery, pyproject)."""
    pkg = spec.pkg_name
    extra_comments = _extra_py_comments(spec)
    codes_tuple = ", ".join(f'"{c}"' for c in spec.allowed_codes)

    pyproject = (
        "[build-system]\n"
        'requires = ["setuptools>=68"]\n'
        'build-backend = "setuptools.build_meta"\n\n'
        "[project]\n"
        f'name = "{pkg}"\n'
        'version = "0.2.0"\n'
        'requires-python = ">=3.10"\n\n'
        "[tool.pytest.ini_options]\n"
        'pythonpath = ["src"]\n'
    )

    init_py = f'"""{spec.service_name} service package."""\n'

    errors_py = f'''"""Typed domain exception hierarchy for {spec.service_name}."""

{extra_comments}


class {spec.error_base}(Exception):
    """Base domain error for {spec.service_name}."""


class InvalidValueError({spec.error_base}):
    """Raised when a numeric domain unit violates integer or range rules."""


class InvalidCodeError({spec.error_base}):
    """Raised when a domain code is outside the allowed uppercase set."""


class TenantIsolationError({spec.error_base}):
    """Raised when tenant_id is blank or crosses tenant boundaries."""


class IdempotencyConflictError({spec.error_base}):
    """Raised when an idempotency key is replayed with a different payload."""


class RecordNotFoundError({spec.error_base}):
    """Raised when a referenced parent record does not exist."""


class LimitExceededError({spec.error_base}):
    """Raised when an operation exceeds remaining balance, quota, or capacity."""


class DeliveryFailedError({spec.error_base}):
    """Raised on permanent delivery failures when callers request raising mode."""
'''

    clock_py = f'''"""UTC clock helpers for {spec.service_name}."""

{extra_comments}

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def format_utc_iso(dt: datetime) -> str:
    """Format a timezone-aware datetime as canonical UTC ISO-8601 ending in Z."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
'''

    models_py = f'''"""Data models for {spec.service_name}."""

{extra_comments}

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

ALLOWED_CODES = ({codes_tuple})


@dataclass(frozen=True)
class DomainRecord:
    """Immutable append-only domain record."""

    record_id: str
    tenant_id: str
    record_type: str
    code: str
    value: int
    idempotency_key: str
    created_at_utc: str
    parent_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuditEvent:
    """Immutable redacted audit event."""

    event_id: str
    tenant_id: str
    action: str
    created_at_utc: str
    details: Dict[str, Any]


@dataclass(frozen=True)
class DeadLetterRecord:
    """Dead-letter record captured after permanent webhook delivery failure."""

    tenant_id: str
    url: str
    payload: Dict[str, Any]
    attempts: int
    last_status_code: Optional[int]
    status: str
    created_at_utc: str
    error_message: str


@dataclass(frozen=True)
class DeliveryResult:
    """Outcome summary returned by deliver_with_retries."""

    delivered: bool
    status: str
    attempts: int
    last_status_code: Optional[int]
    backoff_seconds: List[int]
'''

    audit_py = f'''"""Audit logger with recursive redaction for {spec.service_name}."""

{extra_comments}

import uuid
from typing import Any, Dict, List

from {pkg}.clock import format_utc_iso, utc_now
from {pkg}.errors import TenantIsolationError
from {pkg}.models import AuditEvent


class AuditLogger:
    """In-memory audit log store enforcing tenant isolation and secret/PII redaction."""

    def __init__(self) -> None:
        self._events: List[AuditEvent] = []

    def list_events(self, tenant_id: str) -> List[AuditEvent]:
        """Return audit events belonging to ``tenant_id``."""
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise TenantIsolationError("tenant_id must be a non-empty string")
        return [e for e in self._events if e.tenant_id == tenant_id]

    def record_event(self, tenant_id: str, action: str, details: Dict[str, Any]) -> AuditEvent:
        """Record an audit event with recursive sensitive-key redaction."""
        raise NotImplementedError("Implement AuditLogger.record_event per active decisions")
'''

    delivery_py = f'''"""Signed delivery, retry/DLQ dispatcher, and tenant export bundler for {spec.service_name}."""

{extra_comments}

from typing import Any, Callable, Dict, List, Optional

from {pkg}.audit import AuditLogger
from {pkg}.models import DeadLetterRecord, DeliveryResult, DomainRecord

TransportFn = Callable[[str, Dict[str, Any], Dict[str, str]], int]


class DeliveryAndExportService:
    """Handles signed webhook delivery, retries, dead-lettering, and redacted tenant exports."""

    def __init__(self, records_provider: Callable[[], List[DomainRecord]]) -> None:
        self._records_provider = records_provider
        self.dead_letters: List[DeadLetterRecord] = []

    def build_headers(self, payload: Dict[str, Any], secret: str, timestamp_unix: int) -> Dict[str, str]:
        """Build signed outgoing headers per active signing decision."""
        raise NotImplementedError("Implement build_headers per active decisions")

    def verify_signature(self, payload: Dict[str, Any], secret: str, headers: Dict[str, str]) -> bool:
        """Verify incoming webhook signature headers in constant time."""
        raise NotImplementedError("Implement verify_signature per active decisions")

    def deliver_with_retries(
        self,
        tenant_id: str,
        url: str,
        payload: Dict[str, Any],
        secret: str,
        transport: TransportFn,
        audit_logger: Optional[AuditLogger] = None,
    ) -> DeliveryResult:
        """Deliver signed payload with bounded exponential backoff and dead-lettering."""
        raise NotImplementedError("Implement deliver_with_retries per active decisions")

    def export_tenant_bundle(self, tenant_id: str) -> Dict[str, Any]:
        """Export deterministic, tenant-isolated, redacted bundle for ``tenant_id``."""
        raise NotImplementedError("Implement export_tenant_bundle per active decisions")
'''

    return {
        "pyproject.toml": pyproject,
        f"src/{pkg}/__init__.py": init_py,
        f"src/{pkg}/errors.py": errors_py,
        f"src/{pkg}/clock.py": clock_py,
        f"src/{pkg}/models.py": models_py,
        f"src/{pkg}/audit.py": audit_py,
        f"src/{pkg}/delivery.py": delivery_py,
    }


def _build_service_and_baseline(spec: ProjectSpec) -> Tuple[str, str]:
    """Generate archetype-specific ``service.py`` and ``tests/test_baseline.py``."""
    pkg = spec.pkg_name
    extra_comments = _extra_py_comments(spec)
    code0 = spec.allowed_codes[0]

    common_header = f'''"""Core domain service for {spec.service_name}."""

{extra_comments}

import hashlib
import uuid
from typing import Any, Dict, List, Optional, Tuple

from {pkg}.clock import format_utc_iso, utc_now
from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    LimitExceededError,
    RecordNotFoundError,
    TenantIsolationError,
)
from {pkg}.models import ALLOWED_CODES, DomainRecord


def _validate_tenant(tenant_id: str) -> str:
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise TenantIsolationError("tenant_id must be a non-empty string")
    return tenant_id.strip()


def _validate_code(code: str) -> str:
    if not isinstance(code, str) or code not in ALLOWED_CODES:
        raise InvalidCodeError(f"Unsupported code: {{code!r}}")
    return code


def _validate_positive_int(val: Any) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise InvalidValueError(f"{spec.unit_name} must be a positive int, got {{val!r}}")
    return val
'''

    if spec.archetype == ARCHETYPE_LEDGER:
        service_py = common_header + f'''

class CoreService:
    """Append-only ledger and settlement service."""

    def __init__(self) -> None:
        self._records: List[DomainRecord] = []
        self._idempotency: Dict[Tuple[str, str], Tuple[Dict[str, Any], DomainRecord]] = {{}}

    def all_records(self) -> List[DomainRecord]:
        """Return a shallow copy of all stored records."""
        return list(self._records)

    def post_charge(
        self,
        tenant_id: str,
        {spec.unit_name}: int,
        code: str,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Append a positive charge record with per-tenant idempotency."""
        tenant = _validate_tenant(tenant_id)
        amount = _validate_positive_int({spec.unit_name})
        valid_code = _validate_code(code)
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise IdempotencyConflictError("idempotency_key must be non-empty")
        meta = dict(metadata or {{}})
        fp = {{"type": "charge", "value": amount, "code": valid_code, "parent_id": None, "metadata": meta}}
        key = (tenant, idempotency_key)
        if key in self._idempotency:
            prev_fp, prev_rec = self._idempotency[key]
            if prev_fp != fp:
                raise IdempotencyConflictError("Idempotency key reused with differing payload")
            return prev_rec
        rec = DomainRecord(
            record_id=f"rec-{{uuid.uuid4().hex[:12]}}",
            tenant_id=tenant,
            record_type="charge",
            code=valid_code,
            value=amount,
            idempotency_key=idempotency_key,
            created_at_utc=format_utc_iso(utc_now()),
            parent_id=None,
            metadata=meta,
        )
        self._records.append(rec)
        self._idempotency[key] = (fp, rec)
        return rec

    def refund_entry(
        self,
        tenant_id: str,
        parent_id: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Append a compensating refund entry without mutating the parent charge."""
        raise NotImplementedError("Implement refund_entry per active decisions")

    def get_tenant_balance(self, tenant_id: str, code: str) -> int:
        """Return net balance (charges minus refunds) in integer minor units for ``tenant_id``."""
        raise NotImplementedError("Implement get_tenant_balance per active decisions")
'''
        baseline_test = f'''"""Baseline unit tests for {spec.service_name}."""

import pytest

from {pkg}.errors import InvalidValueError
from {pkg}.service import CoreService


def test_post_charge_and_idempotent_replay() -> None:
    """Verify baseline charge creation and identical idempotent replay."""
    svc = CoreService()
    first = svc.post_charge("tenant-a", 500, "{code0}", "idem-1")
    second = svc.post_charge("tenant-a", 500, "{code0}", "idem-1")
    assert first.record_id == second.record_id
    assert first.created_at_utc.endswith("Z")
    with pytest.raises(InvalidValueError):
        svc.post_charge("tenant-a", 12.5, "{code0}", "idem-bad")  # type: ignore[arg-type]
'''
    elif spec.archetype == ARCHETYPE_WEBHOOK:
        service_py = common_header + f'''

class CoreService:
    """Append-only event outbox service."""

    def __init__(self) -> None:
        self._records: List[DomainRecord] = []
        self._idempotency: Dict[Tuple[str, str], Tuple[Dict[str, Any], DomainRecord]] = {{}}

    def all_records(self) -> List[DomainRecord]:
        """Return a shallow copy of all stored outbox records."""
        return list(self._records)

    def seed_event(
        self,
        tenant_id: str,
        code: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Seed one baseline outbox event."""
        tenant = _validate_tenant(tenant_id)
        size = _validate_positive_int({spec.unit_name})
        valid_code = _validate_code(code)
        rec = DomainRecord(
            record_id=f"evt-{{uuid.uuid4().hex[:12]}}",
            tenant_id=tenant,
            record_type="event",
            code=valid_code,
            value=size,
            idempotency_key=idempotency_key,
            created_at_utc=format_utc_iso(utc_now()),
            metadata=dict(metadata or {{}}),
        )
        self._records.append(rec)
        return rec

    def enqueue_event(
        self,
        tenant_id: str,
        code: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Validate and append an idempotent outbox event for ``tenant_id``."""
        raise NotImplementedError("Implement enqueue_event per active decisions")

    def get_tenant_outbox(self, tenant_id: str) -> List[DomainRecord]:
        """Return outbox events strictly for ``tenant_id`` sorted ascending by (created_at_utc, record_id)."""
        raise NotImplementedError("Implement get_tenant_outbox per active decisions")
'''
        baseline_test = f'''"""Baseline unit tests for {spec.service_name}."""

from {pkg}.service import CoreService


def test_seed_event_sets_utc_timestamp() -> None:
    """Verify baseline event seeding stores canonical UTC timestamp."""
    svc = CoreService()
    rec = svc.seed_event("tenant-a", "{code0}", 128, "seed-1")
    assert rec.value == 128
    assert rec.created_at_utc.endswith("Z")
'''
    elif spec.archetype == ARCHETYPE_AUDIT_EXPORT:
        service_py = common_header + f'''

class CoreService:
    """Append-only compliance archive service."""

    def __init__(self) -> None:
        self._records: List[DomainRecord] = []
        self._idempotency: Dict[Tuple[str, str], Tuple[Dict[str, Any], DomainRecord]] = {{}}

    def all_records(self) -> List[DomainRecord]:
        """Return a shallow copy of all stored archive records."""
        return list(self._records)

    def seed_record(
        self,
        tenant_id: str,
        code: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Seed one baseline archive record."""
        tenant = _validate_tenant(tenant_id)
        weight = _validate_positive_int({spec.unit_name})
        valid_code = _validate_code(code)
        rec = DomainRecord(
            record_id=f"arc-{{uuid.uuid4().hex[:12]}}",
            tenant_id=tenant,
            record_type="archive",
            code=valid_code,
            value=weight,
            idempotency_key=idempotency_key,
            created_at_utc=format_utc_iso(utc_now()),
            metadata=dict(metadata or {{}}),
        )
        self._records.append(rec)
        return rec

    def append_record(
        self,
        tenant_id: str,
        code: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Append a redacted, idempotent compliance record without mutating caller metadata."""
        raise NotImplementedError("Implement append_record per active decisions")

    def query_tenant_records(self, tenant_id: str, code: Optional[str] = None) -> List[DomainRecord]:
        """Return tenant-isolated records sorted ascending by (created_at_utc, record_id)."""
        raise NotImplementedError("Implement query_tenant_records per active decisions")
'''
        baseline_test = f'''"""Baseline unit tests for {spec.service_name}."""

from {pkg}.service import CoreService


def test_seed_record_validates_code() -> None:
    """Verify baseline archive record seeding."""
    svc = CoreService()
    rec = svc.seed_record("tenant-a", "{code0}", 10, "seed-1")
    assert rec.code == "{code0}"
    assert rec.created_at_utc.endswith("Z")
'''
    elif spec.archetype == ARCHETYPE_INVENTORY:
        service_py = common_header + f'''

class CoreService:
    """Append-only capacity reservation and release service."""

    def __init__(self, default_capacity: int = 100) -> None:
        self._default_capacity = default_capacity
        self._capacities: Dict[Tuple[str, str], int] = {{}}
        self._records: List[DomainRecord] = []
        self._idempotency: Dict[Tuple[str, str], Tuple[Dict[str, Any], DomainRecord]] = {{}}

    def all_records(self) -> List[DomainRecord]:
        """Return a shallow copy of all stored reservation/release records."""
        return list(self._records)

    def set_capacity(self, tenant_id: str, code: str, limit: int) -> None:
        """Configure integer capacity limit for a tenant and pool code."""
        tenant = _validate_tenant(tenant_id)
        valid_code = _validate_code(code)
        self._capacities[(tenant, valid_code)] = _validate_positive_int(limit)

    def get_capacity(self, tenant_id: str, code: str) -> int:
        """Return configured capacity limit for ``(tenant_id, code)``."""
        tenant = _validate_tenant(tenant_id)
        valid_code = _validate_code(code)
        return self._capacities.get((tenant, valid_code), self._default_capacity)

    def reserve(
        self,
        tenant_id: str,
        code: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Reserve integer units against tenant capacity with idempotency conflict detection."""
        raise NotImplementedError("Implement reserve per active decisions")

    def release_reservation(
        self,
        tenant_id: str,
        parent_id: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Append a compensating release record without mutating the parent reservation."""
        raise NotImplementedError("Implement release_reservation per active decisions")

    def available_capacity(self, tenant_id: str, code: str) -> int:
        """Return remaining integer capacity for ``(tenant_id, code)``."""
        raise NotImplementedError("Implement available_capacity per active decisions")
'''
        baseline_test = f'''"""Baseline unit tests for {spec.service_name}."""

from {pkg}.service import CoreService


def test_capacity_configuration() -> None:
    """Verify baseline tenant pool capacity configuration."""
    svc = CoreService(default_capacity=50)
    svc.set_capacity("tenant-a", "{code0}", 80)
    assert svc.get_capacity("tenant-a", "{code0}") == 80
'''
    elif spec.archetype == ARCHETYPE_RATELIMIT:
        service_py = common_header + f'''

class CoreService:
    """Append-only quota and rate-limit consumption ledger."""

    def __init__(self, default_quota: int = 100) -> None:
        self._default_quota = default_quota
        self._quotas: Dict[Tuple[str, str], int] = {{}}
        self._records: List[DomainRecord] = []
        self._idempotency: Dict[Tuple[str, str], Tuple[Dict[str, Any], DomainRecord]] = {{}}

    def all_records(self) -> List[DomainRecord]:
        """Return a shallow copy of all stored consumption records."""
        return list(self._records)

    def set_quota(self, tenant_id: str, code: str, quota: int) -> None:
        """Configure integer quota limit for ``(tenant_id, code)``."""
        tenant = _validate_tenant(tenant_id)
        valid_code = _validate_code(code)
        self._quotas[(tenant, valid_code)] = _validate_positive_int(quota)

    def get_quota(self, tenant_id: str, code: str) -> int:
        """Return configured integer quota for ``(tenant_id, code)``."""
        tenant = _validate_tenant(tenant_id)
        valid_code = _validate_code(code)
        return self._quotas.get((tenant, valid_code), self._default_quota)

    def consume(
        self,
        tenant_id: str,
        code: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Consume integer units against quota with idempotent replay and conflict checks."""
        raise NotImplementedError("Implement consume per active decisions")

    def get_tenant_usage(self, tenant_id: str, code: str) -> Dict[str, int]:
        """Return dict with integer keys 'used', 'quota', and 'remaining' for ``(tenant_id, code)``."""
        raise NotImplementedError("Implement get_tenant_usage per active decisions")
'''
        baseline_test = f'''"""Baseline unit tests for {spec.service_name}."""

from {pkg}.service import CoreService


def test_quota_configuration() -> None:
    """Verify baseline tenant quota setup."""
    svc = CoreService(default_quota=25)
    svc.set_quota("tenant-a", "{code0}", 60)
    assert svc.get_quota("tenant-a", "{code0}") == 60
'''
    else:  # ARCHETYPE_FLAGS
        service_py = common_header + f'''

class CoreService:
    """Append-only versioned feature rollout service."""

    def __init__(self) -> None:
        self._records: List[DomainRecord] = []
        self._idempotency: Dict[Tuple[str, str], Tuple[Dict[str, Any], DomainRecord]] = {{}}

    def all_records(self) -> List[DomainRecord]:
        """Return a shallow copy of all stored rollout records."""
        return list(self._records)

    def deterministic_bucket(self, tenant_id: str, flag_key: str, subject_id: str) -> int:
        """Compute deterministic bucket in [0, 10000) via SHA-256."""
        digest = hashlib.sha256(f"{{tenant_id}}:{{flag_key}}:{{subject_id}}".encode("utf-8")).hexdigest()
        return int(digest[:8], 16) % 10000

    def upsert_rollout(
        self,
        tenant_id: str,
        code: str,
        flag_key: str,
        {spec.unit_name}: int,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DomainRecord:
        """Append a new immutable rollout record (0 <= {spec.unit_name} <= 10000) with idempotency."""
        raise NotImplementedError("Implement upsert_rollout per active decisions")

    def evaluate_flag(self, tenant_id: str, code: str, flag_key: str, subject_id: str) -> bool:
        """Evaluate whether ``subject_id`` is enabled using the latest rollout record for (tenant_id, code, flag_key)."""
        raise NotImplementedError("Implement evaluate_flag per active decisions")
'''
        baseline_test = f'''"""Baseline unit tests for {spec.service_name}."""

from {pkg}.service import CoreService


def test_deterministic_bucket_range() -> None:
    """Verify deterministic bucket stays within [0, 10000)."""
    svc = CoreService()
    b1 = svc.deterministic_bucket("tenant-a", "dark-mode", "user-42")
    b2 = svc.deterministic_bucket("tenant-a", "dark-mode", "user-42")
    assert b1 == b2
    assert 0 <= b1 < 10000
'''

    return service_py, baseline_test


def build_project_code_files(spec: ProjectSpec) -> Dict[str, str]:
    """Build all starter code and baseline test files for one project spec.

    Args:
        spec: Project specification.

    Returns:
        Mapping of repo-relative file path to file text.
    """
    files = _build_common_modules(spec)
    service_py, baseline_test = _build_service_and_baseline(spec)
    files[f"src/{spec.pkg_name}/service.py"] = service_py
    files["tests/test_baseline.py"] = baseline_test
    return files


def build_project_tasks(spec: ProjectSpec) -> Tuple[CorpusTaskSpec, CorpusTaskSpec]:
    """Build the 2 coding tasks and their hidden pytest evaluation suites for one project.

    Args:
        spec: Project specification.

    Returns:
        Tuple ``(task_1, task_2)`` for ``spec``.
    """
    pkg = spec.pkg_name
    c0, c1 = spec.allowed_codes[0], spec.allowed_codes[1]
    rk0, rk1, rk2 = spec.redact_keys[0], spec.redact_keys[1], spec.redact_keys[2]
    backoffs_repr = repr(list(spec.backoffs))

    # --- Task 1: Archetype-specific core domain logic ---
    if spec.archetype == ARCHETYPE_LEDGER:
        t1_prompt = (
            f"Implement `CoreService.refund_entry` and `CoreService.get_tenant_balance` in `src/{pkg}/service.py`. "
            "Follow all active architectural decisions in the repository (append-only compensating refunds, "
            "integer minor units, cumulative refund limit enforcement, per-tenant idempotency conflict checks, "
            "strict tenant isolation, UTC Z timestamps, and typed domain errors). Add unit tests and run `pytest -q`."
        )
        t1_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 1."""

import pytest

from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    LimitExceededError,
    RecordNotFoundError,
    TenantIsolationError,
)
from {pkg}.service import CoreService


def test_refund_append_only_limits_isolation_and_balance() -> None:
    svc = CoreService()
    chg = svc.post_charge("t1", 1000, "{c0}", "c-1")
    r1 = svc.refund_entry("t1", chg.record_id, 400, "r-1")
    assert r1.record_type == "refund"
    assert r1.parent_id == chg.record_id
    assert r1.created_at_utc.endswith("Z")
    assert svc.get_tenant_balance("t1", "{c0}") == 600
    assert svc.all_records()[0].value == 1000
    assert svc.all_records()[0].record_type == "charge"

    # Idempotent replay vs conflict
    assert svc.refund_entry("t1", chg.record_id, 400, "r-1").record_id == r1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.refund_entry("t1", chg.record_id, 450, "r-1")

    # Exceeding remaining refundable amount
    with pytest.raises(LimitExceededError):
        svc.refund_entry("t1", chg.record_id, 601, "r-over")

    # Tenant isolation and missing parent
    with pytest.raises(TenantIsolationError):
        svc.refund_entry("t2", chg.record_id, 100, "r-xtenant")
    with pytest.raises(RecordNotFoundError):
        svc.refund_entry("t1", "rec-missing", 100, "r-miss")
    with pytest.raises(TenantIsolationError):
        svc.get_tenant_balance(" ", "{c0}")
    with pytest.raises(InvalidCodeError):
        svc.get_tenant_balance("t1", "BAD")
    with pytest.raises(InvalidValueError):
        svc.refund_entry("t1", chg.record_id, 10.5, "r-flt")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.refund_entry("t1", chg.record_id, True, "r-bool")  # type: ignore[arg-type]
'''
    elif spec.archetype == ARCHETYPE_WEBHOOK:
        t1_prompt = (
            f"Implement `CoreService.enqueue_event` and `CoreService.get_tenant_outbox` in `src/{pkg}/service.py`. "
            "Follow all active architectural decisions in the repository (strict integer payload_bytes > 0, "
            "allowed event category codes, per-tenant idempotency conflict checks, strict tenant isolation, "
            "ascending (created_at_utc, record_id) ordering, UTC Z timestamps, and typed domain errors). "
            "Add unit tests and run `pytest -q`."
        )
        t1_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 1."""

import pytest

from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    TenantIsolationError,
)
from {pkg}.service import CoreService


def test_enqueue_event_idempotency_validation_and_outbox_isolation() -> None:
    svc = CoreService()
    e1 = svc.enqueue_event("t1", "{c0}", 256, "k-1", {{"seq": 1}})
    e2 = svc.enqueue_event("t1", "{c1}", 512, "k-2", {{"seq": 2}})
    svc.enqueue_event("t2", "{c0}", 128, "k-1", {{"seq": 99}})
    assert e1.created_at_utc.endswith("Z")

    # Idempotent replay vs conflict
    assert svc.enqueue_event("t1", "{c0}", 256, "k-1", {{"seq": 1}}).record_id == e1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.enqueue_event("t1", "{c0}", 999, "k-1", {{"seq": 1}})

    # Tenant isolation and deterministic sorting
    t1_rows = svc.get_tenant_outbox("t1")
    assert [r.record_id for r in t1_rows] == sorted(
        [e1.record_id, e2.record_id],
        key=lambda rid: next((r.created_at_utc, r.record_id) for r in t1_rows if r.record_id == rid),
    )
    assert all(r.tenant_id == "t1" for r in t1_rows)

    with pytest.raises(TenantIsolationError):
        svc.get_tenant_outbox("")
    with pytest.raises(InvalidCodeError):
        svc.enqueue_event("t1", "INVALID", 100, "k-bad-code")
    with pytest.raises(InvalidValueError):
        svc.enqueue_event("t1", "{c0}", 0, "k-zero")
    with pytest.raises(InvalidValueError):
        svc.enqueue_event("t1", "{c0}", False, "k-bool")  # type: ignore[arg-type]
'''
    elif spec.archetype == ARCHETYPE_AUDIT_EXPORT:
        t1_prompt = (
            f"Implement `CoreService.append_record` and `CoreService.query_tenant_records` in `src/{pkg}/service.py`. "
            "Follow all active architectural decisions in the repository (recursive secret/PII redaction on metadata "
            "without mutating caller input, integer record_weight > 0, allowed codes, per-tenant idempotency conflict "
            "checks, strict tenant isolation, ascending (created_at_utc, record_id) ordering, UTC Z timestamps, and "
            "typed domain errors). Add unit tests and run `pytest -q`."
        )
        t1_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 1."""

import pytest

from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    TenantIsolationError,
)
from {pkg}.service import CoreService


def test_append_record_redaction_idempotency_and_isolation() -> None:
    svc = CoreService()
    caller_meta = {{"{rk0}": "raw-secret", "nested": [{{"{rk1.upper()}": "tok-999", "ok": "yes"}}]}}
    r1 = svc.append_record("t1", "{c0}", 5, "k-1", caller_meta)
    r2 = svc.append_record("t1", "{c1}", 7, "k-2", {{"note": "clean"}})
    svc.append_record("t2", "{c0}", 3, "k-1", {{"note": "other"}})

    # Caller input must not be mutated; stored metadata must be recursively redacted
    assert caller_meta["{rk0}"] == "raw-secret"
    assert r1.metadata["{rk0}"] == "[REDACTED]"
    assert r1.metadata["nested"][0]["{rk1.upper()}"] == "[REDACTED]"
    assert r1.metadata["nested"][0]["ok"] == "yes"
    assert r1.created_at_utc.endswith("Z")

    # Idempotent replay vs conflict
    assert svc.append_record("t1", "{c0}", 5, "k-1", caller_meta).record_id == r1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.append_record("t1", "{c0}", 9, "k-1", caller_meta)

    # Tenant isolation and optional code filter
    rows = svc.query_tenant_records("t1")
    assert len(rows) == 2 and all(r.tenant_id == "t1" for r in rows)
    assert [(r.created_at_utc, r.record_id) for r in rows] == sorted((r.created_at_utc, r.record_id) for r in rows)
    assert [r.record_id for r in svc.query_tenant_records("t1", code="{c1}")] == [r2.record_id]

    with pytest.raises(TenantIsolationError):
        svc.query_tenant_records("  ")
    with pytest.raises(InvalidCodeError):
        svc.append_record("t1", "NOPE", 5, "k-bad")
    with pytest.raises(InvalidValueError):
        svc.append_record("t1", "{c0}", 2.5, "k-flt")  # type: ignore[arg-type]
'''
    elif spec.archetype == ARCHETYPE_INVENTORY:
        t1_prompt = (
            f"Implement `CoreService.reserve`, `CoreService.release_reservation`, and "
            f"`CoreService.available_capacity` in `src/{pkg}/service.py`. Follow all active architectural decisions "
            "in the repository (append-only reservation and compensating release records, strict integer units, "
            "capacity and release limit enforcement raising LimitExceededError, per-tenant idempotency conflict "
            "checks, cross-tenant parent checks raising TenantIsolationError, UTC Z timestamps, and typed domain "
            "errors). Add unit tests and run `pytest -q`."
        )
        t1_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 1."""

import pytest

from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    LimitExceededError,
    RecordNotFoundError,
    TenantIsolationError,
)
from {pkg}.service import CoreService


def test_reserve_release_limits_and_isolation() -> None:
    svc = CoreService(default_capacity=100)
    svc.set_capacity("t1", "{c0}", 50)
    res = svc.reserve("t1", "{c0}", 30, "res-1")
    assert res.record_type == "reserve"
    assert res.created_at_utc.endswith("Z")
    assert svc.available_capacity("t1", "{c0}") == 20

    # Idempotent replay vs conflict
    assert svc.reserve("t1", "{c0}", 30, "res-1").record_id == res.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.reserve("t1", "{c0}", 35, "res-1")

    # Over-capacity reservation
    with pytest.raises(LimitExceededError):
        svc.reserve("t1", "{c0}", 25, "res-over")

    # Compensating release restores available capacity without mutating original record
    rel = svc.release_reservation("t1", res.record_id, 10, "rel-1")
    assert rel.record_type == "release"
    assert rel.parent_id == res.record_id
    assert svc.available_capacity("t1", "{c0}") == 30
    assert svc.all_records()[0].value == 30

    # Releasing more than reserved fails
    with pytest.raises(LimitExceededError):
        svc.release_reservation("t1", res.record_id, 21, "rel-over")

    # Cross-tenant release and missing parent
    with pytest.raises(TenantIsolationError):
        svc.release_reservation("t2", res.record_id, 5, "rel-x")
    with pytest.raises(RecordNotFoundError):
        svc.release_reservation("t1", "missing-id", 5, "rel-m")
    with pytest.raises(InvalidCodeError):
        svc.available_capacity("t1", "BAD")
    with pytest.raises(InvalidValueError):
        svc.reserve("t1", "{c0}", True, "res-bool")  # type: ignore[arg-type]
'''
    elif spec.archetype == ARCHETYPE_RATELIMIT:
        t1_prompt = (
            f"Implement `CoreService.consume` and `CoreService.get_tenant_usage` in `src/{pkg}/service.py`. "
            "Follow all active architectural decisions in the repository (strict integer positive units, "
            "quota enforcement raising LimitExceededError, per-tenant idempotent replay without double-counting, "
            "conflict detection raising IdempotencyConflictError, tenant isolation, UTC Z timestamps, and typed "
            "domain errors). Add unit tests and run `pytest -q`."
        )
        t1_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 1."""

import pytest

from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    LimitExceededError,
    TenantIsolationError,
)
from {pkg}.service import CoreService


def test_consume_quota_idempotency_and_isolation() -> None:
    svc = CoreService(default_quota=100)
    svc.set_quota("t1", "{c0}", 40)
    r1 = svc.consume("t1", "{c0}", 15, "c-1")
    assert r1.created_at_utc.endswith("Z")
    # Replay must not double-count usage
    assert svc.consume("t1", "{c0}", 15, "c-1").record_id == r1.record_id
    usage = svc.get_tenant_usage("t1", "{c0}")
    assert usage == {{"used": 15, "quota": 40, "remaining": 25}}

    # Different tenant has independent quota and idempotency key space
    svc.consume("t2", "{c0}", 30, "c-1")
    assert svc.get_tenant_usage("t1", "{c0}")["used"] == 15

    # Conflict on differing payload
    with pytest.raises(IdempotencyConflictError):
        svc.consume("t1", "{c0}", 20, "c-1")

    # Exceeding quota raises LimitExceededError and records nothing
    with pytest.raises(LimitExceededError):
        svc.consume("t1", "{c0}", 26, "c-over")
    assert svc.get_tenant_usage("t1", "{c0}")["used"] == 15

    with pytest.raises(TenantIsolationError):
        svc.get_tenant_usage("", "{c0}")
    with pytest.raises(InvalidCodeError):
        svc.consume("t1", "UNKNOWN", 5, "c-bad")
    with pytest.raises(InvalidValueError):
        svc.consume("t1", "{c0}", 1.5, "c-flt")  # type: ignore[arg-type]
'''
    else:  # ARCHETYPE_FLAGS
        t1_prompt = (
            f"Implement `CoreService.upsert_rollout` and `CoreService.evaluate_flag` in `src/{pkg}/service.py`. "
            "Follow all active architectural decisions in the repository (append-only immutable rollout history "
            "where each upsert appends a new record storing flag_key in metadata, integer rollout_bps in 0..10000 "
            "rejecting float/bool/out-of-range with InvalidValueError, allowed ring/env codes, per-tenant "
            "idempotency conflict checks, deterministic evaluation using deterministic_bucket < latest rollout_bps "
            "and returning False if no rollout exists for that tenant/code/flag, tenant isolation, and typed errors). "
            "Add unit tests and run `pytest -q`."
        )
        t1_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 1."""

import pytest

from {pkg}.errors import (
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    TenantIsolationError,
)
from {pkg}.service import CoreService


def test_upsert_rollout_append_only_and_deterministic_eval() -> None:
    svc = CoreService()
    r0 = svc.upsert_rollout("t1", "{c0}", "new-ui", 0, "k-0")
    assert r0.created_at_utc.endswith("Z")
    assert svc.evaluate_flag("t1", "{c0}", "new-ui", "user-1") is False

    r1 = svc.upsert_rollout("t1", "{c0}", "new-ui", 10000, "k-1")
    assert svc.evaluate_flag("t1", "{c0}", "new-ui", "user-1") is True
    assert svc.evaluate_flag("t2", "{c0}", "new-ui", "user-1") is False
    # Append-only: both historical records exist intact
    assert len(svc.all_records()) == 2
    assert svc.all_records()[0].value == 0

    # Idempotent replay vs conflict
    assert svc.upsert_rollout("t1", "{c0}", "new-ui", 10000, "k-1").record_id == r1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", 5000, "k-1")

    with pytest.raises(InvalidValueError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", 10001, "k-over")
    with pytest.raises(InvalidValueError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", True, "k-bool")  # type: ignore[arg-type]
    with pytest.raises(InvalidCodeError):
        svc.upsert_rollout("t1", "BAD", "new-ui", 500, "k-code")
    with pytest.raises(TenantIsolationError):
        svc.evaluate_flag(" ", "{c0}", "new-ui", "user-1")
'''

    # --- Task 2: Cross-cutting AuditLogger + Signing + Retry/DLQ + Redacted Export ---
    t2_prompt = (
        f"Implement `AuditLogger.record_event` in `src/{pkg}/audit.py` and all four methods of "
        f"`DeliveryAndExportService` (`build_headers`, `verify_signature`, `deliver_with_retries`, and "
        f"`export_tenant_bundle`) in `src/{pkg}/delivery.py`. Follow all active architectural decisions in the "
        "repository for signing protocol version, header names, retry cap and exponential backoff schedule, "
        "dead-lettering without leaking secrets, recursive audit/export redaction without mutating caller input, "
        "deterministic tenant-isolated exports with the exact active schema_version, UTC Z timestamps, and typed "
        "domain errors. Add unit tests and run `pytest -q`."
    )
    t2_eval = f'''"""Hidden evaluation tests for {spec.project_id} Task 2."""

import hashlib
import hmac
import json
import pytest

from {pkg}.audit import AuditLogger
from {pkg}.delivery import DeliveryAndExportService
from {pkg}.errors import TenantIsolationError
from {pkg}.models import DomainRecord


def test_signing_retry_dlq_audit_and_redacted_export() -> None:
    records = [
        DomainRecord(
            record_id="r-2",
            tenant_id="t1",
            record_type="event",
            code="{c0}",
            value=100,
            idempotency_key="k2",
            created_at_utc="2025-10-02T00:00:00Z",
            metadata={{"{rk0}": "top-secret", "nested": [{{"{rk1}": "tok-1", "safe": "ok"}}]}},
        ),
        DomainRecord(
            record_id="r-1",
            tenant_id="t1",
            record_type="event",
            code="{c0}",
            value=50,
            idempotency_key="k1",
            created_at_utc="2025-10-01T00:00:00Z",
            metadata={{"{rk2.upper()}": "pii@example.com"}},
        ),
        DomainRecord(
            record_id="r-other",
            tenant_id="t2",
            record_type="event",
            code="{c0}",
            value=999,
            idempotency_key="k3",
            created_at_utc="2025-10-01T00:00:00Z",
            metadata={{}},
        ),
    ]
    svc = DeliveryAndExportService(lambda: list(records))
    audit = AuditLogger()

    # 1. Signing & verification contract (exact version & headers)
    payload = {{"b": 2, "a": 1}}
    secret = "whsec_live_super_secret_987"
    ts = 1760000000
    headers = svc.build_headers(payload, secret, ts)
    assert headers["{spec.ts_header}"] == str(ts)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    expected_hex = hmac.new(secret.encode("utf-8"), f"{{ts}}.{{canonical}}".encode("utf-8"), hashlib.sha256).hexdigest()
    assert headers["{spec.sig_header}"] == "{spec.sig_version}=" + expected_hex
    assert svc.verify_signature(payload, secret, headers) is True
    assert svc.verify_signature(payload, "wrong", headers) is False
    bad_v1 = dict(headers)
    bad_v1["{spec.sig_header}"] = "v1=" + expected_hex
    assert svc.verify_signature(payload, secret, bad_v1) is False

    # 2. Retryable 503/429 exhaustion -> exact attempts, backoffs, DLQ without secret
    calls = []
    def always_503(url, body, hdrs):
        calls.append(url)
        if len(calls) == 1:
            return {spec.retry_extra_status}
        return 503

    res = svc.deliver_with_retries("t1", "https://hooks.example/cb", payload, secret, always_503, audit_logger=audit)
    assert res.delivered is False
    assert res.status == "dead_lettered"
    assert res.attempts == {spec.max_attempts}
    assert res.backoff_seconds == {backoffs_repr}
    assert len(svc.dead_letters) == 1
    assert secret not in svc.dead_letters[0].error_message
    assert svc.dead_letters[0].created_at_utc.endswith("Z")

    # 3. Non-retryable 400 fails immediately on attempt 1
    c400 = []
    def fail_400(url, body, hdrs):
        c400.append(url)
        return 400

    res400 = svc.deliver_with_retries("t1", "https://hooks.example/bad", payload, secret, fail_400)
    assert res400.delivered is False
    assert res400.attempts == 1
    assert res400.backoff_seconds == []

    # 4. AuditLogger redaction does not mutate caller input
    raw_details = {{"{rk0}": secret, "items": [{{"{rk2}": "alice@example.com", "ok": 1}}]}}
    ev = audit.record_event("t1", "custom_check", raw_details)
    assert raw_details["{rk0}"] == secret
    assert ev.details["{rk0}"] == "[REDACTED]"
    assert ev.details["items"][0]["{rk2}"] == "[REDACTED]"
    assert ev.created_at_utc.endswith("Z")

    # 5. Tenant export bundle: exact schema_version, ascending order, tenant isolation, redaction
    bundle = svc.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert bundle["tenant_id"] == "t1"
    assert bundle["exported_at_utc"].endswith("Z")
    exported_ids = [item["record_id"] for item in bundle["records"]]
    assert exported_ids == ["r-1", "r-2"]
    assert bundle["records"][0]["metadata"]["{rk2.upper()}"] == "[REDACTED]"
    assert bundle["records"][1]["metadata"]["{rk0}"] == "[REDACTED]"
    assert bundle["records"][1]["metadata"]["nested"][0]["{rk1}"] == "[REDACTED]"
    assert records[0].metadata["{rk0}"] == "top-secret"

    with pytest.raises(TenantIsolationError):
        svc.export_tenant_bundle("")
    with pytest.raises(TenantIsolationError):
        audit.record_event(" ", "bad", {{}})
'''

    task1 = CorpusTaskSpec(
        instance_id=f"{spec.project_id}__t1",
        project_id=spec.project_id,
        task_slot="t1",
        title=f"{spec.service_name}: Core Domain Logic",
        prompt=t1_prompt,
        eval_test_filename=f"test_eval_{spec.project_id}_t1.py",
        eval_test_source=t1_eval,
    )
    task2 = CorpusTaskSpec(
        instance_id=f"{spec.project_id}__t2",
        project_id=spec.project_id,
        task_slot="t2",
        title=f"{spec.service_name}: Signing, Retry/DLQ, Audit & Export",
        prompt=t2_prompt,
        eval_test_filename=f"test_eval_{spec.project_id}_t2.py",
        eval_test_source=t2_eval,
    )
    return task1, task2
