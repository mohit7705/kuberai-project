"""Quote, then confirm, then record."""

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from app import clock, money, obs
from app.config import Settings
from app.db import transaction
from app.errors import AppError, ErrorCode
from app.ledger import money_fields, record_purchase
from app.price import PriceService

PAYMENT = "SIMULATED"


def _quote_view(row: sqlite3.Row) -> dict:
    return {
        "quote_id": row["id"],
        "user_id": row["user_id"],
        "status": row["status"],
        **money_fields(row),
        "gst_percent": "3",
        "price_source": row["price_source"],
        "price_type": (
            "demo" if row["price_source"].split(":")[0] == "static" else "indicative"
        ),
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "payment": PAYMENT,
    }


def _is_expired(row: sqlite3.Row) -> bool:
    return clock.now() >= datetime.fromisoformat(row["expires_at"])


def _expire(conn: sqlite3.Connection, quote_id: str) -> None:
    conn.execute("UPDATE quotes SET status = 'EXPIRED' WHERE id = ?", (quote_id,))


def _log_quote(name: str, quote: dict) -> None:
    fields = (
        "quote_id user_id status amount_inr taxable_inr gst_inr grams "
        "rate_inr_per_gram price_source expires_at"
    ).split()
    obs.event(name, **{field: quote[field] for field in fields})


def _matching_open_quote(
    conn: sqlite3.Connection,
    user_id: str,
    kind: str,
    units: int,
    expired: list[str],
) -> sqlite3.Row | None:
    """Expire a stale open quote, then return the open one if it matches."""
    row = conn.execute(
        "SELECT q.*, r.kind, r.units FROM quotes q "
        "LEFT JOIN quote_requests r ON r.quote_id = q.id "
        "WHERE q.user_id = ? AND q.status = 'OPEN'",
        (user_id,),
    ).fetchone()
    if row is None:
        return None
    if _is_expired(row):
        _expire(conn, row["id"])
        expired.append(row["id"])
        return None
    return row if (row["kind"], row["units"]) == (kind, units) else None


def create_quote(
    conn: sqlite3.Connection,
    settings: Settings,
    prices: PriceService,
    user_id: str,
    amount_inr: str | None = None,
    grams: str | None = None,
) -> dict:
    expired: list[str] = []
    superseded: list[str] = []
    name, view = _create_once(
        conn, settings, prices, user_id, amount_inr, grams, expired, superseded
    )
    # Every transaction has committed by now.
    for old in expired:
        obs.event("quote_expired", user_id=user_id, quote_id=old, status="EXPIRED")
    for old in superseded:
        obs.event(
            "quote_superseded", user_id=user_id, quote_id=old, status="SUPERSEDED"
        )
    _log_quote(name, view)
    return view


def _create_once(
    conn: sqlite3.Connection,
    settings: Settings,
    prices: PriceService,
    user_id: str,
    amount_inr: str | None,
    grams: str | None,
    expired: list[str],
    superseded: list[str],
) -> tuple[str, dict]:
    if (amount_inr is None) == (grams is None):
        raise AppError(
            ErrorCode.INVALID_REQUEST, "Give exactly one of amount_inr or grams"
        )
    limits = (settings.min_order_inr, settings.max_order_inr)
    # Reject malformed input before touching the price source.
    if amount_inr is not None:
        kind, build, value = "amount", money.breakup_for_amount, amount_inr
        units = money.to_paise(money.parse_rupees(value))
    else:
        kind, build, value = "grams", money.breakup_for_grams, grams
        units = money.to_grams_e4(money.parse_grams(value))

    with transaction(conn):
        existing = _matching_open_quote(conn, user_id, kind, units, expired)
    if existing is not None:
        return "quote_reused", _quote_view(existing)

    # Fetch outside a transaction, so a slow source holds no write lock.
    price = prices.for_transaction(PAYMENT, allow_demo=True)
    result = build(value, price.rate, *limits)

    with transaction(conn):
        existing = _matching_open_quote(conn, user_id, kind, units, expired)
        if existing is not None:
            return "quote_reused", _quote_view(existing)
        now = clock.now()
        expires = now + timedelta(seconds=settings.quote_ttl_seconds)
        quote_id = f"q_{uuid.uuid4().hex}"
        conn.execute(
            "INSERT OR IGNORE INTO users VALUES (?, ?)", (user_id, now.isoformat())
        )
        superseded.extend(
            row["id"]
            for row in conn.execute(
                "SELECT id FROM quotes WHERE user_id = ? AND status = 'OPEN'",
                (user_id,),
            )
        )
        conn.execute(
            "UPDATE quotes SET status = 'SUPERSEDED' "
            "WHERE user_id = ? AND status = 'OPEN'",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO quotes VALUES (?,?,?,?,?,?,?,?,'OPEN',?,?)",
            (
                quote_id,
                user_id,
                money.to_paise(result.amount),
                money.to_paise(result.taxable),
                money.to_paise(result.gst),
                money.to_grams_e4(result.grams),
                money.to_paise(result.rate),
                price.source,
                now.isoformat(),
                expires.isoformat(),
            ),
        )
        conn.execute(
            "INSERT INTO quote_requests VALUES (?, ?, ?)", (quote_id, kind, units)
        )
        row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        return "quote_created", _quote_view(row)


def _receipt(conn: sqlite3.Connection, quote_id: str) -> dict:
    row = conn.execute(
        "SELECT * FROM transactions WHERE source_type = 'QUOTE' AND source_id = ?",
        (quote_id,),
    ).fetchone()
    return {
        "txn_id": row["id"],
        "quote_id": quote_id,
        "user_id": row["user_id"],
        **money_fields(row),
        "created_at": row["created_at"],
        "payment": PAYMENT,
        "replay": False,
    }


def cancel_quote(conn: sqlite3.Connection, user_id: str, quote_id: str) -> None:
    """Close an open quote the customer turned down. Nothing else changes."""
    with transaction(conn):
        changed = conn.execute(
            "UPDATE quotes SET status = 'CANCELLED' "
            "WHERE id = ? AND user_id = ? AND status = 'OPEN'",
            (quote_id, user_id),
        ).rowcount
    if changed:
        obs.event(
            "quote_cancelled", user_id=user_id, quote_id=quote_id, status="CANCELLED"
        )


def confirm_quote(
    conn: sqlite3.Connection,
    user_id: str,
    quote_id: str,
    key: str,
    required_source: str | None = None,
) -> dict:
    """Charge a quote at most once. Never reads the price source."""
    try:
        receipt = _confirm_once(
            conn, user_id, quote_id, key, required_source
        )
    except AppError as error:
        if error.code == ErrorCode.QUOTE_EXPIRED:
            obs.event(
                "quote_expired", user_id=user_id, quote_id=quote_id, status="EXPIRED"
            )
        raise
    fields = (
        "txn_id quote_id amount_inr taxable_inr gst_inr grams rate_inr_per_gram"
    ).split()
    if not receipt["replay"]:
        obs.event(
            "charge",
            user_id=user_id,
            txn_id=receipt["txn_id"],
            order_id=quote_id,
            amount_inr=receipt["amount_inr"],
            payment=PAYMENT,
        )
    obs.event(
        "purchase_replayed" if receipt["replay"] else "purchase_confirmed",
        user_id=user_id,
        source_type="QUOTE",
        status="CONFIRMED",
        **{field: receipt[field] for field in fields},
    )
    return receipt


def _confirm_once(
    conn: sqlite3.Connection,
    user_id: str,
    quote_id: str,
    key: str,
    required_source: str | None = None,
) -> dict:
    request_hash = hashlib.sha256(f"confirm:{quote_id}".encode()).hexdigest()

    with transaction(conn):
        saved = conn.execute(
            "SELECT * FROM idempotency_keys WHERE user_id = ? AND key = ?",
            (user_id, key),
        ).fetchone()
        if saved is not None:
            if saved["request_hash"] != request_hash:
                raise AppError(
                    ErrorCode.IDEMPOTENCY_CONFLICT,
                    "This Idempotency-Key was used for a different request",
                )
            return {**json.loads(saved["response_json"]), "replay": True}

        quote = conn.execute(
            "SELECT * FROM quotes WHERE id = ? AND user_id = ?", (quote_id, user_id)
        ).fetchone()
        if quote is None:
            raise AppError(ErrorCode.QUOTE_NOT_FOUND, "Quote not found")
        status = quote["status"]
        if status in ("SUPERSEDED", "CANCELLED"):
            raise AppError(ErrorCode.INVALID_STATE, f"This quote is {status.lower()}")

        expired = status == "EXPIRED" or (
            status == "OPEN"
            and (
                _is_expired(quote)
                or (
                    required_source is not None
                    and not quote["price_source"].startswith(required_source)
                )
            )
        )
        if expired:
            _expire(conn, quote_id)
        else:
            now = clock.now().isoformat()
            replay = status == "CONFIRMED"
            if not replay:
                record_purchase(
                    conn,
                    user_id=user_id,
                    source_type="QUOTE",
                    source_id=quote_id,
                    amount_paise=quote["amount_paise"],
                    taxable_paise=quote["taxable_paise"],
                    gst_paise=quote["gst_paise"],
                    grams_e4=quote["grams_e4"],
                    rate_paise=quote["rate_paise"],
                    created_at=now,
                )
                conn.execute(
                    "UPDATE quotes SET status = 'CONFIRMED' WHERE id = ?", (quote_id,)
                )
            receipt = {**_receipt(conn, quote_id), "replay": replay}
            conn.execute(
                "INSERT INTO idempotency_keys VALUES (?,?,'confirm_quote',?,?,?)",
                (user_id, key, request_hash, json.dumps(receipt), now),
            )
            return receipt

    # Raise after the commit, so that the EXPIRED status is kept.
    raise AppError(
        ErrorCode.QUOTE_EXPIRED, "This quote has expired. Please ask for a new quote."
    )
