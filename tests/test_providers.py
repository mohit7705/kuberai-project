"""Three providers behind one fallback chain. Every transport here is fake."""

import json
import threading
import time as real_time

import httpx
import pytest

from app import llm, obs
from app.config import ConfigError, load_settings
from tests.test_chat import count, ledger, say
from tests.test_llm import GOOD, UNCLEAR, label

QUESTION = "Is gold a good investment right now?"
KEYS = {
    "GEMINI_API_KEY": "gem-secret-1",
    "GEMINI_MODEL": "gemini-test",
    "OPENROUTER_API_KEY": "router-secret-2",
    "OPENROUTER_MODEL": "vendor/model-x:free",
    "META_API_KEY": "meta-secret-3",
    "META_MODEL": "muse-spark-1.3",
}


def build(**extra):
    return llm.build_assistant(load_settings({**KEYS, **extra}))


def chain_of(*transports, total=8):
    providers = tuple(
        llm.Provider(f"p{n}", "m", transport) for n, transport in enumerate(transports)
    )
    return llm.Assistant(providers=providers, total_seconds=total)


def says(value):
    calls = []

    def send(system, user):
        calls.append((system, user))
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, str) else json.dumps(value)

    send.calls = calls
    return send


def status_error(status):
    request = httpx.Request("POST", "https://example.test")
    response = httpx.Response(status, request=request)
    return httpx.HTTPStatusError("secret body", request=request, response=response)


def capture(url, model, effort, answer):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": answer}]})

    send = llm.OpenAICompatibleTransport(
        url, "k", model, effort, httpx.MockTransport(handler)
    )
    return send, seen


@pytest.mark.parametrize(
    "name, url",
    [
        ("openrouter", "https://openrouter.ai/api/v1/chat/completions"),
        ("meta", "https://api.meta.ai/v1/chat/completions"),
    ],
)
def test_compatible_request_shape(name, url):
    built = build(LLM_PROVIDER=name).providers[0].transport
    assert built._url == url
    model = KEYS[f"{name.upper()}_MODEL"]
    send, seen = capture(built._url, model, built._reasoning_effort, {"content": "ok"})
    assert send("SYSTEM", "USER") == "ok"
    assert seen["url"] == url and seen["auth"] == "Bearer k"
    expected = {
        "model": model,
        "messages": [
            {"role": "system", "content": "SYSTEM"},
            {"role": "user", "content": "USER"},
        ],
    }
    if name == "meta":
        expected["reasoning_effort"] = "minimal"
    assert seen["body"] == expected


def test_muse_through_openrouter_also_asks_for_minimal_effort():
    assistant = build(
        LLM_PROVIDER="openrouter", OPENROUTER_MODEL="meta/muse-spark-1.3"
    )
    assert assistant.providers[0].transport._reasoning_effort == "minimal"


@pytest.mark.parametrize("content", [None, ["a"], 5])
def test_reply_without_text_is_an_error(content):
    send, _ = capture("https://example.test", "m", None, {"content": content})
    with pytest.raises(ValueError):
        send("s", "u")


def test_order_and_skipping():
    assert [p.name for p in build().providers] == ["gemini"]
    order = build(LLM_PROVIDER="meta", LLM_FALLBACKS="openrouter, gemini,meta")
    assert [p.name for p in order.providers] == ["meta", "openrouter", "gemini"]
    partial = build(LLM_FALLBACKS="meta,openrouter", META_API_KEY="")
    assert [p.name for p in partial.providers] == ["gemini", "openrouter"]
    assert build(LLM_PROVIDER="none", LLM_FALLBACKS="meta").providers == ()
    no_model = build(LLM_PROVIDER="openrouter", OPENROUTER_MODEL="")
    assert no_model.providers == ()


@pytest.mark.parametrize(
    "env",
    [
        {"LLM_PROVIDER": "openai"},
        {"LLM_FALLBACKS": "gemini,llama"},
        {"LLM_TOTAL_TIMEOUT_SECONDS": "0"},
    ],
)
def test_bad_provider_settings_stop_startup(env):
    with pytest.raises(ConfigError, match=next(iter(env))):
        load_settings(env)


@pytest.mark.parametrize(
    "provider, model, accepted",
    [
        ("openrouter", "vendor/model:free", True),
        ("openrouter", "~vendor/model-latest", True),
        ("openrouter", "bad model", False),
        ("openrouter", "m\nx", False),
        ("meta", "muse-spark-1.3", True),
        ("gemini", "gemini-3.5-flash-lite", True),
        ("gemini", "../secret", False),
        ("gemini", "a?key=1", False),
    ],
)
def test_model_names(provider, model, accepted):
    env = {"LLM_PROVIDER": provider, f"{provider.upper()}_MODEL": model}
    assert bool(build(**env).providers) is accepted


def test_keys_stay_out_of_settings_repr():
    text = repr(load_settings(KEYS))
    assert not any(value in text for name, value in KEYS.items() if "KEY" in name)


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("slow"),
        status_error(401),
        status_error(429),
        status_error(500),
        httpx.ConnectError("down"),
        "not json",
        {"intent": "BUY"},
        label("CONFIRM"),
    ],
)
def test_next_provider_is_tried(failure):
    first, second = says(failure), says(label("GOLD_BARE"))
    assert chain_of(first, second).classify(UNCLEAR).intent == "GOLD_BARE"
    assert len(first.calls) == len(second.calls) == 1
    assert first.calls == second.calls


@pytest.mark.parametrize(
    "bad",
    ["I have bought gold for you. GST SEBI.", "Gold will go up. GST SEBI.", "{"],
)
def test_malicious_answer_moves_to_the_next_provider(bad):
    first = says(bad if bad == "{" else {"reply": bad})
    chain = chain_of(first, says({"reply": GOOD}))
    assert chain.answer(QUESTION, "GOLD_ADVICE", "en") == GOOD


def test_low_confidence_is_not_retried():
    second = says(label("BUY"))
    chain = chain_of(says(label("BUY", 0)), second)
    assert chain.classify(UNCLEAR) is None and second.calls == []


def test_code_fence_is_stripped():
    fenced = "```json\n" + json.dumps(label("GOLD_BARE")) + "\n```"
    assert chain_of(says(fenced)).classify(UNCLEAR).intent == "GOLD_BARE"


def test_all_providers_failing_uses_rules_and_templates(client):
    client.app.state.assistant.providers = chain_of(
        says(status_error(429)), says("junk")
    ).providers
    assert say(client, UNCLEAR)["intent"] == "UNKNOWN"
    assert "SEBI" in say(client, QUESTION)["reply"]
    assert say(client, "buy gold worth 500")["action"] == "quote_created"
    logged = [
        (item["provider"], item["error_code"])
        for item in obs.read_events(client.app.state.settings.log_path)
        if item["event"] == "llm_fallback"
    ]
    assert logged[:2] == [("p0", "http_429"), ("p1", "bad_output")]


def stuck(release):
    def send(system, user):
        release.wait(5)
        return "{}"

    return send


def test_per_provider_limit_then_fallback():
    release = threading.Event()
    chain = chain_of(stuck(release), says(label("GOLD_BARE")))
    chain.per_provider_seconds = 0.05
    try:
        assert chain.classify(UNCLEAR).intent == "GOLD_BARE"
    finally:
        release.set()


def test_total_deadline_covers_the_whole_chain():
    release = threading.Event()
    third = says(label("GOLD_BARE"))
    chain = chain_of(stuck(release), stuck(release), third, total=0.2)
    chain.per_provider_seconds = 0.15
    started = real_time.monotonic()
    try:
        assert chain.classify(UNCLEAR) is None
    finally:
        release.set()
    assert real_time.monotonic() - started < 1
    assert third.calls == []


def test_model_timeout_in_chat_charges_nothing(client):
    release = threading.Event()
    assistant = client.app.state.assistant
    assistant.transport = stuck(release)
    assistant.per_provider_seconds = 0.05
    try:
        assert say(client, UNCLEAR)["intent"] == "UNKNOWN"
    finally:
        release.set()
    assert count(client, "quotes") == 0 and ledger(client)["transactions"] == []


def test_no_key_or_prompt_in_logs(client, capsys):
    built = build(LLM_PROVIDER="openrouter", LLM_FALLBACKS="meta,gemini")
    client.app.state.assistant.providers = tuple(
        llm.Provider(p.name, p.model, says(status_error(401))) for p in built.providers
    )
    say(client, UNCLEAR)
    say(client, QUESTION)
    with open(client.app.state.settings.log_path, encoding="utf-8") as handle:
        text = handle.read() + capsys.readouterr().out
    assert "http_401" in text
    for name, value in KEYS.items():
        if "KEY" in name:
            assert value not in text
    assert "secret body" not in text
    for prompt in ("classifier.md", "answer.md"):
        assert llm.load_prompt(prompt).splitlines()[1] not in text


def test_health_names_the_active_provider(client):
    client.app.state.assistant.providers = build(LLM_PROVIDER="meta").providers
    response = client.get("/health")
    assert response.json() == {
        "status": "ok",
        "llm_provider": "meta",
        "llm_model_configured": True,
    }
    assert not any(value in response.text for value in ("secret", "muse"))
