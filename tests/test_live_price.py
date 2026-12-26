from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from app.config import ConfigError, load_settings
from app.live_price import GoldPriceDevSource, PriceError, normalise
from app.price import PriceService
from tests.conftest import START

KEY = "optional-test-key"
ENDPOINT = "https://api.goldprice.dev/v1/carat"
SPOT_ENDPOINT = "https://api.goldprice.dev/v1/spot/XAU-INR-SPOT"


def body(at=START, **changes):
    return {
        "currency": "INR",
        "timestamp": at.isoformat().replace("+00:00", "Z"),
        "price_gram_24k": "15000.00",
        "price_gram_22k": "13750.00",
        "price_gram_18k": "11250.00",
        "delayed_minutes": 15,
        **changes,
    }


def source(*replies, retries=2, api_key="", endpoint=ENDPOINT):
    queue, calls = list(replies), []

    def handler(request):
        calls.append(request)
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply)

    made = GoldPriceDevSource(
        endpoint,
        api_key,
        max_retries=retries,
        backoff_ms=0,
        transport=httpx.MockTransport(handler),
    )
    return made, calls


def category(made):
    with pytest.raises(PriceError) as caught:
        made.fetch()
    assert KEY not in str(caught.value)
    return caught.value.category


def test_keyless_request_and_24k_22k_response():
    made, calls = source(body())
    reading = made.fetch()
    assert reading.rate_per_gram == Decimal("15000.00")
    assert reading.rate_22k_per_gram == Decimal("13750.00")
    assert reading.delay_seconds == 900
    assert dict(calls[0].url.params) == {"currency": "INR"}
    assert "authorization" not in calls[0].headers


def test_optional_key_uses_bearer_auth():
    made, calls = source(body(), api_key=KEY)
    made.fetch()
    assert calls[0].headers["authorization"] == f"Bearer {KEY}"


def test_invalid_optional_key_falls_back_to_public_keyless_endpoint():
    made, calls = source(httpx.Response(401), body(), api_key=KEY)
    reading = made.fetch()
    assert reading.rate_per_gram == Decimal("15000.00")
    assert len(calls) == 2
    assert calls[0].headers["authorization"] == f"Bearer {KEY}"
    assert "authorization" not in calls[1].headers


@pytest.mark.parametrize(
    "reply, expected",
    [
        (body(currency="USD"), "wrong_currency"),
        (body(timestamp="not-a-date"), "invalid_timestamp"),
        (body(timestamp="2026-12-26T10:00:00"), "invalid_timestamp"),
        (body(price_gram_24k="abc"), "invalid_price"),
        (body(price_gram_24k="0"), "invalid_price"),
        (body(price_gram_24k="-1"), "invalid_price"),
        (body(price_gram_22k=None), "invalid_price"),
        (body(delayed_minutes="15"), "invalid_delay"),
        (body(delayed_minutes=61), "invalid_delay"),
        ({"error": "unavailable"}, "wrong_currency"),
        (httpx.Response(401), "provider_unauthorized"),
        (httpx.Response(200, text="x"), "invalid_content_type"),
    ],
)
def test_invalid_responses(reply, expected):
    assert category(source(reply)[0]) == expected


@pytest.mark.parametrize(
    "reply, expected",
    [
        (httpx.ReadTimeout("slow"), "timeout"),
        (httpx.ConnectError("down"), "connection_error"),
        (httpx.Response(503), "provider_5xx"),
        (httpx.Response(429), "rate_limited"),
    ],
)
def test_retries_are_bounded(reply, expected):
    made, calls = source(reply)
    assert category(made) == expected
    assert len(calls) == 3


def test_free_plan_15_minute_delay_is_accepted(time):
    reading = normalise(body(at=time.now() - timedelta(minutes=15)))
    price = PriceService(source(body(at=time.now() - timedelta(minutes=15)))[0], 300)
    assert price.current().rate == Decimal("15000.00")


def test_data_older_than_provider_delay_plus_max_age_is_rejected(time):
    stale = body(at=time.now() - timedelta(minutes=21))
    with pytest.raises(Exception):
        PriceService(source(stale)[0], 300).for_transaction()


def test_transaction_never_uses_cache(time):
    made, calls = source(body(at=time.now()), httpx.Response(401))
    service = PriceService(made, 300)
    assert service.current().price_type == "indicative"
    assert service.current().rate == Decimal("15000.00")
    assert len(calls) == 1
    with pytest.raises(Exception):
        service.for_transaction()
    assert service.status()["last_error_category"] == "provider_unauthorized"


def test_real_payment_refuses_an_indicative_rate(time):
    made, _ = source(body(at=time.now()))
    with pytest.raises(Exception):
        PriceService(made, 300).for_transaction("UPI")


def test_production_settings_do_not_require_a_price_api_key():
    settings = load_settings({"APP_ENV": "production", "ALLOW_TIME_TRAVEL": "false"})
    assert settings.price_source == "live"
    assert settings.gold_price_provider == "goldprice.dev"
    assert settings.gold_price_api_key == ""
    assert settings.gold_price_endpoint == "https://api.goldprice.dev/v1/spot/XAU-INR-SPOT"


@pytest.mark.parametrize(
    "change",
    [
        {"PRICE_SOURCE": "static"},
        {"ALLOW_TIME_TRAVEL": "true"},
        {"PRICE_FAILURE": "true"},
        {"GOLD_PRICE_PROVIDER": "unknown-provider"},
        {"GOLD_PRICE_ENDPOINT": "https://example.com/v1/carat"},
        {"GOLD_PRICE_ENDPOINT": "http://api.goldprice.dev/v1/carat"},
    ],
)
def test_unsafe_or_legacy_production_settings_are_refused(change):
    with pytest.raises(ConfigError):
        load_settings({"APP_ENV": "production", "ALLOW_TIME_TRAVEL": "false", **change})
