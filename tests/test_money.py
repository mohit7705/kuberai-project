from decimal import Decimal

import pytest

from app import money
from app.errors import AppError, ErrorCode

RATE = Decimal("15000.00")
MIN = Decimal("10.00")
MAX = Decimal("200000.00")


def buy(amount, rate=RATE):
    return money.breakup_for_amount(amount, rate, MIN, MAX)


@pytest.mark.parametrize(
    "amount, taxable, gst, grams",
    [
        ("10.00", "9.71", "0.29", "0.0006"),
        ("333.33", "323.62", "9.71", "0.0215"),
        ("500.00", "485.44", "14.56", "0.0323"),
        ("1000.00", "970.87", "29.13", "0.0647"),
        ("5000.00", "4854.37", "145.63", "0.3236"),
        ("200000.00", "194174.76", "5825.24", "12.9449"),
    ],
)
def test_spec_table(amount, taxable, gst, grams):
    result = buy(amount)
    assert money.format_rupees(result.amount) == amount
    assert money.format_rupees(result.taxable) == taxable
    assert money.format_rupees(result.gst) == gst
    assert money.format_grams(result.grams) == grams


def test_ten_grams_costs_154500():
    result = money.breakup_for_grams("10", RATE, MIN, MAX)
    assert money.format_rupees(result.amount) == "154500.00"
    assert money.format_rupees(result.taxable) == "150000.00"
    assert money.format_rupees(result.gst) == "4500.00"
    assert money.format_grams(result.grams) == "10.0000"


def test_weight_purchase_rounds_up_and_credits_requested_grams():
    result = money.breakup_for_grams("0.0333", "15000.01", MIN, MAX)
    # 0.0333 * 15000.01 = 499.500333 -> 499.51; * 1.03 = 514.4953 -> 514.50
    assert result.amount == Decimal("514.50")
    assert result.taxable == Decimal("499.51")
    assert result.gst == Decimal("14.99")
    assert result.grams == Decimal("0.0333")


def test_gst_and_taxable_always_add_up():
    for paise in range(1000, 20000001, 9973):
        result = buy(money.from_paise(paise))
        assert result.taxable + result.gst == result.amount
        assert result.grams * RATE <= result.taxable
        assert (result.grams + Decimal("0.0001")) * RATE > result.taxable


@pytest.mark.parametrize(
    "amount, code",
    [
        ("0", ErrorCode.INVALID_AMOUNT),
        ("-0", ErrorCode.INVALID_AMOUNT),
        ("-5000", ErrorCode.INVALID_AMOUNT),
        ("100.001", ErrorCode.INVALID_AMOUNT),
        ("100.000", ErrorCode.INVALID_AMOUNT),
        ("NaN", ErrorCode.INVALID_AMOUNT),
        ("Infinity", ErrorCode.INVALID_AMOUNT),
        ("-Infinity", ErrorCode.INVALID_AMOUNT),
        (Decimal("NaN"), ErrorCode.INVALID_AMOUNT),
        (Decimal("Infinity"), ErrorCode.INVALID_AMOUNT),
        ("1e3", ErrorCode.INVALID_AMOUNT),
        (" 100", ErrorCode.INVALID_AMOUNT),
        ("1,000", ErrorCode.INVALID_AMOUNT),
        ("", ErrorCode.INVALID_AMOUNT),
        (True, ErrorCode.INVALID_AMOUNT),
        (None, ErrorCode.INVALID_AMOUNT),
        ("0.50", ErrorCode.BELOW_MINIMUM),
        ("9.99", ErrorCode.BELOW_MINIMUM),
        ("200000.01", ErrorCode.ABOVE_MAXIMUM),
        ("100000000000", ErrorCode.ABOVE_MAXIMUM),
    ],
)
def test_bad_amounts_are_rejected(amount, code):
    with pytest.raises(AppError) as caught:
        buy(amount)
    assert caught.value.code == code


def test_binary_floating_point_input_is_refused():
    with pytest.raises(AppError):
        buy(500.5)


@pytest.mark.parametrize(
    "grams, code",
    [
        ("0", ErrorCode.INVALID_AMOUNT),
        ("-1", ErrorCode.INVALID_AMOUNT),
        ("0.00001", ErrorCode.INVALID_AMOUNT),
        ("NaN", ErrorCode.INVALID_AMOUNT),
        ("0.0001", ErrorCode.BELOW_MINIMUM),
        ("13", ErrorCode.ABOVE_MAXIMUM),
    ],
)
def test_bad_weights_are_rejected(grams, code):
    with pytest.raises(AppError) as caught:
        money.breakup_for_grams(grams, RATE, MIN, MAX)
    assert caught.value.code == code


def test_result_of_zero_grams_is_rejected():
    with pytest.raises(AppError) as caught:
        buy("10.00", rate="1000000.00")
    assert caught.value.code == ErrorCode.INVALID_AMOUNT


def test_storage_conversion_is_exact_and_never_rounds():
    assert money.to_paise(Decimal("333.33")) == 33333
    assert money.from_paise(33333) == Decimal("333.33")
    assert money.to_grams_e4(Decimal("0.0215")) == 215
    assert money.from_grams_e4(215) == Decimal("0.0215")
    with pytest.raises(ValueError):
        money.to_paise(Decimal("1.001"))
    with pytest.raises(ValueError):
        money.to_grams_e4(Decimal("0.00001"))
