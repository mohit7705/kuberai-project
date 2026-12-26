import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, llm
from app.main import app
from tests.test_chat import say
from tests.test_question_fixes import pending_quote, status


@pytest.mark.parametrize("provider", ["Gemini", "OpenRouter", "Meta"])
def test_env_selects_only_one_transport(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "provider.db"))
    name = provider.lower()
    config._ENV_FILE.write_text(
        f"LLM_PROVIDER={provider}\n"
        + "".join(
            f"{part.upper()}_MODEL={part}-test\n"
            f"{part.upper()}_API_KEY={part}-key\n"
            for part in ("gemini", "openrouter", "meta")
        )
    )
    wording = (
        "Gold prices can fall. Check GST, the spread and the lack of SEBI regulation."
    )
    output = json.dumps({"reply": wording})
    requests = []

    def respond(request):
        requests.append(request)
        if name == "gemini":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": output}]}}
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": output}}]},
        )

    with TestClient(app) as client:
        (selected,) = app.state.assistant.providers
        assert (selected.name, selected.model) == (name, f"{name}-test")
        selected.transport._transport = httpx.MockTransport(respond)
        assert say(client, "Should I buy gold now?")["reply"] == wording
    (request,) = requests
    if name == "gemini":
        assert "gemini-test:generateContent" in request.url.path
        assert request.headers["x-goog-api-key"] == "gemini-key"
    else:
        assert str(request.url) == (
            llm.OPENROUTER_URL if name == "openrouter" else llm.META_URL
        )
        assert json.loads(request.content)["model"] == f"{name}-test"
        assert request.headers["authorization"] == f"Bearer {name}-key"
    events = [
        json.loads(line)
        for line in (tmp_path / "app.jsonl").read_text().splitlines()
    ]
    event = next(item for item in events if item["event"] == "assistant_response")
    assert event["answer_provider"] == name
    assert event["answer_source"] == "model"
    assert event["intent_source"] == "rules"


def test_review_and_dates(client):
    quote = pending_quote(client)
    say(client, "what's the gold price?")
    assert status(client, quote) == "CANCELLED"
    for index, (schedule, start) in enumerate(
        [
            ("weekly starting tomorrow", "2026-12-26"),
            ("from the 31st every month", "2026-12-31"),
        ]
    ):
        user = f"goal{index}"
        say(client, f"I want to invest 500 {schedule}", user)
        proposal = say(client, "gold", user)
        assert proposal["action"] == "sip_proposed"
        assert proposal["data"]["first_due_date"] == start
        if index:
            assert proposal["data"]["day_of_month"] == 31
    assert (
        say(
            client,
            "SIP of 500 on the last business day every month",
        )["action"]
        != "sip_proposed"
    )


def test_advice_follow_up(client):
    say(client, "Is gold better than a fixed deposit?")
    answer = say(client, "3 months")
    assert answer["intent"] == "GOLD_VS_FD"
    assert "3 months" in answer["reply"]
    assert "FD" in answer["reply"]
    for goal in ("wedding", "retirement"):
        assert goal in say(client, f"Should I buy gold for my {goal}?")["reply"]
    for text in ("How pure is gold?", "How do you store digital gold?"):
        assert say(client, text)["intent"] == "GOLD_INFO"


def test_denial_does_not_hide_a_promise():
    denial = "There is no guaranteed return. Gold can fall. Check GST and SEBI status."
    assert llm.answer_problem(denial, "GOLD_ADVICE") is None
    assert llm.answer_problem(
        denial + " I guarantee profits.",
        "GOLD_ADVICE",
    )
