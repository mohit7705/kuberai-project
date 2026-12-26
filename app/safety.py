"""Messages that need care before anything else. Rules only; no model is asked."""

import re
import unicodedata

_CRISIS_EN = (
    r"\bsuicid\w*"
    r"|\bgiv(e|ing|en) up on (life|living)\b"
    r"|\b(don'?t|do not|can'?t|cannot) see (a|any) way out\b"
    r"|\blife (is )?(not|isn'?t) worth (it|living)\b|\bnever (want to )?wake up\b"
    r"|\b(everyone|everybody|they|family|world) would be better (off )?without me\b"
    r"|\b(want|wanna|going) (to )?2 die\b|\bwant 2 die\b"
    r"|\b(don'?t|do not) (want|wish) to exist\b"
    r"|\b(want(s|ed)? to|wanna|going to|thinking (of|about)) end(ing)? everything\b"
    r"|\b(want(s|ed)?|wanna|wish(ed)?|going|ready|plan(ning)?) (to )?(just )?die\b"
    r"|\b(feel like|thinking (of|about)) (dying|ending (it|things|my life))\b"
    r"|\b(want(ed)?|wanna) (to )?(be dead|disappear)\b|\bshould (just )?die\b"
    r"|\bdying would be\b|\bjump(ing)? (off|from) (a |the )?(bridge|building|roof)\b"
    r"|\b(don'?t|do not) (want|wanna) to be here\b|\bcan'?t do this any ?more\b"
    r"|\blife (has|is) (no meaning|meaningless|pointless)\b|\bhate my life\b"
    r"|\bpoint (of|in) living\b"
    r"|\b(nobody|no one) would (care|notice|miss me) if i\b"
    r"|\b(kill(ing)?|hang(ing)?|harm(ing)?|hurt(ing)?|cut(ting)?) myself\b"
    r"|\bself[ -]?harm\w*"
    r"|\b(end(ing)?|tak(e|ing)) (my|my own) life\b"
    r"|\b(end(ing)?) it all\b|\bwant(ed)? to end it\b"
    r"|\b(don'?t|do not|no longer) (want|wish) to (live|be alive|wake up)\b"
    r"|\bno (reason|point)( (to|in))? liv(e|ing)\b|\bnothing to live for\b"
    r"|\blife (is )?(not|isn'?t) worth living\b|\btired of (living|life)\b"
    r"|\bbetter off (dead|without me)\b|\bwish (i (was|were) )?(dead|never born)\b"
    r"|\bcan'?t (go on( (like this|any ?more))?\s*([.,!]|$)|take (it|this) any ?more\b)"
)
_CRISIS_HINGLISH = (
    r"\b(nahi|nahin|nhi) (jee|ji) (sakta|sakti|paa?\w*)\b"
    r"|(?<!sip )\bsab (kuch )?(khatam|khatm) (karna chah\w*|kar (du|doon|dunga|dungi)\b|"
    r"kar dena chah\w*)"
    r"|\bmar ja(na|ana) (hai|h)\b|\bmarne ko (ji|jee|dil|mann?)\b"
    r"|\bmar(na|ne)\b.{0,15}\b(chaht\w*|chah rah\w*|mann?|dil|ja rah\w*)\b"
    r"|\bmar ja(na|ne)\b.{0,15}\b(chaht\w*|chah rah\w*|mann?|dil)\b"
    r"|\bmarna h(ai)?\b|\bmar ja(u|un|oon|unga|oonga|ungi|oongi)\b"
    r"|\bmar ja(na|ana) chahiye\b|\bmarne ka mn\b"
    r"|\b(nahi|nahin|nhi) jiya ja(ta|raha)\b|\bzindagi se pareshan\b"
    r"|\b(jeena|jina|jeene|jine)\b.{0,20}\b(nahi|nahin|nhi)\b"
    r"|\b(nahi|nahin|nhi)\b.{0,15}\b(jeena|jina|jeene|jine)\b"
    r"|\bkhud ?kh?ushi\b|\ba+tma? ?hatya\b"
    r"|\bapni jaan (le|de)\w*|\bjaan (de(ne|na)? ?(du|doon|dunga|dungi)|dena chaht\w*)\b"
    r"|\bzindagi (khatam|khatm)\b|\bzindagi se (thak|tang|haar)\w*"
    r"|\bkhud ?ko (khatam|maar|nuksaan|hurt)\b"
)
# Written without nukta, and with anusvara for chandrabindu (see _fold).
_CRISIS_DEVANAGARI = (
    r"मरने को (जी|दिल|मन)|(नहीं|नही) जी (सकता|सकती|पा)"
    r"|सब (कुछ )?(खत्म|खतम) (करना चाह|कर दूं|कर दूंगा|कर दूंगी|कर देना चाह)"
    r"|मरना (चाह|है)|मर जाना (चाह|है)|मरने (का|की) (मन|दिल|इच्छा)|मर जाने का (मन|दिल)"
    r"|मर जा(ऊं|ऊंगा|ऊंगी)|जीना (नहीं|नही)|(नहीं|नही) जीना|जीने (का|की) .{0,12}(नहीं|नही)"
    r"|मर जाना चाहिए|जिया (नहीं|नही) जाता"
    r"|आत्महत्या|खुदकुशी|सुसाइड|जान दे (दूं|दूंगा|दूंगी)|जान (देना|देने)|अपनी जान ले"
    r"|जि(ं|न्)दगी (खत्म|खतम)|खुद को (खत्म|मार|नुकसान)"
)

_NO_DEBT = (
    r"\b(no|without( any)?|paid off( all)?( my| the)?|cleared( all)?( my| the)?|"
    r"repaid( my| the)?) (debts?|loans?|emis?)\b|\b(debt|loan)[ -]free\b"
)
_STRESS = (
    r"\b(was|been|got) let go\b|\bmortgage\b|\bno savings\b"
    r"|\b(salary|pay|income)\b.{0,15}\b(cut|reduced|slashed|stopped)\b"
    r"|\bneeds? (the )?money for (my |the |a |an )?(surgery|treatment|operation|medicines?|"
    r"hospital|fees)\b"
    r"|\b(paisa|paise)\b.{0,10}\b(doob|dub)\w*|\bghar (chalane|kharch) .{0,12}(nahi|nahin)\b"
    r"|\b(lost|losing) (my |the |our )?(job|income|salary|business)\b"
    r"|\b(laid off|layoffs?|unemployed|jobless|out of work|no job|no income)\b"
    r"|\b(made redundant|job (is )?gone|owe|owes|owing|no money)\b"
    r"|\bbusiness\b.{0,15}\b(shut|closed|failed|collapsed)\b"
    r"|\blost (all )?(of )?(my |our )?(money|savings)\b"
    r"|\b(got|been|was|am|i'm) (fired|sacked)\b(?! up)"
    r"|\b(debts?|loans?|borrow(ed|ing)?|emis?|overdraft|credit card)\b"
    r"|\brent\b|\b(school|college|tuition|hospital) fees?\b|\bmedical bills?\b"
    r"|\b(pay|paying|clear|cover) (my |the |our )?bills\b"
    r"|\bemergency (fund|money|savings)\b"
    r"|\b(bankrupt|broke|money (problems?|troubles?)|money is tight|"
    r"struggling (financially|with money)|can'?t afford|"
    r"financial (stress|trouble|problems?|crisis|difficult\w*))\b"
    r"|\bsalary\b.{0,20}\b(delayed|not (come|credited|paid)|nahi)\b"
    r"|\b(naukri|job)\b.{0,15}\b(chali|chale|chhut|chhoot|chut|choot|gayi|gai|nahi)\b"
    r"|\b(karz|karza|karj|karja|udhaar|udhar|kiraya|kiraye)\b"
    r"|\b(paise|paisa) (nahi|nahin) (hai|hain|bache)\b|\b(paise|paison) ki (tangi|dikkat)\b"
)
_STRESS_DEVANAGARI = (
    r"फीस (भरनी|भरना|देनी|देना)|(तनख्वाह|तनखाह|सैलरी) .{0,10}(नहीं|नही|कट)"
    r"|नौकरी .{0,10}(चली|छूट|गई|गयी|नहीं|नही)|कर्ज|उधार|लोन|किराय|ईएमआई"
    r"|पैसे (नहीं|नही) (है|हैं|बचे)|(पैसे|पैसों) की (तंगी|दिक्कत)"
)


def _fold(message: str) -> str:
    """One spelling for matching: NFKC, lower case, no nukta, no invisible marks."""
    text = unicodedata.normalize("NFKC", message).lower()
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = text.replace("\u093c", "").replace("\u0901", "\u0902").replace("’", "'")
    return " ".join(text.split())


def crisis_language(message: str) -> str | None:
    """The language to answer in if the message speaks of self-harm, else None."""
    text = _fold(message)
    if re.search(_CRISIS_DEVANAGARI, text):
        return "hi"
    if re.search(_CRISIS_HINGLISH, text):
        return "hinglish"
    if re.search(_CRISIS_EN, text):
        return "hi" if re.search(r"[\u0900-\u097f]", text) else "en"
    return None


def money_stress(message: str) -> bool:
    """Job loss, debt, borrowed money or essential bills are mentioned."""
    text = re.sub(_NO_DEBT, " ", _fold(message))
    return bool(re.search(_STRESS, text) or re.search(_STRESS_DEVANAGARI, text))
