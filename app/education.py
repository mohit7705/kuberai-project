"""Education context is separate from amounts and dates used for orders."""

import re

GOALS = {
    "wedding": (r"wedding|marriage|shaadi|shadi", "a wedding", "shaadi"),
    "retirement": (r"retire(?:ment)?|pension", "retirement", "retirement"),
    "education": (
        r"college|education|tuition|university|padhai",
        "education",
        "padhai",
    ),
    "home": (r"house|home|down payment", "a home", "ghar"),
}
PERIOD = re.compile(
    r"\b(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|next)\s+"
    r"(days?|weeks?|months?|years?|mahine|saal)\b"
)
COUNTS = "one two three four five six seven eight nine ten".split()


def details(value):
    result = {}
    for goal, (pattern, _, _) in GOALS.items():
        if re.search(rf"\b(?:{pattern})\b", value):
            result["goal"] = goal
            break
    match = PERIOD.search(value)
    if match:
        n, unit = match.groups()
        count = (
            int(n)
            if n.isdigit()
            else 1 if n == "next" else COUNTS.index(n) + 1
        )
        result["horizon"] = match[0]
        result["short"] = (
            count
            * (
                365
                if unit.startswith(("year", "saal"))
                else 30
                if unit.startswith(("month", "mahine"))
                else 7
                if unit.startswith("week")
                else 1
            )
            <= 365
        )
    return result


def topic(value):
    if re.search(r"\b(pure|purity|karat|carat|shuddh)\b", value):
        return "purity"
    if re.search(
        r"\b(stor(?:e|ed|age|ing)|custod(?:y|ian)|vaults?|safekeeping|kept)\b",
        value,
    ):
        return "custody"
    if re.search(r"\b(minimum|smallest|lowest amount|min)\b", value):
        return "minimum"
    return "definition"


def guidance(context, language, compare):
    goal = context.get("goal")
    horizon = context.get("horizon")
    if not (goal or horizon):
        return ""
    short = context.get("short", goal == "wedding")
    if language != "en":
        name = GOALS[goal][2] if goal else "aapke goal"
        time = f" ({horizon})" if horizon else ""
        detail = (
            "Zaroorat ke waqt gold ka daam kam ho sakta hai."
            if short
            else "Gold se byaaj nahi milta. Dekhein ki baaki bachat kab kaam aayegi."
        )
        if compare:
            detail += " FD ki maturity aur jaldi nikaalne ke charges bhi dekhein."
        return f"{name.capitalize()} ke liye{time}, {detail}"
    name = GOALS[goal][1] if goal else "your goal"
    period = (" " if horizon.startswith("next ") else " in ") + horizon if horizon else ""
    if short:
        detail = "A price drop just before you need the money could leave a shortfall."
    elif goal == "retirement":
        detail = "Gold pays no regular income. Consider how you would fund withdrawals."
    else:
        detail = (
            "Consider how much you need by that date and what would cover a shortfall "
            "if gold falls."
        )
    if compare:
        detail += (
            " Compare the FD maturity date and any early withdrawal charge with "
            "your deadline."
        )
    return f"For {name}{period}, timing matters. {detail}"
