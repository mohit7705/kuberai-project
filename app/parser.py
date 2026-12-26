"""Read amounts, weights and dates out of free text. Never guesses, never rounds."""

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

_MULTIPLIERS = {
    "k": 1000,
    "thousand": 1000,
    "hazaar": 1000,
    "hazar": 1000,
    "hajar": 1000,
    "sau": 100,
    "hundred": 100,
    "lakh": 100000,
    "lakhs": 100000,
    "lac": 100000,
    "lacs": 100000,
    "million": 1000000,
    "crore": 10000000,
    "crores": 10000000,
    "cr": 10000000,
}
_WEIGHT_UNITS = {
    "g": Decimal(1),
    "gm": Decimal(1),
    "gms": Decimal(1),
    "gr": Decimal(1),
    "gram": Decimal(1),
    "grams": Decimal(1),
    "kg": Decimal(1000),
    "mg": Decimal("0.001"),
}
_CURRENCY_AFTER = {"rs", "rupee", "rupees", "rupay", "rupaye", "rupiya", "inr"}
_MAY_FOLLOW = {"ka", "ki", "ke", "wala", "only", "worth"}

_SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS: dict[str, Decimal] = {word: Decimal(n) for n, word in enumerate(_SMALL)}
_WORDS.update({word: Decimal((n + 2) * 10) for n, word in enumerate(_TENS)})
_WORDS.update(
    {
        "ek": Decimal(1),
        "do": Decimal(2),
        "teen": Decimal(3),
        "char": Decimal(4),
        "chaar": Decimal(4),
        "paanch": Decimal(5),
        "panch": Decimal(5),
        "chhe": Decimal(6),
        "che": Decimal(6),
        "saat": Decimal(7),
        "aath": Decimal(8),
        "nau": Decimal(9),
        "das": Decimal(10),
        "gyarah": Decimal(11),
        "barah": Decimal(12),
        "pandrah": Decimal(15),
        "bees": Decimal(20),
        "pachees": Decimal(25),
        "tees": Decimal(30),
        "chalis": Decimal(40),
        "pachas": Decimal(50),
        "pachaas": Decimal(50),
        "sattar": Decimal(70),
        "assi": Decimal(80),
        "nabbe": Decimal(90),
        "dedh": Decimal("1.5"),
        "dhai": Decimal("2.5"),
        "dhaai": Decimal("2.5"),
    }
)
# Hindi has its own word for every number up to 99.
_HINDI = (
    "ek do teen char paanch chhah saat aath nau das gyarah barah terah chaudah "
    "pandrah solah satrah atharah unnis bees ikkis bais teis chaubis pachis "
    "chhabbis sattais atthais untees tees ikattis battis taintis chauntis paintis "
    "chhattis saintis adtis untalis chalis iktalis bayalis tetalis chavalis "
    "paintalis chiyalis saintalis adtalis unchas pachas ikyavan bavan tirpan "
    "chauvan pachpan chhappan sattavan athavan unsath saath iksath basath tirsath "
    "chausath painsath chiyasath sadsath adsath unhattar sattar ikhattar bahattar "
    "tihattar chauhattar pachhattar chihattar satattar athhattar unasi assi ikyasi "
    "bayasi tirasi chaurasi pachasi chiyasi sattasi athasi navasi nabbe ikyanve "
    "banve tiranve chauranve pachanve chiyanve sattanve atthanve ninyanve"
).split()
_DEVANAGARI = (
    "एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह "
    "अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस "
    "इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस "
    "बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन "
    "तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ "
    "छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर "
    "सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी "
    "अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे "
    "अट्ठानवे निन्यानवे"
).split()
for _number, _word in enumerate(_HINDI, start=1):
    _WORDS.setdefault(_word, Decimal(_number))
for _number, _word in enumerate(_DEVANAGARI, start=1):
    _WORDS[unicodedata.normalize("NFKC", _word)] = Decimal(_number)

# A bare "hazaar" means 1000 only after one of these (or at the very start).
_BEFORE_BARE = {"a", "buy", "me", "worth", "for", "gold", "sona", "rs", "₹"}

_UNITS_AFTER_WORD = set(_MULTIPLIERS) | set(_WEIGHT_UNITS) | _CURRENCY_AFTER
_UNITS_AFTER_WORD -= {"k", "g", "cr"}

_MONTHS = {
    name.lower(): number for number, name in enumerate(calendar.month_name) if number
}
_MONTHS.update(
    {name.lower(): number for number, name in enumerate(calendar.month_abbr) if number}
)
_MONTHS["sept"] = 9
_MONTH = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
_WEEKDAYS = {name.lower(): number for number, name in enumerate(calendar.day_name)}
_WEEKDAY = "(?:" + "|".join(_WEEKDAYS) + ")"

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass(frozen=True)
class Parsed:
    amounts: tuple[str, ...] = ()
    grams: tuple[str, ...] = ()
    unclear: bool = False
    frequency: str | None = None
    day_of_month: int | None = None
    start: date | None = None
    past_start: bool = False
    unclear_date: bool = False


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = text.translate(_DEVANAGARI_DIGITS)
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("−", "-").replace("–", "-").replace("—", " - ")
    aliases = {
        "हर": "har",
        "भाव": "bhav",
        "रेट": "rate",
        "दाम": "daam",
        "कीमत": "keemat",
        "क़ीमत": "keemat",
        "कितना": "kitna",
        "कितने": "kitne",
        "आज": "aaj",
        "बताओ": "batao",
        "बताइए": "bataiye",
        "डिजिटल": "digital",
        "बढ़ेगा": "badhega",
        "गिरेगा": "girega",
        "वाला": "wala",
        "वाली": "wali",
        "हटा": "hata",
        "हटाओ": "hatao",
        "हटाइए": "hataiye",
        "महीने": "mahine",
        "दिन": "din",
        "हफ्ते": "hafte",
        "रोज": "roz",
        "रोज़": "roz",
        "सही": "sahi",
        "है": "hai",
        "या": "ya",
        "अच्छा": "accha",
        "शुरू": "shuru",
        "पांच": "paanch",
        "पाँच": "paanch",
        "सौ": "sau",
        "हजार": "hazaar",
        "हज़ार": "hazaar",
        "सोना": "sona",
        "सोने": "sone",
        "गोल्ड": "gold",
        "खरीदो": "kharido",
        "खरीदना": "kharidna",
        "खरीद": "kharid",
        "लो": "lo",
        "मत": "mat",
        "नहीं": "nahi",
        "रुपये": "rupees",
        "रुपए": "rupees",
        "रुपया": "rupee",
        "दैनिक": "daily",
        "मासिक": "monthly",
        "साप्ताहिक": "weekly",
        "एसआईपी": "sip",
        "चाहिए": "chahiye",
        "क्या": "kya",
        "अभी": "abhi",
        "लेना": "lena",
        "पैसे": "paise",
        "पैसा": "paisa",
        "ग्राम": "grams",
        "खरीदें": "kharido",
        "खरीदूं": "kharidu",
        "रोक": "rok",
        "बंद": "band",
        "बन्द": "band",
        "रोको": "roko",
        "रोकें": "rokein",
        "रोकना": "rokna",
        "रोकिए": "rokiye",
        "रोकिये": "rokiye",
        "कर": "kar",
        "करें": "karein",
        "करना": "karna",
        "कीजिए": "kijiye",
        "कीजिये": "kijiye",
        "दें": "dein",
        "दीजिए": "dijiye",
        "दीजिये": "dijiye",
        "को": "ko",
        "का": "ka",
        "की": "ki",
        "के": "ke",
        "में": "mein",
        "ले": "le",
        "दे": "de",
        "लीजिए": "lijiye",
        "मुझे": "mujhe",
        "महीना": "mahina",
        "लाख": "lakh",
        "करोड़": "crore",
        "करवा": "karwa",
        "अपनी": "apni",
        "कृपया": "please",
        "bnd": "band",
        "kro": "karo",
        "krdo": "kardo",
        "krna": "karna",
        "मेरी": "meri",
        "करो": "karo",
        "दो": "do",
        "gld": "gold",
        "goldd": "gold",
        "sipp": "sip",
        "montly": "monthly",
        "daliy": "daily",
        "weekely": "weekly",
        "rupeess": "rupees",
    }
    aliases = {unicodedata.normalize("NFKC", key): item for key, item in aliases.items()}
    text = re.sub(r"[\u0900-\u0963]+|[a-z]+", lambda m: aliases.get(m[0], m[0]), text)
    return " ".join(text.split())


def _plain(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_day_of_month(day: int, on_or_after: date) -> date | None:
    year, month = on_or_after.year, on_or_after.month
    for _ in range(13):
        found = _safe_date(year, month, day)
        if found is not None and found >= on_or_after:
            return found
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return None


def _frequency(text: str) -> tuple[str | None, bool]:
    """Return the frequency, and whether the wording asks for something unsupported."""
    if re.search(
        r"\bevery (other|alternate|\d+|two|three|second) "
        r"|\b(fortnight\w*|yearly|annual\w*|quarterly|hourly|twice|thrice)\b",
        text,
    ):
        return None, True
    patterns = {
        "daily": r"\b(daily|every ?day|each day|per day|a day|roz|rozana|har din)\b",
        "weekly": r"\b(weekly|every week|each week|per week|a week|har hafte|hafte)\b"
        rf"|\bevery {_WEEKDAY}\b|\bhar {_WEEKDAY}\b",
        "monthly": r"\b(monthly|every month|each month|per month|a month|"
        r"har mahine|har mahina|mahine|of every month)\b",
    }
    found = [name for name, pattern in patterns.items() if re.search(pattern, text)]
    if len(found) > 1:
        return None, True
    return (found[0] if found else None), False


class _Dates:
    """Pull date wording out of the text, so its digits are not read as money."""

    def __init__(self, text: str, today: date) -> None:
        self.text = text
        self.today = today
        self.explicit: list[date] = []
        self.ordinals: list[int] = []
        self.past = False
        self.unclear = False

    def _take(self, pattern: str, handle) -> None:
        def replace(match: re.Match) -> str:
            handle(match)
            return " | "

        self.text = re.sub(pattern, replace, self.text)

    def _add(self, value: date | None) -> None:
        if value is None:
            self.unclear = True
        else:
            self.explicit.append(value)

    def _named(self, day: str, month: str, year: str | None) -> None:
        number = _MONTHS[month]
        if year:
            self._add(_safe_date(int(year), number, int(day)))
            return
        value = _safe_date(self.today.year, number, int(day))
        if value is not None and value < self.today:
            if (self.today - value).days <= 31:
                self.past = True
            value = _safe_date(self.today.year + 1, number, int(day))
        elif value is None:
            value = _safe_date(self.today.year + 1, number, int(day))
        self._add(value)

    def read(self) -> None:
        today = self.today
        self._take(
            r"\b(\d{4})-(\d{2})-(\d{2})\b",
            lambda m: self._add(_safe_date(int(m[1]), int(m[2]), int(m[3]))),
        )
        self._take(
            r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b",
            lambda m: self._add(_safe_date(int(m[3]), int(m[2]), int(m[1]))),
        )
        self._take(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({_MONTH})\b,?(?: (\d{{4}}))?",
            lambda m: self._named(m[1], m[2], m[3]),
        )
        self._take(
            rf"\b({_MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?\b(?!,\d)(?:,? (\d{{4}}))?",
            lambda m: self._named(m[2], m[1], m[3]),
        )
        self._take(
            r"\bday after tomorrow\b",
            lambda m: self._add(today + timedelta(days=2)),
        )
        self._take(r"\btomorrow\b", lambda m: self._add(today + timedelta(days=1)))
        self._take(
            r"\b(yesterday|(last|previous) (week|month|year|" + _WEEKDAY + r")|"
            r"pichhle|pichle|beete)\b|\b\d+ (days?|weeks?|months?) ago\b",
            lambda m: setattr(self, "past", True),
        )
        self._take(
            r"\b(kal|parso|parson)\b|\b(in|after) \d+ (days?|weeks?|months?)\b",
            lambda m: setattr(self, "unclear", True),
        )
        self._take(r"\b(today|aaj)\b", lambda m: self._add(today))
        self._take(
            rf"\b(?:from|starting|start on|next|coming) (?:next )?({_WEEKDAY})\b",
            lambda m: self._add(
                today + timedelta(days=(_WEEKDAYS[m[1]] - today.weekday() - 1) % 7 + 1)
            ),
        )
        self._take(
            rf"\b(?:every|har) ({_WEEKDAY})\b",
            lambda m: self._add(
                today + timedelta(days=(_WEEKDAYS[m[1]] - today.weekday()) % 7)
            ),
        )
        self._take(
            r"\b([0-3]?\d)(?:st|nd|rd|th)\b|\b([0-3]?\d) ?(?:tareekh|tarikh)\b",
            lambda m: self.ordinals.append(int(m[1] or m[2])),
        )


def _is_multiplier(word: str) -> bool:
    return word in _MULTIPLIERS and word not in ("k", "cr")


def _compose(words: list[str]) -> Decimal | None:
    """Compose a Hindi/English number sequence, or reject ambiguous words."""
    total = current = last = Decimal(0)
    previous = None
    scale = None
    for word in words:
        if word == "and":
            continue
        if word in _WORDS:
            value = _WORDS[word]
            if previous == "number" and not (
                last >= 20 and last % 10 == 0 and 0 < value < 10
            ):
                return None
            current, last, previous = current + value, value, "number"
        elif _MULTIPLIERS[word] == 100:
            if current >= 100:
                return None
            current, previous = (current or 1) * 100, "hundred"
        else:
            if scale is not None and _MULTIPLIERS[word] >= scale:
                return None
            scale = _MULTIPLIERS[word]
            total, current = total + (current or 1) * scale, Decimal(0)
            previous = "scale"
    return total + current


def words_to_digits(text: str) -> tuple[str, bool]:
    """Turn number words into digits while retaining unrelated words."""
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text)
    tokens = text.split(" ")
    bare = [token.strip(".,!?।") for token in tokens]
    unclear = any(
        word in (
            "saadhe", "sade", "sadhe", "paune", "sava", "sawa", "half", "quarter",
            "aadha", "aadhe", "couple", "few", "साढ़े", "सवा", "आधा", "आधे", "पौने",
        )
        for word in bare
    )
    out: list[str] = []
    index = 0
    while index < len(tokens):
        word = bare[index]
        previous = out[-1].strip(".,!?") if out else ""
        after_amount = bool(re.search(r"\d$", previous)) or previous in _MULTIPLIERS
        starts_bare = _is_multiplier(word) and not after_amount
        if starts_bare and previous not in _BEFORE_BARE | {""}:
            unclear = True
            out.append(tokens[index])
            index += 1
            continue
        give = (
            word == "do"
            and previous == "de"
            and index + 1 < len(tokens)
            and bare[index + 1] in _WORDS
        )
        if give or (word not in _WORDS and not starts_bare):
            out.append(tokens[index])
            index += 1
            continue
        end = index + 1
        while end < len(tokens):
            joins = (
                bare[end] == "and"
                and end + 1 < len(tokens)
                and bare[end + 1] in _WORDS
            )
            if not (joins or bare[end] in _WORDS or _is_multiplier(bare[end])):
                break
            end += 1
        words = bare[index:end]
        following = bare[end:end + 2] + ["", ""]
        counts = (
            any(_is_multiplier(item) for item in words)
            or following[0] in _UNITS_AFTER_WORD
            or (
                following[0] in ("ka", "ki", "ke")
                and following[1] in ("gold", "sona", "sone")
            )
            or previous in _MULTIPLIERS
        )
        value = _compose(words) if counts else None
        if value is None:
            unclear = unclear or counts
            out.extend(tokens[index:end])
        else:
            if previous == "a" and starts_bare:
                out.pop()
            out.append(_plain(value))
        index = end
    return " ".join(out), unclear


_NUMBER = re.compile(
    r"(?P<sign>(?:(?<![\w.])-|\bminus\b|\bnegative\b)\s*)?"
    r"(?P<currency>₹|\brs\b|\binr\b)?\s*"
    r"(?P<sign2>-\s*)?"
    r"(?P<number>\d+(?:,\d+)*(?:\.\d+)?|(?<![\w\d])\.\d+)"
    r"(?P<suffix>\s*[a-z%]+)?"
)
_GROUPED = re.compile(r"\d{1,3}(,\d{3})+(\.\d+)?|\d{1,2}(,\d{2})*,\d{3}(\.\d+)?")


@dataclass
class _Found:
    value: Decimal
    text: str
    weight: bool
    scale: int
    start: int
    end: int
    negative: bool


def _numbers(text: str) -> tuple[list[_Found], bool]:
    unclear = False
    found: list[_Found] = []
    position = 0
    while match := _NUMBER.search(text, position):
        position = match.end("number")
        raw = match["number"]
        before = text[: match.start("number")]
        if re.search(r"[a-z_]$", before) and not match["currency"]:
            unclear = True
            continue
        if len(raw.replace(",", "")) > 30:
            unclear = True
            continue
        if "," in raw:
            if not _GROUPED.fullmatch(raw):
                unclear = True
                continue
            raw = raw.replace(",", "")
        value = Decimal(raw)
        scale = 1
        weight = False
        end = match.end("number")
        rest = text[end:]
        while suffix := re.match(r"\s*([a-z]+|%)", rest):
            word = suffix[1]
            glued = not suffix[0].startswith(" ")
            if word in _MULTIPLIERS:
                scale *= _MULTIPLIERS[word]
            elif word in ("paisa", "paise"):
                if value != value.to_integral_value() or match["currency"]:
                    unclear = True
                value = value.scaleb(-2)
                raw = _plain(value)
            elif word in _WEIGHT_UNITS:
                weight = True
                value *= _WEIGHT_UNITS[word]
                raw = _plain(value)
            elif word in (
                "%",
                "percent",
                "minute",
                "minutes",
                "hour",
                "hours",
                "year",
                "years",
                "saal",
            ):
                value = None
            elif word == "tola":
                unclear = True
                value = None
            elif glued and word not in _CURRENCY_AFTER | _MAY_FOLLOW:
                unclear = True
                value = None
            else:
                break
            end += suffix.end()
            rest = text[end:]
            if value is None or weight or word not in _MULTIPLIERS:
                break
        position = max(position, end)
        if value is None:
            continue
        if re.match(r"[.]\d", text[end:]):
            unclear = True
            continue
        negative = bool(match["sign"] or match["sign2"])
        if scale != 1:
            raw = _plain(value * scale)
        found.append(
            _Found(
                value * scale,
                raw,
                weight,
                scale,
                match.start("number"),
                end,
                negative,
            )
        )
    return found, unclear


def _merge(text: str, found: list[_Found]) -> list[_Found]:
    """Join '1 lakh 50 thousand' into one number."""
    merged: list[_Found] = []
    last_scale = 1
    for item in found:
        previous = merged[-1] if merged else None
        if (
            previous is not None
            and last_scale > 1
            and item.scale < last_scale
            and item.value < last_scale
            and not item.weight
            and not previous.weight
            and not item.negative
            and not text[previous.end : item.start].strip()
        ):
            previous.value += item.value
            previous.text = _plain(previous.value)
            previous.end = item.end
        else:
            merged.append(item)
        last_scale = item.scale
    return merged


def parse(message: str, today: date) -> Parsed:
    text = normalise(message)
    text = re.sub(r"\brs\.", "rs ", text)
    text = text.replace("/-", " ")
    text = re.sub(r"\b(18|22|24) ?(k|kt|karat|carat|ct)\b", " | ", text)
    text = re.sub(
        r"\b((?:last day|end) of (?:the |each |every )?month|month[ -]end|mahine ke aakhri din)\b",
        "monthly 31st",
        text,
    )
    text = re.sub(rf"\b(?:on|each|every) ({_WEEKDAY})s\b", r"every \1", text)
    if re.search(r"\bweekly\b", text):
        text = re.sub(rf"\bon ({_WEEKDAY})\b", r"every \1", text)
    frequency, odd_frequency = _frequency(text)

    dates = _Dates(text, today)
    dates.read()
    text, odd_words = words_to_digits(dates.text)
    found, odd_numbers = _numbers(text)
    found = _merge(text, found)

    amounts: dict[Decimal, str] = {}
    grams: dict[Decimal, str] = {}
    for item in found:
        sign = "-" if item.negative else ""
        value = -item.value if item.negative else item.value
        (grams if item.weight else amounts).setdefault(value, sign + item.text)

    unsupported_calendar = re.search(
        r"\b(?:(?:business|working|banking|trading)[ -]days?|weekdays?|"
        r"weekends?|holidays?|except (?:on )?\w+|excluding \w+)\b",
        text,
    )
    unclear_date = dates.unclear or odd_frequency or bool(unsupported_calendar)
    unclear_date |= len(set(dates.explicit)) > 1 or len(set(dates.ordinals)) > 1
    start = dates.explicit[0] if dates.explicit else None
    ordinal = dates.ordinals[0] if dates.ordinals else None
    if ordinal is not None and not 1 <= ordinal <= 31:
        ordinal, unclear_date = None, True

    past = dates.past or (start is not None and start < today)
    next_month = re.search(r"\b(next month|agle mahine)\b", text)
    if next_month:
        if ordinal is not None and start is None:
            start = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
        else:
            unclear_date = True
    if re.search(r"\b(next week|agle hafte|next year)\b", text):
        unclear_date = True

    day_of_month = None
    if ordinal is not None and start is None:
        if frequency in (None, "monthly"):
            day_of_month = ordinal
        else:
            start = _next_day_of_month(ordinal, today)
    elif ordinal is not None:
        if frequency in (None, "monthly"):
            day_of_month = ordinal
        else:
            start = _next_day_of_month(ordinal, start)

    return Parsed(
        amounts=tuple(amounts.values()),
        grams=tuple(grams.values()),
        unclear=odd_words
        or bool(
            re.search(r"\b(paise|paisa)\b", text)
            and not re.search(r"\d\s*(paise|paisa)\b", text)
        )
        or bool(re.search(r"\d\s*(?:/|\.\.)\s*\d", text))
        or bool(
            re.search(
                r"\b(cad|aud|sgd|jpy|gbp|eur|yen|dollar|cents?|bucks?|btc|usdt)\b|[¥₽₿]",
                text,
            )
        )
        or odd_numbers
        or bool(
            re.search(r"[$€£]|\b(usd|dollars?|euros?|pounds?|aed|dirhams?)\b", text)
        ),
        frequency=frequency,
        day_of_month=day_of_month,
        start=start,
        past_start=past,
        unclear_date=unclear_date,
    )
