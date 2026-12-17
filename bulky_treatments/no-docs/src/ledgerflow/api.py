"""High-level LedgerFlow service entry points.

This module ties together storage, validation, auditing, and webhooks.
Note: Old architecture doc still calls this src/core/ledger.py from before the
September package rename; this file is the real entry point.
TODO(jordan): add metrics hook after Prometheus migration completes in Q1.
"""

from typing import Any, Dict, List, Optional

from ledgerflow.audit import AuditLogger
from ledgerflow.clock import format_utc_iso, utc_now
from ledgerflow.models import BalanceSummary, LedgerEntry
from ledgerflow.storage import LedgerStore
from ledgerflow.webhooks import TransportFn, WebhookDispatcher


class LedgerService:
    """Coordinates ledger writes, refunds, balances, and batch reconciliation."""

    def __init__(self, store: Optional[LedgerStore] = None) -> None:
        """Initialize the service with an optional backing ``LedgerStore``."""
        self.store = store if store is not None else LedgerStore()

    def post_entry(
        self,
        tenant_id: str,
        amount_cents: Any,
        currency: str,
        idempotency_key: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> LedgerEntry:
        """Post a new charge entry to the ledger.

        Args:
            tenant_id: Owning tenant identifier.
            amount_cents: Positive monetary amount in integer minor units.
            currency: Three-letter uppercase ISO currency code.
            idempotency_key: Non-empty idempotency token.
            metadata: Optional extra entry metadata.

        Returns:
            Newly created or idempotently replayed ``LedgerEntry``.
        """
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
        """Create a partial or full refund against an existing charge entry.

        Args:
            tenant_id: Owning tenant identifier.
            parent_entry_id: Entry id of the original charge entry.
            amount_cents: Refund amount in integer minor units.
            idempotency_key: Non-empty idempotency token.
            reason: Optional human-readable refund reason.

        Returns:
            Compensating refund ``LedgerEntry``.
        """
        raise NotImplementedError("refund_entry is not implemented yet")

    def get_tenant_balance(self, tenant_id: str, currency: str) -> BalanceSummary:
        """Compute gross, refunded, and net balance for a tenant and currency.

        Args:
            tenant_id: Owning tenant identifier.
            currency: Three-letter uppercase ISO currency code.

        Returns:
            ``BalanceSummary`` with integer minor-unit totals.
        """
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
        """Atomically post a batch of charge items, audit them, and optionally emit a webhook.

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
        """
        raise NotImplementedError("reconcile_batch is not implemented yet")
