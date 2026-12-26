"""Calendar rules for recurring purchases. Pure functions, no clock."""

import calendar
from datetime import date, timedelta

_DAYS = {"daily": 1, "weekly": 7}


def anchor_for(frequency: str, start: date, day_of_month: int | None = None) -> int:
    """0 for daily, weekday (Monday 0) for weekly, day of month for monthly."""
    if frequency == "daily":
        return 0
    if frequency == "weekly":
        return start.weekday()
    return day_of_month or start.day


def _in_month(year: int, month: int, anchor: int) -> date:
    """The anchor day in that month, or the last day of a shorter month."""
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1]))


def _month_after(current: date, anchor: int) -> date:
    year, month = divmod(current.year * 12 + current.month, 12)
    return _in_month(year, month + 1, anchor)


def first_due(frequency: str, anchor: int, on_or_after: date) -> date:
    if frequency == "daily":
        return on_or_after
    if frequency == "weekly":
        return on_or_after + timedelta(days=(anchor - on_or_after.weekday()) % 7)
    candidate = _in_month(on_or_after.year, on_or_after.month, anchor)
    if candidate >= on_or_after:
        return candidate
    return _month_after(on_or_after, anchor)


def next_due(frequency: str, anchor: int, current: date) -> date:
    """The scheduled date that follows the scheduled date `current`."""
    if frequency == "monthly":
        return _month_after(current, anchor)
    return current + timedelta(days=_DAYS[frequency])
