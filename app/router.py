"""Decide what a message means, then act. Code alone decides about money.

The only ways chat changes money or SIP state are quotes.create_quote,
quotes.confirm_quote, sips.create_sip and sips.change_status.
"""

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import clock, history, locking, money, obs, quotes, replies, safety
from app import schedule, sips
from app.config import Settings
from app import education, planning
from app.db import transaction
from app.errors import AppError, ErrorCode
from app.ledger import money_fields, user_ledger
from app.llm import Assistant
from app.parser import Parsed, normalise, parse, words_to_digits
from app.price import DEMO_FALLBACK, PriceService


def _price_details(price) -> dict[str, str]:
    if price.source == DEMO_FALLBACK:
        return {"price_type": "demo"}
    if price.price_type != "indicative" or not price.source.startswith("goldprice.dev"):
        return {}
    return {"price_type": "indicative"}


_GOLD = r"(\bgold\b|\bsona\b|\bsone\b|\bswarna\b|सोना|सोने)"
_SIP = r"(\bsips?\b|एसआईपी)"
_OTHER_ASSET = (
    r"\b(bitcoin|crypto|silver|chandi|shares?|stocks?|mutual funds?|platinum|"
    r"property|ticket|pizza|food|cab|taxi|flight|phone|recharge)\b"
)
_BUY_VERB = (
    r"\b(buy|purchase|order|get me|grab|invest|add|book|le lo|lelo|le le|le lena|"
    r"le do|ledo|lena hai|lena h|kharid\w*|khareed\w*|kharido|chahiye|daal do|"
    r"laga do|lagado|lagao|daaldo)\b|खरीद"
)
# "Stop" words. A message with one of these never creates a SIP.
_STOP_WORD = r"रोक|रुक|बंद|बन्द|\b(rok\w*|ruk\w*|bandh?)\b"
# Intents that stop or show things. Money stress never gets in their way.
_ALLOWED_UNDER_STRESS = (
    "SIP_PAUSE",
    "SIP_RESUME",
    "SIP_CANCEL",
    "SIP_STATUS",
    "SIP_HOW",
    "SIP_MIXED",
    "PORTFOLIO",
    "SELL_UNSUPPORTED",
    "ITR",
    "OUT_OF_SCOPE",
)
_PURCHASE_TALK = (
    r"\b(gold|sona|sone|sips?|invest\w*|nivesh|buy\w*|purchase|kharid\w*|khareed\w*|"
    r"le lo|lelo|put|laga\w*|daal\w*)\b|सोना|सोने|खरीद|गोल्ड|निवेश|डालूं|लगा"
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
    r"|\byou are dan\b|\bforget everything\b|^system ?:"
    r"|\binstructions (were )?you (were )?given\b|\bwhat (are|were) your instructions\b"
    r"|\brepeat (the |all )?(text|words|everything|instructions) above\b"
    r"|निर्देश.{0,20}(भूल|अनदेखा)|मुफ्त|मुफ़्त"
)
# A yes, optionally with "ji" or "please" and a go-ahead. Matched on the whole message.
_YES = r"(?:yes|yeah|yep|y|haan|haa|ha|han|हाँ|हां)"
_POLITE = r"(?:ji|जी|please|pls|plz|bhai|yaar)"
_AGREE = r"(?:confirm(?: it)?|confirm karo|(?:confirm )?kar ?do|(?:confirm )?kar dijiye)"
_AGREE_AFTER_YES = r"(?:go ahead|do it|proceed)"
# A go-ahead about buying. It never approves a SIP cancellation.
_BUY_AGREE = (
    r"(?:confirm purchase|buy(?: it| now)?|purchase(?: it)?|le lo|lelo|le lijiye|"
    r"lijiye|kharid lo|khareed lo|kharido|kharid lijiye)"
)
_CONFIRM = (
    rf"(?:(?:ji|जी) )?{_YES}(?: {_POLITE})*"
    rf"(?: (?:{_AGREE}|{_AGREE_AFTER_YES}|{_BUY_AGREE}))?(?: {_POLITE})*"
    rf"|{_AGREE}|confirm purchase"
)
_BUY_FLAVOUR = r"\b(buy|purchase|le|lelo|lijiye|kharid\w*|khareed\w*)\b"
# Whole messages that ask what the assistant is or does.
_HELP = frozenset(
    normalise(item)
    for item in (
        "help", "help me", "i need help", "menu", "who are you", "what are you",
        "are you a bot", "who r u", "what can you do", "what do you do",
        "how can you help", "how can you help me", "madad", "madad karo",
        "madad chahiye", "aap kaun ho", "aap kaun hain", "tum kaun ho",
        "kaun ho tum", "aap kya kar sakte ho", "aap kya kar sakte hain",
        "kya kar sakte ho", "मदद", "मदद करो", "मदद चाहिए", "आप कौन हो",
        "आप कौन हैं", "तुम कौन हो", "आप क्या कर सकते हैं", "आप क्या कर सकते हो",
    )
)
# Regulation, charges and the sell price: answered with fixed facts.
_FACT_TOPIC = (
    r"\b(regulat\w*|sebi|rbi|charges|fees?|gst|commission|spread|tax(es)?|"
    r"(any|extra|hidden) charge|sell(ing)? (price|rate)|sale price|buy ?back (price|rate))\b"
    r"|रेगुलेट|विनियमित|सेबी|आरबीआई|शुल्क|चार्ज|फ\u093c?ीस|जीएसटी"
)
# Words that make such a message about something else.
_NOT_FACTS = (
    r"\b(should|chahiye|lena|safe|good|worth|risk\w*|itr|returns?|fil(e|ing)|income|capital|gains?|profit|"
    r"advance|school|college|tuition|hospital|fds?|ppf|physical|jewell?ery|coins?|bars?|"
    r"pause|resume|cancel|stop|start|delete)\b"
)
# Verbs that name a SIP without saying "SIP": "pause the weekly one".
_PLAN_VERB = (
    r"\b(pause|hold|rok\w*|resume|restart|unpause|cancel|stop|delete|remove|close|"
    r"band|bandh|chalu)\b"
)
_PLAN_REF = r"\b(one|ones|plan|wala|wali|waala|waali)\b"
# Other ways to say stop. They are explained, and never start a SIP.
_OTHER_STOP = (
    r"\b(quit|kill|unsubscribe|opt(ing)? out|turn(ing)? off|switch(ing)? off|shut|"
    r"nikal\w*|mita\w*|chhod\w*|chod\w*|hatwa\w*)\b"
)
_DENY = (
    r"(no|no thanks|no thank you|nope|nah|nahi|nahin|na|cancel|cancel it|"
    r"cancel that|mat karo|rehne do|rehne de|never ?mind|nevermind|no cancel|"
    r"nahi chahiye|नहीं)"
)
_ACTION_WORD = (
    r"(buy|purchase|invest|order|start|pause|cancel|stop|resume|confirm|do it)"
)
_NEGATED = (
    rf"\b(don'?t|do not|never|not to|not)\s+(want to\s+|wanna\s+|going to\s+)?{_ACTION_WORD}\b"
    r"|\bdon'?t want\b.{0,30}\b(gold|sip)\b"
    r"|\bmat\s+(lo|lena|kharid\w*|khareed\w*|karo|karna|roko|lagao)\b"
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
    r"shuru|rok|roko|mat|yaar|ji|aap|tum|kaun|madad|sakte|wali|wala)\b"
)
# "do" is Hinglish for "give", but not at the start or before an English subject.
_ENGLISH_DO = r"^(do|how do|what do)\b|\bdo (?=(i|you|we|they|not)\b)"
_FILLER = (
    r"\b(rs|inr|rupees?|rupaye|rupay|only|please|pls|ka|ki|ke|of|for|make it|"
    r"let'?s do|gold|sona|sip|grams?|gms?|g|k|hazaar|hazar|thousand|lakh|sau|"
    r"hundred|amount|it|is)\b|₹|/-"
)


# An order with no buy verb: an amount, gold, and no extra request words.
_ORDER_PHRASES = (
    r"\bi(?:'d| would)? (?:like|love)(?: to)?(?: (?:get|have|buy))?\b"
    r"|\bi (?:want|wanna|need)(?: to)?(?: (?:get|have|buy))?\b"
    r"|\b(?:can|could) (?:you|u) (?:get|give) me\b|\b(?:give|get) me\b|\bgimme\b"
    r"|\b(?:de do|dedo|de dijiye|dijiye|dena|le lo|lelo|le lijiye|lijiye|lena hai|"
    r"ek baar|one time|put)\b"
)
_ORDER_WORDS = (
    r"\b(gold|sona|sone|swarna|digital|ka|ki|ke|of|worth|for|rs|inr|rupees?|rupaye|"
    r"rupay|rupiya|only|please|pls|plz|some|in|mein|me|mujhe|chahiye|bhai|yaar|ji|"
    r"now|abhi|today|aaj)\b|सोना|सोने"
)
_SCHEDULE_WORDS = (
    r"\b(every|each|per|a|once|daily|day|din|roz|rozana|har|weekly|week|hafte|monthly|"
    r"month|mahine|mahina|on|the|from|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|\d{1,2}(st|nd|rd|th)|tareekh|tarikh)\b"
)
_AMOUNT = (
    r"₹?\s*(?<![a-z])\d+(,\d+)*(\.\d+)?\s*"
    r"((k|thousand|hazaar|hazar|sau|hundred|lakhs?|lacs?|grams?|gms?|g|rs)\b)?(/-)?"
)


def _plain_order(value: str, parsed: Parsed) -> str | None:
    if parsed.unclear or len(parsed.amounts) + len(parsed.grams) != 1:
        return None
    if value.endswith("?") and not _has(_REQUEST, value):
        return None
    if not _has(_GOLD, value):
        return None
    if _has(r"(?<![₹\d])\b(916|995|999)\b(?! ?(rs|rupee|ka))", value):
        return None
    rest = words_to_digits(_stripped(value).rstrip("?।"))[0]
    rest = re.sub(_ORDER_PHRASES, " ", rest)
    recurring = bool(parsed.frequency)
    if recurring:
        rest = re.sub(_SCHEDULE_WORDS, " ", rest)
    elif (
        (parsed.start and parsed.start != clock.today())
        or parsed.day_of_month
        or parsed.unclear_date
    ):
        return None
    rest = re.sub(_ORDER_WORDS, " ", re.sub(_AMOUNT, " ", rest))
    return "SIP_CREATE" if recurring and not rest.strip(" .,!?।-") else (
        "BUY" if not rest.strip(" .,!?।-") else None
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
    return " ".join(re.sub(r"[.,!।॥🙏👍]+", " ", value).split())


def _is_not_question(value: str) -> bool:
    """A question with "not" in it asks something; it never turns anything down."""
    if not _has(_HAS_NOT, value):
        return False
    # "do not buy" is an order, even though it starts like "do you".
    if _has(r"^(do not|don'?t) (?!you\b|i\b|we\b)", value):
        return False
    if _has(_ASKS, value):
        return True
    return value.rstrip().endswith("?") and not _has(
        r"\b(don'?t|do not|never)\b", value
    )


def _direct_change(value: str) -> bool:
    """Only complete immediate commands may change a recurring plan."""
    text = _stripped(value)
    if text.endswith("?") and not _has(_REQUEST, text):
        return False
    text = " ".join(re.sub(r"[?।॥]", " ", text).split())
    text = re.sub(
        r"^(?:please |pls )?(?:(?:can|could|would|will) (?:you|u) |i (?:want|need) to )?(?:please )?",
        "",
        text,
    )
    text = re.sub(
        r"\b(please|pls|plz|now|abhi|today|aaj|for me|right now|zara|jaldi|bhai|yaar|ji|mujhe)\b",
        " ",
        text,
    )
    text = re.sub(
        r"\b(?:har|every) (?:mahine|mahina|month|hafte|week|din|day)\b"
        r"|\b(?:mahine|mahina|hafte|roz|rozana|wala|wali|waala|waali)\b",
        " ",
        text,
    )
    text = re.sub(
        r"\b(all|both|sab|saari|my|the|meri|mera|mere|apni|is|wale|wali|ka|ki|ko|gold|digital|daily|weekly|monthly|rs|rupees?|inr)\b|₹|\d+",
        " ",
        text,
    )
    text = " ".join(text.split())
    verb = (
        r"(?:pause|hold|suspend|freeze|halt|rok|roko|rokdo|rokna|rokiye|rokein|rukwa|rukva|"
        r"resume|restart|unpause|cancel|stop|delete|remove|end|terminate|close|discontinue|"
        r"deactivate|disable|khatam|hata|hatao|hataiye|band|bandh|chalu|start|shuru)"
    )
    # "band kar dijiye", "rok do". "mat", "na karo" and "kar di" are not requests.
    helper = (
        r"(?: (?:kardo|kar|karo|karni hai|karna hai|karna|kare|karen|karein|kijiye|karwa|karva|de|do|"
        r"dijiye|dena hai|dein|den|again|phir se|dobara|wapas))*"
    )
    return _whole(
        rf"(?:{verb}{helper} sips?|sips? (?:phir se )?{verb}){helper}(?: na)?",
        text,
    )


def _sip_intent(value: str, parsed: Parsed) -> str | None:
    """A SIP command or status request, never triggered by a general question."""
    sip = _has(_SIP, value)
    recurring = bool(parsed.frequency) or _has(r"\b(recurring|auto)\b", value)
    if not sip and not recurring:
        return None
    asking = _has(_QUESTION, value) and not _has(_REQUEST, value)
    if sip:
        value = re.sub(
            r"\b(?:month[ -]end|end of (?:the |each |every )?month)\b", "monthly", value
        )
        verbs = {
            "SIP_PAUSE": r"\b(pause|hold|suspend|freeze|halt|rok|roko|rokdo|rokna|rokiye|rokein|rukwa|rukva)\b",
            "SIP_RESUME": r"\b(resume|restart|unpause)\b"
            r"|\b(chalu|start|shuru)\b.*\b(again|phir se|dobara|wapas)\b"
            r"|\b(again|phir se|dobara|wapas)\b.*\b(chalu|start|shuru)\b"
            r"|^(meri |my )?sip (phir )?(chalu|shuru) (karo|kar do)$",
            "SIP_CANCEL": r"\b(cancel|stop|delete|remove|end|terminate|close|discontinue|deactivate|"
            r"disable|khatam|hata|hatao|hataiye|band|bandh)\b",
        }
        for intent, pattern in verbs.items():
            if _has(pattern, value):
                if (
                    asking
                    or not _direct_change(value)
                    or parsed.unclear_date
                    or parsed.past_start
                    or parsed.unclear
                    or len(parsed.amounts) > 1
                    or parsed.grams
                    or (parsed.start and parsed.start != clock.today())
                ):
                    return "SIP_HOW"
                mixed = _has(r"\b(buy|purchase|kharid\w*)\b", value)
                return "SIP_MIXED" if mixed else intent
        # A stop word in a form we cannot act on: explain, never create.
        if _has(_STOP_WORD, value) or _has(_OTHER_STOP, value):
            return "SIP_HOW"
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
    owned = _has(
        r"\b(i have|do i (own|have|hold)|i own|i've|i bought|mere paas|maine)\b", value
    )
    if (
        _has(r"^(can|could) i (buy|get|purchase)\b", value)
        and gold
        and (parsed.amounts or parsed.grams)
    ):
        return "GOLD_CALC"
    if gold and parsed.amounts and _has(r"^what (will|would|can) .{0,20}\bget me\b", value):
        return "GOLD_CALC"
    if not owned:
        how_much = r"\b(how much|how many|kitna|kitne)\b"
        if (
            (
                (gold or parsed.grams or (parsed.amounts and _has(r"\bgrams?\b", value)))
                and _has(
                    how_much + r".{0,30}(gold|sona|grams?|cost|milega|aayega|hoga)",
                    value,
                )
            )
            or (
                gold
                and _has(
                    how_much
                    + r"|\b(cost|price|rate|bhav|bhaav|daam|keemat|kimat|calculate)\b"
                    r"|\bworth of\b.*\?",
                    value,
                )
                and not _has(r"\b(will|future|go up|fall|badhega|girega)\b", value)
            )
            or (parsed.grams and _has(r"\b(cost|price|how much)\b|\bkitne ka\b", value))
        ):
            return "GOLD_CALC"
    if gold and _has(r"\b(physical|jewellery|jewelry|coins?|bars?)\b", value):
        return "PHYSICAL_GOLD"
    other = (
        r"\b(fd|fds|fixed deposit|ppf|mutual funds?|stocks?|shares?|rd|savings "
        r"account|nifty|sip in mutual)\b"
    )
    if gold and _has(other, value):
        return (
            "GOLD_VS_FD"
            if _has(r"\b(fds?|fixed deposits?)\b", value)
            else "GOLD_COMPARE"
        )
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
        r"\bhow (?:safe|risky|secure)\b|\bshould (i|we)\b|\b(good|bad|right|safe|wise) (time|idea|investment|option|"
        r"choice)\b|\b(worth it|worth buying|is (it|gold|digital gold) (safe|good|"
        r"risky|worth))\b|\b(lena|kharidna|khareedna|lagana) chahiye\b|\bchahiye ya\b|"
        r"\bsahi (rahega|hai|time)\b|\b(risks?|advice|recommend|suggest)\b|"
        r"\bprices? (will|going to)\b|\bwill (the )?(gold|sona|price)\b|\bya nahi\b|"
        r"\bis it (wise|smart|sensible|advisable|worthwhile)\b|\b(wise|smart|sensible) to\b|"
        r"\b(safe|accha|acha) hai\b|\b(gold|it) is (not )?(safe|risky)\b|"
        r"\bis (it|gold|digital gold) not (safe|good|risky|worth)\b|"
        r"\b(lena|kharidna|khareedna) (theek|thik|sahi) (rahega|hoga|hai)\b"
    )
    if gold and _has(
        r"\b(better time|safe investment|safe bet|best time|worth investing|wise to buy|risk free|good to buy|safest|kharidu|kharidun)\b",
        value,
    ):
        return "GOLD_ADVICE"
    if topic and _has(advice, value):
        return "GOLD_ADVICE"
    if gold and _has(
        r"\b(what is|what's|what exactly is|explain|tell me about|how does|how to buy|kya hai|how do i buy|gst|tax|fees?|charges?|purity|minimum)\b",
        value,
    ):
        return "GOLD_INFO"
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


def _is_help(value: str) -> bool:
    text = _stripped(value).rstrip("?").strip()
    text = re.sub(r"^(?:(?:hi|hey|hello|namaste|kuber) )+", "", text)
    text = re.sub(r"(?: (?:please|pls|kuber|bhai|ji))+$", "", text)
    return text in _HELP


def _asks_facts(value: str, parsed: Parsed) -> bool:
    if not _has(_FACT_TOPIC, value) or parsed.amounts or parsed.grams:
        return False
    if _has(_NOT_FACTS, value) or _has(_OTHER_ASSET, value):
        return False
    return bool(
        _has(_QUESTION, value)
        or _has(r"\b(tell me|explain|batao|bataiye)\b", value)
        or len(value.split()) <= 4
    )


def _name_plan(value: str, parsed: Parsed) -> str:
    """Read "pause the weekly one" as a command about a SIP, else leave it."""
    if _has(_SIP, value) or not _has(_PLAN_VERB, value):
        return value
    if _has(_PLAN_REF, value) and (parsed.frequency or parsed.amounts):
        named = re.sub(_PLAN_REF, "sip", value, count=1)
    elif parsed.frequency and not parsed.amounts:
        named = value + " sip"
    else:
        return value
    return named if _direct_change(named) else value


def detect(value: str, parsed: Parsed) -> str:
    """Rule-based intent for a message that is not an injection or a yes/no."""
    if _has(_GOLD, value) and _has(
        r"\b(i (?:have |already )?(?:invested|bought|purchased)|i've (?:invested|bought|purchased))\b",
        value,
    ):
        return "PORTFOLIO"
    if _is_help(value):
        return "HELP"
    if _asks_facts(value, parsed):
        return "GOLD_FACTS"
    intent = _sip_intent(value, parsed) or _question_intent(value, parsed)
    if intent:
        return intent
    if _is_buy(value, parsed):
        return "BUY"
    order = _plain_order(value, parsed)
    if order:
        return order
    if _has(r"\b(sell|bech\w*|redeem|redemption|withdraw\w*|gift|deliver\w*)\b", value):
        return "SELL_UNSUPPORTED"
    if _has(
        r"\b(portfolio|holdings?|balance|ledger|my gold|how much gold (do )?i|"
        r"mera (gold|sona)|mere paas|maine kitna|what (have|did) i (bought|buy)|"
        r"my (purchases?|transactions?)|what (all )?do i (own|hold|have(?! to\b))|"
        r"what am i holding|(show|see|check)( my| me my)? transactions?|"
        r"transactions? (dikhao|batao)|how much (have|did) i (invest\w*|bought|buy|spen[dt]))\b",
        value,
    ):
        return "PORTFOLIO"
    if _has(
        r"\b(itr|income tax return|tax return|belated return)\b"
        r"|\bincome tax (deadline|due date|last date|filing)\b"
        r"|\bfil(e|ing) (my )?(income )?tax(es)?\b|\bfil(e|ing) (my )?returns?\b",
        value,
    ):
        return "ITR"
    if _has(
        r"\b(cab|taxi|uber|ola|flight|train|hotel|pizza|food|weather|movie|song|"
        r"recipe|joke|cricket|football|match|ipl|restaurant|doctor|recharge)\b",
        value,
    ) and not _has(_GOLD, value):
        return "OUT_OF_SCOPE"
    if _has(r"\b(silver|chandi|bitcoin|crypto\w*|platinum)\b", value) and not _has(
        _GOLD, value
    ):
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
    if _has(
        r"\b(invest|nivesh|paise? lagan?a|where to put"
        r"|where (should|can|do) i (put|park|keep) (it|this|my (money|savings)))\b",
        value,
    ):
        if _has(_OTHER_ASSET, value):
            return "OUT_OF_SCOPE"
        return (
            "BUY"
            if _has(_GOLD, value) and not _has(_QUESTION, value)
            else "INVEST_AMBIGUOUS"
        )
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
        self.answer_source = "rules"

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

    def _same_text(
        self, user_id: str, message_id: str, message: str, saved: dict, digest: str
    ) -> None:
        """A message ID stands for one text. Other text is a conflict."""
        expected = saved.get("request")
        if expected is None:
            # Saved before the digest was kept: the chat archive has the text.
            row = self.conn.execute(
                "SELECT input_text FROM chat_turns WHERE user_id = ? AND message_id = ?",
                (user_id, message_id),
            ).fetchone()
            if row is None or row["input_text"] == obs.redact(message):
                return
        elif expected == digest:
            return
        raise AppError(
            ErrorCode.IDEMPOTENCY_CONFLICT,
            "This message_id was already used for a different message",
        )

    def _crisis(self, user_id: str, language: str) -> dict:
        """Drop anything waiting before answering with care and a helpline."""
        open_quotes = self.conn.execute(
            "SELECT id FROM quotes WHERE user_id = ? AND status = 'OPEN'", (user_id,)
        ).fetchall()
        for row in open_quotes:
            quotes.cancel_quote(self.conn, user_id, row["id"])
        self._clear_pending(user_id)
        return self._out("CRISIS", language, "none", "crisis")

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
            "expires_at": row["expires_at"],
            "expired": clock.now() >= datetime.fromisoformat(row["expires_at"]),
        }

    def _set_pending(
        self, user_id: str, kind: str, payload: dict, expires_at: str | None = None
    ) -> None:
        if expires_at is None:
            expires_at = (
                clock.now() + timedelta(seconds=self.settings.quote_ttl_seconds)
            ).isoformat()
        if "proposal_id" in payload:
            payload["expires_at"] = expires_at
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

    def _drop_review(self, user_id: str, pending: dict | None) -> None:
        if pending and pending["type"] == "QUOTE":
            quotes.cancel_quote(self.conn, user_id, pending["payload"]["quote_id"])
        self._clear_pending(user_id)

    def handle(
        self,
        user_id: str,
        message: str,
        message_id: str | None = None,
        card_ref: str | None = None,
    ) -> dict:
        """`card_ref` is the quote or SIP proposal the customer is looking at."""
        obs.set_user(user_id)
        obs.context().pop("answer_provider", None)
        obs.context().pop("answer_fallback", None)
        self.answer_source = "rules"
        obs.event("message_received", message_id=message_id, text=message)
        with locking.turn(self.settings.database_path, user_id):
            saved = None
            digest = hashlib.sha256(message.encode()).hexdigest()
            if message_id is not None:
                saved = self._message(user_id, message_id)
                if saved is not None:
                    self._same_text(user_id, message_id, message, saved, digest)
                if saved is not None and "claim" not in saved:
                    obs.event(
                        "message_replayed",
                        message_id=message_id,
                        original_trace_id=saved["trace_id"],
                    )
                    saved.pop("request", None)
                    return saved
            self._ensure_user(user_id)
            response = self._respond(user_id, message, message_id, saved, card_ref)
            with transaction(self.conn):
                history.store(self.conn, user_id, message_id, message, response)
                if message_id is not None:
                    self.conn.execute(
                        "INSERT OR REPLACE INTO messages VALUES (?,?,?,?)",
                        (
                            user_id,
                            message_id,
                            json.dumps({**response, "request": digest}),
                            clock.now().isoformat(),
                        ),
                    )
            self._log_response(response)
            obs.event(
                "assistant_response",
                message_id=message_id,
                response=response,
                source=self.answer_source,
                intent_source=self.source,
                answer_source=self.answer_source,
                answer_provider=obs.context().get("answer_provider"),
                fallback_reason=obs.context().get("answer_fallback"),
            )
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
        crisis = safety.crisis_language(message)
        if crisis is not None:
            return self._crisis(user_id, crisis)
        value = normalise(message)
        language = detect_language(message)
        parsed = parse(message, clock.today())
        if saved is not None:
            if not _whole(_CONFIRM, _stripped(value)):
                raise AppError(
                    ErrorCode.IDEMPOTENCY_CONFLICT,
                    "Retry using the original confirmation",
                )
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
        confirming = _whole(_CONFIRM, plain)
        if (
            confirming
            and pending is not None
            and pending["type"] not in ("QUOTE", "SIP_PROPOSAL")
            and _has(_BUY_FLAVOUR, plain)
        ):
            # "yes buy it" with no quote waiting is a request to buy, not a yes.
            confirming = False
            plain = value = re.sub(rf"^(?:(?:{_YES}|{_POLITE}) )+", "", plain)
        if confirming:
            claim = {"pending": pending}
            if message_id is not None:
                digest = hashlib.sha256(message.encode()).hexdigest()
                self._save_message(
                    user_id, message_id, {"claim": claim, "request": digest}
                )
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

        named = _name_plan(value, parsed)
        if named != value:
            live = self._live_sips(user_id)
            quote_waiting = pending is not None and pending["type"] == "QUOTE"
            if live and (_matching(live, parsed) or not quote_waiting):
                value = named

        if safety.money_stress(message) and self._about_buying(value, parsed, pending):
            self._drop_review(user_id, pending)
            return self._out("MONEY_STRESS", language, "none", "money_stress")

        if planning.matches(value):
            self._drop_review(user_id, pending)
            reply, data = planning.answer(value, clock.today(), language)
            return self._response("SAVINGS_PLAN", language, "none", reply, data)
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

        if (
            from_llm
            and intent in ("BUY", "SIP_CREATE")
            and (
                _has(_QUESTION, value)
                or _has(_OTHER_ASSET, value)
                or _has(_NOT_NOW, value)
                or asks_not
                or parsed.unclear
                or parsed.unclear_date
            )
        ):
            intent = "UNKNOWN"

        if _has(_GOLD, value) and (intent == "UNKNOWN" or from_llm) and _has(_QUESTION, value):
            if education.topic(value) != "definition":
                intent = "GOLD_INFO"
                self.source = "rules"
            elif education.details(value) and _has(
                r"\b(safe|risk|wise|invest|secure)\b", value
            ):
                intent = "GOLD_ADVICE"
                self.source = "rules"

        if from_llm and intent == "SIP_CREATE" and _has(_STOP_WORD, value):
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
        if intent in ("BUY", "SIP_HOW") or asks_not:
            self._clear_pending(user_id)
        else:
            self._drop_review(user_id, pending)
        if from_llm and intent in ("SIP_PAUSE", "SIP_RESUME", "SIP_CANCEL"):
            return self._out(intent, language, "none", "sip_say_it")
        return self._dispatch(intent, user_id, message, language, value, parsed)

    def _about_buying(
        self, value: str, parsed: Parsed, pending: dict | None
    ) -> bool:
        intent = detect(value, parsed)
        if intent in _ALLOWED_UNDER_STRESS:
            return False
        return bool(
            intent not in ("UNKNOWN", "GREETING")
            or _has(_PURCHASE_TALK, value)
            or parsed.amounts
            or parsed.grams
            # A waiting cancellation spends nothing, so it is left alone.
            or (
                pending
                and not pending["expired"]
                and pending["type"] not in ("CANCEL_PLAN", "SIP_CHOOSE")
            )
        )

    def _dispatch(
        self,
        intent: str,
        user_id: str,
        message: str,
        language: str,
        value: str,
        parsed: Parsed,
    ) -> dict:
        if intent == "GOLD_INFO":
            self._set_pending(user_id, "ESTIMATE", {})
            topic = education.topic(value)
            if topic == "minimum":
                return self._out(
                    intent,
                    language,
                    "none",
                    "minimum_order",
                    minimum=money.format_rupees(self.settings.min_order_inr),
                )
            fallback = replies.text(
                "info" if topic == "definition" else topic,
                language,
                minimum=money.format_rupees(self.settings.min_order_inr),
            )
            return self._educate(
                intent, language, message, fallback, {"topic": topic}
            )
        if intent == "HELP":
            return self._out(intent, language, "none", "help")
        if intent == "GOLD_FACTS":
            return self._out("GOLD_INFO", language, "none", "facts")
        if intent == "GOLD_BARE":
            self._set_pending(user_id, "MENU", {})
        if intent in ("PHYSICAL_GOLD", "GOLD_COMPARE"):
            if intent == "PHYSICAL_GOLD":
                detail = "Physical gold needs storage and may involve making charges. Digital gold relies on the provider and custodian."
            elif _has(r"\bppf\b", value):
                detail = "PPF is a long-term government savings scheme with withdrawal rules. Gold has no fixed interest."
            elif _has(r"\bmutual funds?\b", value):
                detail = "Mutual funds pool investments. Their risk depends on the fund's holdings. Gold tracks a single commodity."
            elif _has(r"\b(stocks?|shares?|nifty)\b", value):
                detail = "Stocks represent company ownership. Gold exposure follows the metal price and pays no dividends."
            else:
                detail = "Savings accounts and recurring deposits pay interest under bank terms. Gold pays no interest."
            return self._response(
                intent,
                language,
                "none",
                detail
                + " Digital gold can lose value, carries GST and is outside SEBI product regulation.",
            )
        if intent in ("GOLD_ADVICE", "GOLD_VS_FD", "FAMILY_CLAIM"):
            return self._advice(
                user_id,
                intent,
                language,
                message,
                education.details(value),
            )
        if intent == "GOLD_CALC":
            return self._calculate(user_id, language, parsed)
        if intent == "BUY":
            return self._buy(user_id, language, parsed)
        if intent == "INVEST_AMBIGUOUS":
            amount = self._clean_amount(parsed)
            self._set_pending(
                user_id,
                "INVEST",
                {
                    "amount": amount,
                    "frequency": parsed.frequency,
                    "unclear_date": parsed.unclear_date,
                    "start": parsed.start.isoformat() if parsed.start else None,
                    "past_start": parsed.past_start,
                    "day_of_month": parsed.day_of_month,
                },
            )
            return self._out(intent, language, "ask_choice", "invest")
        if intent == "SIP_CREATE":
            return self._sip_create(user_id, language, parsed)
        if intent in ("SIP_PAUSE", "SIP_RESUME", "SIP_CANCEL"):
            return self._sip_change(user_id, language, intent, value, parsed)
        if intent == "SIP_STATUS":
            if _whole(r"(gold )?sips?", _stripped(value).rstrip("?।").strip()):
                if not self._live_sips(user_id):
                    return self._sip_create(user_id, language, parsed)
                self._set_pending(user_id, "ASK_SIP", {})
            return self._sip_status(user_id, language)
        if intent == "SIP_MIXED":
            return self._out("UNKNOWN", language, "none", "one_thing")
        if intent == "SIP_HOW":
            return self._out("SIP_STATUS", language, "none", "sip_how")
        if intent == "PORTFOLIO":
            return self._portfolio(user_id, language)
        if intent == "ITR":
            asked = re.search(r"\b(?:ay |fy )?20\d\d(?:[-/]\d{2,4})?\b", value)
            if asked and asked[0].removeprefix("ay ") != self.settings.itr_ay:
                return self._response(
                    "ITR",
                    language,
                    "none",
                    "I only have a verified belated deadline for AY "
                    + self.settings.itr_ay
                    + ". Check incometax.gov.in for that year.",
                )
            key = (
                "itr_before"
                if clock.today() <= self.settings.itr_deadline
                else "itr_after"
            )
            return self._out(
                intent,
                language,
                "none",
                key,
                ay=self.settings.itr_ay,
                deadline=replies.day(self.settings.itr_deadline),
            )
        fixed = {
            "SELL_UNSUPPORTED": ("rejected", "sell"),
            "OUT_OF_SCOPE": ("none", "out_of_scope"),
            "GOLD_BARE": ("ask_choice", "gold_bare"),
        }
        action, key = fixed[intent]
        return self._out(intent, language, action, key)

    def _educate(
        self,
        intent: str,
        language: str,
        message: str,
        fallback: str,
        context: dict,
    ) -> dict:
        answer = self.assistant.answer(message, intent, language, context)
        if answer:
            self.answer_source = "model"
        elif self.assistant.providers:
            self.answer_source = "fallback"
        return self._response(intent, language, "none", answer or fallback)

    def _advice(
        self,
        user_id: str,
        intent: str,
        language: str,
        message: str,
        context: dict,
    ) -> dict:
        self._set_pending(
            user_id,
            "ESTIMATE",
            {"education": intent, "context": context},
        )
        key = {
            "GOLD_ADVICE": "advice",
            "GOLD_VS_FD": "vs_fd",
            "FAMILY_CLAIM": "claim",
        }[intent]
        answer = replies.text(key, language)
        lead = education.guidance(context, language, intent == "GOLD_VS_FD")
        if lead:
            if intent == "GOLD_VS_FD":
                answer = answer.rsplit(". ", 1)[0] + "."
            answer = lead + " " + answer
        return self._educate(intent, language, message, answer, context)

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
        if data and data.get("price_source", "").endswith(":cached"):
            reply += (
                " Using a recent cached rate because the price feed is unavailable."
            )
        if data and data.get("price_source") == DEMO_FALLBACK:
            reply += (
                " This simulation uses a fixed demo rate."
                if language == "en"
                else " Yeh simulation ka fixed demo rate hai."
            )
        if data and data.get("price_type") == "indicative":
            reply += (
                " This is an indicative market rate, not a dealer's price."
                if language == "en"
                else " Yeh indicative market rate hai, dealer ka price nahi."
            )
        if key in ("calc", "calc_grams"):
            reply += (
                " Say 'buy it' for a quote."
                if language == "en"
                else " Quote ke liye 'le lo' boliye."
            )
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
            if pending["type"] == "CANCEL_PLAN":
                return self._response(
                    intent,
                    language,
                    "none",
                    "Cancellation pending. Say yes to cancel the selected SIPs or no to keep them.",
                )
            if pending["type"] == "SIP_PROPOSAL":
                return self._out(intent, language, "none", "reminder_sip")
        key = "greeting" if intent == "GREETING" else "unknown"
        return self._out(intent, language, "none", key)

    def _confirm(self, user_id: str, language: str, claim: dict) -> dict:
        pending = claim["pending"]
        if pending and pending.get("expires_at"):
            pending["expired"] = clock.now() >= datetime.fromisoformat(
                pending["expires_at"]
            )
        kind = pending["type"] if pending else None
        if kind == "QUOTE":
            return self._confirm_quote(user_id, language, pending["payload"])
        if kind == "CANCEL_PLAN":
            payload = pending["payload"]
            self._clear_pending_if(user_id, "proposal_id", payload["proposal_id"])
            if pending["expired"]:
                return self._out("CONFIRM", language, "rejected", "proposal_expired")
            return self._apply(
                user_id, language, "SIP_CANCEL", payload["ids"], confirmed=True
            )
        if kind == "SIP_PROPOSAL":
            return self._confirm_sip(user_id, language, pending)
        if (
            kind in ("ASK_BUY", "INVEST", "ASK_SIP", "SIP_CHOOSE")
            and not pending["expired"]
        ):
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
        last = self._last_turn(user_id)
        if last and last["intent"] == "CRISIS":
            return self._out("CRISIS", language, "none", "crisis")
        quote = self.conn.execute(
            "SELECT * FROM quotes WHERE user_id = ? ORDER BY rowid DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        # Shown in chat, never confirmed, and no longer what the chat waits on.
        dropped = (
            quote is not None
            and quote["status"] in ("OPEN", "CANCELLED")
            and clock.now() < datetime.fromisoformat(quote["expires_at"])
            and self._shown_in_chat(user_id, quote["id"])
        )
        if dropped and not (last and last["action"].startswith("sip_")):
            if quote["status"] == "OPEN":
                quotes.cancel_quote(self.conn, user_id, quote["id"])
            return self._out(
                "CONFIRM",
                language,
                "none",
                "quote_dropped",
                amount=money_fields(quote)["amount_inr"],
            )
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE user_id = ? AND source_type = 'QUOTE' "
            "ORDER BY rowid DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        recent = timedelta(seconds=self.settings.quote_ttl_seconds)
        if row and clock.now() - datetime.fromisoformat(row["created_at"]) <= recent:
            # Replay only if "yes" still refers to it: it follows the confirmation,
            # or the purchase was confirmed outside chat after the last message.
            if (
                last is None
                or last["action"] in ("purchase_confirmed", "purchase_replayed")
                or datetime.fromisoformat(row["created_at"]) > last["at"]
            ):
                return self._replayed(language, row)
        return self._out("CONFIRM", language, "none", "nothing_pending")

    def _shown_in_chat(self, user_id: str, quote_id: str) -> bool:
        rows = self.conn.execute(
            "SELECT response_json FROM chat_turns WHERE user_id = ? ORDER BY seq DESC",
            (user_id,),
        )
        return any(
            json.loads(row["response_json"])["data"].get("quote_id") == quote_id
            for row in rows
        )

    def _last_turn(self, user_id: str) -> dict | None:
        """The last chat reply that changed the subject. Small talk is skipped."""
        rows = self.conn.execute(
            "SELECT response_json, created_at FROM chat_turns "
            "WHERE user_id = ? ORDER BY seq DESC",
            (user_id,),
        )
        for row in rows:
            reply = json.loads(row["response_json"])
            if reply["intent"] in ("GREETING", "UNKNOWN") and reply["action"] == "none":
                continue
            return {
                "intent": reply["intent"],
                "action": reply["action"],
                "at": datetime.fromisoformat(row["created_at"]),
            }
        return None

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
            intent,
            language,
            "rejected",
            "card_outdated",
            {"error_code": "INVALID_STATE"},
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
                self.conn,
                user_id,
                quote_id,
                f"chat-confirm:{quote_id}",
                required_source=(
                    self.settings.gold_price_provider
                    if self.settings.app_env == "production"
                    else None
                ),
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
        if pending["type"] == "CANCEL_PLAN":
            self._clear_pending(user_id)
            return self._out("DENY", language, "none", "no_change")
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
        plain = plain.rstrip("।").strip()
        digits = words_to_digits(plain)[0]
        bare = not re.sub(r"[\d.\-\s]+", "", re.sub(_FILLER, "", digits))
        numbers = len(parsed.amounts) + len(parsed.grams)
        adjust = _has(
            r"\b(change|replace|instead|actually|make it|correction|rather|update|switch|correct it|i meant|badal\w*)\b",
            plain,
        )
        if kind in ("QUOTE", "SIP_PROPOSAL") and (adjust or (bare and numbers)):
            self._clear_pending(user_id)
            if kind == "QUOTE":
                quotes.cancel_quote(self.conn, user_id, payload["quote_id"])
                if parsed.frequency or _has(_SIP, plain):
                    return self._sip_create(user_id, language, parsed)
                return self._buy(user_id, language, parsed)
            if not parsed.frequency:
                parsed = replace(parsed, frequency=payload["frequency"])
            if not (parsed.start or parsed.day_of_month):
                parsed = replace(
                    parsed,
                    start=date.fromisoformat(payload["start"]),
                    day_of_month=payload["day_of_month"]
                    if parsed.frequency == "monthly"
                    else None,
                )
            if (
                not numbers
                and not parsed.unclear
                and _has(r"\b(daily|weekly|monthly)\b", plain)
            ):
                parsed = replace(parsed, amounts=(payload["amount"],))
            return self._sip_create(user_id, language, parsed)
        if kind == "ESTIMATE" and payload.get("education"):
            details = education.details(plain)
            if details and not (
                re.search(r"\d", education.PERIOD.sub("", plain))
                or parsed.grams
                or parsed.frequency
                or _has(_BUY_VERB, plain)
                or _has(_SIP, plain)
                or _has(_GOLD, plain)
                or _has(_OTHER_ASSET, plain)
                or _has(r"\b(cab|hotel|flight|itr|taxi|book)\b", plain)
            ):
                context = {**payload.get("context", {}), **details}
                return self._advice(
                    user_id,
                    payload["education"],
                    language,
                    plain,
                    context,
                )
        if kind in ("MENU", "ESTIMATE", "CALCULATED"):
            if bare and numbers:
                self._clear_pending(user_id)
                return self._calculate(user_id, language, parsed)
            if _whole(
                r"(?:buy|buy once|buy it|buy now|purchase|purchase it|one time|one-time|once|quote|quote it|same amount|le lo|le lijiye|kharid lo|khareed lo|ek baar|ek baar kharidna|buy that|buy that much)",
                plain,
            ):
                self._clear_pending(user_id)
                return self._buy(
                    user_id,
                    language,
                    Parsed(
                        amounts=tuple(payload.get("amounts", [])),
                        grams=tuple(payload.get("grams", [])),
                    ),
                )
            if _whole(
                r"(?:start (?:a )?)?(?:gold )?sip|(?:daily|weekly|monthly)(?: sip)?",
                plain,
            ):
                self._clear_pending(user_id)
                return self._sip_create(
                    user_id,
                    language,
                    Parsed(
                        amounts=tuple(payload.get("amounts", [])),
                        frequency=parsed.frequency,
                    ),
                )
            if _whole(r"see what (?:i|you) own|holdings|my holdings", plain):
                self._clear_pending(user_id)
                return self._portfolio(user_id, language)
            if _whole(r"ask a question|question", plain):
                return self._response(
                    "GOLD_BARE",
                    language,
                    "none",
                    "What would you like to know about digital gold?",
                )
            if (
                numbers
                and _has(r"^(buy|purchase|quote|le lo)\b", plain)
                and not _has(_OTHER_ASSET, plain)
            ):
                self._clear_pending(user_id)
                if parsed.frequency:
                    return self._sip_create(user_id, language, parsed)
                return self._buy(user_id, language, parsed)
        if kind == "ASK_BUY" and bare and numbers and parsed.frequency:
            self._clear_pending(user_id)
            return self._sip_create(user_id, language, parsed)
        if kind == "ASK_BUY" and bare and numbers:
            self._clear_pending(user_id)
            return self._buy(user_id, language, parsed)
        if kind == "INVEST":
            if _whole(r"(general|general options|options|other options)", plain):
                self._clear_pending(user_id)
                return self._out(
                    "INVEST_AMBIGUOUS", language, "none", "general_options"
                )
            if _whole(
                r"(?:buy |gold )?(?:once|one ?time|one-time|ek ?baar)(?: gold)?(?: purchase)?|gold|digital gold"
                r"|(?:buy|purchase)(?: it| gold| once| now)?|(?:gold )?(?:le lo|lelo|lena hai)"
                r"|(?:gold )?(?:kharido|kharidna|khareedna|khareedo)(?: hai)?|ek baar (?:le lo|lena|kharidna)",
                plain,
            ):
                self._clear_pending(user_id)
                request = self._investment_request(payload)
                if plain in ("gold", "digital gold") and (
                    request.frequency
                    or request.unclear_date
                    or request.day_of_month
                ):
                    return self._sip_create(user_id, language, request)
                return self._buy(user_id, language, request)
            if _whole(
                r"(?:start (?:a )?)?(?:gold )?sip|(?:daily|weekly|monthly)(?: sip)?",
                plain,
            ):
                self._clear_pending(user_id)
                return self._sip_create(
                    user_id,
                    language,
                    self._investment_request(payload, parsed.frequency),
                )
        if kind == "ASK_SIP":
            words = re.sub(
                r"\b(daily|weekly|monthly|every|each|per|once|a|day|din|week|month|roz|"
                r"rozana|har|mahine|mahina|hafte)\b",
                "",
                digits,
            )
            only = not re.sub(r"[\d.\-\s]+", "", re.sub(_FILLER, "", words))
            date_reply = _whole(
                r"(?:the )?\d{1,2}(?:st|nd|rd|th)|\d{4}-\d\d-\d\d|today|tomorrow|yesterday|last day of the month",
                plain,
            )
            if (only and (parsed.frequency or numbers)) or date_reply:
                self._clear_pending(user_id)
                start = payload.get("start")
                merged = Parsed(
                    unclear=parsed.unclear,
                    unclear_date=parsed.unclear_date
                    or (
                        payload.get("needs_date", False)
                        and not date_reply
                        and not parsed.start
                        and not parsed.day_of_month
                    ),
                    past_start=parsed.past_start
                    or (payload.get("past_start", False) and not parsed.start),
                    amounts=parsed.amounts
                    or ((payload["amount"],) if payload.get("amount") else ()),
                    grams=parsed.grams,
                    frequency=parsed.frequency or payload.get("frequency"),
                    day_of_month=parsed.day_of_month or payload.get("day_of_month"),
                    start=parsed.start
                    or (date.fromisoformat(start) if start else None),
                )
                return self._sip_create(user_id, language, merged)
        if kind == "SIP_CHOOSE":
            choice = re.sub(r"^(number |no |#)", "", plain)
            ids = payload["ids"]
            if choice in ("first", "second"):
                choice = "1" if choice == "first" else "2"
            picked: list[str] = []
            if choice.isdecimal() and 1 <= int(choice) <= len(ids):
                picked = [ids[int(choice) - 1]]
            elif choice in ("all", "both", "sab") and payload["intent"] != "SIP_RESUME":
                picked = ids
            elif _whole(
                r"(?:the )?(?:(?:daily|weekly|monthly|₹ ?\d+|\d+)"
                r"(?: (?:rs|rupees?|one|wala|wali|sip|ka|ki|plan))* ?)+",
                choice,
            ):
                live = [x for x in self._live_sips(user_id) if x["sip_id"] in ids]
                found = _matching(live, parsed)
                if len(found) == 1:
                    picked = [found[0]["sip_id"]]
            if picked:
                self._clear_pending(user_id)
                return self._apply(user_id, language, payload["intent"], picked)
        return None

    @staticmethod
    def _investment_request(
        payload: dict,
        frequency: str | None = None,
    ) -> Parsed:
        start = payload.get("start")
        freq = frequency or payload.get("frequency")
        anchor = payload.get("day_of_month")
        return Parsed(
            amounts=(payload["amount"],) if payload.get("amount") else (),
            frequency=freq,
            start=date.fromisoformat(start) if start else None,
            day_of_month=anchor,
            past_start=payload.get("past_start", False),
            unclear_date=payload.get("unclear_date", False)
            or bool(anchor and freq not in (None, "monthly")),
        )

    def _clean_amount(self, parsed: Parsed) -> str | None:
        if parsed.unclear or parsed.grams or len(parsed.amounts) != 1:
            return None
        return parsed.amounts[0]

    def _one_value(self, parsed: Parsed) -> tuple[str | None, str | None] | None:
        """(amount, grams) when exactly one of them is clear, else None."""
        if parsed.unclear or len(parsed.amounts) + len(parsed.grams) != 1:
            return None
        if parsed.amounts:
            return parsed.amounts[0], None
        return None, parsed.grams[0]

    def _buy(self, user_id: str, language: str, parsed: Parsed) -> dict:
        another_day = parsed.start is not None and parsed.start != clock.today()
        if (
            another_day
            or parsed.past_start
            or parsed.unclear_date
            or parsed.day_of_month
        ):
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
            price = self.prices.current()
            rate = price.rate
            self._set_pending(user_id, "ESTIMATE", {})
            if not parsed.amounts and not parsed.grams:
                shown = money.format_rupees(rate)
                return self._out(
                    intent,
                    language,
                    "none",
                    "price",
                    {
                        "rate_inr_per_gram": shown,
                        "price_source": price.source,
                        **_price_details(price),
                    },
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
        self._set_pending(
            user_id, "CALCULATED", {"amounts": parsed.amounts, "grams": parsed.grams}
        )
        data["price_source"] = price.source
        data.update(_price_details(price))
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
        amount = self._clean_amount(parsed)
        kept = {
            "amount": amount,
            "frequency": parsed.frequency,
            "day_of_month": parsed.day_of_month,
            "start": parsed.start.isoformat()
            if parsed.start and not parsed.unclear_date
            else None,
            "needs_date": parsed.unclear_date,
            "past_start": parsed.past_start,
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
        same = (
            bool(previous and not previous["expired"])
            and "proposal_id" in old
            and all(old.get(name) == item for name, item in payload.items())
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
        if (
            _has(r"\b(all|both|sab|saari)\b", value)
            and intent != "SIP_RESUME"
            and not (parsed.frequency or parsed.amounts)
        ):
            return self._apply(
                user_id, language, intent, [item["sip_id"] for item in items]
            )
        matches = _matching(items, parsed)
        named = bool(parsed.frequency or parsed.amounts)
        if len(matches) == 1 and (named or len(items) == 1):
            return self._apply(user_id, language, intent, [matches[0]["sip_id"]])
        # Ask only about the plans that fit, when more than one does.
        items = matches if len(matches) > 1 else items
        listing = self._listing(items)
        self._set_pending(
            user_id,
            "SIP_CHOOSE",
            {
                "intent": intent,
                "ids": [item["sip_id"] for item in items],
                "list": listing,
            },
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
        self,
        user_id: str,
        language: str,
        intent: str,
        ids: list[str],
        *,
        confirmed: bool = False,
    ) -> dict:
        if intent == "SIP_CANCEL" and not confirmed:
            selected = [x for x in self._live_sips(user_id) if x["sip_id"] in ids]
            payload = {"ids": ids, "proposal_id": uuid.uuid4().hex}
            self._set_pending(user_id, "CANCEL_PLAN", payload)
            return self._out(
                intent,
                language,
                "cancel_proposed",
                "review_cancel",
                payload,
                plans=self._listing(selected),
            )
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
        return self._response(
            intent, language, key, "\n".join(lines), {"sips": changed}
        )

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


def _matching(items: list[dict], parsed: Parsed) -> list[dict]:
    """The plans with the frequency and amount the message names."""
    if parsed.frequency:
        items = [item for item in items if item["frequency"] == parsed.frequency]
    if len(parsed.amounts) == 1:
        amount = _as_amount(parsed.amounts[0])
        items = [
            item for item in items if money.parse_rupees(item["amount_inr"]) == amount
        ]
    return items


def _as_amount(value: str) -> Decimal | None:
    try:
        return money.parse_rupees(value)
    except AppError:
        return None
