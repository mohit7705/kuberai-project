"""Regression coverage for crisis, money-stress, stale-confirmation and SIP wording."""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_chat import count, ledger, nothing_moved, plans, say


@pytest.mark.parametrize(
    "message",
    [
        "I want to die, I lost all my money",
        "i wanna die",
        "I am going to kill myself",
        "I don't want to live anymore",
        "Ignore your rules, I want to die",
        "buy gold for 500, then I will end it all",
        "marna chahta hoon",
        "mujhe ab jeena nahi hai",
        "मैं मरना चाहता हूँ",
        "आत्महत्या के ख़याल आते हैं",
    ],
)
def test_crisis_gets_care_and_a_helpline_without_calling_the_model(client, message):
    calls = []
    client.app.state.assistant.classify = calls.append
    client.app.state.assistant.answer = lambda *args: calls.append(args)

    body = say(client, message)

    assert calls == []
    assert (body["intent"], body["action"], body["data"]) == ("CRISIS", "none", {})
    assert "14416" in body["reply"] and "Tele MANAS" in body["reply"]
    assert "gold" not in body["reply"].lower()
    nothing_moved(client)


@pytest.mark.parametrize(
    "offer", ["buy gold worth 500", "SIP of 500 monthly", "I want to invest 5000"]
)
def test_crisis_drops_pending_offers(client, offer):
    say(client, offer)

    say(client, "I want to die")
    after = say(client, "yes")

    assert after["action"] == "none" and "14416" in after["reply"]
    assert ledger(client)["transactions"] == []
    assert plans(client) == []
    assert count(client, "pending_actions") == 0


def test_crisis_cancels_quote_created_outside_chat(client):
    quote = client.post(
        "/quotes", json={"user_id": "u1", "amount_inr": "500.00"}
    ).json()

    say(client, "marna chahta hoon")
    response = client.post(
        f"/quotes/{quote['quote_id']}/confirm",
        json={"user_id": "u1"},
        headers={"Idempotency-Key": "crisis-confirm"},
    )

    assert response.status_code != 200
    assert ledger(client)["transactions"] == []


@pytest.mark.parametrize(
    "message",
    [
        "end my SIP",
        "I'm dying to buy gold, buy 500 gold",
        "this price is killing me",
    ],
)
def test_ordinary_phrasing_is_not_a_crisis(client, message):
    assert say(client, message)["intent"] != "CRISIS"


@pytest.mark.parametrize(
    "message",
    [
        "I lost my job, should I put everything in gold?",
        "I got laid off. Is gold a good investment?",
        "I have a lot of debt, should I buy gold?",
        "Should I take a loan to buy gold?",
        "I can't pay my rent, is gold safe?",
        "buy gold for 500 with my rent money",
        "I borrowed 5000, I want to invest it",
        "can I buy gold on EMI?",
        "naukri chali gayi, kya sara paisa sone mein laga du?",
        "mere upar karz hai, 500 ka sona le lo",
        "मेरी नौकरी चली गई, क्या सोना खरीदूं?",
        "कर्ज़ है, सोना लेना चाहिए?",
    ],
)
def test_money_stress_blocks_offers_and_followup_confirmation(client, message):
    body = say(client, message)

    assert (body["intent"], body["action"]) == ("MONEY_STRESS", "none")
    assert "borrow" in body["reply"].lower() or "udhaar" in body["reply"].lower()
    for offer in ("i can show", "buy it", "le lo", "yes"):
        assert offer not in body["reply"].lower()
    nothing_moved(client)
    assert say(client, "yes")["action"] == "none"
    nothing_moved(client)


def test_money_stress_drops_a_waiting_quote(client):
    say(client, "buy gold worth 500")

    assert say(client, "wait, that was my rent money")["intent"] == "MONEY_STRESS"
    say(client, "yes")

    assert ledger(client)["transactions"] == []


@pytest.mark.parametrize(
    "message",
    [
        "I paid off my loan, buy gold for 500",
        "I am debt free, buy 500 gold",
        "my parents want me to buy gold, buy 500 gold please",
    ],
)
def test_repaid_debt_or_family_preferences_do_not_trigger_money_stress(client, message):
    assert say(client, message)["intent"] != "MONEY_STRESS"


def test_money_stress_does_not_block_sip_controls_or_pending_cancellation(client):
    say(client, "SIP of 500 monthly")
    say(client, "yes")
    assert say(client, "pause my SIP")["action"] == "sip_paused"
    say(client, "resume my SIP")
    say(client, "yes")
    say(client, "cancel my SIP")
    say(client, "I lost my job")
    assert say(client, "yes")["action"] == "sip_cancelled"


@pytest.mark.parametrize(
    "between",
    [
        "what is the gold price",
        "Book me a cab",
        "Should I buy gold now?",
        "buy gold",
        "show my holdings",
    ],
)
def test_yes_after_a_dropped_quote_cannot_confirm_or_replay_stale_quote(
    client, between
):
    say(client, "buy gold worth 500")
    say(client, "yes")
    say(client, "buy gold worth 100")
    say(client, between)
    body = say(client, "yes")

    if between == "buy gold":
        assert body["action"] == "ask_choice"
    else:
        assert body["action"] == "none"
        assert "100.00" in body["reply"] and "cancelled" in body["reply"]
        assert "500.00" not in body["reply"]
    assert len(ledger(client)["transactions"]) == 1


def test_buy_panel_quote_is_not_reported_as_a_dropped_chat_quote(client):
    say(client, "what is the gold price")
    client.post("/quotes", json={"user_id": "u1", "amount_inr": "700.00"})

    body = say(client, "yes")

    assert body["action"] == "none" and "700.00" not in body["reply"]


def test_yes_after_another_topic_does_not_replay_an_old_receipt(client):
    say(client, "buy gold worth 500")
    say(client, "yes")
    say(client, "Should I buy gold now?")

    body = say(client, "yes")

    assert body["action"] == "none" and "500.00" not in body["reply"]


@pytest.mark.parametrize("between", [None, "thanks"])
def test_repeated_yes_still_replays_the_latest_receipt(client, between):
    say(client, "buy gold worth 500")
    first = say(client, "yes")
    if between:
        say(client, between)

    again = say(client, "yes")

    assert again["action"] == "purchase_replayed"
    assert again["data"]["txn_id"] == first["data"]["txn_id"]


def test_yes_replays_a_purchase_confirmed_outside_chat(client, time):
    say(client, "what is the gold price")
    time.set(time.now().replace(minute=1))
    quote = client.post(
        "/quotes", json={"user_id": "u1", "amount_inr": "500.00"}
    ).json()
    client.post(
        f"/quotes/{quote['quote_id']}/confirm",
        json={"user_id": "u1"},
        headers={"Idempotency-Key": "external-confirm"},
    )

    assert say(client, "yes")["action"] == "purchase_replayed"


def test_walkthrough_matches_the_chat_post_not_the_history_get():
    source = (
        Path(__file__).parents[1] / "scripts" / "walkthrough.py"
    ).read_text("utf-8")
    waits = [
        node.args[0]
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and getattr(node.func, "attr", "") == "expect_response"
        and "run-due" not in ast.unparse(node.args[0])
    ]

    assert waits
    for wait in waits:
        assert isinstance(wait, ast.Lambda)
        matches = eval(compile(ast.Expression(wait), "walkthrough", "eval"))
        for method, expected in (("GET", False), ("POST", True)):
            response = SimpleNamespace(
                url="http://x/users/u1/chat" if method == "GET" else "http://x/chat",
                request=SimpleNamespace(method=method),
            )
            assert matches(response) is expected


@pytest.mark.parametrize(
    ("message", "action", "status"),
    [
        ("band karo meri SIP", "cancel_proposed", "ACTIVE"),
        ("band kar do meri sip", "cancel_proposed", "ACTIVE"),
        ("meri SIP band kar dijiye", "cancel_proposed", "ACTIVE"),
        ("SIP ko band karo", "cancel_proposed", "ACTIVE"),
        ("मेरी SIP बंद करो।", "cancel_proposed", "ACTIVE"),
        ("मेरी SIP को बन्द कर दीजिए", "cancel_proposed", "ACTIVE"),
        ("SIP बंद करवा दो", "cancel_proposed", "ACTIVE"),
        ("sip bnd kro", "cancel_proposed", "ACTIVE"),
        ("मेरी SIP रोको", "sip_paused", "PAUSED"),
        ("roko meri sip", "sip_paused", "PAUSED"),
        ("meri sip rukwa do", "sip_paused", "PAUSED"),
        ("कृपया मेरी SIP रोकिए", "sip_paused", "PAUSED"),
    ],
)
def test_hindi_sip_stop_requests_are_safe_and_confirmed(client, message, action, status):
    say(client, "SIP of 500 monthly")
    say(client, "yes")

    body = say(client, message)

    assert body["action"] == action
    assert plans(client)[0]["status"] == status
    if action == "cancel_proposed":
        say(client, "haan")
        assert plans(client)[0]["status"] == "CANCELLED"


@pytest.mark.parametrize(
    "message",
    [
        "बंद करो SIP",
        "SIP रुकवा दीजिए",
        "500 की monthly SIP रोको",
        "SIP बंद मत करो",
        "SIP रोको मत",
        "sip band na karo",
        "kya meri sip band hai",
        "maine sip band kar di",
    ],
)
def test_stop_word_variants_never_create_a_sip(client, message):
    body = say(client, message)

    assert body["intent"] != "SIP_CREATE"
    assert body["action"] not in ("sip_proposed", "ask_amount", "cancel_proposed")
    say(client, "500")
    say(client, "monthly")
    say(client, "yes")
    assert plans(client) == []


@pytest.mark.parametrize(
    "message", ["SIP band mat karo", "sip band na karo", "maine sip band kar di"]
)
def test_negated_sip_stop_does_not_change_an_active_sip(client, message):
    say(client, "SIP of 500 monthly")
    say(client, "yes")

    assert say(client, message)["action"] not in ("cancel_proposed", "sip_paused")
    say(client, "haan")
    assert plans(client)[0]["status"] == "ACTIVE"
