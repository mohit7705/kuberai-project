from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import clock, db
from app.main import app


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    return path


@pytest.fixture
def conn(db_path):
    connection = db.connect(db_path)
    connection.execute("INSERT INTO users VALUES ('u1', '2026-12-25T10:00:00+05:30')")
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    """No test may use a developer's real keys or write into the project logs."""
    monkeypatch.setattr("app.config._ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("PROVIDER", raising=False)
    for name in (
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "META_API_KEY",
        "META_MODEL",
        "LLM_PROVIDER",
        "LLM_FALLBACKS",
        "LLM_TOTAL_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    for name in ("APP_ENV", "GOLD_PRICE_API_KEY", "GOLD_PRICE_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PRICE_SOURCE", "static")
    monkeypatch.setenv("SIP_POLL_SECONDS","0")
    monkeypatch.delenv("ITR_AY",raising=False)
    monkeypatch.delenv("ITR_BELATED_DEADLINE",raising=False)
    monkeypatch.setenv("LOG_PATH", str(tmp_path / "app.jsonl"))


@pytest.fixture(autouse=True)
def restore_clock():
    yield
    clock.reset_clock()


START = datetime(2026, 12, 25, 10, 0, tzinfo=clock.IST)


@pytest.fixture
def time():
    fixed = clock.FixedClock(START)
    clock.set_clock(fixed)
    return fixed


@pytest.fixture
def client(monkeypatch, tmp_path, time):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "api.db"))
    for name in (
        "GOLD_RATE_INR",
        "PRICE_FAILURE",
        "PRICE_MAX_AGE_SECONDS",
        "QUOTE_TTL_SECONDS",
        "MIN_ORDER_INR",
        "MAX_ORDER_INR",
        "ALLOW_TIME_TRAVEL",
        "PRICE_URL",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as test_client:
        yield test_client
