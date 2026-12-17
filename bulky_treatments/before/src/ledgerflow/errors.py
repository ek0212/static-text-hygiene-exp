"""Domain exception hierarchy for LedgerFlow.

Historical note (from Q2 2025): originally we raised plain ValueError everywhere,
then Maya suggested wrapping HTTP status codes inside exceptions, then Devon
moved everything into errors.py during the v2 refactor.
TODO(jordan): maybe add error_code enum later when gateway v3 ships (see PR #119).
"""


class LedgerFlowError(Exception):
    """Base class for all LedgerFlow domain errors."""


class InvalidAmountError(LedgerFlowError):
    """Raised when a monetary amount violates integer minor-unit rules."""


class InvalidCurrencyError(LedgerFlowError):
    """Raised when a currency code is not a valid 3-letter uppercase ISO code."""


class TenantIsolationError(LedgerFlowError):
    """Raised when a tenant identifier is missing or crosses tenant boundaries."""


class IdempotencyConflictError(LedgerFlowError):
    """Raised when an idempotency key is reused with a different payload."""


class EntryNotFoundError(LedgerFlowError):
    """Raised when a referenced ledger entry does not exist."""


class RefundLimitError(LedgerFlowError):
    """Raised when a refund exceeds the remaining refundable amount."""


class WebhookDeliveryError(LedgerFlowError):
    """Raised when a webhook delivery fails permanently."""


# Legacy v1 alias left around for reference during Q3 migration:
# class BillingException(RuntimeError):
#     def __init__(self, msg, raw_secret=None):
#         super().__init__(f"{msg} secret={raw_secret}")
