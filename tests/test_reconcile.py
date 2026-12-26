from pathlib import Path
from scripts.reconcile import inspect_events, read, main
from tests.test_chat import make_sip, say

SAMPLE = Path(__file__).resolve().parents[1] / "scripts" / "anomalies.jsonl"


def test_three_distinct_anomalies():
    assert [(x["type"], x["line"]) for x in inspect_events(read(SAMPLE))] == [
        ("duplicate", 3),
        ("double_charge", 4),
        ("missing_confirmation", 6),
    ]
    assert main([str(SAMPLE)]) == 1


def test_replay_not_a_duplicate(client):
    say(client, "buy gold for 10")
    say(client, "yes")
    say(client, "yes")
    make_sip(client)
    client.post("/sips/run-due")
    client.post("/sips/run-due")
    events = list(read(client.app.state.settings.log_path))
    assert len([x for x in events if x["event"] == "charge"]) == 2
    assert not inspect_events(reversed(events))


def test_compare_scoped_records():
    a, b, *_ = list(read(SAMPLE))
    results = inspect_events(
        [a, dict(b, amount_inr="499.99"), dict(b, user_id="other"), None]
    )
    assert [x["type"] for x in results] == [
        "confirmation_mismatch",
        "missing_charge",
        "invalid_record",
    ]
