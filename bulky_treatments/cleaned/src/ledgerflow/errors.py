"""Domain exception hierarchy for LedgerFlow."""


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
