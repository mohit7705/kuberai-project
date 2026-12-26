from decimal import Decimal
import pytest
from tests.test_chat import say, nothing_moved
from tests.test_llm import use, Fake, UNCLEAR


@pytest.mark.parametrize(
    "text",
    [
        "save ₹1000 in 3 months",
        "savings goal of 1000 over 3 months",
        "3 mahine mein 1000 ki bachat",
    ],
)
def test_goal_splits_every_paisa(client, text):
    response = say(client, text)
    assert response["intent"] == "SAVINGS_PLAN"
    parts = response["data"]["parts"]
    assert sum(x["months"] * Decimal(x["amount_inr"]) for x in parts) == Decimal(
        "1000.00"
    )
    assert sum(x["months"] for x in parts) == 3
    say(client, "yes")
    nothing_moved(client)


@pytest.mark.parametrize(
    "text",
    [
        "save $500 in 3 months",
        "save 500 in 0 months",
        "budget",
        "save 100 or 200 in 3 months",
    ],
)
def test_bad_goal(client, text):
    assert say(client, text)["data"] == {}
    nothing_moved(client)


@pytest.mark.parametrize(
    "payload",
    [
        '{"intent":"GOLD_BARE","intent":"BUY","language":"en","confidence":1}',
        '{"intent":"BUY","language":"en","confidence":NaN}',
    ],
)
def test_bad_labels(client, payload):
    use(client, Fake(classify=payload))
    assert say(client, UNCLEAR)["intent"] == "UNKNOWN"
    nothing_moved(client)


def test_irrelevant_answer_rejected(client):
    use(client, Fake(answer={"reply": "Buses GST SEBI."}))
    assert "It depends" in say(client, "Is gold safe?")["reply"]
