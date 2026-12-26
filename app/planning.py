"""A savings goal calculation. No rates, forecasts, account writes or SIP setup."""

import re
from app import money
from app.errors import AppError
from app.parser import parse

_GOAL = re.compile(
    r"\b(save|saving goal|savings goal|budget|bachat|bachana|bachaana)\b"
)
_HORIZON = re.compile(
    r"\b(?:over |in |within |for )?([0-9]{1,3})\s*(months?|years?|mahine|saal)\b"
)


def matches(value):
    return bool(_GOAL.search(value)) and not re.search(
        r"\b(sips?|gold|sona|buy|purchase|invest)\b", value
    )


def plan(value, today):
    periods = list(_HORIZON.finditer(value))
    if len(periods) != 1:
        return None
    count, unit = periods[0].groups()
    months = int(count) * (12 if unit in ("year", "years", "saal") else 1)
    parsed = parse(_HORIZON.sub(" ", value), today)
    if (
        not 1 <= months <= 600
        or len(parsed.amounts) != 1
        or parsed.grams
        or parsed.unclear
        or parsed.frequency
        or parsed.unclear_date
    ):
        return None
    try:
        target = money.to_paise(money.parse_rupees(parsed.amounts[0]))
    except AppError:
        return None
    base, extra = divmod(target, months)

    def inr(paise):
        return money.format_rupees(money.from_paise(paise))

    parts = []
    for n, amount in ((extra, base + 1), (months - extra, base)):
        if n:
            parts.append({"months": n, "amount_inr": inr(amount)})
    return {"target_inr": inr(target), "months": months, "parts": parts}


def answer(value, today, language):
    result = plan(value, today)
    if not result:
        return (
            "Give one INR goal and a time period, for example ‘save ₹12000 in 6 months’.",
            {},
        )
    if language == "en":
        steps = " then ".join(
            f"₹{x['amount_inr']} a month for {x['months']} month(s)"
            for x in result["parts"]
        )
        return (
            f"To reach ₹{result['target_inr']}, set aside {steps}. This assumes no interest. No order was placed.",
            result,
        )
    steps = " phir ".join(
        f"{x['months']} mahine har mahine ₹{x['amount_inr']}" for x in result["parts"]
    )
    return (
        f"₹{result['target_inr']} ke liye {steps} bachayein. Interest shamil nahi hai. Koi order nahi hua.",
        result,
    )
