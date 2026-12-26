from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.config import ConfigError, load_settings
from app.main import app


def test_defaults():
    settings = load_settings({})
    assert settings.gold_rate_inr == Decimal("15000.00")
    assert settings.price_source == "static"
    assert settings.price_url == ""
    assert settings.price_failure is False
    assert settings.price_max_age_seconds == 300
    assert settings.quote_ttl_seconds == 300
    assert settings.min_order_inr == Decimal("10.00")
    assert settings.max_order_inr == Decimal("200000.00")
    assert settings.allow_time_travel is True


@pytest.mark.parametrize(
    "env",
    [
        {"GOLD_RATE_INR": "0"},
        {"GOLD_RATE_INR": "abc"},
        {"GOLD_RATE_INR": "15000.001"},
        {"PRICE_SOURCE": "ftp"},
        {"PRICE_SOURCE": "http"},
        {"PRICE_SOURCE": "http", "PRICE_URL": "file:///etc/passwd"},
        {"PRICE_FAILURE": "yes"},
        {"PRICE_MAX_AGE_SECONDS": "-1"},
        {"QUOTE_TTL_SECONDS": "0"},
        {"QUOTE_TTL_SECONDS": "1.5"},
        {"MIN_ORDER_INR": "-10"},
        {"MAX_ORDER_INR": "5.00"},
        {"MAX_ORDER_INR": "99999999999999"},
        {"ALLOW_TIME_TRAVEL": "maybe"},
        {"DATABASE_PATH": ":memory:"},
    ],
)
def test_invalid_values_are_refused_and_named(env):
    with pytest.raises(ConfigError) as caught:
        load_settings(env)
    assert any(name in str(caught.value) for name in env)


def test_api_key_is_not_shown_in_repr():
    assert "s3cret" not in repr(load_settings({"GEMINI_API_KEY": "s3cret"}))


def test_bad_setting_stops_startup(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "a.db"))
    monkeypatch.setenv("GOLD_RATE_INR", "-1")
    with pytest.raises(ConfigError, match="GOLD_RATE_INR"):
        with TestClient(app):
            pass
    assert not (tmp_path / "a.db").exists()


def test_good_settings_start_and_create_the_database(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "data" / "a.db"))
    with TestClient(app):
        assert (tmp_path / "data" / "a.db").exists()
