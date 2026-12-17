"""UTC timestamp helpers for LedgerFlow."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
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
    utc_dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(value: str) -> datetime:
    """Parse a canonical UTC ISO-8601 timestamp string ending in ``Z``."""
    if not value.endswith("Z"):
        raise ValueError(f"Expected UTC timestamp ending in 'Z', got {value!r}")
    return datetime.fromisoformat(value[:-1] + "+00:00")
