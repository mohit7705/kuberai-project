"""The server behaviour the Buy, SIP, demo and history panels rely on."""

import re

from app import main
from tests.test_chat import ledger, say

STATIC = main.STATIC_DIR


def quote(client, amount="500", user="u1"):
    response = client.post("/quotes", json={"user_id": user, "amount_inr": amount})
    assert response.status_code == 200, response.text
    return response.json()


def confirm(client, quote_id, key, user="u1"):
    return client.post(
        f"/quotes/{quote_id}/confirm",
        json={"user_id": user},
        headers={"Idempotency-Key": key},
    )


def plan(client, key, **body):
    payload = {"user_id": "u1", "amount_inr": "500", "frequency": "monthly", **body}
    return client.post("/sips", json=payload, headers={"Idempotency-Key": key})


def test_every_element_the_scripts_look_up_exists():
    page = (STATIC / "dashboard.html").read_text("utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', page))
    for name in ("dashboard", "chat", "buy", "sip", "history"):
        script = (STATIC / "js" / f"{name}.js").read_text("utf-8")
        wanted = set(re.findall(r'getElementById\("([^"]+)"\)', script))
        assert wanted <= ids, (name, wanted - ids)


def test_demo_box_says_it_affects_all_users(client):
    page = client.get("/dashboard").text
    assert "Demo tools" in page and "Affects all users." in page


def test_chat_quote_supersedes_the_panel_quote(client):
    old = quote(client, "500")["quote_id"]
    say(client, "buy gold worth 900")
    refused = confirm(client, old, "panel-1")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "INVALID_STATE"
    assert ledger(client)["transactions"] == []


def test_panel_and_chat_confirming_one_quote_buy_once(client):
    shared = quote(client, "500")["quote_id"]
    assert say(client, "buy gold worth 500")["data"]["quote_id"] == shared
    assert say(client, "yes")["action"] == "purchase_confirmed"
    late = confirm(client, shared, "panel-1").json()
    assert late["replay"] is True
    assert len(ledger(client)["transactions"]) == 1


def test_an_open_quote_is_returned_during_a_price_outage(client):
    first = quote(client)
    client.app.state.prices.failure = True
    client.app.state.prices._last_good = None
    assert quote(client)["quote_id"] == first["quote_id"]
    other = client.post("/quotes", json={"user_id": "u1", "amount_inr": "600"})
    assert other.json()["error"]["code"] == "PRICE_UNAVAILABLE"


def test_sip_retry_and_repeat_create_one_sip(client):
    first = plan(client, "k1", day_of_month=31).json()
    retried = plan(client, "k1", day_of_month=31).json()
    again = plan(client, "k2", day_of_month=31).json()
    assert retried["replay"] is True and retried["sip_id"] == first["sip_id"]
    assert again["created"] is False and again["sip_id"] == first["sip_id"]
    assert len(client.get("/users/u1/sips").json()["sips"]) == 1


def test_run_due_results_carry_what_the_demo_box_shows(client):
    plan(client, "k1", frequency="daily")
    done = client.post("/sips/run-due?as_of=2026-12-27").json()
    item = done["results"][0]
    assert done["as_of"] == "2026-12-27" and item["status"] == "SUCCESS"
    fields = {"user_id", "sip_id", "amount_inr", "grams", "due_date", "next_due_date"}
    assert fields <= item.keys()
    assert item["skipped"] == [
        {"due_date": "2026-12-25", "status": "SKIPPED_MISSED"},
        {"due_date": "2026-12-26", "status": "SKIPPED_MISSED"},
    ]
    history = client.get("/users/u1/sips").json()["sips"][0]["instalments"]
    paid = [row["txn_id"] for row in history if row["status"] == "SUCCESS"]
    assert paid == [ledger(client)["transactions"][0]["txn_id"]]
