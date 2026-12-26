from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from app import db, obs
from app.main import app
from app.price import HttpPriceSource, PriceService, StaticPriceSource
from tests.conftest import START


def later(time, seconds):
    time.set(time.now() + timedelta(seconds=seconds))


def quote(client, user="u1", **body):
    body = body or {"amount_inr": "500.00"}
    return client.post("/quotes", json={"user_id": user, **body})


def confirm(client, quote_id, key="k1", user="u1"):
    return client.post(
        f"/quotes/{quote_id}/confirm",
        json={"user_id": user},
        headers={"Idempotency-Key": key},
    )


def ledger(client, user="u1"):
    return client.get(f"/users/{user}/ledger").json()


def rows(client, sql):
    conn = db.connect(client.app.state.settings.database_path)
    try:
        return [tuple(row) for row in conn.execute(sql)]
    finally:
        conn.close()


def code(response):
    return response.json()["error"]["code"]


def test_health_and_price(client):
    assert client.get("/health").json() == {
        "status": "ok",
        "llm_provider": "none",
        "llm_model_configured": False,
    }
    body = client.get("/price").json()
    assert (body["rate_inr_per_gram"], body["source"], body["cached"]) == (
        "15000.00",
        "static",
        False,
    )


def test_quote_shows_breakup_and_moves_no_money(client):
    body = quote(client).json()
    assert body["amount_inr"] == "500.00"
    assert body["taxable_inr"] == "485.44"
    assert body["gst_inr"] == "14.56"
    assert body["grams"] == "0.0323"
    assert body["rate_inr_per_gram"] == "15000.00"
    assert body["status"] == "OPEN"
    assert body["payment"] == "SIMULATED"
    assert body["expires_at"] == (START + timedelta(seconds=300)).isoformat()
    assert ledger(client)["transactions"] == []


def test_quote_by_weight(client):
    body = quote(client, grams="10").json()
    assert (body["amount_inr"], body["grams"]) == ("154500.00", "10.0000")


@pytest.mark.parametrize(
    "body, expected",
    [
        ({"amount_inr": "-5000"}, "INVALID_AMOUNT"),
        ({"amount_inr": "0.50"}, "BELOW_MINIMUM"),
        ({"amount_inr": "100000000000"}, "ABOVE_MAXIMUM"),
        ({"amount_inr": 500}, "INVALID_AMOUNT"),
        ({"amount_inr": 500.5}, "INVALID_AMOUNT"),
        ({"grams": "0.00001"}, "INVALID_AMOUNT"),
        ({"amount_inr": "500", "grams": "1"}, "INVALID_REQUEST"),
        ({"amount_inr": None}, "INVALID_REQUEST"),
        ({"amount": "500"}, "INVALID_REQUEST"),
    ],
)
def test_bad_quote_requests(client, body, expected):
    response = quote(client, **body)
    assert (response.status_code, code(response)) == (422, expected)
    assert rows(client, "SELECT * FROM quotes") == []


def test_bad_user_id_is_refused(client):
    assert code(quote(client, user="a b")) == "INVALID_REQUEST"
    assert client.get("/users/a%20b/ledger").status_code == 422


def test_same_request_returns_the_same_quote(client):
    first = quote(client, amount_inr="500").json()
    second = quote(client, amount_inr="500.00").json()
    assert first == second
    assert len(rows(client, "SELECT * FROM quotes")) == 1


def test_different_request_supersedes(client):
    first = quote(client).json()["quote_id"]
    second = quote(client, amount_inr="600").json()["quote_id"]
    assert first != second
    assert dict(rows(client, "SELECT id, status FROM quotes")) == {
        first: "SUPERSEDED",
        second: "OPEN",
    }
    response = confirm(client, first)
    assert (response.status_code, code(response)) == (409, "INVALID_STATE")
    assert ledger(client)["transactions"] == []


def test_amount_and_weight_are_different_requests(client):
    by_weight = quote(client, grams="10").json()["quote_id"]
    by_amount = quote(client, amount_inr="154500").json()["quote_id"]
    assert by_weight != by_amount


def test_stale_quote_is_marked_expired_and_replaced(client, time):
    first = quote(client).json()["quote_id"]
    later(time, 300)
    second = quote(client).json()["quote_id"]
    assert dict(rows(client, "SELECT id, status FROM quotes")) == {
        first: "EXPIRED",
        second: "OPEN",
    }


def test_expired_quote_is_never_charged(client, time):
    quote_id = quote(client).json()["quote_id"]
    later(time, 300)
    for key in ("k1", "k1", "k2"):
        response = confirm(client, quote_id, key)
        assert (response.status_code, code(response)) == (409, "QUOTE_EXPIRED")
    assert ledger(client)["transactions"] == []
    assert rows(client, "SELECT status FROM quotes") == [("EXPIRED",)]


def test_confirm_just_before_expiry(client, time):
    quote_id = quote(client).json()["quote_id"]
    later(time, 299)
    assert confirm(client, quote_id).status_code == 200


def test_double_confirm_gives_one_row(client, time):
    quote_id = quote(client).json()["quote_id"]
    first = confirm(client, quote_id, "k1").json()
    later(time, 3600)
    same_key = confirm(client, quote_id, "k1").json()
    new_key = confirm(client, quote_id, "k2").json()
    assert first["replay"] is False
    assert same_key == new_key == {**first, "replay": True}
    book = ledger(client)
    assert len(book["transactions"]) == 1
    assert (book["total_amount_inr"], book["total_grams"]) == ("500.00", "0.0323")


def test_totals_add_up_exactly(client):
    for index, amount in enumerate(["333.33", "500.00", "1000.00"]):
        quote_id = quote(client, amount_inr=amount).json()["quote_id"]
        confirm(client, quote_id, f"k{index}")
    book = ledger(client)
    assert (book["total_amount_inr"], book["total_grams"]) == ("1833.33", "0.1185")


@pytest.mark.parametrize("same_key", [True, False])
def test_20_concurrent_confirms_give_one_row(client, same_key):
    quote_id = quote(client).json()["quote_id"]
    keys = ["k" if same_key else f"k{n}" for n in range(20)]
    with ThreadPoolExecutor(max_workers=20) as pool:
        responses = list(pool.map(lambda key: confirm(client, quote_id, key), keys))
    assert [response.status_code for response in responses] == [200] * 20
    assert len({response.json()["txn_id"] for response in responses}) == 1
    assert sum(not response.json()["replay"] for response in responses) == 1
    assert len(ledger(client)["transactions"]) == 1


def test_20_concurrent_quotes_give_one_quote(client):
    with ThreadPoolExecutor(max_workers=20) as pool:
        responses = list(pool.map(lambda _: quote(client), range(20)))
    assert len({response.json()["quote_id"] for response in responses}) == 1


def test_same_key_for_another_quote_conflicts(client):
    first = quote(client).json()["quote_id"]
    confirm(client, first, "k1")
    second = quote(client, amount_inr="600").json()["quote_id"]
    response = confirm(client, second, "k1")
    assert (response.status_code, code(response)) == (409, "IDEMPOTENCY_CONFLICT")
    assert len(ledger(client)["transactions"]) == 1


def test_missing_key_is_refused(client):
    quote_id = quote(client).json()["quote_id"]
    response = client.post(f"/quotes/{quote_id}/confirm", json={"user_id": "u1"})
    assert (response.status_code, code(response)) == (422, "INVALID_REQUEST")
    assert ledger(client)["transactions"] == []


def test_wrong_user_is_refused(client):
    quote_id = quote(client).json()["quote_id"]
    response = confirm(client, quote_id, user="u2")
    assert (response.status_code, code(response)) == (404, "QUOTE_NOT_FOUND")
    assert code(confirm(client, "q_missing")) == "QUOTE_NOT_FOUND"
    assert ledger(client)["transactions"] == []
    assert ledger(client, "u2")["transactions"] == []


def test_failure_midway_through_confirm_writes_nothing(client, monkeypatch):
    quote_id = quote(client).json()["quote_id"]

    def explode(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr("app.quotes._receipt", explode)
    response = confirm(client, quote_id)
    assert (response.status_code, code(response)) == (500, "INTERNAL_ERROR")
    assert ledger(client)["transactions"] == []
    assert rows(client, "SELECT status FROM quotes") == [("OPEN",)]


def test_price_down_with_fresh_cache_works(client, time):
    client.get("/price")
    client.app.state.prices.failure = True
    later(time, 300)
    response = quote(client)
    assert response.json()["price_source"] == "static:cached"
    events = obs.read_events(client.app.state.settings.log_path)
    assert "price_cached" in [item["event"] for item in events]


def test_price_down_with_stale_cache_gives_no_quote(client, time):
    client.get("/price")
    client.app.state.prices.failure = True
    later(time, 301)
    response = quote(client)
    assert (response.status_code, code(response)) == (503, "PRICE_UNAVAILABLE")
    assert rows(client, "SELECT * FROM quotes") == []
    assert client.get("/price").status_code == 503


def test_price_down_with_no_cache_gives_no_quote(client):
    client.app.state.prices.failure = True
    assert code(quote(client)) == "PRICE_UNAVAILABLE"
    assert rows(client, "SELECT * FROM users") == []


def test_locked_rate_survives_price_failure(client, time):
    quote_id = quote(client).json()["quote_id"]
    client.app.state.prices.failure = True
    later(time, 299)
    client.app.state.prices.max_age_seconds = 0
    assert confirm(client, quote_id).json()["rate_inr_per_gram"] == "15000.00"


def http_prices(handler):
    source = HttpPriceSource("http://price.test/gold", httpx.MockTransport(handler))
    return PriceService(source, 300)


@pytest.mark.parametrize("payload", ['"15100.50"', "15100.50"])
def test_http_source_reads_exact_rate(payload):
    service = http_prices(
        lambda _: httpx.Response(200, text=f'{{"rate_inr_per_gram": {payload}}}')
    )
    assert service.current().rate == Decimal("15100.50")


def timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        timeout,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(200, text="not json"),
        lambda _: httpx.Response(200, json={}),
        lambda _: httpx.Response(200, json={"rate_inr_per_gram": "0"}),
        lambda _: httpx.Response(200, json={"rate_inr_per_gram": "-1"}),
        lambda _: httpx.Response(200, text='{"rate_inr_per_gram": NaN}'),
        lambda _: httpx.Response(200, json={"rate_inr_per_gram": "15000.123"}),
    ],
)
def test_http_failures_never_invent_a_price(time, handler):
    with pytest.raises(Exception) as caught:
        http_prices(handler).current()
    assert caught.value.code == "PRICE_UNAVAILABLE"


def test_new_price_applies_to_new_quotes_only(client):
    first = quote(client).json()
    client.app.state.prices.source = StaticPriceSource(Decimal("16000.00"))
    assert quote(client).json() == first
    assert quote(client, amount_inr="600").json()["rate_inr_per_gram"] == "16000.00"


def test_docs_state_that_payment_is_simulated(client):
    spec = client.get("/openapi.json").json()
    assert "Payment is simulated" in spec["info"]["description"]
