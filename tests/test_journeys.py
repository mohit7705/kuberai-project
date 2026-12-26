"""Assignment follow-ups. Check stored effects, not just the bot's labels."""

import pytest
from tests.test_chat import ledger, make_sip, plans, say


@pytest.mark.parametrize(
    "question",
    [
        "Tell me how to cancel my SIP",
        "Can you explain how to cancel my SIP?",
        "Please do not ever cancel my SIP",
        "Cancel my SIP tomorrow",
        "Remind me to pause my SIP",
        "I might cancel my SIP later",
        "Please explain what happens if I pause my SIP",
        "Don't ever pause my SIP",
        "Should I pause my SIP?",
        "pause my SIP for 2 months",
        "meri SIP mat roko",
        "I want to cancel my SIP and buy gold",
        "If I stop my SIP will I lose money?",
    ],
)
def test_explanation_or_qualified_request_never_mutates(client, question):
    make_sip(client)
    before = plans(client)
    say(client, question)
    say(client, "yes")
    assert plans(client) == before


def test_resume_help_does_not_reactivate(client):
    make_sip(client)
    say(client, "pause my SIP")
    say(client, "Can you explain how to resume my SIP?")
    assert client.post("/sips/run-due").json()["results"] == []
    assert plans(client)[0]["status"] == "PAUSED"
    assert not ledger(client)["transactions"]


@pytest.mark.parametrize(
    "start,choice",
    [
        ("I want to invest half a lakh", "gold"),
        ("I want to invest 500 dollars", "gold"),
        ("start a SIP of half a lakh", "monthly"),
        ("SIP of 500 USD", "daily"),
    ],
)
def test_unresolved_amount_never_returns(client, start, choice):
    say(client, start)
    assert say(client, choice)["action"] == "ask_amount"
    say(client, "yes")
    assert not plans(client) and not ledger(client)["transactions"]


def test_unit(client):
    assert say(client, "Buy 500 paise of gold")["data"]["error_code"] == "BELOW_MINIMUM"
    assert say(client, "Buy 1001 paise of gold")["data"]["amount_inr"] == "10.01"


@pytest.mark.parametrize(
    "edit",
    ["change it to ₹1000", "yes but make it 1000", "actually 1000", "₹1000 instead"],
)
def test_corrected_amount_needs_new_confirmation(client, edit):
    old = say(client, "Buy gold for 500")["data"]["quote_id"]
    new = say(client, edit)
    assert new["action"] == "quote_created" and new["data"]["amount_inr"] == "1000.00"
    assert (
        client.post(
            f"/quotes/{old}/confirm",
            json={"user_id": "u1"},
            headers={"Idempotency-Key": "old"},
        ).status_code
        == 409
    )
    assert not ledger(client)["transactions"]
    say(client, "yes")
    assert ledger(client)["total_amount_inr"] == "1000.00"


@pytest.mark.parametrize(
    "words,freq",
    [
        ("per month", "monthly"),
        ("a month", "monthly"),
        ("each week", "weekly"),
        ("per day", "daily"),
        ("every month", "monthly"),
        ("every Monday", "weekly"),
    ],
)
def test_repeat(client, words, freq):
    data = say(client, "Buy ₹500 gold " + words)
    assert data["action"] == "sip_proposed" and data["data"]["frequency"] == freq
    say(client, "yes")
    assert not ledger(client)["transactions"]


def test_month_end(client):
    p = say(client, "Set up a monthly SIP of 500 from the last day of the month")
    assert p["data"]["first_due_date"] == "2026-12-31"


def test_advice_to_estimate_to_purchase(client):
    say(client, "Is gold a good investment right now?")
    assert say(client, "₹500")["data"]["grams"] == "0.0323"
    assert not ledger(client)["transactions"]
    assert say(client, "buy it")["action"] == "quote_created"
    assert say(client, "yes")["action"] == "purchase_confirmed"


def test_menu(client):
    say(client, "gold")
    assert say(client, "buy once")["action"] == "ask_amount"
    assert say(client, "10")["data"]["grams"] == "0.0006"
    say(client, "yes")
    assert ledger(client)["total_amount_inr"] == "10.00"


@pytest.mark.parametrize("asset", ["physical gold", "mutual funds", "PPF", "stocks"])
def test_comparisons(client, asset):
    result = say(client, f"Compare digital gold and {asset}")
    assert asset.lower() in result["reply"].lower()
    assert "bank FD" not in result["reply"]


def test_history_is_not_an_order(client):
    assert say(client, "I invested 500 in gold")["action"] == "none"
    say(client, "yes")
    assert not ledger(client)["transactions"]


def test_confirm_cancellation_by_plan(client):
    make_sip(client)
    proposal = say(client, "Cancel my SIP")
    assert proposal["action"] == "cancel_proposed"
    assert plans(client)[0]["status"] == "ACTIVE"
    say(client, "no")
    second = say(client, "cancel my SIP")

    def confirm(ref):
        return client.post(
            "/chat", json={"user_id": "u1", "message": "yes", "confirm_ref": ref}
        ).json()

    assert confirm(proposal["data"]["proposal_id"])["action"] == "rejected"
    assert confirm(second["data"]["proposal_id"])["action"] == "sip_cancelled"
    assert plans(client)[0]["status"] == "CANCELLED"


@pytest.mark.parametrize(
    "message",
    [
        "what is digital gold?",
        "Tell me about gold",
        "How does digital gold work?",
        "digital gold kya hai?",
    ],
)
def test_education_and_estimate(client, message):
    assert say(client, message)["intent"] == "GOLD_INFO"
    assert say(client, "₹500")["data"]["grams"] == "0.0323"
    assert not ledger(client)["transactions"]


def test_frequency_survives_asset_choice(client):
    say(client, "I want to invest 200 every month")
    assert say(client, "gold")["action"] == "sip_proposed"


def test_weekday(client):
    assert (
        say(client, "SIP 500 weekly on Mondays")["data"]["first_due_date"]
        == "2026-12-28"
    )


def test_calendar_and_scripts(client):
    assert (
        say(client, "SIP of Rs 500 at the end of the month")["data"]["first_due_date"]
        == "2026-12-31"
    )
    assert say(client, "हर महीने 500 रुपये का सोना खरीदो")["action"] == "sip_proposed"
    assert say(client, "५०० रुपये का सोना खरीदो")["data"]["amount_inr"] == "500.00"


def test_reissue_after_expiry_has_unique_confirmation(client, time):
    from tests.test_chat import later

    old = say(client, "Start a SIP of 100 monthly")
    later(time, 310)
    new = say(client, "Start a SIP of 100 monthly")
    assert old["data"]["proposal_id"] != new["data"]["proposal_id"]


def test_purchase_page_totals(client):
    for amount in ("100", "200", "300"):
        say(client, f"Buy gold for {amount}")
        say(client, "yes")
    first = client.get("/users/u1/ledger?limit=2").json()
    assert first["next_offset"] == 2
    assert first["total_amount_inr"] == "600.00"
    assert [x["amount_inr"] for x in first["transactions"]] == ["200.00", "300.00"]
    last = client.get("/users/u1/ledger?limit=2&offset=2").json()
    assert (
        last["transactions"][0]["amount_inr"] == "100.00"
        and last["next_offset"] is None
    )
