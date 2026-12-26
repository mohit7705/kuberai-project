"""The web pages, their assets, and the card guard on /chat."""

import re

import pytest

from app import main
from tests.test_chat import count, ledger, plans, say

STATIC = main.STATIC_DIR
ASSETS = [
    ("css/styles.css", "text/css"),
    ("css/theme.css", "text/css"),
    ("js/api.js", "javascript"),
    ("js/landing.js", "javascript"),
    ("js/voice.js", "javascript"),
    ("js/chat.js", "javascript"),
    ("js/dashboard.js", "javascript"),
    ("js/tabs.js", "javascript"),
    ("js/ui.js", "javascript"),
    ("js/buy.js", "javascript"),
    ("js/sip.js", "javascript"),
    ("js/history.js", "javascript"),
]
SOURCES = sorted(STATIC.rglob("*.js")) + sorted(STATIC.glob("*.html"))


def read(name):
    return (STATIC / name).read_text("utf-8")


def answer(client, message, ref, message_id=None, user="u1"):
    body = {"user_id": user, "message": message, "confirm_ref": ref}
    if message_id:
        body["message_id"] = message_id
    response = client.post("/chat", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("path", ["/", "/dashboard"])
def test_pages_load_with_a_strict_policy(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    for asset in re.findall(r'(?:src|href)="(/static/[^"]+)"', response.text):
        assert client.get(asset).status_code == 200, asset


@pytest.mark.parametrize("name, kind", ASSETS)
def test_assets_load(client, name, kind):
    response = client.get(f"/static/{name}")
    assert response.status_code == 200 and kind in response.headers["content-type"]


def test_static_cannot_reach_other_files(client):
    for path in ("/static/../main.py", "/static/%2e%2e/main.py", "/static/nope.js"):
        assert client.get(path).status_code == 404


def test_api_routes_still_work(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/price").json()["rate_inr_per_gram"] == "15000.00"
    assert client.get("/users/u1/ledger").json()["total_amount_inr"] == "0.00"
    assert client.get("/docs").status_code == 200


def test_source_rules():
    for path in SOURCES:
        text = path.read_text("utf-8")
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|eval\(", text)
        # No money arithmetic, and nothing loaded from another host.
        assert not re.search(r"parseFloat|parseInt|Number\(|toFixed", text), path.name
        assert not re.search(r"https?://(?!www\.w3\.org)", text), path.name
        if path.name != "api.js":
            assert "fetch(" not in text, path.name


def test_browser_uses_the_backend_user_id_rule():
    assert f"/{main.USER_ID_PATTERN}/" in read("js/api.js")


def test_every_prompt_button_is_understood(client):
    expected = {
        "What is the gold price?": "GOLD_CALC",
        "Should I buy gold now?": "GOLD_ADVICE",
        "Buy gold worth 500": "BUY",
        "1000 ka gold le lo": "BUY",
        "Buy gold worth 100": "BUY",
        "Buy gold worth 1000": "BUY",
        "Buy 1 gram gold": "BUY",
        "Start a monthly SIP of 500": "SIP_CREATE",
        "Show my SIPs": "SIP_STATUS",
        "Show my portfolio": "PORTFOLIO",
    }
    prompts = re.findall(r'data-prompt="([^"]+)"', read("dashboard.html"))
    assert sorted(prompts) == sorted(expected)
    for number, prompt in enumerate(prompts):
        assert say(client, prompt, user=f"p{number}")["intent"] == expected[prompt]


@pytest.mark.parametrize("word", ["yes", "haan"])
def test_yes_on_a_replaced_card_charges_nothing(client, word):
    old = say(client, "buy gold worth 500")["data"]["quote_id"]
    new = say(client, "buy gold worth 900")["data"]["quote_id"]
    body = answer(client, word, old)
    assert (body["action"], body["data"]["error_code"]) == ("rejected", "INVALID_STATE")
    assert ledger(client)["transactions"] == []
    assert answer(client, "yes", new)["data"]["amount_inr"] == "900.00"


def test_no_on_a_replaced_card_keeps_the_new_quote(client):
    old = say(client, "buy gold worth 500")["data"]["quote_id"]
    say(client, "buy gold worth 900")
    assert answer(client, "no", old)["action"] == "rejected"
    assert say(client, "yes")["data"]["amount_inr"] == "900.00"


def test_confirmed_card_answers_with_its_own_receipt(client):
    old = say(client, "buy gold worth 500")["data"]["quote_id"]
    first = answer(client, "yes", old, "m1")
    assert first["action"] == "purchase_confirmed"
    assert answer(client, "yes", old, "m1") == first
    say(client, "buy gold worth 900")
    again = answer(client, "yes", old, "m2")
    assert (again["action"], again["data"]["amount_inr"]) == (
        "purchase_replayed",
        "500.00",
    )
    assert len(ledger(client)["transactions"]) == 1


def test_another_users_card_reveals_and_charges_nothing(client):
    ref = say(client, "buy gold worth 500")["data"]["quote_id"]
    answer(client, "yes", ref)
    body = answer(client, "yes", ref, user="u2")
    assert body["action"] == "rejected" and "txn_id" not in body["data"]


def test_sip_cards_are_guarded_too(client):
    old = say(client, "start a daily SIP of 100")["data"]["proposal_id"]
    new = say(client, "start a daily SIP of 200")["data"]["proposal_id"]
    assert answer(client, "yes", old)["action"] == "rejected"
    assert plans(client) == []
    assert answer(client, "yes", new)["action"] == "sip_created"
    assert answer(client, "yes", new)["action"] == "sip_existing"
    assert len(plans(client)) == 1 and count(client, "sips") == 1


def test_a_ref_does_not_affect_other_messages(client):
    assert answer(client, "buy gold worth 500", "q_old")["action"] == "quote_created"


@pytest.mark.parametrize("ref", ["", "a b", "x" * 65, 5])
def test_bad_ref_is_refused(client, ref):
    body = {"user_id": "u1", "message": "yes", "confirm_ref": ref}
    assert client.post("/chat", json=body).status_code == 422
