"""Load and validate every setting. A bad value stops startup.

Precedence: environment (then .env), config/*.yaml, built-in default.
Secrets come only from the environment or .env.
"""

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from dotenv import dotenv_values

from app.errors import AppError
from app.money import parse_rupees

_ROOT = Path(__file__).resolve().parents[1]
_ENV_FILE = _ROOT / ".env"
_CONFIG_DIR = _ROOT / "config"

# Upper bounds keep every stored integer well inside SQLite's 64-bit range.
_LARGEST_RUPEES = Decimal("1000000000")
_LARGEST_SECONDS = 86400

PROVIDERS = ("gemini", "openrouter", "meta")
GOLD_PROVIDERS = ("goldprice.dev",)
_GOLD_ENDPOINT = "https://api.goldprice.dev/v1/spot/XAU-INR-SPOT"

_YAML_KEYS = {
    "APP_ENV": ("settings", "application.environment"),
    "DATABASE_PATH": ("settings", "database.local_path"),
    "PRICE_TIMEOUT_SECONDS": ("settings", "pricing.request_timeout_seconds"),
    "PRICE_MAX_RETRIES": ("settings", "pricing.max_retries"),
    "PRICE_RETRY_BACKOFF_MS": ("settings", "pricing.retry_backoff_ms"),
    "PRICE_REFRESH_SECONDS": ("settings", "pricing.refresh_seconds"),
    "PRICE_CLOCK_SKEW_SECONDS": ("settings", "pricing.clock_skew_seconds"),
    "PRICE_ANOMALY_PERCENT": ("settings", "pricing.anomaly_percent"),
    "GOLD_PRICE_PROVIDER": ("providers", "gold_pricing.provider"),
    "GOLD_PRICE_ENDPOINT": ("providers", "gold_pricing.endpoint"),
    "LOG_PATH": ("settings", "logging.path"),
    "PRICE_SOURCE": ("settings", "pricing.source"),
    "GOLD_RATE_INR": ("settings", "pricing.static_rate_inr"),
    "PRICE_URL": ("settings", "pricing.url"),
    "PRICE_FAILURE": ("settings", "pricing.failure"),
    "PRICE_MAX_AGE_SECONDS": ("settings", "pricing.max_age_seconds"),
    "QUOTE_TTL_SECONDS": ("settings", "pricing.quote_ttl_seconds"),
    "LLM_TOTAL_TIMEOUT_SECONDS": ("settings", "llm.total_timeout_seconds"),
    "SIP_POLL_SECONDS": ("settings", "sip.poll_interval_seconds"),
    "ALLOW_TIME_TRAVEL": ("settings", "time.allow_time_travel"),
    "MIN_ORDER_INR": ("business", "orders.minimum_inr"),
    "MAX_ORDER_INR": ("business", "orders.maximum_inr"),
    "ITR_AY": ("business", "tax.assessment_year"),
    "ITR_BELATED_DEADLINE": ("business", "tax.belated_deadline"),
    "LLM_PROVIDER": ("providers", "llm.active_provider"),
    "LLM_FALLBACKS": ("providers", "llm.fallbacks"),
    "GEMINI_MODEL": ("providers", "llm.providers.gemini.model"),
    "OPENROUTER_MODEL": ("providers", "llm.providers.openrouter.model"),
    "META_MODEL": ("providers", "llm.providers.meta.model"),
}
_QUOTED = ("GOLD_RATE_INR", "MIN_ORDER_INR", "MAX_ORDER_INR")
_DEPLOYMENT_KEYS = ("APP_ENV", "DATABASE_PATH", "LOG_PATH", "PRICE_SOURCE")


class ConfigError(Exception):
    pass


def _load_yaml() -> dict[str, str]:
    """Return YAML values as text keyed by environment variable name."""
    values: dict[str, str] = {}
    for file in ("settings", "business", "providers"):
        path = _CONFIG_DIR / f"{file}.yaml"
        wanted = {key: name for name, (section, key) in _YAML_KEYS.items() if section == file}
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError, yaml.YAMLError) as error:
            raise ConfigError(
                f"Invalid configuration: cannot read {path.name} "
                f"({type(error).__name__})"
            ) from None

        def walk(node: object, prefix: str) -> None:
            if node is None:
                return
            if not isinstance(node, dict):
                raise ConfigError(
                    f"Invalid configuration: {path.name}: {prefix or 'top level'} "
                    "must be a mapping"
                )
            for part, value in node.items():
                key = f"{prefix}.{part}" if prefix else str(part)
                name = wanted.get(key)
                if name is None:
                    if not any(item.startswith(f"{key}.") for item in wanted):
                        raise ConfigError(
                            f"Invalid configuration: {path.name}: unknown key {key}"
                        )
                    walk(value, key)
                    continue
                if value is None:
                    continue
                if name in _QUOTED and not isinstance(value, str):
                    raise ConfigError(
                        f"Invalid configuration: {path.name}: {key} ({name}) "
                        "must be a quoted string"
                    )
                if name == "LLM_FALLBACKS" and isinstance(value, list):
                    value = ",".join(str(item) for item in value)
                elif isinstance(value, (dict, list)):
                    raise ConfigError(
                        f"Invalid configuration: {path.name}: {key} ({name}) "
                        "must be a single value"
                    )
                values[name] = str(value)

        walk(document, "")
    return values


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
    app_env: str
    gold_price_api_key: str = field(repr=False)
    gold_price_provider: str
    gold_price_endpoint: str
    price_timeout_seconds: int
    price_max_retries: int
    price_retry_backoff_ms: int
    price_refresh_seconds: int
    price_clock_skew_seconds: int
    price_anomaly_percent: int


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read settings. An unset or empty variable takes its default."""
    if env is None:
        local = dotenv_values(_ENV_FILE, interpolate=False, encoding="utf-8-sig")
        source = {key: value for key, value in local.items() if value is not None}
        source.update(os.environ)
    else:
        source = env
    overrides = {
        name: value
        for name, value in source.items()
        if value.strip() or name.endswith("_MODEL")
    }
    if "PROVIDER" in overrides:
        overrides.setdefault("LLM_PROVIDER", overrides["PROVIDER"])
    legacy = sorted(
        name
        for name, value in overrides.items()
        if value.strip()
        and name in _YAML_KEYS
        and name not in _DEPLOYMENT_KEYS
    )
    if legacy:
        logging.getLogger(__name__).warning(
            "Deprecated environment overrides (move to config/*.yaml): %s",
            ", ".join(legacy),
        )
    defaults = _load_yaml()
    merged = {**defaults, **overrides}
    for prefix in ("GEMINI", "OPENROUTER", "META"):
        if not merged.get(f"{prefix}_API_KEY"):
            merged.pop(f"{prefix}_MODEL", None)
    source = merged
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

    def seconds(
        name: str,
        default: str,
        lowest: int,
        highest: int = _LARGEST_SECONDS,
    ) -> int:
        raw = text(name, default)
        if raw.isascii() and raw.isdigit() and len(raw) <= 6:
            value = int(raw)
            if lowest <= value <= highest:
                return value
        problems.append(
            f"{name} must be a whole number from {lowest} to {highest} "
            f"(got {raw!r})"
        )
        return int(default)

    def flag(name: str, default: str) -> bool:
        raw = text(name, default).lower()
        if raw not in ("true", "false"):
            problems.append(f"{name} must be true or false (got {raw!r})")
        return raw == "true"

    price_source = text("PRICE_SOURCE", "live").lower()
    price_url = text("PRICE_URL", "")
    if price_source not in ("live", "static", "http"):
        problems.append(
            f"PRICE_SOURCE must be live, static or http (got {price_source!r})"
        )
    app_env = text("APP_ENV", "development").lower()
    if app_env not in ("development", "production"):
        problems.append(f"APP_ENV must be development or production (got {app_env!r})")
    gold_provider = text("GOLD_PRICE_PROVIDER", "goldprice.dev").lower()
    if gold_provider not in GOLD_PROVIDERS:
        problems.append(f"GOLD_PRICE_PROVIDER must be goldprice.dev (got {gold_provider!r})")
    endpoint = text("GOLD_PRICE_ENDPOINT", _GOLD_ENDPOINT)
    try:
        target = urlsplit(endpoint)
        secure = (
            target.scheme == "https"
            and bool(target.hostname)
            and not (target.username or target.password or target.query)
        )
    except ValueError:
        secure = False
    if not secure:
        problems.append(
            "GOLD_PRICE_ENDPOINT must be an https URL without credentials or a query"
        )
    elif target.hostname != "api.goldprice.dev" or target.path not in (
        "/v1/carat",
        "/v1/spot/XAU-INR-SPOT",
    ):
        problems.append(
            "GOLD_PRICE_ENDPOINT must use the INR carat endpoint or "
            "the XAU-INR spot endpoint"
        )
    if price_source == "http":
        try:
            parts = urlsplit(price_url)
            usable = (
                parts.scheme in ("http", "https")
                and bool(parts.hostname)
                and not (parts.username or parts.password)
            )
        except ValueError:
            usable = False
        if not usable:
            problems.append("PRICE_URL must be an http(s) URL when PRICE_SOURCE=http")

    llm_provider = text("LLM_PROVIDER", "gemini").lower()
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

    ay = text("ITR_AY", "2026-27")
    try:
        deadline = date.fromisoformat(text("ITR_BELATED_DEADLINE", "2026-12-31"))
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
        deadline = date(2026, 12, 31)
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
        app_env=app_env,
        gold_price_api_key=text("GOLD_PRICE_API_KEY", ""),
        gold_price_provider=gold_provider,
        gold_price_endpoint=endpoint,
        price_timeout_seconds=seconds("PRICE_TIMEOUT_SECONDS", "10", 1, 60),
        price_max_retries=seconds("PRICE_MAX_RETRIES", "2", 0, 5),
        price_retry_backoff_ms=seconds("PRICE_RETRY_BACKOFF_MS", "500", 0, 10000),
        price_refresh_seconds=seconds("PRICE_REFRESH_SECONDS", "60", 0),
        price_clock_skew_seconds=seconds("PRICE_CLOCK_SKEW_SECONDS", "60", 0, 600),
        price_anomaly_percent=seconds("PRICE_ANOMALY_PERCENT", "10", 1, 100),
    )
    if settings.app_env == "production":
        if settings.price_source != "live":
            problems.append("PRICE_SOURCE must be live when APP_ENV=production")
        if settings.allow_time_travel:
            problems.append("ALLOW_TIME_TRAVEL must be false when APP_ENV=production")
        if settings.price_failure:
            problems.append("PRICE_FAILURE must be false when APP_ENV=production")
    if settings.min_order_inr > settings.max_order_inr:
        problems.append("MIN_ORDER_INR must not be greater than MAX_ORDER_INR")
    if settings.database_path == ":memory:":
        problems.append("DATABASE_PATH must be a file, so that data survives restarts")
    if problems:
        raise ConfigError("Invalid configuration: " + "; ".join(problems))
    return settings
