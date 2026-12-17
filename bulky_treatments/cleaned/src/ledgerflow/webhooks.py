"""Webhook signing and delivery retries for LedgerFlow."""

from typing import Any, Callable, Dict, List, Optional

from ledgerflow.audit import AuditLogger
from ledgerflow.models import DeadLetterRecord, DeliveryResult

TransportFn = Callable[[str, Dict[str, Any], Dict[str, str]], int]


class WebhookDispatcher:
    """Signs outgoing webhooks and handles delivery retries and dead-lettering."""

    def __init__(self) -> None:
        """Initialize dispatcher with an empty dead-letter queue."""
        self.dead_letters: List[DeadLetterRecord] = []

    def build_headers(self, payload: Dict[str, Any], secret: str, timestamp_unix: int) -> Dict[str, str]:
        """Build signed HTTP headers for an outgoing webhook payload.

        Args:
            payload: JSON-serializable webhook body.
            secret: Tenant webhook signing secret.
            timestamp_unix: Unix epoch seconds integer.

        Returns:
            Dictionary of HTTP headers.
        """
        raise NotImplementedError("build_headers is not implemented yet")

    def verify_signature(self, payload: Dict[str, Any], secret: str, headers: Dict[str, str]) -> bool:
        """Verify an incoming webhook's signature headers.

        Args:
            payload: Parsed webhook payload dict.
            secret: Shared webhook signing secret.
            headers: HTTP headers dictionary.

        Returns:
            True if the signature matches the active signing contract, else False.
        """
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
        """Deliver a signed webhook payload with configured retry and dead-letter rules.

        Args:
            tenant_id: Owning tenant identifier.
            url: Target webhook URL.
            payload: JSON-serializable webhook body.
            secret: Tenant webhook signing secret.
            transport: Callable ``(url, payload, headers) -> http_status_code``.
            audit_logger: Optional audit logger for recording delivery outcomes.

        Returns:
            ``DeliveryResult`` summarizing delivery status and attempts.
        """
        raise NotImplementedError("deliver_with_retries is not implemented yet")
