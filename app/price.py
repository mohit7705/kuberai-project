"""Gold price sources and the last-good cache. No price is ever invented."""

import json
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

import httpx

from app import clock, obs
from app.config import Settings
from app.errors import AppError, ErrorCode
from app.live_price import GoldPriceDevSource, PriceError, Reading
from app.money import parse_rupees

HTTP_TIMEOUT_SECONDS = 2
_UI_WAIT_SECONDS = 3
DEMO_FALLBACK = "static:fallback"
_LARGEST_RATE = Decimal("1000000000")


class PriceSource(Protocol):
    name: str

    def fetch(self) -> Decimal | Reading:
        """Return the pre-GST rupee price of one gram, or raise."""


class StaticPriceSource:
    name = "static"
    price_type = "demo"
    live = False

    def __init__(self, rate: Decimal) -> None:
        self._rate = rate

    def fetch(self) -> Decimal:
        return self._rate


class HttpPriceSource:
    """Expects JSON like {"rate_inr_per_gram": "15000.00"}."""

    name = "http"
    price_type = "indicative"
    live = False

    def __init__(self, url: str, transport: httpx.BaseTransport | None = None) -> None:
        self._url = url
        self._transport = transport

    def fetch(self) -> Decimal:
        with httpx.Client(
            timeout=HTTP_TIMEOUT_SECONDS, transport=self._transport
        ) as client:
            response = client.get(self._url)
        response.raise_for_status()
        body = json.loads(response.text, parse_float=Decimal)
        return parse_rupees(body["rate_inr_per_gram"], "Rate")


@dataclass(frozen=True)
class Price:
    rate: Decimal
    source: str
    fetched_at: datetime
    cached: bool
    price_type: str = "demo"
    source_timestamp: datetime | None = None
    expires_at: datetime | None = None
    currency: str = "INR"
    purity: str = "999"
    rate_22k: Decimal | None = None
    delay_seconds: int = 0


class PriceService:
    def __init__(
        self,
        source: PriceSource,
        max_age_seconds: int,
        failure: bool = False,
        refresh_seconds: int = 60,
        clock_skew_seconds: int = 60,
        anomaly_percent: int = 10,
        *,
        demo_rate: Decimal | None = None,
    ) -> None:
        self.source = source
        self.max_age_seconds = max_age_seconds
        self.failure = failure
        self.refresh_seconds = refresh_seconds
        self.clock_skew_seconds = clock_skew_seconds
        self.anomaly_percent = anomaly_percent
        self._last_good: Price | None = None
        self._suspect: Price | None = None
        self._last_error: str | None = None
        self._fetches = 0
        self._failures = 0
        self._lock = threading.Lock()
        self._refresh_lock = threading.Lock()
        self._demo_rate = demo_rate
        self._worker = ThreadPoolExecutor(max_workers=1) if demo_rate is not None else None
        self._pending: Future[Price] | None = None

    def close(self) -> None:
        if self._worker is not None:
            self._worker.shutdown(wait=False, cancel_futures=True)

    def _interactive_refresh(self) -> Price:
        if self._worker is None or self.failure:
            return self._refresh()
        with self._lock:
            if self._pending is None or self._pending.done():
                self._pending = self._worker.submit(copy_context().run, self._refresh)
            pending = self._pending
        try:
            return pending.result(timeout=_UI_WAIT_SECONDS)
        except TimeoutError:
            raise PriceError("timeout") from None

    def _demo_fallback(self) -> Price:
        if self._demo_rate is None or self.failure:
            raise AppError(
                ErrorCode.PRICE_UNAVAILABLE,
                "The gold price is unavailable. Nothing was charged; please try again.",
            )
        obs.event("price_demo_fallback", "warning", source=DEMO_FALLBACK)
        return Price(self._demo_rate, DEMO_FALLBACK, clock.now(), cached=False)

    @property
    def live(self) -> bool:
        return getattr(self.source, "live", False)

    def current(self) -> Price:
        if not self.live:
            return self._demo_current()
        if not self.failure:
            recent = self._recent()
            if recent is not None:
                return recent
        try:
            return self._interactive_refresh()
        except Exception as error:
            self._rejected(error)
            return self._cached(allow_demo=isinstance(error, PriceError))

    def for_transaction(
        self, payment: str = "SIMULATED", *, allow_demo: bool = False
    ) -> Price:
        allow_demo = allow_demo and payment == "SIMULATED" and self._demo_rate is not None
        if not self.live:
            price = self._demo_current()
        else:
            try:
                price = self._interactive_refresh() if allow_demo else self._refresh()
            except Exception as error:
                self._rejected(error)
                # A rate limit is the provider asking us to slow down, not an
                # outage: a price fetched within the refresh window still holds.
                recent = (
                    self._recent()
                    if getattr(error, "category", None) == "rate_limited"
                    else None
                )
                if recent is None and allow_demo and isinstance(error, PriceError):
                    return self._demo_fallback()
                if recent is None:
                    raise AppError(
                        ErrorCode.PRICE_UNAVAILABLE,
                        "The gold price is unavailable. Nothing was charged; please try again.",
                    ) from None
                price = recent
        if payment != "SIMULATED" and price.price_type != "customer_buy":
            raise AppError(
                ErrorCode.PRICE_UNAVAILABLE,
                "A real purchase needs a dealer executable price.",
            )
        return price

    def status(self) -> dict:
        with self._lock:
            last, error = self._last_good, self._last_error
        age = None
        if last is not None:
            age = int((clock.now() - self._age_from(last)).total_seconds())
        fresh = age is not None and age <= self.max_age_seconds + (last.delay_seconds if last else 0)
        stamp = last.source_timestamp if last else None
        return {
            "provider": self.source.name,
            "status": "available" if fresh and not self.failure else "unavailable",
            "last_success_at": last.fetched_at.isoformat() if last else None,
            "source_timestamp": stamp.isoformat() if stamp else None,
            "last_error_category": error,
            "cache_age_seconds": age,
            "price_type": getattr(self.source, "price_type", "demo"),
            "currency": "INR",
            "unit": "g",
        }

    @staticmethod
    def _age_from(price: Price) -> datetime:
        return price.source_timestamp or price.fetched_at

    def _rejected(self, error: Exception) -> None:
        category = getattr(error, "category", type(error).__name__)
        with self._lock:
            self._last_error = category
            self._failures += 1
        obs.event("price_failed", "warning", error=category)

    def _recent(self) -> Price | None:
        with self._lock:
            last = self._last_good
        if last is None:
            return None
        now = clock.now()
        if (
            (now - last.fetched_at).total_seconds() < self.refresh_seconds
            and (now - self._age_from(last)).total_seconds()
            <= self.max_age_seconds + last.delay_seconds
        ):
            obs.event("price_cache_hit", source=last.source)
            return last
        return None

    def _refresh(self) -> Price:
        with self._refresh_lock:
            if self.failure:
                raise RuntimeError("PRICE_FAILURE is set")
            reading = self.source.fetch()
            if isinstance(reading, Decimal):
                reading = Reading(reading, clock.now())
            price = self._validated(reading)
            self._store(price)
            return price

    def _validated(self, reading: Reading) -> Price:
        now = clock.now()
        stamp = reading.source_timestamp
        if stamp - now > timedelta(seconds=self.clock_skew_seconds):
            raise PriceError("future_timestamp")
        if now - stamp > timedelta(seconds=self.max_age_seconds + reading.delay_seconds):
            raise PriceError("stale_price")
        rate = reading.rate_per_gram
        if rate > _LARGEST_RATE:
            raise PriceError("implausible_price")
        price = Price(
            rate,
            self.source.name,
            now,
            cached=False,
            price_type=self.source.price_type,
            source_timestamp=stamp,
            expires_at=stamp + timedelta(seconds=self.max_age_seconds + reading.delay_seconds),
            rate_22k=reading.rate_22k_per_gram,
            delay_seconds=reading.delay_seconds,
        )
        self._check_jump(price)
        return price

    def _check_jump(self, price: Price) -> None:
        last = self._last_good
        suspect = self._suspect

        def near(other: Price) -> bool:
            return abs(price.rate - other.rate) * 100 <= (
                other.rate * self.anomaly_percent
            )

        if last is None or near(last):
            self._suspect = None
            return
        if suspect is not None and near(suspect):
            if (
                price.source_timestamp is not None
                and suspect.source_timestamp is not None
                and price.source_timestamp > suspect.source_timestamp
            ):
                self._suspect = None
                return
        self._suspect = price
        raise PriceError("price_anomaly")

    def _store(self, price: Price) -> None:
        with self._lock:
            self._last_good = price
            self._last_error = None
            self._fetches += 1
        obs.event("price_fetched", rate_inr_per_gram=str(price.rate), source=price.source)

    def _demo_current(self) -> Price:
        try:
            if self.failure:
                raise RuntimeError("PRICE_FAILURE is set")
            rate = parse_rupees(self.source.fetch(), "Rate")
            if rate > _LARGEST_RATE:
                raise ValueError("Rate is implausibly large")
        except Exception as error:  # any source failure is handled the same way
            obs.event("price_failed", "warning", error=type(error).__name__)
            self._rejected(error)
            return self._cached()
        price = Price(
            rate,
            self.source.name,
            clock.now(),
            cached=False,
            price_type=getattr(self.source, "price_type", "demo"),
        )
        self._store(price)
        return price

    def _cached(self, *, allow_demo: bool = False) -> Price:
        with self._lock:
            last = self._last_good
        if last is not None:
            age = (clock.now() - self._age_from(last)).total_seconds()
            if age <= self.max_age_seconds + last.delay_seconds:
                obs.event(
                    "price_cached",
                    "warning",
                    rate_inr_per_gram=str(last.rate),
                    fetched_at=last.fetched_at.isoformat(),
                )
                return replace(last, source=f"{last.source}:cached", cached=True)
        if allow_demo and self._demo_rate is not None and not self.failure:
            return self._demo_fallback()
        obs.event(
            "price_unavailable", "warning", error_code=ErrorCode.PRICE_UNAVAILABLE
        )
        raise AppError(
            ErrorCode.PRICE_UNAVAILABLE,
            "The gold price is unavailable. Nothing was charged; please try again.",
        )


def build_price_service(settings: Settings) -> PriceService:
    source: PriceSource
    if settings.price_source == "live":
        source = GoldPriceDevSource(
            settings.gold_price_endpoint,
            settings.gold_price_api_key,
            settings.price_timeout_seconds,
            settings.price_max_retries,
            settings.price_retry_backoff_ms,
        )
    elif settings.price_source == "http":
        source = HttpPriceSource(settings.price_url)
    else:
        source = StaticPriceSource(settings.gold_rate_inr)
    return PriceService(
        source,
        settings.price_max_age_seconds,
        settings.price_failure,
        settings.price_refresh_seconds,
        settings.price_clock_skew_seconds,
        settings.price_anomaly_percent,
        demo_rate=(
            settings.gold_rate_inr
            if settings.price_source == "live" and settings.app_env == "development"
            else None
        ),
    )
