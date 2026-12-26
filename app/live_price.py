"""GoldPrice.dev INR carat-price adapter.

The Free/keyless endpoint returns spot-derived per-gram prices in INR.
Free/keyless responses are delayed by 15 minutes and are indicative only.
"""

import json
import logging
import time
from urllib.parse import urlsplit
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx

from app.money import RUPEE_STEP

_MAX_BYTES = 64 * 1024
_MAX_RETRY_AFTER_SECONDS = 5
_MAX_PROVIDER_DELAY_MINUTES = 60

logging.getLogger("httpx").setLevel(logging.WARNING)


class PriceError(Exception):
    def __init__(self, category: str, retry: bool = False, wait: int = 0) -> None:
        super().__init__(category)
        self.category = category
        self.retry = retry
        self.wait = wait


@dataclass(frozen=True)
class Reading:
    rate_per_gram: Decimal
    source_timestamp: datetime
    rate_22k_per_gram: Decimal | None = None
    delay_seconds: int = 0


def _decimal_price(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise PriceError("invalid_price")
    try:
        price = Decimal(value)
    except (InvalidOperation, ValueError):
        raise PriceError("invalid_price") from None
    if not price.is_finite() or price <= 0:
        raise PriceError("invalid_price")
    return price.quantize(RUPEE_STEP, rounding=ROUND_HALF_UP)


def normalise(body: object) -> Reading:
    """Normalize either /v1/carat or /v1/spot/XAU-INR-SPOT?include=karat.

    The spot response exposes `is_stale` and `computed_at`; prefer that
    explicit freshness signal over inferring freshness from an opaque timestamp.
    """
    if not isinstance(body, dict):
        raise PriceError("invalid_response")
    spot_response = "quote_currency" in body or "computed_at" in body
    currency = body.get("quote_currency") if spot_response else body.get("currency")
    if currency != "INR":
        raise PriceError("wrong_currency")
    if spot_response:
        stale_flag = body.get("is_stale")
        if not isinstance(stale_flag, bool):
            raise PriceError("invalid_staleness")
        if stale_flag:
            raise PriceError("stale_price")
    try:
        stamp_raw = body["computed_at" if spot_response else "timestamp"]
        stamp = datetime.fromisoformat(stamp_raw.replace("Z", "+00:00"))
    except (KeyError, AttributeError, TypeError, ValueError):
        raise PriceError("invalid_timestamp") from None
    if stamp.tzinfo is None:
        raise PriceError("invalid_timestamp")
    stamp = stamp.astimezone(timezone.utc)

    delay = body.get("delayed_minutes", 0)
    if isinstance(delay, bool) or not isinstance(delay, int):
        raise PriceError("invalid_delay")
    if delay < 0 or delay > _MAX_PROVIDER_DELAY_MINUTES:
        raise PriceError("invalid_delay")

    return Reading(
        rate_per_gram=_decimal_price(body.get("price_gram_24k")),
        source_timestamp=stamp,
        rate_22k_per_gram=_decimal_price(body.get("price_gram_22k")),
        delay_seconds=delay * 60,
    )


class GoldPriceDevSource:
    live = True
    price_type = "indicative"

    def __init__(
        self,
        endpoint: str = "https://api.goldprice.dev/v1/spot/XAU-INR-SPOT",
        api_key: str = "",
        timeout_seconds: int = 10,
        max_retries: int = 2,
        backoff_ms: int = 500,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = "goldprice.dev"
        self._endpoint = endpoint
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._retries = max_retries
        self._backoff_ms = backoff_ms
        self._transport = transport

    def fetch(self) -> Reading:
        # The /v1/carat endpoint is public. A configured key may be stale
        # (for example, a key from the previous provider); retry once without
        # credentials on 401 before declaring the live price unavailable.
        try:
            return self._fetch_with_retries(use_api_key=bool(self._api_key))
        except PriceError as error:
            if error.category != "provider_unauthorized" or not self._api_key:
                raise
            return self._fetch_with_retries(use_api_key=False)

    def _fetch_with_retries(self, use_api_key: bool) -> Reading:
        attempt = 0
        while True:
            try:
                return self._once(use_api_key=use_api_key)
            except PriceError as error:
                if not error.retry or attempt >= self._retries:
                    raise
                time.sleep(max(error.wait, self._backoff_ms * 2**attempt / 1000))
                attempt += 1

    def _once(self, use_api_key: bool = True) -> Reading:
        headers = {"Accept": "application/json"}
        if self._api_key and use_api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                with client.stream(
                    "GET",
                    self._endpoint,
                    params=(
                        {"include": "karat"}
                        if urlsplit(self._endpoint).path == "/v1/spot/XAU-INR-SPOT"
                        else {"currency": "INR"}
                    ),
                    headers=headers,
                ) as response:
                    self._check(response)
                    content = bytearray()
                    for chunk in response.iter_bytes():
                        content.extend(chunk)
                        if len(content) > _MAX_BYTES:
                            raise PriceError("oversized_response")
        except httpx.TimeoutException:
            raise PriceError("timeout", retry=True) from None
        except httpx.HTTPError:
            raise PriceError("connection_error", retry=True) from None
        try:
            body = json.loads(content, parse_float=Decimal)
        except (ValueError, UnicodeDecodeError):
            raise PriceError("invalid_json") from None
        return normalise(body)

    @staticmethod
    def _check(response: httpx.Response) -> None:
        status = response.status_code
        if status == 429:
            after = response.headers.get("retry-after", "")
            wait = int(after) if after.isascii() and after.isdigit() else 0
            raise PriceError(
                "rate_limited",
                retry=wait <= _MAX_RETRY_AFTER_SECONDS,
                wait=wait,
            )
        if status >= 500:
            raise PriceError("provider_5xx", retry=True)
        if status == 401:
            raise PriceError("provider_unauthorized")
        if status != 200:
            raise PriceError(f"provider_http_{status}")
        if "json" not in response.headers.get("content-type", ""):
            raise PriceError("invalid_content_type")
