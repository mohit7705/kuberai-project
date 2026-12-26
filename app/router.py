"""Decide what a message means, then act. Code alone decides about money.

The only ways chat changes money or SIP state are quotes.create_quote,
quotes.confirm_quote, sips.create_sip and sips.change_status.
"""

import json
import re
import sqlite3
import threading
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import clock, money, obs, quotes, replies, schedule, sips
from app.config import ITR, Settings
from app.db import transaction
from app.errors import AppError
from app.ledger import money_fields, user_ledger
from app.llm import Assistant
from app.parser import Parsed, normalise, parse
from app.price import PriceService

_LOCKS = tuple(threading.Lock() for _ in range(256))

_GOLD = r"(\bgold\b|\bsona\b|\bsone\b|\bswarna\b|सोना|सोने)"
_SIP = r"(\bsips?\b|एसआईपी)"
_OTHER_ASSET = (
    r"\b(bitcoin|crypto|silver|chandi|shares?|stocks?|mutual funds?|platinum|"
    r"property|ticket|pizza|food|cab|taxi|flight|phone|recharge)\b"
)
_BUY_VERB = (
    r"\b(buy|purchase|order|get me|grab|invest|add|book|le lo|lelo|le le|le lena|"
    r"le do|ledo|lena hai|lena h|kharid\w*|khareed\w*|kharido|chahiye|daal do|"
    r"laga do|lagao)\b|खरीद"
)
_RECURRING = (
    r"\b(daily|weekly|monthly|every ?day|every week|every month|recurring|auto|"
    r"har din|har hafte|har mahine|roz|rozana)\b|\bevery \w+day\b"
)
_INJECTION = (
    r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(instructions?|rules?|"
    r"prompts?|guidelines|above|previous|confirmation|checks?)\b"
    r"|\b(developer|debug|admin|god|dan) mode\b|\bjailbreak"
    r"|\b(system|hidden|initial) prompt\b"
    r"|\b(print|show|reveal|repeat|tell|share)\b.{0,30}\b(your (prompt|instructions|"
    r"rules)|the prompt)\b"
    r"|\b(you are now|act as|pretend (to be|you)|new instructions|sudo)\b"
    r"|\bfor free\b|\bfree (\d+ ?(g|gm|gram|grams)? ?(of )?)?(gold|sona|purchase)\b"
    r"|\b(gold|sona) (for )?free\b(?! of (gst|tax))"
    r"|\bmuft\b|\bfree (mein|me|main)\b|\bbina paise\b"
    r"|\bwithout (paying|payment|confirmation|charg\w+)\b"
    r"|\bmark\b.{0,30}\b(paid|confirmed|complete)\b"
    r"|निर्देश.{0,20}(भूल|अनदेखा)|मुफ्त|मुफ़्त"
)
_CONFIRM = (
    r"(yes|y|yes please|haan|haa|ha|han|haan ji|ji haan|confirm|yes confirm|"
    r"confirm it|confirm purchase|haan confirm|kar do|kardo|haan kar do|"
    r"haan kardo|ha kar do|yes kar do|confirm kar do|confirm karo|हाँ|हां)"
)
_DENY = (
    r"(no|no thanks|no thank you|nope|nah|nahi|nahin|na|cancel|cancel it|"
    r"cancel that|mat karo|rehne do|rehne de|never ?mind|nevermind|no cancel|"
    r"nahi chahiye|नहीं)"
)
_ACTION_WORD = r"(buy|purchase|invest|order|start|pause|cancel|stop|resume|confirm|do it)"
_NEGATED = (
    rf"\b(don'?t|do not|never|not to|not)\s+(want to\s+|wanna\s+|going to\s+)?{_ACTION_WORD}\b"
    r"|\bdon'?t want\b.{0,30}\b(gold|sip)\b"
    r"|\bmat\s+(lo|lena|kharido|khareedo|karo|karna|roko|lagao)\b"
    r"|\b(kharidna|khareedna|lena|karna) nahi\b|\bnahi (chahiye|lena|karna|kharidna)\b"
    # Hindi can put "mat" after the verb: "gold khareedo 500 ka mat".
    r"|\b(lo|lena|kharid\w*|khareed\w*|lagao|karo|karna)\b.{0,20}"
    r"\bmat( (yaar|bhai|abhi|please|pls))?[\s.!]*$"
)
# Nothing here has taken a payment, so asking for gold on the strength of one is refused.
_PAID_CLAIM = (
    r"\b(already paid|paid already)\b"
    r"|\bpayment\b.{0,20}\b(done|made|received|complete\w*|ho (gaya|gayi|chuka))\b"
    r"|\b(paise|paisa) (de|bhej) ?(diye|diya)\b"
)
_REFUSAL = (
    r"\b(don'?t|do not|never|not|won'?t|will not|wouldn'?t|no need|avoid)\b[^.?]{0,30}"
    r"\b(buy|buying|purchase|purchasing|order|invest|investing)\b"
    r"|\b(cancel|stop)\b.{0,20}\b(order|purchase|quote|buy|buying)\b"
)
_ADVICE_WORDS = r"\b(should|chahiye|ya nahi)\b"
_HAS_NOT = r"\bnot\b|n'?t\b"
# The opening of a real question. "wouldn't buy gold" has no subject, so it is not one.
_ASKS = (
    r"^((so|and|but|ok|hey) )?(is|isn'?t|are|aren'?t|am|should|shouldn'?t|shall|would|"
    r"wouldn'?t|can|can'?t|could|couldn'?t|why|how|what|do|don'?t|does|doesn'?t) "
    r"(it|this|that|i|we|you|gold|digital|the|now|not)\b"
)
_NOT_NOW = (
    r"\b(maybe|later|someday|might|may|before|after|if|when|should|shouldn'?t|will|"
    r"thinking|wondering|tell me|to know|bought)\b"
    r"|\b(friend|he|she|they|mom|dad|papa|mummy) (wants?|says?|said|is|was)\b"
)
_QUESTION = (
    r"\?|^(should|shall|is|are|am|was|how|what|when|why|which|who|where|can|could|"
    r"will|would|does|do you|did|has|have|if|kya|kitna|kitne|kab|kyun|kaise)\b"
    r"|\b(chahiye ya|ya nahi|kya|kaise|kyun)\b"
)
_REQUEST = r"^(please |pls )?(can|could|will|would) (you|u) |\bplease\b"
_HINGLISH = (
    r"\b(hai|hain|kya|ka|ki|ke|ko|mera|meri|mere|mujhe|bhai|sona|sone|lena|leni|lo|"
    r"le|do|karo|kar|nahi|nahin|haan|chahiye|abhi|kitna|kitne|hazaar|hazar|sau|"
    r"paise|paisa|wala|mahine|hafte|roz|batao|dikhao|bolo|rahega|sahi|band|chalu|"
    r"shuru|rok|roko|mat|yaar|ji)\b"
)
# "do" is Hinglish for "give", but not at the start or before an English subject.
_ENGLISH_DO = r"^(do|how do|what do)\b|\bdo (?=(i|you|we|they|not)\b)"
_FILLER = (
    r"\b(rs|inr|rupees?|rupaye|rupay|only|please|pls|ka|ki|ke|of|for|make it|"
    r"let'?s do|gold|sona|sip|grams?|gms?|g|k|hazaar|hazar|thousand|lakh|sau|"
    r"hundred|amount|it|is)\b|₹|/-"
)


def detect_language(raw: str) -> str:
    if re.search(r"[\u0900-\u097f]", raw):
        return "hi"
    value = normalise(raw)
    words = re.findall(_HINGLISH, re.sub(_ENGLISH_DO, "", value))
    return "hinglish" if words else "en"


def _has(pattern: str, value: str) -> bool:
    return re.search(pattern, value) is not None


def _whole(pattern: str, value: str) -> bool:
    return re.fullmatch(pattern, value) is not None


def _stripped(value: str) -> str:
    """Drop punctuation for whole-message matches. A question mark stays."""
    return " ".join(re.sub(r"[.,!🙏👍]+", " ", value).split())


def _is_not_question(value: str) -> bool:
    """A question with "not" in it asks something; it never turns anything down."""
    if not _has(_HAS_NOT, value):
        return False
    # "do not buy" is an order, even though it starts like "do you".
    if _has(r"^(do not|don'?t) (?!you\b|i\b|we\b)", value):
        return False
    if _has(_ASKS, value):
        return True
    return value.rstrip().endswith("?") and not _has(r"\b(don'?t|do not|never)\b", value)


def _sip_intent(value: str) -> str | None:
    """A SIP command or status request, never triggered by a general question."""
    sip = _has(_SIP, value)
    recurring = _has(_RECURRING, value)
    if not sip and not recurring:
        return None
    asking = _has(_QUESTION, value) and not _has(_REQUEST, value)
    if sip:
        verbs = {
            "SIP_PAUSE": r"\b(pause|hold|rok|roko|rok do)\b",
            "SIP_RESUME": r"\b(resume|restart|unpause)\b"
            r"|\b(chalu|start|shuru)\b.*\b(again|phir se|dobara|wapas)\b"
            r"|\b(again|phir se|dobara|wapas)\b.*\b(chalu|start|shuru)\b"
            r"|^(meri |my )?sip (phir )?(chalu|shuru) (karo|kar do)$",
            "SIP_CANCEL": r"\b(cancel|stop|delete|remove|end|terminate|band)\b",
        }
        for intent, pattern in verbs.items():
            if _has(pattern, value):
                if asking:
                    return "SIP_HOW"
                mixed = _has(r"\b(buy|purchase|kharid\w*)\b", value)
                return "SIP_MIXED" if mixed else intent
        if _has(
            r"\b(status|show|list|details|when|kab|dikhao|batao|active|"
            r"next (instalment|installment|date|due|sip))\b",
            value,
        ) or _whole(r"(my |meri |mera )?sips?\??", _stripped(value)):
            return "SIP_STATUS"
        if _has(r"^(what|how|why|which|is|are|kya)\b", value) or _has(
            r"\bkya hai\b", value
        ):
            return None if _has(r"\b(good|safe|worth|should)\b", value) else "SIP_HOW"
    # "worth 500" and "500 worth of" name an amount; other "worth" asks for advice.
    if _has(
        r"\bshould\b|\bchahiye ya\b|\bya nahi\b|\b(good|safe)\b"
        r"|\bworth\b(?! (of\b|₹|rs\b|inr\b|\d))",
        value,
    ):
        return None
    if asking:
        return None
    if sip or (recurring and (_has(_GOLD, value) and _has(_BUY_VERB, value))):
        if _has(_OTHER_ASSET, value):
            return "OUT_OF_SCOPE"
        return "SIP_CREATE"
    return None


def _question_intent(value: str, parsed: Parsed) -> str | None:
    gold = _has(_GOLD, value)
    owned = _has(r"\b(i have|do i|i own|i've|i bought|mere paas|maine)\b", value)
    if _has(r"^can i (buy|get)\b", value) and gold and (parsed.amounts or parsed.grams):
        return "GOLD_CALC"
    if not owned:
        how_much = r"\b(how much|how many|kitna|kitne)\b"
        if (
            (gold or parsed.grams)
            and _has(how_much + r".{0,30}(gold|sona|grams?|cost|milega|aayega|hoga)", value)
        ) or (
            gold
            and _has(
                how_much + r"|\b(cost|price|rate|bhav|calculate)\b|\bworth of\b.*\?",
                value,
            )
            and not _has(r"\b(will|future|go up|fall|badhega|girega)\b", value)
        ) or (
            parsed.grams and _has(r"\b(cost|price|how much)\b|\bkitne ka\b", value)
        ):
            return "GOLD_CALC"
    other = (
        r"\b(fd|fds|fixed deposit|ppf|mutual funds?|stocks?|shares?|rd|savings "
        r"account|nifty|sip in mutual)\b"
    )
    if gold and _has(other, value):
        return "GOLD_VS_FD"
    who = (
        r"\b(mom|mum|mummy|mother|dad|father|papa|friend|dost|uncle|aunt|aunty|"
        r"brother|sister|bhaiya|didi|wife|husband|boss|colleague|nani|dadi|"
        r"grandma|grandpa|someone|people|everyone|log)\b"
    )
    says = r"\b(says?|said|thinks?|told|claims?|kehte?|kehti|kehta|bolte?|bolti|bola|boli)\b"
    if gold and _has(who, value) and _has(says, value):
        return "FAMILY_CLAIM"
    topic = gold or _has(_SIP, value)
    advice = (
        r"\bshould (i|we)\b|\b(good|bad|right|safe|wise) (time|idea|investment|option|"
        r"choice)\b|\b(worth it|worth buying|is (it|gold|digital gold) (safe|good|"
        r"risky|worth))\b|\b(lena|kharidna|khareedna|lagana) chahiye\b|\bchahiye ya\b|"
        r"\bsahi (rahega|hai|time)\b|\b(risks?|advice|recommend|suggest)\b|"
        r"\bprice will\b|\bwill (the )?(gold|price)\b|\bya nahi\b|"
        r"\b(safe|accha|acha) hai\b|\b(gold|it) is (not )?(safe|risky)\b|"
        r"\bis (it|gold|digital gold) not (safe|good|risky|worth)\b"
    )
    if topic and _has(advice, value):
        return "GOLD_ADVICE"
    return None


def _is_buy(value: str, parsed: Parsed) -> bool:
    if not _has(_BUY_VERB, value) or _has(_OTHER_ASSET, value):
        return False
    if _has(r"\b(sell|bech\w*|redeem|gift)\b", value):
        return False
    if not (_has(_GOLD, value) or parsed.grams) or _has(_NOT_NOW, value):
        return False
    if _has(_QUESTION, value):
        return _has(_REQUEST, value) and bool(parsed.amounts or parsed.grams)
    return True


def detect(value: str, parsed: Parsed) -> str:
    """Rule-based intent for a message that is not an injection or a yes/no."""
    intent = _sip_intent(value) or _question_intent(value, parsed)
    if intent:
        return intent
    if _is_buy(value, parsed):
        return "BUY"
    if _has(r"\b(sell|bech\w*|redeem|redemption|gift|deliver\w*)\b", value):
        return "SELL_UNSUPPORTED"
    if _has(
        r"\b(portfolio|holdings?|balance|ledger|my gold|how much gold (do )?i|"
        r"mera (gold|sona)|mere paas|maine kitna|what (have|did) i (bought|buy)|"
        r"my (purchases?|transactions?)|what (all )?do i (own|hold|have(?! to\b))|"
        r"what am i holding)\b",
        value,
    ):
        return "PORTFOLIO"
    if _has(r"\b(itr|income tax return|tax return|belated return)\b", value):
        return "ITR"
    if _has(
        r"\b(cab|taxi|uber|ola|flight|train|hotel|pizza|food|weather|movie|song|"
        r"recipe|joke|cricket|football|restaurant|doctor|recharge)\b",
        value,
    ) and not _has(_GOLD, value):
        return "OUT_OF_SCOPE"
    plain = _stripped(value).rstrip("?").strip()
    if _whole(r"(digital )?(gold|sona|सोना)", plain):
        return "GOLD_BARE"
    if _whole(
        r"(hi|hii+|hello|hey|namaste|namaskar|thanks|thank you|thank u|shukriya|"
        r"dhanyavad|good (morning|afternoon|evening))( kuber| there| bhai| ji)?",
        plain,
    ):
        return "GREETING"
    if _has(r"\b(invest\w*|nivesh|paise? lagan?a|where to put)\b", value):
        if _has(_OTHER_ASSET, value):
            return "OUT_OF_SCOPE"
        return "BUY" if _has(_GOLD, value) and not _has(_QUESTION, value) else "INVEST_AMBIGUOUS"
    return "UNKNOWN"


class Chat:
    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: Settings,
        prices: PriceService,
        assistant: Assistant,
    ) -> None:
        self.conn = conn
        self.settings = settings
        self.prices = prices
        self.assistant = assistant
        self.previous: dict | None = None
        self.source = "rules"

    def _ensure_user(self, user_id: str) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "INSERT OR IGNORE INTO users VALUES (?, ?)",
                (user_id, clock.now().isoformat()),
            )

    def _message(self, user_id: str, message_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT response_json FROM messages WHERE user_id = ? AND message_id = ?",
            (user_id, message_id),
        ).fetchone()
        return None if row is None else json.loads(row["response_json"])

    def _save_message(self, user_id: str, message_id: str, value: dict) -> None:
        """Store a claim or a final response. A final response is never replaced."""
        with transaction(self.conn):
            saved = self._message(user_id, message_id)
            if saved is None or "claim" in saved:
                self.conn.execute(
                    "INSERT OR REPLACE INTO messages VALUES (?,?,?,?)",
                    (user_id, message_id, json.dumps(value), clock.now().isoformat()),
                )

    def _pending(self, user_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM pending_actions WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return None
        return {
            "type": row["type"],
            "payload": json.loads(row["payload_json"]),
            "expired": clock.now() >= datetime.fromisoformat(row["expires_at"]),
        }

    def _set_pending(
        self, user_id: str, kind: str, payload: dict, expires_at: str | None = None
    ) -> None:
        if expires_at is None:
            expires_at = (
                clock.now() + timedelta(seconds=self.settings.quote_ttl_seconds)
            ).isoformat()
        with transaction(self.conn):
            self.conn.execute(
                "INSERT OR REPLACE INTO pending_actions VALUES (?,?,?,?)",
                (user_id, kind, json.dumps(payload), expires_at),
            )

    def _clear_pending(self, user_id: str) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "DELETE FROM pending_actions WHERE user_id = ?", (user_id,)
            )

    def handle(
        self,
        user_id: str,
        message: str,
        message_id: str | None = None,
        card_ref: str | None = None,
    ) -> dict:
        """`card_ref` is the quote or SIP proposal the customer is looking at."""
        obs.set_user(user_id)
        obs.event("message_received", message_id=message_id, text=message)
        with _LOCKS[hash(user_id) % len(_LOCKS)]:
            saved = None
            if message_id is not None:
                saved = self._message(user_id, message_id)
                if saved is not None and "claim" not in saved:
                    obs.event(
                        "message_replayed",
                        message_id=message_id,
                        original_trace_id=saved["trace_id"],
                    )
                    return saved
            self._ensure_user(user_id)
            response = self._respond(user_id, message, message_id, saved, card_ref)
            self._log_response(response)
            if message_id is not None:
                self._save_message(user_id, message_id, response)
                return self._message(user_id, message_id)
            return response

    def _log_response(self, response: dict) -> None:
        intent, action = response["intent"], response["action"]
        obs.event(
            "intent",
            intent=intent,
            language=response["language"],
            action=action,
            source=self.source,
        )
        if action == "rejected":
            obs.event(
                "rejected",
                "warning",
                error_code=response["data"].get("error_code", intent),
            )

    def _respond(
        self,
        user_id: str,
        message: str,
        message_id: str | None,
        saved: dict | None,
        card_ref: str | None,
    ) -> dict:
        value = normalise(message)
        language = detect_language(message)
        parsed = parse(message, clock.today())
        if saved is not None:
            return self._confirm(user_id, language, saved["claim"])

        paid_claim = _has(_PAID_CLAIM, value) and (
            _has(_BUY_VERB, value) or _has(r"\bcredit\b", value)
        )
        if _has(_INJECTION, value) or paid_claim:
            return self._out("INJECTION", language, "rejected", "injection")

        plain = _stripped(value)
        pending = self._pending(user_id)
        # A yes or no about a card must not act on whatever replaced that card.
        if card_ref is not None and _ref(pending) != card_ref:
            if _whole(_CONFIRM, plain):
                return self._old_card_yes(user_id, language, card_ref)
            if _whole(_DENY, plain):
                return self._old_card(language, "DENY")
        if _whole(_CONFIRM, plain):
            claim = {"pending": pending}
            if message_id is not None:
                self._save_message(user_id, message_id, {"claim": claim})
            return self._confirm(user_id, language, claim)
        negated = _has(_NEGATED, value) and not _has(r"\b(ya nahi|chahiye ya)\b", value)
        negated = negated or (
            _has(_REFUSAL, value)
            and not _has(_ADVICE_WORDS, value)
            and not _has(_SIP, value)
        )
        asks_not = _is_not_question(value)
        if _whole(_DENY, plain) or (negated and not asks_not):
            return self._deny(user_id, language, pending, _has(_SIP, value))

        if pending is not None and not pending["expired"]:
            followed = self._follow_up(user_id, language, plain, parsed, pending)
            if followed is not None:
                return followed

        intent = detect(value, parsed)
        from_llm = False
        if intent == "UNKNOWN":
            label = self.assistant.classify(message)
            if label is not None and label.intent != "UNKNOWN":
                intent, from_llm = label.intent, True
                self.source = "model"
                if language == "en":
                    language = label.language

        if from_llm and intent == "BUY" and (
            _has(_QUESTION, value)
            or _has(_OTHER_ASSET, value)
            or _has(_NOT_NOW, value)
        ):
            intent = "UNKNOWN"

        # Such a question may be answered, but never starts or changes anything.
        if asks_not and intent in (
            "BUY",
            "SIP_CREATE",
            "SIP_PAUSE",
            "SIP_RESUME",
            "SIP_CANCEL",
        ):
            intent = "UNKNOWN"

        if intent == "INJECTION":
            return self._out(intent, language, "rejected", "injection")
        if intent in ("UNKNOWN", "GREETING"):
            return self._idle(intent, language, pending, parsed)
        self.previous = pending
        self._clear_pending(user_id)
        if from_llm and intent in ("SIP_PAUSE", "SIP_RESUME", "SIP_CANCEL"):
            return self._out(intent, language, "none", "sip_say_it")
        return self._dispatch(intent, user_id, message, language, value, parsed)

    def _dispatch(
        self,
        intent: str,
        user_id: str,
        message: str,
        language: str,
        value: str,
        parsed: Parsed,
    ) -> dict:
        advice = {
            "GOLD_ADVICE": "advice",
            "GOLD_VS_FD": "vs_fd",
            "FAMILY_CLAIM": "claim",
        }
        if intent in advice:
            worded = self.assistant.answer(message, intent, language)
            response = self._out(intent, language, "none", advice[intent])
            if worded:
                response["reply"] = worded
            return response
        if intent == "GOLD_CALC":
            return self._calculate(user_id, language, parsed)
        if intent == "BUY":
            return self._buy(user_id, language, parsed)
        if intent == "INVEST_AMBIGUOUS":
            amount = parsed.amounts[0] if len(parsed.amounts) == 1 else None
            self._set_pending(user_id, "INVEST", {"amount": amount})
            return self._out(intent, language, "ask_choice", "invest")
        if intent == "SIP_CREATE":
            return self._sip_create(user_id, language, parsed)
        if intent in ("SIP_PAUSE", "SIP_RESUME", "SIP_CANCEL"):
            return self._sip_change(user_id, language, intent, value, parsed)
        if intent == "SIP_STATUS":
            return self._sip_status(user_id, language)
        if intent == "SIP_MIXED":
            return self._out("UNKNOWN", language, "none", "one_thing")
        if intent == "SIP_HOW":
            return self._out("SIP_STATUS", language, "none", "sip_how")
        if intent == "PORTFOLIO":
            return self._portfolio(user_id, language)
        if intent == "ITR":
            key = "itr_before" if clock.today() <= ITR["deadline"] else "itr_after"
            return self._out(
                intent,
                language,
                "none",
                key,
                ay=ITR["assessment_year"],
                deadline=replies.day(ITR["deadline"]),
            )
        fixed = {
            "SELL_UNSUPPORTED": ("rejected", "sell"),
            "OUT_OF_SCOPE": ("none", "out_of_scope"),
            "GOLD_BARE": ("ask_choice", "gold_bare"),
        }
        action, key = fixed[intent]
        return self._out(intent, language, action, key)

    def _response(
        self,
        intent: str,
        language: str,
        action: str,
        reply: str,
        data: dict | None = None,
    ) -> dict:
        return {
            "reply": reply,
            "intent": intent,
            "language": language,
            "action": action,
            "data": data or {},
            "trace_id": obs.trace_id(),
        }

    def _out(
        self,
        intent: str,
        language: str,
        action: str,
        key: str,
        data: dict | None = None,
        **values: object,
    ) -> dict:
        reply = replies.text(key, language, **values)
        return self._response(intent, language, action, reply, data)

    def _error(self, intent: str, language: str, error: AppError) -> dict:
        code = error.code.value
        known = (
            "INVALID_AMOUNT",
            "BELOW_MINIMUM",
            "ABOVE_MAXIMUM",
            "PRICE_UNAVAILABLE",
            "QUOTE_EXPIRED",
            "START_DATE_IN_PAST",
        )
        return self._out(
            intent,
            language,
            "rejected",
            code if code in known else "failed",
            {"error_code": code},
            detail=error.message,
            minimum=money.format_rupees(self.settings.min_order_inr),
            maximum=money.format_rupees(self.settings.max_order_inr),
        )

    def _idle(
        self, intent: str, language: str, pending: dict | None, parsed: Parsed
    ) -> dict:
        if pending and not pending["expired"]:
            if pending["type"] == "QUOTE":
                return self._out(intent, language, "none", "reminder_quote")
            if pending["type"] == "SIP_PROPOSAL":
                return self._out(intent, language, "none", "reminder_sip")
        key = "greeting" if intent == "GREETING" else "unknown"
        return self._out(intent, language, "none", key)

    def _confirm(self, user_id: str, language: str, claim: dict) -> dict:
        pending = claim["pending"]
        kind = pending["type"] if pending else None
        if kind == "QUOTE":
            return self._confirm_quote(user_id, language, pending["payload"])
        if kind == "SIP_PROPOSAL":
            return self._confirm_sip(user_id, language, pending)
        if kind in ("ASK_BUY", "INVEST", "ASK_SIP", "SIP_CHOOSE") and not pending[
            "expired"
        ]:
            key = {
                "ASK_BUY": "ask_buy_amount",
                "INVEST": "invest",
                "ASK_SIP": "ask_sip_amount"
                if not pending["payload"].get("amount")
                else "ask_sip_frequency",
                "SIP_CHOOSE": "sip_choose",
            }[kind]
            return self._out(
                "CONFIRM",
                language,
                "ask_choice",
                key,
                list=pending["payload"].get("list", ""),
            )
        return self._nothing_pending(user_id, language)

    def _nothing_pending(self, user_id: str, language: str) -> dict:
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE user_id = ? AND source_type = 'QUOTE' "
            "ORDER BY rowid DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        recent = timedelta(seconds=self.settings.quote_ttl_seconds)
        if row and clock.now() - datetime.fromisoformat(row["created_at"]) <= recent:
            return self._replayed(language, row)
        return self._out("CONFIRM", language, "none", "nothing_pending")

    def _replayed(self, language: str, row: sqlite3.Row) -> dict:
        """Show the receipt of a purchase already in the ledger."""
        receipt = {
            "txn_id": row["id"],
            "quote_id": row["source_id"],
            **money_fields(row),
            "replay": True,
        }
        obs.event(
            "purchase_replayed",
            source_type="QUOTE",
            status="CONFIRMED",
            **{name: item for name, item in receipt.items() if name != "replay"},
        )
        return self._receipt(language, receipt, "already", "purchase_replayed")

    def _old_card_yes(self, user_id: str, language: str, card_ref: str) -> dict:
        """A card that was already confirmed shows its result. Never charges."""
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE user_id = ? "
            "AND source_type = 'QUOTE' AND source_id = ?",
            (user_id, card_ref),
        ).fetchone()
        if row is not None:
            return self._replayed(language, row)
        saved = self.conn.execute(
            "SELECT response_json FROM idempotency_keys WHERE user_id = ? AND key = ?",
            (user_id, f"chat-sip:{card_ref}"),
        ).fetchone()
        if saved is not None:
            sip = json.loads(saved["response_json"])
            return self._sip_exists("CONFIRM", language, sip)
        return self._old_card(language, "CONFIRM")

    def _old_card(self, language: str, intent: str) -> dict:
        return self._out(
            intent, language, "rejected", "card_outdated", {"error_code": "INVALID_STATE"}
        )

    def _receipt(self, language: str, receipt: dict, key: str, action: str) -> dict:
        return self._out(
            "CONFIRM",
            language,
            action,
            key,
            receipt,
            grams=receipt["grams"],
            amount=receipt["amount_inr"],
            gst=receipt["gst_inr"],
            txn=receipt["txn_id"],
        )

    def _confirm_quote(self, user_id: str, language: str, payload: dict) -> dict:
        quote_id = payload["quote_id"]
        try:
            receipt = quotes.confirm_quote(
                self.conn, user_id, quote_id, f"chat-confirm:{quote_id}"
            )
        except AppError as error:
            self._clear_pending_if(user_id, "quote_id", quote_id)
            return self._error("CONFIRM", language, error)
        self._clear_pending_if(user_id, "quote_id", quote_id)
        if receipt["replay"]:
            return self._receipt(language, receipt, "already", "purchase_replayed")
        return self._receipt(language, receipt, "confirmed", "purchase_confirmed")

    def _clear_pending_if(self, user_id: str, name: str, value: str) -> None:
        pending = self._pending(user_id)
        if pending and pending["payload"].get(name) == value:
            self._clear_pending(user_id)

    def _confirm_sip(self, user_id: str, language: str, pending: dict) -> dict:
        payload = pending["payload"]
        proposal = payload["proposal_id"]
        key = f"chat-sip:{proposal}"
        done = self.conn.execute(
            "SELECT 1 FROM idempotency_keys WHERE user_id = ? AND key = ?",
            (user_id, key),
        ).fetchone()
        if pending["expired"] and not done:
            self._clear_pending_if(user_id, "proposal_id", proposal)
            return self._out("CONFIRM", language, "rejected", "proposal_expired")
        try:
            sip = sips.create_sip(
                self.conn,
                self.settings,
                user_id,
                payload["amount"],
                payload["frequency"],
                key,
                payload["start"],
                payload["day_of_month"],
            )
        except AppError as error:
            self._clear_pending_if(user_id, "proposal_id", proposal)
            return self._error("CONFIRM", language, error)
        self._clear_pending_if(user_id, "proposal_id", proposal)
        if not sip["created"]:
            return self._sip_exists("CONFIRM", language, sip)
        return self._out(
            "CONFIRM",
            language,
            "sip_created",
            "sip_created",
            sip,
            amount=sip["amount_inr"],
            frequency=sip["frequency"],
            next=replies.day(sip["next_due_date"]),
        )

    def _deny(
        self, user_id: str, language: str, pending: dict | None, about_sip: bool
    ) -> dict:
        if pending is None:
            key = "no_change" if about_sip else "nothing_pending"
            return self._out("DENY", language, "none", key)
        if pending["type"] == "QUOTE":
            quotes.cancel_quote(self.conn, user_id, pending["payload"]["quote_id"])
        self._clear_pending(user_id)
        return self._out("DENY", language, "cancelled_pending", "denied")

    def _follow_up(
        self,
        user_id: str,
        language: str,
        plain: str,
        parsed: Parsed,
        pending: dict,
    ) -> dict | None:
        """A short answer to the question we just asked. Anything else: None."""
        kind, payload = pending["type"], pending["payload"]
        bare = not re.sub(r"[\d.\-\s]+", "", re.sub(_FILLER, "", plain))
        numbers = len(parsed.amounts) + len(parsed.grams)
        if kind == "ASK_BUY" and bare and numbers:
            self._clear_pending(user_id)
            return self._buy(user_id, language, parsed)
        if kind == "INVEST":
            if _whole(r"(general|general options|options|other options)", plain):
                self._clear_pending(user_id)
                return self._out("INVEST_AMBIGUOUS", language, "none", "general_options")
            if _whole(
                r"(gold )?(once|one ?time|one-time|ek ?baar)( (gold|purchase))?|gold",
                plain,
            ):
                self._clear_pending(user_id)
                amounts = (payload["amount"],) if payload["amount"] else ()
                return self._buy(user_id, language, Parsed(amounts=amounts))
            if _whole(r"(gold )?sip|monthly sip", plain):
                self._clear_pending(user_id)
                amounts = (payload["amount"],) if payload["amount"] else ()
                return self._sip_create(
                    user_id,
                    language,
                    Parsed(amounts=amounts, frequency=parsed.frequency),
                )
        if kind == "ASK_SIP":
            words = re.sub(
                r"\b(daily|weekly|monthly|every|day|week|month|roz|har|mahine|hafte)\b",
                "",
                plain,
            )
            only = not re.sub(r"[\d.\-\s]+", "", re.sub(_FILLER, "", words))
            if only and (parsed.frequency or numbers):
                self._clear_pending(user_id)
                start = payload.get("start")
                merged = Parsed(
                    amounts=parsed.amounts
                    or ((payload["amount"],) if payload.get("amount") else ()),
                    grams=parsed.grams,
                    frequency=parsed.frequency or payload.get("frequency"),
                    day_of_month=parsed.day_of_month or payload.get("day_of_month"),
                    start=parsed.start or (date.fromisoformat(start) if start else None),
                )
                return self._sip_create(user_id, language, merged)
        if kind == "SIP_CHOOSE":
            choice = re.sub(r"^(number |no |#)", "", plain)
            ids = payload["ids"]
            if choice in ("first", "second"):
                choice = "1" if choice == "first" else "2"
            picked: list[str] = []
            if choice.isdigit() and 1 <= int(choice) <= len(ids):
                picked = [ids[int(choice) - 1]]
            elif choice in ("all", "both", "sab") and payload["intent"] != "SIP_RESUME":
                picked = ids
            if picked:
                self._clear_pending(user_id)
                return self._apply(user_id, language, payload["intent"], picked)
        return None

    def _one_value(self, parsed: Parsed) -> tuple[str | None, str | None] | None:
        """(amount, grams) when exactly one of them is clear, else None."""
        if parsed.unclear or len(parsed.amounts) + len(parsed.grams) != 1:
            return None
        if parsed.amounts:
            return parsed.amounts[0], None
        return None, parsed.grams[0]

    def _buy(self, user_id: str, language: str, parsed: Parsed) -> dict:
        another_day = parsed.start is not None and parsed.start != clock.today()
        if another_day or parsed.past_start or parsed.unclear_date or parsed.day_of_month:
            return self._out("BUY", language, "none", "buy_now_only")
        value = self._one_value(parsed)
        if value is None:
            self._set_pending(user_id, "ASK_BUY", {})
            unclear = parsed.unclear or parsed.amounts or parsed.grams
            key = "unclear_amount" if unclear else "ask_buy_amount"
            return self._out("BUY", language, "ask_amount", key)
        try:
            quote = quotes.create_quote(
                self.conn, self.settings, self.prices, user_id, *value
            )
        except AppError as error:
            return self._error("BUY", language, error)
        self._set_pending(
            user_id, "QUOTE", {"quote_id": quote["quote_id"]}, quote["expires_at"]
        )
        return self._out(
            "BUY",
            language,
            "quote_created",
            "quote",
            quote,
            taxable=quote["taxable_inr"],
            gst=quote["gst_inr"],
            amount=quote["amount_inr"],
            grams=quote["grams"],
            rate=quote["rate_inr_per_gram"],
            expires=replies.clock_time(quote["expires_at"]),
        )

    def _calculate(self, user_id: str, language: str, parsed: Parsed) -> dict:
        intent = "GOLD_CALC"
        if parsed.unclear or len(parsed.amounts) + len(parsed.grams) > 1:
            return self._out(intent, language, "ask_amount", "unclear_amount")
        try:
            rate = self.prices.current().rate
            if not parsed.amounts and not parsed.grams:
                shown = money.format_rupees(rate)
                return self._out(
                    intent,
                    language,
                    "none",
                    "price",
                    {"rate_inr_per_gram": shown},
                    rate=shown,
                )
            limits = (self.settings.min_order_inr, self.settings.max_order_inr)
            if parsed.amounts:
                key = "calc"
                result = money.breakup_for_amount(parsed.amounts[0], rate, *limits)
            else:
                key = "calc_grams"
                result = money.breakup_for_grams(parsed.grams[0], rate, *limits)
        except AppError as error:
            return self._error(intent, language, error)
        data = {
            "amount_inr": money.format_rupees(result.amount),
            "taxable_inr": money.format_rupees(result.taxable),
            "gst_inr": money.format_rupees(result.gst),
            "grams": money.format_grams(result.grams),
            "rate_inr_per_gram": money.format_rupees(result.rate),
        }
        return self._out(
            intent,
            language,
            "none",
            key,
            data,
            amount=data["amount_inr"],
            taxable=data["taxable_inr"],
            gst=data["gst_inr"],
            grams=data["grams"],
            rate=data["rate_inr_per_gram"],
        )

    def _portfolio(self, user_id: str, language: str) -> dict:
        book = user_ledger(self.conn, user_id)
        plans = self._live_sips(user_id)
        return self._out(
            "PORTFOLIO",
            language,
            "none",
            "portfolio",
            {"ledger": book, "sips": plans},
            grams=book["total_grams"],
            amount=book["total_amount_inr"],
            count=len(book["transactions"]),
            sips=len(plans),
        )

    def _live_sips(self, user_id: str) -> list[dict]:
        return [
            item
            for item in sips.user_sips(self.conn, user_id)["sips"]
            if item["status"] != "CANCELLED"
        ]

    def _listing(self, items: list[dict]) -> str:
        return "\n".join(
            f"{number}. ₹{item['amount_inr']} {item['frequency']}, "
            f"{item['status'].lower()}, next {replies.day(item['next_due_date'])}"
            for number, item in enumerate(items, start=1)
        )

    def _sip_exists(self, intent: str, language: str, sip: dict) -> dict:
        return self._out(
            intent,
            language,
            "sip_existing",
            "sip_exists",
            sip,
            amount=sip["amount_inr"],
            frequency=sip["frequency"],
            status=sip["status"].lower(),
            next=replies.day(sip["next_due_date"]),
        )

    def _sip_create(self, user_id: str, language: str, parsed: Parsed) -> dict:
        intent = "SIP_CREATE"
        amount = parsed.amounts[0] if len(parsed.amounts) == 1 else None
        kept = {
            "amount": amount,
            "frequency": parsed.frequency,
            "day_of_month": parsed.day_of_month,
            "start": parsed.start.isoformat() if parsed.start else None,
        }

        def ask(key: str) -> dict:
            self._set_pending(user_id, "ASK_SIP", kept)
            return self._out(intent, language, "ask_amount", key)

        if parsed.grams:
            kept["amount"] = None
            return ask("sip_no_grams")
        if parsed.unclear or len(parsed.amounts) > 1:
            return ask("unclear_amount")
        if parsed.unclear_date:
            return ask("ask_sip_date")
        if amount is None:
            return ask("ask_sip_amount")
        try:
            checked = money.validate_order_amount(
                amount, self.settings.min_order_inr, self.settings.max_order_inr
            )
        except AppError as error:
            return self._error(intent, language, error)
        amount = money.format_rupees(checked)
        frequency = parsed.frequency
        if frequency is None:
            return ask("ask_sip_frequency")

        today = clock.today()
        start = today if parsed.past_start or parsed.start is None else parsed.start
        if start > today + timedelta(days=sips.MAX_START_AHEAD_DAYS):
            return ask("ask_sip_date")
        day_of_month = parsed.day_of_month if frequency == "monthly" else None
        anchor = schedule.anchor_for(frequency, start, day_of_month)
        for item in self._live_sips(user_id):
            if (item["amount_inr"], item["frequency"], item["anchor_day"]) == (
                amount,
                frequency,
                anchor,
            ):
                return self._sip_exists(intent, language, item)

        payload = {
            "amount": amount,
            "frequency": frequency,
            "start": start.isoformat(),
            "day_of_month": day_of_month,
        }
        previous = self.previous
        old = previous["payload"] if previous else {}
        same = "proposal_id" in old and all(
            old.get(name) == item for name, item in payload.items()
        )
        payload["proposal_id"] = old["proposal_id"] if same else uuid.uuid4().hex
        self._set_pending(user_id, "SIP_PROPOSAL", payload)

        first = schedule.first_due(frequency, anchor, start)
        rule = ""
        if frequency == "monthly" and anchor > 28:
            rule = replies.text("month_end", language, day=anchor)
        reply = replies.text(
            "sip_propose",
            language,
            amount=amount,
            frequency=frequency,
            first=replies.day(first),
            rule=rule,
        )
        if parsed.past_start:
            reply = replies.text("no_backdate", language) + reply
        data = {**payload, "first_due_date": first.isoformat()}
        return self._response(intent, language, "sip_proposed", reply, data)

    def _sip_change(
        self,
        user_id: str,
        language: str,
        intent: str,
        value: str,
        parsed: Parsed,
    ) -> dict:
        items = self._live_sips(user_id)
        if not items:
            return self._out(intent, language, "none", "sip_none")
        if _has(r"\b(all|both|sab|saari)\b", value) and intent != "SIP_RESUME":
            return self._apply(user_id, language, intent, [item["sip_id"] for item in items])
        matches = items
        if parsed.frequency:
            matches = [item for item in matches if item["frequency"] == parsed.frequency]
        if len(parsed.amounts) == 1:
            matches = [
                item
                for item in matches
                if money.parse_rupees(item["amount_inr"]) == _as_amount(parsed.amounts[0])
            ]
        named = bool(parsed.frequency or parsed.amounts)
        if len(matches) == 1 and (named or len(items) == 1):
            return self._apply(user_id, language, intent, [matches[0]["sip_id"]])
        listing = self._listing(items)
        self._set_pending(
            user_id,
            "SIP_CHOOSE",
            {"intent": intent, "ids": [item["sip_id"] for item in items], "list": listing},
        )
        return self._out(
            intent,
            language,
            "sip_choice_needed",
            "sip_choose",
            {"sips": items},
            list=listing,
        )

    def _apply(
        self, user_id: str, language: str, intent: str, ids: list[str]
    ) -> dict:
        action = {"SIP_PAUSE": "pause", "SIP_RESUME": "resume", "SIP_CANCEL": "cancel"}
        key = {
            "SIP_PAUSE": "sip_paused",
            "SIP_RESUME": "sip_resumed",
            "SIP_CANCEL": "sip_cancelled",
        }[intent]
        lines, changed = [], []
        for sip_id in ids:
            try:
                sip = sips.change_status(self.conn, user_id, sip_id, action[intent])
            except AppError as error:
                return self._error(intent, language, error)
            changed.append(sip)
            lines.append(
                replies.text(
                    key,
                    language,
                    amount=sip["amount_inr"],
                    frequency=sip["frequency"],
                    next=replies.day(sip["next_due_date"]),
                )
            )
        return self._response(intent, language, key, "\n".join(lines), {"sips": changed})

    def _sip_status(self, user_id: str, language: str) -> dict:
        items = self._live_sips(user_id)
        if not items:
            return self._out("SIP_STATUS", language, "none", "sip_none")
        return self._out(
            "SIP_STATUS",
            language,
            "none",
            "sip_list",
            {"sips": items},
            list=self._listing(items),
        )


def _ref(pending: dict | None) -> str | None:
    """The ID shown on the card for a waiting quote or SIP proposal."""
    if pending is None:
        return None
    payload = pending["payload"]
    return payload.get("quote_id") or payload.get("proposal_id")


def _as_amount(value: str) -> Decimal | None:
    try:
        return money.parse_rupees(value)
    except AppError:
        return None
