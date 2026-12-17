"""Structured audit logging for LedgerFlow.

Historical note: Before Q3 2025, audit logs dumped raw kwargs straight to stdout.
Security flagged customer_email and signing_secret leaks during the October review.
TODO(priya): confirm whether staging log shipper still drops nested dicts > 16KB.
"""

from typing import Any, Dict, List

from ledgerflow.clock import format_utc_iso, utc_now
from ledgerflow.models import AuditEvent


class AuditLogger:
    """In-memory structured audit logger."""

    def __init__(self) -> None:
        """Initialize an empty audit log buffer."""
        self.events: List[AuditEvent] = []
        self._seq: int = 0

    def record_event(self, tenant_id: str, action: str, details: Dict[str, Any]) -> AuditEvent:
        """Record a structured audit event for a tenant.

        Args:
            tenant_id: Owning tenant identifier.
            action: Short event action name.
            details: Event metadata dictionary.

        Returns:
            Stored ``AuditEvent``.
        """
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
