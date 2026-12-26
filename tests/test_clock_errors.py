from datetime import date, datetime, timedelta, timezone

import pytest

from app import clock
from app.errors import AppError, ErrorCode


def test_clock_can_be_replaced_and_uses_india_time():
    clock.set_clock(clock.FixedClock(datetime(2026, 12, 31, 19, 0, tzinfo=timezone.utc)))
    assert clock.today() == date(2027, 1, 1)
    assert clock.now().utcoffset() == timedelta(hours=5, minutes=30)


def test_system_clock_is_in_india_time():
    assert clock.now().utcoffset() == timedelta(hours=5, minutes=30)


def test_naive_time_is_refused():
    with pytest.raises(ValueError):
        clock.FixedClock(datetime(2026, 12, 25))


def test_error_codes_are_stable():
    assert [code.value for code in ErrorCode] == (
        "INVALID_AMOUNT BELOW_MINIMUM ABOVE_MAXIMUM PRICE_UNAVAILABLE "
        "QUOTE_NOT_FOUND QUOTE_EXPIRED IDEMPOTENCY_CONFLICT START_DATE_IN_PAST "
        "SIP_NOT_FOUND INVALID_STATE INVALID_REQUEST MESSAGE_TOO_LONG NOT_FOUND "
        "METHOD_NOT_ALLOWED DATABASE_BUSY INTERNAL_ERROR"
    ).split()
    error = AppError(ErrorCode.SIP_NOT_FOUND, "No such SIP")
    assert (error.code, error.message) == ("SIP_NOT_FOUND", "No such SIP")
