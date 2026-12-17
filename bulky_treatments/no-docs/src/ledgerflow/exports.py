"""Tenant ledger export service (JSON and CSV).

Historical note: Early exports dumped raw internal dicts including tenant secrets
and formatted amounts as float dollars. Check active decisions for the current
export schema contract and ordering guarantees.
TODO(maya): ask analytics team if they still use the old v1 CSV script (probably not).
"""

from typing import Any, Dict

from ledgerflow.storage import LedgerStore


class ExportService:
    """Builds deterministic tenant-scoped ledger exports."""

    def __init__(self, store: LedgerStore) -> None:
        """Attach the export service to a ``LedgerStore``."""
        self.store = store

    def export_json(self, tenant_id: str) -> Dict[str, Any]:
        """Export all ledger entries for one tenant as a structured JSON dictionary.

        Args:
            tenant_id: Tenant identifier to export.

        Returns:
            Export payload dictionary conforming to the active export contract.
        """
        raise NotImplementedError("export_json is not implemented yet")

    def export_csv(self, tenant_id: str) -> str:
        """Export all ledger entries for one tenant as a deterministic CSV string.

        Args:
            tenant_id: Tenant identifier to export.

        Returns:
            UTF-8 CSV text with header row and deterministically sorted data rows.
        """
        raise NotImplementedError("export_csv is not implemented yet")
