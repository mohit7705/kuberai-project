"""Restarts, races, partial failures, a busy database and hostile input."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import db, quotes
from app.main import app
from tests.test_chat import count, ledger, say


def quote(client, user="u1"):
    body = {"user_id": user, "amount_inr": "500.00"}
    return client.post("/quotes", json=body).json()["quote_id"]


def confirm(client, quote_id, key, user="u1"):
    return client.post(
        f"/quotes/{quote_id}/confirm",
        json={"user_id": user},
        headers={"Idempotency-Key": key},
    )


def error_of(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["trace_id"].startswith("tr_")
    assert "Traceback" not in response.text and 'File "' not in response.text


def test_restart_keeps_ledger_keys_and_pending_quote(client):
    first = quote(client)
    receipt = confirm(client, first, "k1").json()
    say(client, "buy gold worth 700")
    with TestClient(app) as restarted:
        assert confirm(restarted, first, "k1").json() == {**receipt, "replay": True}
        assert say(restarted, "yes")["action"] == "purchase_confirmed"
        assert ledger(restarted)["total_amount_inr"] == "1200.00"


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_confirm_charges_once(client, same_key):
    quote_id = quote(client)
    with ThreadPoolExecutor(8) as pool:
        results = list(
            pool.map(
                lambda n: confirm(client, quote_id, "k" if same_key else f"k{n}"),
                range(8),
            )
        )
    assert {r.status_code for r in results} == {200}
    assert [r.json()["replay"] for r in results].count(False) == 1
    assert len(ledger(client)["transactions"]) == 1


def test_concurrent_chat_yes_charges_once(client):
    say(client, "buy gold worth 500")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: say(client, "yes", message_id=f"m{n}"), range(6)))
    assert len(ledger(client)["transactions"]) == 1


def test_failure_midway_through_confirm_leaves_nothing(client, monkeypatch):
    quote_id = quote(client)
    real = quotes._receipt

    def crash(*args):
        raise RuntimeError("secret-internal-detail")

    monkeypatch.setattr(quotes, "_receipt", crash)
    response = confirm(client, quote_id, "k1")
    error_of(response, 500, "INTERNAL_ERROR")
    assert "secret-internal-detail" not in response.text
    assert ledger(client)["transactions"] == []
    assert count(client, "idempotency_keys") == 0
    monkeypatch.setattr(quotes, "_receipt", real)
    assert confirm(client, quote_id, "k1").json()["replay"] is False
    assert len(ledger(client)["transactions"]) == 1


def test_chat_retry_after_a_crash_confirms_the_same_quote(client, monkeypatch):
    say(client, "buy gold worth 500")
    real = quotes._receipt
    monkeypatch.setattr(quotes, "_receipt", lambda *a: 1 / 0)
    body = {"user_id": "u1", "message": "yes", "message_id": "m1"}
    error_of(client.post("/chat", json=body), 500, "INTERNAL_ERROR")
    monkeypatch.setattr(quotes, "_receipt", real)
    assert say(client, "yes", message_id="m1")["action"] == "purchase_confirmed"
    assert len(ledger(client)["transactions"]) == 1


def test_busy_database_is_reported_and_retry_works(client, monkeypatch):
    quote_id = quote(client)
    monkeypatch.setattr(db, "BUSY_TIMEOUT_MS", 50)
    monkeypatch.setattr(db.connect, "__defaults__", (50, True))
    holder = sqlite3.connect(
        client.app.state.settings.database_path, isolation_level=None
    )
    holder.execute("BEGIN IMMEDIATE")
    try:
        error_of(confirm(client, quote_id, "k1"), 503, "DATABASE_BUSY")
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert confirm(client, quote_id, "k1").json()["replay"] is False


def test_price_outage_never_blocks_a_locked_quote(client):
    quote_id = quote(client)
    client.app.state.prices.failure = True
    assert confirm(client, quote_id, "k1").status_code == 200


@pytest.mark.parametrize("user_id", ["", "a b", "u1\n", "../x", "x" * 65, "ü", 5])
def test_bad_user_id(client, user_id):
    body = {"user_id": user_id, "message": "hi"}
    error_of(client.post("/chat", json=body), 422, "INVALID_REQUEST")
    assert count(client, "users") == 0


def test_message_length_cap(client):
    say(client, "a" * 2000)
    body = {"user_id": "u1", "message": "a" * 2001}
    error_of(client.post("/chat", json=body), 422, "MESSAGE_TOO_LONG")


@pytest.mark.parametrize(
    "raw",
    [
        b'{"user_id":"u1","message":"hi \\ud800"}',
        b'{"user_id":"u1","message":"hi","message_id":"\\ud800"}',
        b'{"user_id":"u1","message":"hi","\\ud800":1}',
        b"{not json",
        b"[]",
    ],
)
def test_broken_input_gets_a_safe_error(client, raw):
    response = client.post(
        "/chat", content=raw, headers={"Content-Type": "application/json"}
    )
    error_of(response, 422, "INVALID_REQUEST")


def test_unknown_route_and_method(client):
    error_of(client.get("/nope"), 404, "NOT_FOUND")
    error_of(client.delete("/price"), 405, "METHOD_NOT_ALLOWED")
