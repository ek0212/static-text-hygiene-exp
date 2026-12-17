"""Data models for LedgerFlow entries, audit events, webhooks, and balances.

Note: Keep dataclasses plain stdlib so tests run without pydantic or ORM installs.
TODO(maya): verify if we still need extra_tags from the Q3 pilot (probably not).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class LedgerEntry:
    """Immutable append-only ledger entry."""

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
    """Structured audit log record."""

    event_id: str
    tenant_id: str
    action: str
    created_at_utc: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DeliveryResult:
    """Outcome of a webhook delivery attempt sequence."""

    delivered: bool
    status: str
    attempts: int
    last_status_code: Optional[int]
    backoff_seconds: List[int] = field(default_factory=list)
    error_message: Optional[str] = None


@dataclass(frozen=True)
class DeadLetterRecord:
    """Record stored when a webhook exhausts retries or fails permanently."""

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
    """Tenant balance summary for one currency in integer minor units."""

    tenant_id: str
    currency: str
    gross_cents: int
    refunded_cents: int
    net_cents: int
    entry_count: int
