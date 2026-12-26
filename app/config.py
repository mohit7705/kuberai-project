"""Load and validate every setting. A bad value stops startup."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

from app.errors import AppError
from app.money import parse_rupees

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Upper bounds keep every stored integer well inside SQLite's 64-bit range.
_LARGEST_RUPEES = Decimal("1000000000")
_LARGEST_SECONDS = 86400

PROVIDERS = ("gemini", "openrouter", "meta")

ITR = {"assessment_year": "2026-27", "deadline": date(2026, 12, 31)}


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    gold_rate_inr: Decimal
    price_source: str
    price_url: str
    price_failure: bool
    price_max_age_seconds: int
    quote_ttl_seconds: int
    min_order_inr: Decimal
    max_order_inr: Decimal
    allow_time_travel: bool
    database_path: str
    gemini_api_key: str = field(repr=False)
    gemini_model: str
    llm_provider: str
    llm_fallbacks: tuple[str, ...]
    llm_total_timeout_seconds: int
    openrouter_api_key: str = field(repr=False)
    openrouter_model: str
    meta_api_key: str = field(repr=False)
    meta_model: str
    log_path: str
    sip_poll_seconds: int
    itr_ay: str
    itr_deadline: date


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read settings. An unset or empty variable takes its default."""
    if env is None:
        local = dotenv_values(_ENV_FILE, interpolate=False, encoding="utf-8-sig")
        source = {key: value for key, value in local.items() if value is not None}
        source.update(os.environ)
    else:
        source = env
    problems: list[str] = []

    def text(name: str, default: str) -> str:
        return source.get(name, "").strip() or default

    def rupees(name: str, default: str) -> Decimal:
        raw = text(name, default)
        try:
            value = parse_rupees(raw, name)
        except AppError as error:
            problems.append(f"{error.message} (got {raw!r})")
            return Decimal(default)
        if value > _LARGEST_RUPEES:
            problems.append(f"{name} must not exceed {_LARGEST_RUPEES} (got {raw!r})")
        return value

    def seconds(name: str, default: str, lowest: int) -> int:
        raw = text(name, default)
        if raw.isascii() and raw.isdigit() and len(raw) <= 6:
            value = int(raw)
            if lowest <= value <= _LARGEST_SECONDS:
                return value
        problems.append(
            f"{name} must be a whole number from {lowest} to {_LARGEST_SECONDS} "
            f"(got {raw!r})"
        )
        return int(default)

    def flag(name: str, default: str) -> bool:
        raw = text(name, default).lower()
        if raw not in ("true", "false"):
            problems.append(f"{name} must be true or false (got {raw!r})")
        return raw == "true"

    price_source = text("PRICE_SOURCE", "static").lower()
    price_url = text("PRICE_URL", "")
    if price_source not in ("static", "http"):
        problems.append(f"PRICE_SOURCE must be static or http (got {price_source!r})")
    if price_source == "http":
        try:
            parts = urlsplit(price_url)
            usable = parts.scheme in ("http", "https") and bool(parts.hostname)
        except ValueError:
            usable = False
        if not usable:
            problems.append("PRICE_URL must be an http(s) URL when PRICE_SOURCE=http")

    llm_provider = text("LLM_PROVIDER", text("PROVIDER", "gemini")).lower()
    if llm_provider not in (*PROVIDERS, "none"):
        problems.append(
            f"LLM_PROVIDER must be gemini, openrouter, meta or none "
            f"(got {llm_provider!r})"
        )
    fallbacks = tuple(
        name.strip().lower()
        for name in text("LLM_FALLBACKS", "").split(",")
        if name.strip()
    )
    if any(name not in PROVIDERS for name in fallbacks):
        problems.append(
            f"LLM_FALLBACKS may list only gemini, openrouter and meta (got {fallbacks})"
        )

    ay = text("ITR_AY", ITR["assessment_year"])
    try:
        deadline = date.fromisoformat(
            text("ITR_BELATED_DEADLINE", ITR["deadline"].isoformat())
        )
        if (
            not re.fullmatch(r"[0-9]{4}-[0-9]{2}", ay)
            or int(ay[-2:]) != (int(ay[:4]) + 1) % 100
            or deadline.year not in (int(ay[:4]), int(ay[:4]) + 1)
        ):
            raise ValueError
    except ValueError:
        problems.append(
            "ITR_AY and ITR_BELATED_DEADLINE must be a matching assessment year and ISO date"
        )
        deadline = ITR["deadline"]
    settings = Settings(
        sip_poll_seconds=seconds("SIP_POLL_SECONDS", "60", 0),
        itr_ay=ay,
        itr_deadline=deadline,
        gold_rate_inr=rupees("GOLD_RATE_INR", "15000.00"),
        price_source=price_source,
        price_url=price_url,
        price_failure=flag("PRICE_FAILURE", "false"),
        price_max_age_seconds=seconds("PRICE_MAX_AGE_SECONDS", "300", 0),
        quote_ttl_seconds=seconds("QUOTE_TTL_SECONDS", "300", 1),
        min_order_inr=rupees("MIN_ORDER_INR", "10.00"),
        max_order_inr=rupees("MAX_ORDER_INR", "200000.00"),
        allow_time_travel=flag("ALLOW_TIME_TRAVEL", "true"),
        database_path=text("DATABASE_PATH", "data/kuber.db"),
        gemini_api_key=text("GEMINI_API_KEY", ""),
        gemini_model=text("GEMINI_MODEL", ""),
        llm_provider=llm_provider,
        llm_fallbacks=fallbacks,
        llm_total_timeout_seconds=seconds("LLM_TOTAL_TIMEOUT_SECONDS", "8", 1),
        openrouter_api_key=text("OPENROUTER_API_KEY", ""),
        openrouter_model=text("OPENROUTER_MODEL", ""),
        meta_api_key=text("META_API_KEY", ""),
        meta_model=text("META_MODEL", ""),
        log_path=text("LOG_PATH", "logs/app.jsonl"),
    )
    if settings.min_order_inr > settings.max_order_inr:
        problems.append("MIN_ORDER_INR must not be greater than MAX_ORDER_INR")
    if settings.database_path == ":memory:":
        problems.append("DATABASE_PATH must be a file, so that data survives restarts")
    if problems:
        raise ConfigError("Invalid configuration: " + "; ".join(problems))
    return settings
