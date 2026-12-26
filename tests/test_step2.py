"""Messages that were not understood: number words, plain orders and SIP answers."""

import pytest

from tests.test_chat import ledger, nothing_moved, plans, say


def quoted(client, message, amount):
    body = say(client, message)
    assert (body["action"], body["data"].get("amount_inr")) == ("quote_created", amount)
    assert ledger(client)["transactions"] == []


def proposed(body, amount, frequency):
    assert body["action"] == "sip_proposed", body
    assert (body["data"]["amount"], body["data"]["frequency"]) == (amount, frequency)


@pytest.mark.parametrize(
    "message, amount",
    [
        ("500 rs gold", "500.00"),
        ("gold worth 500", "500.00"),
        ("I'd like to get 1k of gold", "1000.00"),
        ("₹750 gold please", "750.00"),
        ("I want 300 rupees of gold", "300.00"),
        ("give me gold for 250", "250.00"),
        ("mujhe 400 ka sona de dijiye", "400.00"),
        ("sona 600 ka", "600.00"),
        ("sona de do ek hazaar ka", "1000.00"),
        ("mujhe sona de do paanch sau ka", "500.00"),
        ("ek baar 500 ka sona", "500.00"),
    ],
)
def test_plain_order_is_quoted(client, message, amount):
    quoted(client, message, amount)


@pytest.mark.parametrize(
    "message, amount",
    [
        ("200 rupaye ka sona de do", "200.00"),
        ("ek hazaar ka gold", "1000.00"),
        ("two thousand rupees gold", "2000.00"),
        ("one thousand five hundred rupees gold", "1500.00"),
        ("one thousand and fifty rupees gold", "1050.00"),
        ("a hundred rupees gold", "100.00"),
        ("do sau pachas ka sona", "250.00"),
        ("buy gold for do sau pachas", "250.00"),
        ("do hazaar paanch sau ka gold le lo", "2500.00"),
        ("2 hazaar pachas ka gold le lo", "2050.00"),
        ("pachas rupaye ka sona", "50.00"),
        ("ikyavan rupaye ka sona", "51.00"),
        ("buy gold for ikkis hazaar", "21000.00"),
        ("sawa sau nahi, sau rupaye ka gold", None),
        ("पाँच सौ का गोल्ड ले लो", "500.00"),
        ("पांच सौ का गोल्ड ले लो", "500.00"),
        ("दो हज़ार पांच सौ का सोना दे दो", "2500.00"),
        ("पच्चीस रुपये का सोना", "25.00"),
    ],
)
def test_number_words(client, message, amount):
    body = say(client, message)
    if amount is None:
        assert body["action"] != "quote_created"
        nothing_moved(client)
    else:
        assert (body["action"], body["data"].get("amount_inr")) == (
            "quote_created",
            amount,
        )
        assert ledger(client)["transactions"] == []


@pytest.mark.parametrize(
    "message, amount, frequency",
    [
        ("har mahine 500 ka sona", "500.00", "monthly"),
        ("every week 300 gold", "300.00", "weekly"),
        ("daily 50 ka gold", "50.00", "daily"),
        ("हर महीने 500 रुपये का सोना", "500.00", "monthly"),
        ("500 rs gold every month", "500.00", "monthly"),
        ("gold worth 200 every monday", "200.00", "weekly"),
        ("har mahine paanch sau ka sona", "500.00", "monthly"),
        ("रोज़ 50 का सोना", "50.00", "daily"),
        ("500 gold monthly on the 5th", "500.00", "monthly"),
    ],
)
def test_frequency_order_proposes_a_sip(client, message, amount, frequency):
    proposed(say(client, message), amount, frequency)
    assert plans(client) == []
    nothing_moved(client)


@pytest.mark.parametrize(
    "turns",
    [
        ["SIP", "500", "monthly"],
        ["SIP", "monthly", "500"],
        ["sip", "paanch sau", "har mahine"],
        ["SIP", "500 rupees", "per month"],
        ["SIP", "five hundred", "once a month"],
        ["एसआईपी", "पाँच सौ", "हर महीने"],
    ],
)
def test_sip_answers_are_remembered(client, turns):
    say(client, turns[0])
    say(client, turns[1])
    proposed(say(client, turns[2]), "500.00", "monthly")
    assert plans(client) == []


def test_bare_sip_with_a_plan_lists_it_and_can_add_another(client):
    say(client, "SIP of 500 monthly")
    say(client, "yes")
    assert "500.00" in say(client, "SIP")["reply"]
    say(client, "100")
    proposed(say(client, "daily"), "100.00", "daily")


def test_my_sip_with_none_still_says_so(client):
    body = say(client, "my SIP")
    assert body["intent"] == "SIP_STATUS"
    assert say(client, "500")["action"] == "none"


@pytest.mark.parametrize(
    "answer",
    ["buy", "buy it", "buy gold", "purchase", "le lo", "kharidna hai", "खरीदो", "ले लो"],
)
def test_buy_picks_the_one_time_purchase(client, answer):
    say(client, "I want to invest 5000")
    quoted(client, answer, "5000.00")


@pytest.mark.parametrize(
    "message",
    [
        "should I buy 500 gold?",
        "don't buy gold",
        "maybe buy 500 gold later",
        "buy silver for 500",
        "half a lakh ka gold",
        "500 rs gold?",
        "gold 500 tomorrow",
        "gold 500 nahi",
        "I had 500 rs of gold",
        "my friend wants 500 rs gold",
        "500 rs silver",
        "aadha hazaar ka gold",
        "sava sau ka sona",
        "gold 500 or 600",
        "999 gold",
        "every other week 300 gold",
        "क्या 500 का सोना लूं",
        "बाद में पाँच सौ का सोना लूंगा",
    ],
)
def test_no_quote_from_these(client, message):
    body = say(client, message)
    assert body["action"] not in ("quote_created", "sip_proposed"), body
