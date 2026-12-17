"""Starter baseline tests verifying core LedgerFlow helpers work out of the box."""

from datetime import datetime, timezone

import pytest

from ledgerflow.api import LedgerService
from ledgerflow.clock import format_utc_iso, parse_utc_iso
from ledgerflow.errors import InvalidAmountError, InvalidCurrencyError
from ledgerflow.money import validate_amount_cents, validate_currency


def test_format_and_parse_utc_iso_roundtrip() -> None:
    """UTC formatting produces a Z suffix and round-trips cleanly."""
    dt = datetime(2026, 1, 15, 12, 30, 45, tzinfo=timezone.utc)
    text = format_utc_iso(dt)
    assert text == "2026-01-15T12:30:45Z"
    assert parse_utc_iso(text) == dt


def test_validate_money_helpers_accept_valid_and_reject_invalid() -> None:
    """Money helpers enforce integer cents and uppercase ISO currencies."""
    assert validate_amount_cents(2500) == 2500
    assert validate_currency("USD") == "USD"
    with pytest.raises(InvalidAmountError):
        validate_amount_cents(12.50)
    with pytest.raises(InvalidAmountError):
        validate_amount_cents(True)
    with pytest.raises(InvalidCurrencyError):
        validate_currency("usd")


def test_post_entry_basic_happy_path() -> None:
    """Posting a valid charge stores an immutable entry in the ledger."""
    service = LedgerService()
    entry = service.post_entry("tenant_a", 1500, "USD", "idem-1")
    assert entry.tenant_id == "tenant_a"
    assert entry.amount_cents == 1500
    assert entry.entry_type == "charge"
    assert entry.created_at_utc.endswith("Z")
