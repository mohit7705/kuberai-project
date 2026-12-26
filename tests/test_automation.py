import json
import time as wall
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient

from app import obs
from app.main import app
from scripts.trace_user import trace
from tests.test_chat import ledger, make_sip, plans, say


def test_startup_and_timer(monkeypatch, tmp_path, time):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "job.db"))
    with TestClient(app) as client:
        make_sip(client)
    monkeypatch.setenv("SIP_POLL_SECONDS", "1")
    with TestClient(app) as client:
        assert ledger(client)["total_amount_inr"] == "100.00"
        make_sip(client, "SIP of 200 daily")
        deadline = wall.monotonic() + 6
        while wall.monotonic() < deadline and len(ledger(client)["transactions"]) < 2:
            wall.sleep(0.05)
        assert ledger(client)["total_amount_inr"] == "300.00"
    assert not app.state.scheduler.thread.is_alive()
    with TestClient(app) as client:
        assert ledger(client)["total_amount_inr"] == "300.00"


def test_scheduler_outage_race(client):
    make_sip(client)
    state = client.app.state
    state.prices.failure = True
    state.scheduler.tick()
    assert plans(client)[0]["instalments"][0]["status"] == "PENDING_PRICE"
    state.prices.failure = False
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: state.scheduler.tick(), range(4)))
    assert ledger(client)["total_amount_inr"] == "100.00"
    assert not state.scheduler.tick()


def test_history_is_scoped_and_restores_only_current_cards(client, time):
    a = say(client, "hello", message_id="1")
    say(client, "hello", message_id="1")
    say(client, "hello", user="other")
    b = say(client, "Buy ₹10 gold")
    end = client.get("/users/u1/chat?limit=1").json()
    assert end["pending_ref"] == b["data"]["quote_id"]
    start = client.get("/users/u1/chat", params={"before": end["before"]}).json()
    assert [x["response"] for x in start["turns"]] == [a]
    assert start["before"] is None
    assert client.get("/users/other/chat").json()["pending_ref"] is None
    say(client, "yes")
    assert client.get("/users/u1/chat").json()["pending_ref"] is None


def test_log_reconstructs_turns_across_rotation(client, monkeypatch):
    monkeypatch.setattr(obs, "ROTATE_BYTES", 1500)
    replies = [say(client, x) for x in ("Is gold safe?", "SIP of Rs 100 daily", "yes")]
    for d in ("2026-12-25", "2026-12-26", "2026-12-27"):
        client.post("/sips/run-due?as_of=" + d)
    replies.append(say(client, "pause my SIP"))
    result = trace(client.app.state.settings.log_path, "u1")
    assert [
        x["response"] for x in result["events"] if x["event"] == "assistant_response"
    ] == replies
    assert len(result["txn_ids"]) == 3
    assert result["total_amount_inr"] == "300.00"


def test_chat_recovery(client):
    previous = say(client, "Is gold safe?")
    path = client.app.state.settings.log_path
    with open(path, "w") as f:
        f.write(json.dumps({"event": "partial"}) + "\n")
    with TestClient(app):
        pass
    with TestClient(app):
        pass
    assert [
        x["response"] for x in obs.read_events(path) if x["event"] == "turn_recovered"
    ] == [previous]


def test_wrong_year(client):
    assert "incometax.gov.in" in say(client, "ITR deadline AY 2024-25?")["reply"]
