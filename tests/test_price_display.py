from datetime import timedelta
from decimal import Decimal
from threading import Event

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.errors import AppError
from app.live_price import GoldPriceDevSource, PriceError, normalise
from app.main import app
from app.price import build_price_service


def spot(time, minutes=15, stale=False):
    return normalise({
        "quote_currency": "INR",
        "is_stale": stale,
        "computed_at": (time.now() - timedelta(minutes=minutes)).isoformat(),
        "delayed_minutes": 15,
        "price_gram_24k": "12456.78",
        "price_gram_22k": "11418.72",
    })


@pytest.fixture
def live(monkeypatch, tmp_path, time):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "price.db"))
    monkeypatch.setenv("PRICE_SOURCE", "live")
    monkeypatch.setenv("GOLD_RATE_INR", "14991.75")
    monkeypatch.setattr(GoldPriceDevSource, "fetch", lambda self: spot(time, 1440))
    with TestClient(app) as client:
        yield client


def test_old_timestamp_even_when_provider_reports_fresh(live, time, monkeypatch):
    price = live.get("/price").json()
    assert price["rate_24k_inr_per_gram"] == price["rate_inr_per_gram"] == "14991.75"
    assert price["source"] == "static:fallback"
    assert price["price_type"] == "demo"
    assert price["rate_22k_inr_per_gram"] is None
    assert price["source_timestamp"] is None
    assert not price["cached"]
    status = live.get("/price/status").json()
    assert status["last_error_category"] == "stale_price"
    assert status["last_success_at"] is None
    chat = live.post("/chat", json={"user_id": "u", "message": "What is the gold price?"}).json()
    assert "demo rate" in chat["reply"].lower()
    assert chat["data"]["rate_inr_per_gram"] == "14991.75"
    body = {"user_id": "u", "amount_inr": "1000"}
    quote = live.post("/quotes", json=body).json()
    assert quote["price_type"] == "demo"
    assert quote["price_source"] == price["source"]
    assert quote["rate_inr_per_gram"] == price["rate_inr_per_gram"]
    monkeypatch.setattr(GoldPriceDevSource, "fetch", lambda self: spot(time))
    restored = live.get("/price").json()
    assert restored["source"] == "goldprice.dev"
    assert restored["rate_inr_per_gram"] == "12456.78"
    assert restored["rate_22k_inr_per_gram"] == "11418.72"
    assert live.get("/price/status").json()["last_error_category"] is None
    assert live.post("/quotes", json=body).json() == quote


@pytest.mark.parametrize("reason", ["stale_price", "connection_error", "rate_limited"])
def test_only_interactive_simulations_fall_back(live, time, monkeypatch, reason):
    def offline(self):
        if reason == "stale_price":
            return spot(time, stale=True)
        raise PriceError(reason)

    monkeypatch.setattr(GoldPriceDevSource, "fetch", offline)
    assert live.get("/price").json()["price_type"] == "demo"
    prices = live.app.state.prices
    with pytest.raises(AppError, match="unavailable"):
        prices.for_transaction()
    with pytest.raises(AppError, match="unavailable"):
        prices.for_transaction("UPI", allow_demo=True)
    prices.failure = True
    assert live.get("/price").status_code == 503


def test_production_never_substitutes_a_demo_rate(time, monkeypatch):
    settings = load_settings({"APP_ENV": "production", "ALLOW_TIME_TRAVEL": "false"})
    prices = build_price_service(settings)
    monkeypatch.setattr(prices.source, "fetch", lambda: spot(time, 1440))
    with pytest.raises(AppError, match="unavailable"):
        prices.current()
    with pytest.raises(AppError, match="unavailable"):
        prices.for_transaction(allow_demo=True)


def test_last_valid_price_takes_priority_until_expiry(live, time, monkeypatch):
    prices = live.app.state.prices
    monkeypatch.setattr(prices.source, "fetch", lambda: spot(time))
    assert prices.current().rate == Decimal("12456.78")
    time.set(time.now() + timedelta(seconds=61))
    monkeypatch.setattr(prices.source, "fetch", lambda: spot(time, 1440))
    cached = prices.current()
    assert cached.cached and cached.source == "goldprice.dev:cached"
    time.set(time.now() + timedelta(seconds=240))
    assert prices.current().source == "static:fallback"


def test_slow_feed_shares_one_request_and_can_recover(live, time, monkeypatch):
    started, finish = Event(), Event()
    calls = []

    def slow():
        calls.append(1)
        started.set()
        assert finish.wait(5)
        return spot(time)

    prices = live.app.state.prices
    monkeypatch.setattr(prices.source, "fetch", slow)
    monkeypatch.setattr("app.price._UI_WAIT_SECONDS", 0)
    try:
        assert prices.current().price_type == "demo"
        assert started.wait(2)
        assert prices.current().price_type == "demo"
    finally:
        finish.set()
    assert prices._pending.result(timeout=2).source == "goldprice.dev"
    assert prices.current().rate == Decimal("12456.78")
    assert len(calls) == 1
