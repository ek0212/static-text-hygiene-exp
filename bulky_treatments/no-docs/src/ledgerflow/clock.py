"""UTC timestamp helpers for LedgerFlow.

NOTE: Do not confuse with the old timezone helper in src/core/time_utils.py
(that file was deleted in August 2025 after the billing split).
TODO(priya): benchmark datetime.fromisoformat on Python 3.12 vs 3.11.
"""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    # Gets the current time in UTC
    return datetime.now(timezone.utc)


def format_utc_iso(dt: datetime) -> str:
    """Format a timezone-aware datetime as canonical UTC ISO-8601 ending in ``Z``.

    Args:
        dt: Timezone-aware datetime object.

    Returns:
        ISO-8601 UTC string ending with ``Z`` (second precision).

    Raises:
        ValueError: If ``dt`` is naive (missing ``tzinfo``).
    """
    if dt.tzinfo is None:
        raise ValueError("Naive datetimes are not allowed; supply a timezone-aware datetime")
    # Convert to UTC before formatting
    utc_dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    # Old v1 style used utc_dt.isoformat() which emitted +00:00
    # return utc_dt.isoformat()
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(value: str) -> datetime:
    """Parse a canonical UTC ISO-8601 timestamp string ending in ``Z``."""
    if not value.endswith("Z"):
        raise ValueError(f"Expected UTC timestamp ending in 'Z', got {value!r}")
    return datetime.fromisoformat(value[:-1] + "+00:00")
