""""not" questions, English "do", and two rule-only intents. No model key is set."""

import pytest

from app import db
from app.router import detect_language
from tests.test_chat import ledger, nothing_moved, say


def status(client, quote_id):
    conn = db.connect(client.app.state.settings.database_path)
    try:
        row = conn.execute("SELECT status FROM quotes WHERE id = ?", (quote_id,))
        return row.fetchone()["status"]
    finally:
        conn.close()


def pending_quote(client):
    return say(client, "buy gold worth 500")["data"]["quote_id"]


@pytest.mark.parametrize(
    "message",
    [
        "is it not a good time to buy gold?",
        "should i not buy gold today?",
        # paraphrases
        "isn't this a bad time to buy gold?",
        "is gold not safe?",
    ],
)
def test_not_question_is_advice_and_cancels_nothing(client, message):
    quote_id = pending_quote(client)
    body = say(client, message)
    assert (body["intent"], body["action"]) == ("GOLD_ADVICE", "none")
    assert status(client, quote_id) == "OPEN"
    assert ledger(client)["transactions"] == []


@pytest.mark.parametrize(
    "message",
    [
        "why not buy gold?",
        "can you not buy gold for 500?",
        "why not?",
    ],
)
def test_not_question_keeps_the_waiting_quote_and_starts_nothing(client, message):
    quote_id = pending_quote(client)
    assert say(client, message)["action"] == "none"
    assert status(client, quote_id) == "OPEN"
    assert say(client, "yes")["data"]["quote_id"] == quote_id


def test_not_question_about_a_sip_cancels_no_quote(client):
    quote_id = pending_quote(client)
    assert say(client, "why don't you cancel my SIP?")["action"] == "none"
    assert status(client, quote_id) == "OPEN"


@pytest.mark.parametrize(
    "message",
    [
        "no",
        "don't buy",
        "do not buy it",
        "don't buy gold, ok?",
        "please don't buy gold for 500?",
        "i will not buy it",
    ],
)
def test_real_denials_still_cancel(client, message):
    quote_id = pending_quote(client)
    say(client, message)
    assert status(client, quote_id) == "CANCELLED"
    say(client, "yes")
    assert ledger(client)["transactions"] == []


@pytest.mark.parametrize(
    "message",
    [
        "how much gold do i have",
        # paraphrases
        "how many grams of gold do i own",
        "how much do i have in gold",
    ],
)
def test_english_do_is_not_hinglish(client, message):
    assert detect_language(message) == "en"
    assert say(client, message)["language"] == "en"


@pytest.mark.parametrize("message", ["mujhe sona do", "500 ka gold de do"])
def test_hinglish_do_is_still_hinglish(message):
    assert detect_language(message) == "hinglish"


@pytest.mark.parametrize(
    "message",
    [
        "do you think gold is safe?",
        # paraphrases
        "would you say gold is safe?",
        "do you feel digital gold is risky?",
    ],
)
def test_opinion_on_safety_is_advice(client, message):
    assert say(client, message)["intent"] == "GOLD_ADVICE"
    nothing_moved(client)


@pytest.mark.parametrize(
    "message",
    [
        "what do i own",
        # paraphrases
        "what all do i hold",
        "what am i holding",
    ],
)
def test_ownership_question_is_portfolio(client, message):
    assert say(client, message)["intent"] == "PORTFOLIO"
    nothing_moved(client)
