"""Gold price sources and the last-good cache. No price is ever invented."""

import json
import threading
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

import httpx

from app import clock, obs
from app.config import Settings
from app.errors import AppError, ErrorCode
from app.money import parse_rupees

HTTP_TIMEOUT_SECONDS = 2
_LARGEST_RATE = Decimal("1000000000")


class PriceSource(Protocol):
    name: str

    def fetch(self) -> Decimal:
        """Return the pre-GST rupee price of one gram, or raise."""


class StaticPriceSource:
    name = "static"

    def __init__(self, rate: Decimal) -> None:
        self._rate = rate

    def fetch(self) -> Decimal:
        return self._rate


class HttpPriceSource:
    """Expects JSON like {"rate_inr_per_gram": "15000.00"}."""

    name = "http"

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


class PriceService:
    def __init__(
        self, source: PriceSource, max_age_seconds: int, failure: bool = False
    ) -> None:
        self.source = source
        self.max_age_seconds = max_age_seconds
        self.failure = failure
        self._last_good: Price | None = None
        self._lock = threading.Lock()

    def current(self) -> Price:
        try:
            if self.failure:
                raise RuntimeError("PRICE_FAILURE is set")
            rate = parse_rupees(self.source.fetch(), "Rate")
            if rate > _LARGEST_RATE:
                raise ValueError("Rate is implausibly large")
        except Exception as error:  # any source failure is handled the same way
            obs.event("price_failed", "warning", error=type(error).__name__)
            return self._cached()
        price = Price(rate, self.source.name, clock.now(), cached=False)
        with self._lock:
            self._last_good = price
        obs.event("price_fetched", rate_inr_per_gram=str(rate), source=price.source)
        return price

    def _cached(self) -> Price:
        with self._lock:
            last = self._last_good
        if last is not None:
            age = (clock.now() - last.fetched_at).total_seconds()
            if age <= self.max_age_seconds:
                obs.event(
                    "price_cached",
                    "warning",
                    rate_inr_per_gram=str(last.rate),
                    fetched_at=last.fetched_at.isoformat(),
                )
                return Price(
                    last.rate, f"{last.source}:cached", last.fetched_at, cached=True
                )
        obs.event(
            "price_unavailable", "warning", error_code=ErrorCode.PRICE_UNAVAILABLE
        )
        raise AppError(
            ErrorCode.PRICE_UNAVAILABLE,
            "The gold price is unavailable. Nothing was charged; please try again.",
        )


def build_price_service(settings: Settings) -> PriceService:
    source: PriceSource = (
        HttpPriceSource(settings.price_url)
        if settings.price_source == "http"
        else StaticPriceSource(settings.gold_rate_inr)
    )
    return PriceService(source, settings.price_max_age_seconds, settings.price_failure)
