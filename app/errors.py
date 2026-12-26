from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_AMOUNT = "INVALID_AMOUNT"
    BELOW_MINIMUM = "BELOW_MINIMUM"
    ABOVE_MAXIMUM = "ABOVE_MAXIMUM"
    PRICE_UNAVAILABLE = "PRICE_UNAVAILABLE"
    QUOTE_NOT_FOUND = "QUOTE_NOT_FOUND"
    QUOTE_EXPIRED = "QUOTE_EXPIRED"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    START_DATE_IN_PAST = "START_DATE_IN_PAST"
    SIP_NOT_FOUND = "SIP_NOT_FOUND"
    INVALID_STATE = "INVALID_STATE"
    INVALID_REQUEST = "INVALID_REQUEST"
    MESSAGE_TOO_LONG = "MESSAGE_TOO_LONG"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    DATABASE_BUSY = "DATABASE_BUSY"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """A rejected request. `code` is stable, `message` is for people."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
