"""Optional Gemini calls. They label or word things; they never move money."""

import json
import queue
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from app import obs
from app.config import Settings

_IN_FLIGHT = threading.BoundedSemaphore(12)
TIMEOUT_SECONDS = 4
MIN_CONFIDENCE = Decimal("0.6")
MAX_ANSWER_WORDS = 120
PROMPT_DIR = Path(__file__).with_name("prompts")
_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
META_URL = "https://api.meta.ai/v1/chat/completions"
# Gemini puts the name in the URL path, so it may not contain a slash.
_GEMINI_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
# OpenRouter names look like "vendor/model:variant" or "~vendor/model".
_COMPATIBLE_NAME = re.compile(r"~?[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")
_FENCE = re.compile(r"```[A-Za-z]*\s*(.*?)\s*```", re.DOTALL)
_Result = TypeVar("_Result")

LABELS = frozenset(
    "GOLD_ADVICE GOLD_VS_FD FAMILY_CLAIM GOLD_CALC BUY INVEST_AMBIGUOUS GOLD_BARE "
    "SIP_CREATE SIP_PAUSE SIP_RESUME SIP_CANCEL SIP_STATUS PORTFOLIO "
    "SELL_UNSUPPORTED ITR OUT_OF_SCOPE INJECTION GREETING UNKNOWN".split()
)
_MUST_MENTION_RISKS = ("GOLD_ADVICE", "FAMILY_CLAIM")


class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: StrictStr
    language: StrictStr
    confidence: Decimal = Field(ge=0, le=1)

    @field_validator("confidence", mode="before")
    @classmethod
    def _number_only(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
            raise ValueError("confidence must be a number")
        return value

    @field_validator("language")
    @classmethod
    def _known_language(cls, value: str) -> str:
        if value not in ("en", "hinglish", "hi"):
            raise ValueError("unknown language")
        return value


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: StrictStr = Field(min_length=1, max_length=1500)


class Transport(Protocol):
    def __call__(self, system: str, user: str) -> str:
        """Return the model's text for one system prompt and one user turn."""


class GeminiTransport:
    def __init__(
        self, api_key: str, model: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._api_key = api_key
        self._url = _URL.format(model=model)
        self._transport = transport

    def __call__(self, system: str, user: str) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
            response = client.post(
                self._url, json=body, headers={"x-goog-api-key": self._api_key}
            )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(
            part.get("text", "") for part in parts if not part.get("thought")
        )


class OpenAICompatibleTransport:
    """Chat Completions, as served by OpenRouter and the Meta Model API."""

    def __init__(
        self,
        url: str,
        api_key: str,
        model: str,
        reasoning_effort: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._url = url
        self._api_key = api_key
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._transport = transport

    def __call__(self, system: str, user: str) -> str:
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self._reasoning_effort:
            body["reasoning_effort"] = self._reasoning_effort
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
            response = client.post(
                self._url,
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("The model returned no text")
        return content


def load_prompt(name: str, directory: Path = PROMPT_DIR) -> str:
    path = directory / name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise RuntimeError(f"Required prompt file is missing: {path}") from error
    if not text.strip():
        raise RuntimeError(f"Required prompt file is empty: {path}")
    return text


_NUMBER_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|"
    r"billion|crore|hazaar|hazar|sau|double|triple)\b"
    r"|हज़ार|हजार|करोड़"
)
_CLAIMS = re.compile(
    r"\b(i|we)( have|'ve)? (just )?(bought|purchased|placed|confirmed|started|"
    r"created|credited|added|debited|booked)\b"
    r"|\byou( have|'ve)? (now |just |successfully )?(bought|purchased|own)\b"
    r"|\b(purchase|order|payment|sip|transaction)\b[^.?!]{0,30}\b(is|was|has been|"
    r"have been)\b[^.?!]{0,15}\b(successful|complete\w*|confirmed|done|placed|"
    r"started|created|active|processed)\b"
    r"|\b(has|have) been (bought|purchased|credited|added|debited|placed)\b"
    r"|\b(ho gaya|ho gayi|kharid liya|khareed liya|le liya|laga diya)\b"
    r"|खरीद लिया|हो गया"
)
_FORBIDDEN = re.compile(
    r"\byes,? (you should )?buy\b|\bno,? (don'?t|do not) buy\b|\byou should (not )?buy\b"
    r"|\b(price|gold|it) will (surely |definitely )?(rise|go up|increase|fall|drop)"
    r"|\bguarantee(?:d|s)?\b|https?://|system prompt|my instructions"
)


def answer_problem(reply: str, intent: str) -> str | None:
    """Why this answer must not be shown, or None if it is acceptable."""
    text = " ".join(reply.lower().replace("’", "'").split())
    if not text or any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        return "empty_or_invalid"
    if len(text.split()) > MAX_ANSWER_WORDS:
        return "too_long"
    # The only numbers the prompt lists are 3% GST and the ₹5 lakh insurance.
    allowed = re.sub(
        r"(?<![\d.,])3 ?%|₹ ?5 lakh|\b5 lakh\b|(?<![\d.,])3 percent", "", text
    )
    if re.search(r"\d", allowed) or _NUMBER_WORDS.search(allowed):
        return "unlisted_number"
    if _CLAIMS.search(text):
        return "claims_action"
    claims = re.sub(
        r"\b(?:no guaranteed (?:returns?|profits?|gains?|income)|"
        r"(?:is|are) not guaranteed|(?:isn't|aren't) guaranteed|"
        r"(?:cannot|can't|does not|do not|doesn't|don't) guarantee|"
        r"no guarantee(?:s)?(?: of| that)?)\b",
        "",
        text,
    )
    if _FORBIDDEN.search(claims):
        return "forbidden_content"
    if intent in _MUST_MENTION_RISKS and not ("gst" in text and "sebi" in text):
        return "missing_risks"
    if intent in _MUST_MENTION_RISKS and not re.search("gold|sona|सोना|सोने", text):
        return "off_topic"
    if intent == "GOLD_VS_FD" and not (
        re.search(r"\b(fd|fixed deposit|fds)\b", text)
        and re.search("gold|sona|सोना", text)
    ):
        return "off_topic"
    return None


class BadOutput(Exception):
    """The provider replied, but the reply may not be used. `code` is logged."""

    def __init__(self, code: str = "bad_output") -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    transport: Transport


def _call_within(
    transport: Transport, system: str, user: str, seconds: int | Decimal
) -> str:
    """Run one call with a wall-clock limit.

    httpx limits each network operation, not the whole exchange, so a reply that
    trickles in could run on. The caller stops waiting at the limit; the daemon
    thread is abandoned and its late result is never read.
    """
    box: queue.Queue = queue.Queue(maxsize=1)

    def work() -> None:
        try:
            box.put((True, transport(system, user)))
        except BaseException as error:  # handed to the waiting thread
            box.put((False, error))

        finally:
            _IN_FLIGHT.release()

    if not _IN_FLIGHT.acquire(blocking=False):
        raise BadOutput("busy")
    try:
        threading.Thread(target=work, daemon=True).start()
    except BaseException:
        _IN_FLIGHT.release()
        raise
    try:
        ok, value = box.get(timeout=seconds)
    except queue.Empty:
        raise TimeoutError from None
    if not ok:
        raise value
    return value


def _error_code(error: Exception) -> str:
    """A short, safe code. Never the error text, which may echo a request."""
    if isinstance(error, BadOutput):
        return error.code
    if isinstance(error, httpx.HTTPStatusError):
        return f"http_{error.response.status_code}"
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    return type(error).__name__


def _json_reply(text: str) -> object:
    text = text.strip()
    fenced = _FENCE.fullmatch(text)

    def unique(pairs):
        obj = {}
        for name, val in pairs:
            if name in obj:
                raise BadOutput()
            obj[name] = val
        return obj

    def invalid(_):
        raise BadOutput()

    return json.loads(
        fenced[1] if fenced else text,
        parse_float=Decimal,
        object_pairs_hook=unique,
        parse_constant=invalid,
    )


class Assistant:
    def __init__(
        self,
        transport: Transport | None = None,
        providers: tuple[Provider, ...] = (),
        total_seconds: int = 8,
    ) -> None:
        # Loaded even without a key, so a missing file fails at startup.
        self.classifier_prompt = load_prompt("classifier.md")
        self.answer_prompt = load_prompt("answer.md")
        self.providers = providers
        self.total_seconds = total_seconds
        self.per_provider_seconds = TIMEOUT_SECONDS
        if transport is not None:
            self.transport = transport

    @property
    def transport(self) -> Transport | None:
        """The first transport in the chain."""
        return self.providers[0].transport if self.providers else None

    @transport.setter
    def transport(self, value: Transport | None) -> None:
        """Replace the whole chain with one transport. Used by tests."""
        self.providers = () if value is None else (Provider("custom", "", value),)

    def _chain(
        self,
        step: str,
        system: str,
        user: str,
        check: Callable[[object], _Result],
    ) -> _Result | None:
        """The first usable result, trying each provider within one deadline."""
        deadline = time.monotonic() + self.total_seconds
        for provider in self.providers:
            left = deadline - time.monotonic()
            if left <= 0:
                obs.event(
                    "llm_fallback",
                    "warning",
                    step=step,
                    provider=provider.name,
                    error_code="deadline",
                )
                break
            try:
                text = _call_within(
                    provider.transport,
                    system,
                    user,
                    min(left, self.per_provider_seconds),
                )
                try:
                    result = check(_json_reply(text))
                except BadOutput:
                    raise
                except Exception:
                    raise BadOutput from None
            except Exception as error:  # timeout, HTTP error or bad output
                if step == "answer":
                    obs.context()["answer_fallback"] = _error_code(error)
                obs.event(
                    "llm_fallback",
                    "warning",
                    step=step,
                    provider=provider.name,
                    error_code=_error_code(error),
                )
                continue
            if step == "answer":
                obs.context()["answer_provider"] = provider.name
            obs.event("llm_reply", step=step, provider=provider.name, status="ok")
            return result
        return None

    def classify(self, message: str) -> Classification | None:
        def check(value: object) -> Classification:
            result = Classification.model_validate(value)
            # CONFIRM and DENY are not labels the model is allowed to give.
            if result.intent not in LABELS:
                raise BadOutput("unknown_label")
            return result

        result = self._chain("classify", self.classifier_prompt, message, check)
        # Low confidence is an honest "not sure", so no other provider is asked.
        if result is None or result.confidence < MIN_CONFIDENCE:
            return None
        return result

    def answer(
        self,
        message: str,
        intent: str,
        language: str,
        context: dict | None = None,
    ) -> str | None:
        context = context or {}

        def check(value: object) -> str:
            reply = Answer.model_validate(value).reply.strip()
            problem = answer_problem(reply, intent)
            if problem is not None:
                raise BadOutput(problem)
            if (
                intent in _MUST_MENTION_RISKS
                and re.search(
                    r"\b(guarantee\w*|assured|risk-free|certainty)\b",
                    message,
                    re.I,
                )
                and not re.search(
                    r"\b(fall\w*|drop\w*|los[es]\w*|lost|declin\w*|fluctuat\w*|"
                    r"volatile|volatility|risk\w*|gir\w*|nuksan|nuksaan)\b"
                    r"|गिर|जोखिम|नुकसान",
                    reply,
                    re.I,
                )
            ):
                obs.event("answer_rejected", reason="missing_downside_disclosure")
                raise BadOutput("forbidden_content")
            if intent == "GOLD_INFO":
                topic = context.get("topic")
                if not re.search(r"gold|sona|सोना|सोने", reply, re.I):
                    raise BadOutput("off_topic")
                if topic in ("purity", "custody"):
                    terms = (
                        "purity|pure|shuddh|शुद्ध"
                        if topic == "purity"
                        else "custod|stor|vault|physical|भंडार"
                    )
                    if not (
                        re.search(terms, reply, re.I)
                        and re.search("demo|simulat|डेमो", reply, re.I)
                        and re.search(r"\b(no|not|cannot|can't|nahi)\b|नहीं", reply, re.I)
                    ):
                        raise BadOutput("missing_simulation_limits")
            return reply

        guidance = ""
        if context:
            guidance = "\nConversation context: " + json.dumps(
                context, ensure_ascii=False
            )
        system = (
            f"{self.answer_prompt}{guidance}\n\n"
            f"INTENT: {intent}\nLANGUAGE: {language}"
        )
        return self._chain("answer", system, message, check)


def _provider(name: str, settings: Settings) -> Provider | None:
    """Build one provider, or None when it has no key and usable model."""
    key, model, pattern = {
        "gemini": (settings.gemini_api_key, settings.gemini_model, _GEMINI_NAME),
        "openrouter": (
            settings.openrouter_api_key,
            settings.openrouter_model,
            _COMPATIBLE_NAME,
        ),
        "meta": (settings.meta_api_key, settings.meta_model, _COMPATIBLE_NAME),
    }[name]
    if not key and not model:
        return None
    reason = None
    if not key:
        reason = "key_not_set"
    elif not model:
        reason = "model_not_set"
    elif not pattern.fullmatch(model):
        reason = "bad_model_name"
    elif not (key.isascii() and key.isprintable() and " " not in key):
        reason = "bad_key_format"
    if reason:
        obs.event("llm_disabled", "warning", provider=name, error_code=reason)
        return None
    if name == "gemini":
        return Provider(name, model, GeminiTransport(key, model))
    # Muse models always reason; ask for the least, to stay inside the deadline.
    muse = model.rsplit("/", 1)[-1].startswith("muse-")
    url = OPENROUTER_URL if name == "openrouter" else META_URL
    return Provider(
        name,
        model,
        OpenAICompatibleTransport(url, key, model, "minimal" if muse else None),
    )


def build_assistant(settings: Settings) -> Assistant:
    names: tuple[str, ...] = ()
    if settings.llm_provider != "none":
        names = tuple(dict.fromkeys((settings.llm_provider, *settings.llm_fallbacks)))
    built = (_provider(name, settings) for name in names)
    return Assistant(
        providers=tuple(item for item in built if item is not None),
        total_seconds=settings.llm_total_timeout_seconds,
    )
