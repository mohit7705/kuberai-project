"""Exact money and gold arithmetic. Decimal in code, integers in storage."""

import re
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal, localcontext

from app.errors import AppError, ErrorCode

GST_MULTIPLIER = Decimal("1.03")
RUPEE_STEP = Decimal("0.01")
GRAM_STEP = Decimal("0.0001")
PAISE_PER_RUPEE = Decimal("100")
E4_PER_GRAM = Decimal("10000")

_PRECISION = 50
_MAX_INPUT_LENGTH = 30
_PLAIN_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


@dataclass(frozen=True)
class Breakup:
    amount: Decimal
    taxable: Decimal
    gst: Decimal
    grams: Decimal
    rate: Decimal


def _invalid(message: str) -> AppError:
    return AppError(ErrorCode.INVALID_AMOUNT, message)


def _parse(value: str | int | Decimal, places: int, label: str) -> Decimal:
    """Turn input into a positive Decimal. Never rounds, never drops a sign."""
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise _invalid(f"{label} must be given as a decimal string")
    if isinstance(value, str):
        if len(value) > _MAX_INPUT_LENGTH or not _PLAIN_NUMBER.fullmatch(value):
            raise _invalid(f"{label} must be a plain number such as 500 or 500.50")
    number = Decimal(value)
    if not number.is_finite():
        raise _invalid(f"{label} must be a finite number")
    if number <= 0:
        raise _invalid(f"{label} must be more than zero")
    if -number.as_tuple().exponent > places:
        raise _invalid(f"{label} can have at most {places} decimal places")
    return number


def parse_rupees(value: str | int | Decimal, label: str = "Amount") -> Decimal:
    return _parse(value, 2, label)


def parse_grams(value: str | int | Decimal) -> Decimal:
    return _parse(value, 4, "Grams")


def _check_limits(amount: Decimal, minimum: Decimal, maximum: Decimal) -> None:
    if amount < minimum:
        raise AppError(
            ErrorCode.BELOW_MINIMUM, f"The minimum order is ₹{format_rupees(minimum)}"
        )
    if amount > maximum:
        raise AppError(
            ErrorCode.ABOVE_MAXIMUM, f"The maximum order is ₹{format_rupees(maximum)}"
        )


def validate_order_amount(
    value: str | int | Decimal, minimum: Decimal, maximum: Decimal
) -> Decimal:
    amount = parse_rupees(value)
    _check_limits(amount, minimum, maximum)
    return amount.quantize(RUPEE_STEP)


def _split_gst(amount: Decimal) -> tuple[Decimal, Decimal]:
    taxable = (amount / GST_MULTIPLIER).quantize(RUPEE_STEP, rounding=ROUND_HALF_UP)
    return taxable, amount - taxable


def breakup_for_amount(
    amount: str | int | Decimal,
    rate: str | int | Decimal,
    minimum: Decimal,
    maximum: Decimal,
) -> Breakup:
    """Buy by rupees. The amount includes GST."""
    with localcontext() as context:
        context.prec = _PRECISION
        rupees = parse_rupees(amount)
        price = parse_rupees(rate, "Rate")
        _check_limits(rupees, minimum, maximum)
        rupees = rupees.quantize(RUPEE_STEP)
        taxable, gst = _split_gst(rupees)
        grams = (taxable / price).quantize(GRAM_STEP, rounding=ROUND_DOWN)
        if grams <= 0:
            raise _invalid("This amount is too small to buy 0.0001 g")
        return Breakup(rupees, taxable, gst, grams, price.quantize(RUPEE_STEP))


def breakup_for_grams(
    grams: str | int | Decimal,
    rate: str | int | Decimal,
    minimum: Decimal,
    maximum: Decimal,
) -> Breakup:
    """Buy by weight. Exactly the requested grams are credited."""
    with localcontext() as context:
        context.prec = _PRECISION
        weight = parse_grams(grams)
        price = parse_rupees(rate, "Rate")
        needed = (weight * price).quantize(RUPEE_STEP, rounding=ROUND_UP)
        amount = (needed * GST_MULTIPLIER).quantize(RUPEE_STEP, rounding=ROUND_UP)
        _check_limits(amount, minimum, maximum)
        taxable, gst = _split_gst(amount)
        return Breakup(
            amount,
            taxable,
            gst,
            weight.quantize(GRAM_STEP),
            price.quantize(RUPEE_STEP),
        )


def _to_units(value: Decimal, scale: Decimal) -> int:
    with localcontext() as context:
        context.prec = _PRECISION
        scaled = value * scale
        if scaled != scaled.to_integral_value():
            raise ValueError(f"{value} cannot be stored without rounding")
        return int(scaled)


def to_paise(rupees: Decimal) -> int:
    return _to_units(rupees, PAISE_PER_RUPEE)


def from_paise(paise: int) -> Decimal:
    return Decimal(paise).scaleb(-2)


def to_grams_e4(grams: Decimal) -> int:
    return _to_units(grams, E4_PER_GRAM)


def from_grams_e4(units: int) -> Decimal:
    return Decimal(units).scaleb(-4)


def format_rupees(rupees: Decimal) -> str:
    """JSON form of rupees. Refuses to round."""
    return format(from_paise(to_paise(rupees)), "f")


def format_grams(grams: Decimal) -> str:
    return format(from_grams_e4(to_grams_e4(grams)), "f")
