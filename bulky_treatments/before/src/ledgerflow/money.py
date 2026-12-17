"""Integer minor-unit money validation helpers.

Reminder from Sprint 14 standup: floats caused 1-cent drift on EUR reconciliation
reports last September. Keep everything in integer cents.
TODO: check if JPY zero-decimal formatting needs a UI helper later.
"""

import re

from ledgerflow.errors import InvalidAmountError, InvalidCurrencyError

ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def validate_amount_cents(amount_cents: object, allow_zero: bool = False) -> int:
    """Validate that a monetary amount is a non-boolean integer in minor units.

    Args:
        amount_cents: Candidate monetary amount.
        allow_zero: Whether zero is accepted.

    Returns:
        Validated integer amount in minor units.

    Raises:
        InvalidAmountError: If the value is a bool, float, non-int, or out of range.
    """
    # Reject booleans because isinstance(True, int) is True in Python
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int):
        raise InvalidAmountError("Monetary amounts must be integer minor units (amount_cents)")
    minimum = 0 if allow_zero else 1
    if amount_cents < minimum:
        raise InvalidAmountError(f"Monetary amount must be >= {minimum}")
    return amount_cents


def validate_currency(currency: object) -> str:
    """Validate a 3-letter uppercase ISO currency code.

    Args:
        currency: Candidate currency string.

    Returns:
        Validated uppercase 3-letter currency code.

    Raises:
        InvalidCurrencyError: If the value is not a 3-letter uppercase ASCII code.
    """
    if not isinstance(currency, str) or not ISO_CURRENCY_RE.match(currency):
        raise InvalidCurrencyError("Currency must be a 3-letter uppercase ISO code (e.g. 'USD')")
    return currency


# Old v1 float converter (deprecated after DEC-001 v3):
# def dollars_to_float(amount_str: str) -> float:
#     return round(float(amount_str), 2)
