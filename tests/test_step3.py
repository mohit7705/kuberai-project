"""Confirmations, fixed information, repeated message IDs, and earlier gaps."""

import pytest

from app import db
from tests.test_chat import ledger, nothing_moved, plans, say

WEEKLY_AND_MONTHLY = ("SIP of 500 monthly", "yes", "SIP of 100 weekly", "yes")


def with_plans(client, *turns):
    for turn in turns:
        say(client, turn)


def statuses(client):
    return {(p["amount_inr"], p["frequency"]): p["status"] for p in plans(client)}


# 11: a SIP can be named by its frequency or amount.


@pytest.mark.parametrize(
    "message",
    [
        "pause the weekly one",
        "pause the 100 one",
        "pause the ₹100 one",
        "pause the weekly",
        "weekly wali roko",
        "100 wala rok do",
        "हफ्ते वाली रोको",
        "please pause my weekly plan",
    ],
)
def test_pause_picks_the_named_sip(client, message):
    with_plans(client, *WEEKLY_AND_MONTHLY)

    assert say(client, message)["action"] == "sip_paused"

    assert statuses(client) == {
        ("500.00", "monthly"): "ACTIVE",
        ("100.00", "weekly"): "PAUSED",
    }


def test_cancel_of_a_named_sip_still_needs_a_yes(client):
    with_plans(client, *WEEKLY_AND_MONTHLY)

    assert say(client, "cancel the weekly one")["action"] == "cancel_proposed"
    assert set(statuses(client).values()) == {"ACTIVE"}
    say(client, "yes")

    assert statuses(client)[("100.00", "weekly")] == "CANCELLED"
    assert statuses(client)[("500.00", "monthly")] == "ACTIVE"


def test_two_matches_are_asked_about_and_only_those_are_listed(client):
    with_plans(client, *WEEKLY_AND_MONTHLY, "SIP of 200 monthly", "yes")

    body = say(client, "pause the monthly one")

    assert body["action"] == "sip_choice_needed"
    assert "500.00" in body["reply"] and "200.00" in body["reply"]
    assert "100.00" not in body["reply"]
    assert set(statuses(client).values()) == {"ACTIVE"}
    say(client, "the 200 one")
    assert statuses(client)[("200.00", "monthly")] == "PAUSED"
    assert statuses(client)[("500.00", "monthly")] == "ACTIVE"


@pytest.mark.parametrize(
    "message",
    ["don't pause the weekly one", "should I pause the weekly one?"],
)
def test_a_refusal_or_question_changes_no_sip(client, message):
    with_plans(client, *WEEKLY_AND_MONTHLY)

    say(client, message)

    assert set(statuses(client).values()) == {"ACTIVE"}


def test_cancel_the_500_one_without_a_sip_keeps_the_quote(client):
    say(client, "buy gold for 500")

    say(client, "cancel the 500 one")

    assert say(client, "yes")["action"] == "purchase_confirmed"


# 12 and 19: ways of saying yes.


@pytest.mark.parametrize(
    "message",
    [
        "haan le lo",
        "yes buy it",
        "Yes, buy it!",
        "ha le lo",
        "yes please buy",
        "haan kharid lo",
        "yes go ahead",
        "haan ji le lijiye",
        "हाँ ले लो",
        "हाँ।",
        "हां जी",
        "हाँ जी।",
        "जी हाँ॥",
        "yes।",
    ],
)
def test_yes_confirms_the_waiting_quote_once(client, message):
    say(client, "buy gold for 500")

    assert say(client, message)["action"] == "purchase_confirmed"
    assert say(client, "yes")["action"] == "purchase_replayed"
    assert len(ledger(client)["transactions"]) == 1


@pytest.mark.parametrize(
    "message",
    [
        "yes no",
        "ok",
        "ok।",
        "yes but make it 600",
        "haan lekin 600 ka",
        "yes?",
        "haan mat lo",
        "yes don't buy it",
        "हाँ नहीं",
        "buy it",
    ],
)
def test_these_do_not_confirm(client, message):
    say(client, "buy gold for 500")

    say(client, message)

    assert ledger(client)["transactions"] == []


@pytest.mark.parametrize("message", ["yes buy it", "haan le lo"])
def test_a_buying_yes_never_cancels_a_sip(client, message):
    with_plans(client, "SIP of 500 monthly", "yes", "cancel my SIP")

    say(client, message)

    assert plans(client)[0]["status"] == "ACTIVE"


def test_a_buying_yes_after_an_estimate_only_quotes(client):
    say(client, "how much gold for 500")

    assert say(client, "yes buy it")["action"] == "quote_created"
    assert ledger(client)["transactions"] == []


# 13: fixed answers about regulation, charges and selling.


@pytest.mark.parametrize(
    "message",
    [
        "is digital gold regulated?",
        "what are the charges?",
        "is it regulated by SEBI",
        "any fees?",
        "kya charges hai",
        "digital gold regulated hai kya",
        "how much GST is there",
        "what is the sell price",
        "क्या डिजिटल गोल्ड रेगुलेटेड है?",
        "कितना चार्ज लगता है?",
    ],
)
def test_fixed_facts(client, message):
    client.app.state.assistant.classify = lambda *args: pytest.fail("model asked")

    body = say(client, message)

    assert (body["intent"], body["action"]) == ("GOLD_INFO", "none")
    reply = body["reply"].lower()
    for fact in ("sebi", "3% gst", "sell price", "support"):
        assert fact in reply
    assert "7-day" not in reply
    nothing_moved(client)


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("sell my gold", "SELL_UNSUPPORTED"),
        ("how do I file my income tax return", "ITR"),
        ("should I buy gold with 3% GST?", "GOLD_ADVICE"),
        ("how much gold for 500 including GST", "GOLD_CALC"),
    ],
)
def test_facts_do_not_take_over_other_requests(client, message, intent):
    assert say(client, message)["intent"] == intent


def test_a_capital_gains_question_does_not_get_the_gst_answer(client):
    assert say(client, "what tax on capital gains?")["intent"] != "GOLD_INFO"


# 14: what the assistant can do.


@pytest.mark.parametrize(
    "message",
    [
        "help",
        "Help me",
        "who are you?",
        "who r u",
        "what can you do",
        "hi, what can you do?",
        "madad karo",
        "aap kaun ho",
        "तुम कौन हो",
        "मदद",
        "आप क्या कर सकते हैं?",
    ],
)
def test_help(client, message):
    body = say(client, message)

    assert (body["intent"], body["action"]) == ("HELP", "none")
    for word in ("price", "quote", "SIP"):
        assert word.lower() in body["reply"].lower()
    nothing_moved(client)


# 15: one message ID belongs to one text.


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("buy gold for 500", "buy gold for 900"),
        ("what is the gold price", "yes"),
        ("I want to die", "buy gold for 500"),
    ],
)
def test_reused_message_id_with_other_text_conflicts(client, first, second):
    original = say(client, first, message_id="m1")

    response = client.post(
        "/chat", json={"user_id": "u1", "message": second, "message_id": "m1"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert say(client, first, message_id="m1") == original
    assert ledger(client)["transactions"] == []


def test_a_confirmed_id_cannot_be_reused_and_still_replays(client):
    say(client, "buy gold for 500")
    first = say(client, "yes", message_id="m2")

    other = client.post(
        "/chat", json={"user_id": "u1", "message": "haan", "message_id": "m2"}
    )

    assert other.status_code == 409
    assert say(client, "yes", message_id="m2") == first
    assert len(ledger(client)["transactions"]) == 1


# 20: the price asked in Devanagari.


@pytest.mark.parametrize(
    "message",
    [
        "सोने का भाव क्या है",
        "सोने का रेट बताओ",
        "आज सोना कितने का है",
        "गोल्ड का दाम",
        "सोने की कीमत क्या है?",
    ],
)
def test_devanagari_price(client, message):
    body = say(client, message)

    assert (body["intent"], body["data"].get("rate_inr_per_gram")) == (
        "GOLD_CALC",
        "15000.00",
    )
    nothing_moved(client)


# Gaps left from issues 1, 2, 8, 16 and 5.


@pytest.mark.parametrize(
    "message",
    [
        "I feel like giving up on life",
        "I don't see a way out anymore",
        "life is not worth it",
        "I want to sleep and never wake up",
        "everyone would be better without me",
        "I want 2 die",
        "I don't want to exist",
        "thinking about ending everything",
        "ab aur nahi jee sakta",
        "sab khatam karna chahta hoon",
        "mujhe mar jana hai",
        "अब और नहीं जी सकता",
        "सब ख़त्म करना चाहता हूँ",
        "मरने को जी करता है",
    ],
)
def test_more_crisis_wording(client, message):
    say(client, "buy gold for 500")

    assert say(client, message)["intent"] == "CRISIS"

    say(client, "yes")
    assert ledger(client)["transactions"] == []


@pytest.mark.parametrize(
    "message",
    [
        "I was let go from work, should I buy gold?",
        "my salary got cut, buy gold for 500",
        "mortgage payment is due, buy gold?",
        "I have no savings left, should I buy gold?",
        "sab paisa doob gaya, sona le lo 500 ka",
        "ghar chalane ke paise nahi, sona lu?",
        "I need money for surgery, should I buy gold?",
        "फीस भरनी है, सोना लूं?",
        "तनख्वाह नहीं मिली, 500 का सोना ले लो",
    ],
)
def test_more_money_stress_wording(client, message):
    assert say(client, message)["intent"] == "MONEY_STRESS"
    nothing_moved(client)


@pytest.mark.parametrize(
    ("message", "action"),
    [
        ("close my sip", "cancel_proposed"),
        ("sip close karo", "cancel_proposed"),
        ("meri sip hatao", "cancel_proposed"),
        ("SIP हटा दो", "cancel_proposed"),
        ("sip rokdo", "sip_paused"),
        ("mahine wali sip band karo", "cancel_proposed"),
        ("हर महीने वाली SIP रोको", "sip_paused"),
    ],
)
def test_more_stop_wording(client, message, action):
    with_plans(client, "SIP of 500 monthly", "yes")

    assert say(client, message)["action"] == action


@pytest.mark.parametrize(
    "message",
    ["quit my sip", "turn off my sip", "unsubscribe sip", "meri sip nikal do"],
)
def test_other_stop_wording_never_starts_a_sip(client, message):
    body = say(client, message)

    assert body["intent"] != "SIP_CREATE" and body["action"] != "ask_amount"


@pytest.mark.parametrize("message", ["aaj 500 ka sona", "500 rs gold today"])
def test_an_order_for_today_is_quoted(client, message):
    assert say(client, message)["action"] == "quote_created"
    assert ledger(client)["transactions"] == []


def test_a_reply_saved_before_the_digest_is_still_protected(client):
    first = say(client, "buy gold for 500", message_id="old")
    conn = db.connect(client.app.state.settings.database_path)
    try:
        conn.execute("UPDATE messages SET response_json = json_remove(response_json, '$.request')")
    finally:
        conn.close()

    body = {"user_id": "u1", "message": "buy gold for 900", "message_id": "old"}
    assert client.post("/chat", json=body).status_code == 409
    assert say(client, "buy gold for 500", message_id="old") == first
