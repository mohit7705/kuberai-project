from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime

import pytest

from app import clock, schedule, sips

TODAY = "2026-12-25"


def create(client, key="k1", user="u1", **body):
    payload = {"user_id": user, "amount_inr": "500.00", "frequency": "monthly"}
    return client.post(
        "/sips", json={**payload, **body}, headers={"Idempotency-Key": key}
    )


def act(client, sip_id, action, user="u1"):
    return client.post(f"/sips/{sip_id}/{action}", json={"user_id": user})


def run(client, as_of=None):
    return client.post("/sips/run-due", params={"as_of": as_of} if as_of else {})


def statuses(client, as_of=None):
    return [item["status"] for item in run(client, as_of).json()["results"]]


def history(client, user="u1", index=0):
    items = client.get(f"/users/{user}/sips").json()["sips"][index]["instalments"]
    return [(item["due_date"], item["status"]) for item in items]


def charges(client, user="u1"):
    return len(client.get(f"/users/{user}/ledger").json()["transactions"])


def code(response):
    return response.json()["error"]["code"]


def walk(frequency, anchor, start, count):
    days = [schedule.first_due(frequency, anchor, start)]
    while len(days) < count:
        days.append(schedule.next_due(frequency, anchor, days[-1]))
    return [day.isoformat() for day in days]


def test_month_end_sequence():
    assert walk("monthly", 31, date(2026, 12, 25), 5) == [
        "2026-12-31",
        "2027-01-31",
        "2027-02-28",
        "2027-03-31",
        "2027-04-30",
    ]


def test_leap_year():
    assert walk("monthly", 31, date(2028, 1, 1), 3) == [
        "2028-01-31",
        "2028-02-29",
        "2028-03-31",
    ]
    assert walk("monthly", 29, date(2028, 2, 1), 2) == [
        "2028-02-29",
        "2028-03-29",
    ]


def test_daily_and_weekly_dates():
    assert walk("daily", 0, date(2026, 12, 30), 3) == [
        "2026-12-30",
        "2026-12-31",
        "2027-01-01",
    ]
    assert walk("weekly", 4, date(2026, 12, 25), 3) == [
        "2026-12-25",
        "2027-01-01",
        "2027-01-08",
    ]
    assert walk("weekly", 0, date(2026, 12, 25), 1) == ["2026-12-28"]


def test_monthly_day_already_gone_starts_next_month():
    assert walk("monthly", 5, date(2026, 12, 25), 2) == [
        "2027-01-05",
        "2027-02-05",
    ]


def test_create_defaults_to_today_and_charges_nothing(client):
    body = create(client).json()
    assert (body["start_date"], body["next_due_date"], body["anchor_day"]) == (
        TODAY,
        TODAY,
        25,
    )
    assert (body["status"], body["created"], body["amount_inr"]) == (
        "ACTIVE",
        True,
        "500.00",
    )
    assert charges(client) == 0


@pytest.mark.parametrize(
    "body, expected",
    [
        ({"start_date": "2026-12-24"}, "START_DATE_IN_PAST"),
        ({"start_date": "25-12-2026"}, "INVALID_REQUEST"),
        ({"start_date": "2027-02-30"}, "INVALID_REQUEST"),
        ({"start_date": "9999-12-31"}, "INVALID_REQUEST"),
        ({"amount_inr": "-500"}, "INVALID_AMOUNT"),
        ({"amount_inr": "0.50"}, "BELOW_MINIMUM"),
        ({"amount_inr": "100000000000"}, "ABOVE_MAXIMUM"),
        ({"amount_inr": 500}, "INVALID_AMOUNT"),
        ({"frequency": "yearly"}, "INVALID_REQUEST"),
        ({"day_of_month": 32}, "INVALID_REQUEST"),
        ({"day_of_month": 0}, "INVALID_REQUEST"),
        ({"frequency": "daily", "day_of_month": 5}, "INVALID_REQUEST"),
    ],
)
def test_bad_sip_requests(client, body, expected):
    response = create(client, **body)
    assert (response.status_code, code(response)) == (422, expected)
    assert client.get("/users/u1/sips").json()["sips"] == []


def test_same_sip_twice_gives_one(client):
    first = create(client, "k1").json()
    other_key = create(client, "k2").json()
    same_key = create(client, "k1").json()
    assert other_key["sip_id"] == same_key["sip_id"] == first["sip_id"]
    assert (other_key["created"], same_key["replay"]) == (False, True)
    assert len(client.get("/users/u1/sips").json()["sips"]) == 1


def test_key_reused_for_a_different_sip_conflicts(client):
    create(client, "k1")
    response = create(client, "k1", amount_inr="600")
    assert (response.status_code, code(response)) == (409, "IDEMPOTENCY_CONFLICT")


def test_replay_still_works_on_a_later_day(client, time):
    first = create(client, start_date=TODAY).json()
    time.set(datetime(2027, 1, 2, tzinfo=clock.IST))
    assert create(client, start_date=TODAY).json()["sip_id"] == first["sip_id"]


def test_concurrent_creation_gives_one_sip(client):
    with ThreadPoolExecutor(max_workers=10) as pool:
        replies = list(pool.map(lambda n: create(client, f"k{n}"), range(10)))
    assert len({reply.json()["sip_id"] for reply in replies}) == 1


def test_anchor_31_gives_exactly_three_instalments(client):
    create(client, day_of_month=31)
    for day in ("2026-12-31", "2027-01-31", "2027-02-28"):
        assert statuses(client, day) == ["SUCCESS"]
    assert history(client) == [
        ("2026-12-31", "SUCCESS"),
        ("2027-01-31", "SUCCESS"),
        ("2027-02-28", "SUCCESS"),
    ]
    book = client.get("/users/u1/ledger").json()
    assert (book["total_amount_inr"], book["total_grams"]) == ("1500.00", "0.0969")


def test_run_twice_charges_once(client):
    create(client, frequency="daily")
    assert statuses(client) == ["SUCCESS"]
    assert statuses(client) == ["ALREADY_DONE"]
    assert charges(client) == 1


def test_concurrent_runs_charge_once(client):
    create(client, frequency="daily")
    with ThreadPoolExecutor(max_workers=20) as pool:
        replies = list(pool.map(lambda _: run(client), range(20)))
    assert [reply.status_code for reply in replies] == [200] * 20
    found = [reply.json()["results"][0]["status"] for reply in replies]
    assert found.count("SUCCESS") == 1
    assert charges(client) == 1


def test_missed_dates_are_skipped_not_charged(client):
    create(client, frequency="daily")
    assert statuses(client, "2026-12-28") == ["SUCCESS"]
    assert history(client) == [
        ("2026-12-25", "SKIPPED_MISSED"),
        ("2026-12-26", "SKIPPED_MISSED"),
        ("2026-12-27", "SKIPPED_MISSED"),
        ("2026-12-28", "SUCCESS"),
    ]
    assert charges(client) == 1


def test_pause_run_resume(client, time):
    sip_id = create(client, frequency="daily").json()["sip_id"]
    assert act(client, sip_id, "pause").json()["status"] == "PAUSED"
    assert act(client, sip_id, "pause").json()["status"] == "PAUSED"
    assert run(client).json()["results"] == []
    time.set(datetime(2026, 12, 29, 9, 0, tzinfo=clock.IST))
    resumed = act(client, sip_id, "resume").json()
    assert (resumed["status"], resumed["next_due_date"]) == ("ACTIVE", "2026-12-29")
    assert act(client, sip_id, "resume").json() == resumed
    assert statuses(client) == ["SUCCESS"]
    assert history(client) == [("2026-12-29", "SUCCESS")]


def test_resume_does_not_repeat_a_charged_date(client):
    sip_id = create(client, frequency="daily").json()["sip_id"]
    run(client)
    act(client, sip_id, "pause")
    assert act(client, sip_id, "resume").json()["next_due_date"] == "2026-12-26"
    assert charges(client) == 1


def test_price_failure_then_recovery_on_the_same_day(client):
    create(client, frequency="daily")
    client.app.state.prices.failure = True
    assert statuses(client) == ["PENDING_PRICE"]
    assert charges(client) == 0
    assert history(client) == [(TODAY, "PENDING_PRICE")]
    client.app.state.prices.failure = False
    assert statuses(client) == ["SUCCESS"]
    assert history(client) == [(TODAY, "SUCCESS")]
    assert charges(client) == 1


def test_pending_price_is_skipped_on_a_later_day(client):
    create(client, frequency="daily")
    client.app.state.prices.failure = True
    run(client)
    client.app.state.prices.failure = False
    assert statuses(client, "2026-12-26") == ["SUCCESS"]
    assert history(client) == [
        (TODAY, "SKIPPED_PRICE"),
        ("2026-12-26", "SUCCESS"),
    ]
    assert charges(client) == 1


def test_cancel_then_run(client):
    sip_id = create(client, frequency="daily").json()["sip_id"]
    client.app.state.prices.failure = True
    run(client)
    assert act(client, sip_id, "cancel").json()["status"] == "CANCELLED"
    assert act(client, sip_id, "cancel").json()["status"] == "CANCELLED"
    client.app.state.prices.failure = False
    assert run(client).json()["results"] == []
    assert history(client) == [(TODAY, "SKIPPED_PRICE")]
    for action in ("resume", "pause"):
        response = act(client, sip_id, action)
        assert (response.status_code, code(response)) == (409, "INVALID_STATE")
    again = create(client, "k2", frequency="daily").json()
    assert again["created"] is True and again["sip_id"] != sip_id


@pytest.mark.parametrize("action", ["pause", "resume", "cancel"])
def test_another_users_sip_is_not_found(client, action):
    sip_id = create(client).json()["sip_id"]
    for response in (act(client, sip_id, action, "u2"), act(client, "s_none", action)):
        assert (response.status_code, code(response)) == (404, "SIP_NOT_FOUND")


@pytest.mark.parametrize("as_of", ["2026-12-24", "tomorrow", "9999-12-31"])
def test_bad_as_of_is_refused(client, as_of):
    create(client, frequency="daily")
    assert code(run(client, as_of)) == "INVALID_REQUEST"
    assert charges(client) == 0


def test_time_travel_can_be_switched_off(client):
    create(client, frequency="daily")
    state = client.app.state
    state.settings = replace(state.settings, allow_time_travel=False)
    assert code(run(client, "2026-12-26")) == "INVALID_REQUEST"
    assert statuses(client, TODAY) == ["SUCCESS"]


def test_one_failing_sip_does_not_stop_the_others(client, monkeypatch):
    create(client, frequency="daily", user="u1")
    create(client, frequency="daily", user="u2")
    real = sips.record_purchase

    def patched(conn, **values):
        txn_id = real(conn, **values)
        if values["user_id"] == "u1":
            raise RuntimeError("failure after the ledger insert")
        return txn_id

    monkeypatch.setattr(sips, "record_purchase", patched)
    assert statuses(client) == ["ERROR", "SUCCESS"]
    assert (charges(client, "u1"), charges(client, "u2")) == (0, 1)
    assert history(client, "u1") == []
    monkeypatch.setattr(sips, "record_purchase", real)
    assert statuses(client) == ["SUCCESS", "ALREADY_DONE"]
    assert charges(client, "u1") == 1
