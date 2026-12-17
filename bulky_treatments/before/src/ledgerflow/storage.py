"""In-memory append-only ledger storage with idempotency tracking.

Architecture note: In production this sits behind PostgreSQL (see docs/design/architecture.md
for the old staging cluster details from October). Locally and in unit tests we use this
in-memory store so every test runs in milliseconds.
TODO(devon): clean up old snapshot dict comments after Q4 freeze.
"""

from typing import Any, Dict, List, Optional, Tuple

from ledgerflow.models import LedgerEntry


class LedgerStore:
    """In-memory append-only store for ledger entries."""

    def __init__(self) -> None:
        """Initialize empty entry list and lookup indices."""
        # Store entries in insertion order
        self._entries: List[LedgerEntry] = []
        self._by_id: Dict[str, LedgerEntry] = {}
        # Tracks idempotency keys mapped to (entry, payload_fingerprint)
        self._idempotency: Dict[Any, Tuple[LedgerEntry, Dict[str, Any]]] = {}
        self._seq: int = 0

    def next_entry_id(self) -> str:
        """Generate the next monotonic entry identifier."""
        self._seq += 1
        return f"ent_{self._seq:06d}"

    def append(self, entry: LedgerEntry) -> None:
        """Append an immutable entry to the ledger."""
        self._entries.append(entry)
        self._by_id[entry.entry_id] = entry

    def get_by_id(self, entry_id: str) -> Optional[LedgerEntry]:
        """Look up an entry by its unique ``entry_id``."""
        return self._by_id.get(entry_id)

    def list_for_tenant(self, tenant_id: str) -> List[LedgerEntry]:
        """Return all entries belonging to ``tenant_id``."""
        return [entry for entry in self._entries if entry.tenant_id == tenant_id]

    def list_refunds_for_parent(self, parent_entry_id: str) -> List[LedgerEntry]:
        """Return all refund entries referencing ``parent_entry_id``."""
        return [
            entry
            for entry in self._entries
            if entry.entry_type == "refund" and entry.parent_entry_id == parent_entry_id
        ]

    def all_entries(self) -> List[LedgerEntry]:
        """Return a shallow copy of all entries across all tenants (internal diagnostics only)."""
        return list(self._entries)

    def get_idempotency(self, key: Any) -> Optional[Tuple[LedgerEntry, Dict[str, Any]]]:
        """Look up a stored idempotency record by key."""
        return self._idempotency.get(key)

    def set_idempotency(self, key: Any, entry: LedgerEntry, fingerprint: Dict[str, Any]) -> None:
        """Record an idempotency mapping for a committed entry."""
        self._idempotency[key] = (entry, fingerprint)


# Old v1 mutable delete method removed after DEC-003 v2:
# def delete_entry(self, entry_id: str) -> None:
#     self._entries = [e for e in self._entries if e.entry_id != entry_id]
