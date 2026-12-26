"""Recurring purchases. An instalment is charged at most once."""

import hashlib
import json
import re
import sqlite3
import uuid
from datetime import date, timedelta

from app import clock, money, obs, schedule
from app.config import Settings
from app.db import is_busy, transaction
from app.errors import AppError, ErrorCode
from app.ledger import money_fields, record_purchase
from app.price import Price, PriceService

MAX_START_AHEAD_DAYS = 366
MAX_RUN_AHEAD_DAYS = 1830
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def parse_date(value: str, label: str) -> date:
    try:
        if _ISO_DATE.fullmatch(value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise AppError(ErrorCode.INVALID_REQUEST, f"{label} must be a date as YYYY-MM-DD")


def _view(row: sqlite3.Row) -> dict:
    return {
        "sip_id": row["id"],
        "user_id": row["user_id"],
        "amount_inr": money.format_rupees(money.from_paise(row["amount_paise"])),
        "frequency": row["frequency"],
        "start_date": row["start_date"],
        "anchor_day": row["anchor_day"],
        "next_due_date": row["next_due_date"],
        "status": row["status"],
        "created_at": row["created_at"],
        "payment": "SIMULATED",
    }


def _get(conn: sqlite3.Connection, sip_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sips WHERE id = ?", (sip_id,)).fetchone()


def _log_sip(name: str, sip: dict) -> None:
    fields = (
        "sip_id user_id amount_inr frequency anchor_day start_date next_due_date status"
    ).split()
    obs.event(name, **{field: sip[field] for field in fields})


def create_sip(
    conn: sqlite3.Connection,
    settings: Settings,
    user_id: str,
    amount_inr: str,
    frequency: str,
    key: str,
    start_date: str | None = None,
    day_of_month: int | None = None,
) -> dict:
    response = _create_once(
        conn,
        settings,
        user_id,
        amount_inr,
        frequency,
        key,
        start_date,
        day_of_month,
    )
    if response["replay"]:
        _log_sip("sip_replayed", response)
    else:
        _log_sip("sip_created" if response["created"] else "sip_exists", response)
    return response


def _create_once(
    conn: sqlite3.Connection,
    settings: Settings,
    user_id: str,
    amount_inr: str,
    frequency: str,
    key: str,
    start_date: str | None = None,
    day_of_month: int | None = None,
) -> dict:
    if day_of_month is not None and frequency != "monthly":
        raise AppError(
            ErrorCode.INVALID_REQUEST, "day_of_month is only for monthly SIPs"
        )
    amount = money.validate_order_amount(
        amount_inr, settings.min_order_inr, settings.max_order_inr
    )
    paise = money.to_paise(amount)
    requested = None if start_date is None else parse_date(start_date, "start_date")
    request_hash = hashlib.sha256(
        json.dumps(["create_sip", paise, frequency, start_date, day_of_month]).encode()
    ).hexdigest()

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

        today = clock.today()
        start = requested or today
        if start < today:
            raise AppError(
                ErrorCode.START_DATE_IN_PAST,
                f"A SIP cannot start before today ({today.isoformat()})",
            )
        if start > today + timedelta(days=MAX_START_AHEAD_DAYS):
            raise AppError(
                ErrorCode.INVALID_REQUEST, "start_date is more than a year ahead"
            )
        anchor = schedule.anchor_for(frequency, start, day_of_month)
        now = clock.now().isoformat()
        conn.execute("INSERT OR IGNORE INTO users VALUES (?, ?)", (user_id, now))

        row = conn.execute(
            "SELECT * FROM sips WHERE user_id = ? AND amount_paise = ? "
            "AND frequency = ? AND anchor_day = ? AND status <> 'CANCELLED'",
            (user_id, paise, frequency, anchor),
        ).fetchone()
        created = row is None
        if created:
            sip_id = f"s_{uuid.uuid4().hex}"
            due = schedule.first_due(frequency, anchor, start)
            conn.execute(
                "INSERT INTO sips VALUES (?,?,?,?,?,?,?,'ACTIVE',?)",
                (
                    sip_id,
                    user_id,
                    paise,
                    frequency,
                    start.isoformat(),
                    anchor,
                    due.isoformat(),
                    now,
                ),
            )
            row = _get(conn, sip_id)
        response = {**_view(row), "created": created, "replay": False}
        conn.execute(
            "INSERT INTO idempotency_keys VALUES (?,?,'create_sip',?,?,?)",
            (user_id, key, request_hash, json.dumps(response), now),
        )
        return response


def _instalment(conn: sqlite3.Connection, sip_id: str, due: date) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM sip_instalments WHERE sip_id = ? AND due_date = ?",
        (sip_id, due.isoformat()),
    ).fetchone()


def _save_instalment(
    conn: sqlite3.Connection,
    sip_id: str,
    due: date,
    status: str,
    txn_id: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO sip_instalments VALUES (?,?,?,?,?,?) "
        "ON CONFLICT (sip_id, due_date) DO UPDATE SET "
        "status = excluded.status, txn_id = excluded.txn_id, "
        "updated_at = excluded.updated_at",
        (
            f"i_{uuid.uuid4().hex}",
            sip_id,
            due.isoformat(),
            status,
            txn_id,
            clock.now().isoformat(),
        ),
    )


def _skip_pending(
    conn: sqlite3.Connection, sip_id: str, before: date | None
) -> list[str]:
    """Close price-pending instalments that will never be retried."""
    limit = "9999-12-31" if before is None else before.isoformat()
    dates = [
        row["due_date"]
        for row in conn.execute(
            "SELECT due_date FROM sip_instalments WHERE sip_id = ? "
            "AND status = 'PENDING_PRICE' AND due_date < ?",
            (sip_id, limit),
        )
    ]
    conn.execute(
        "UPDATE sip_instalments SET status = 'SKIPPED_PRICE', updated_at = ? "
        "WHERE sip_id = ? AND status = 'PENDING_PRICE' AND due_date < ?",
        (clock.now().isoformat(), sip_id, limit),
    )
    return dates


def change_status(
    conn: sqlite3.Connection, user_id: str, sip_id: str, action: str
) -> dict:
    """Pause, resume or cancel. Repeating an action changes nothing."""
    view, changed, skipped = _change_once(conn, user_id, sip_id, action)
    for due in skipped:
        obs.event(
            "instalment_skipped",
            user_id=user_id,
            sip_id=sip_id,
            due_date=due,
            status="SKIPPED_PRICE",
        )
    name = {"pause": "sip_paused", "resume": "sip_resumed", "cancel": "sip_cancelled"}
    _log_sip(name[action] if changed else "sip_unchanged", view)
    return view


def _change_once(
    conn: sqlite3.Connection, user_id: str, sip_id: str, action: str
) -> tuple[dict, bool, list[str]]:
    target = {"pause": "PAUSED", "resume": "ACTIVE", "cancel": "CANCELLED"}[action]
    with transaction(conn):
        row = _get(conn, sip_id)
        if row is None or row["user_id"] != user_id:
            raise AppError(ErrorCode.SIP_NOT_FOUND, "SIP not found")
        if row["status"] == target:
            return _view(row), False, []
        if row["status"] == "CANCELLED":
            raise AppError(ErrorCode.INVALID_STATE, "This SIP is cancelled")

        due = row["next_due_date"]
        skipped: list[str] = []
        if action == "resume":
            today = clock.today()
            skipped = _skip_pending(conn, sip_id, today)
            frequency, anchor = row["frequency"], row["anchor_day"]
            start = date.fromisoformat(row["start_date"])
            day = schedule.first_due(frequency, anchor, max(today, start))
            while (done := _instalment(conn, sip_id, day)) is not None and done[
                "status"
            ] != "PENDING_PRICE":
                day = schedule.next_due(frequency, anchor, day)
            due = day.isoformat()
        elif action == "cancel":
            skipped = _skip_pending(conn, sip_id, None)

        conn.execute(
            "UPDATE sips SET status = ?, next_due_date = ? WHERE id = ?",
            (target, due, sip_id),
        )
        return _view(_get(conn, sip_id)), True, skipped


def _log_instalment(result: dict) -> None:
    """Called only after the instalment's transaction has committed."""
    who = {"user_id": result["user_id"], "sip_id": result["sip_id"]}
    for item in result.get("skipped", []):
        obs.event("instalment_skipped", **who, **item)
    status = result["status"]
    if status == "SUCCESS":
        fields = "txn_id amount_inr taxable_inr gst_inr grams rate_inr_per_gram"
        obs.event(
            "charge",
            **who,
            due_date=result["due_date"],
            txn_id=result["txn_id"],
            amount_inr=result["amount_inr"],
            payment="SIMULATED",
        )
        obs.event(
            "instalment_success",
            **who,
            source_type="SIP_INSTALMENT",
            price_source=result["price_source"],
            status=status,
            due_date=result["due_date"],
            **{field: result[field] for field in fields.split()},
        )
    elif status == "PENDING_PRICE":
        obs.event(
            "instalment_pending_price",
            "warning",
            **who,
            status=status,
            due_date=result["due_date"],
            error_code=ErrorCode.PRICE_UNAVAILABLE,
        )
    elif status == "ALREADY_DONE":
        obs.event(
            "instalment_already_done",
            **who,
            status=status,
            due_date=result["due_date"],
        )


def _process(
    conn: sqlite3.Connection,
    settings: Settings,
    sip_id: str,
    as_of: date,
    price: Price | None,
) -> dict | None:
    """Bring one SIP up to `as_of`. The caller owns the transaction."""
    sip = _get(conn, sip_id)
    if sip["status"] != "ACTIVE":
        return None
    frequency, anchor = sip["frequency"], sip["anchor_day"]
    due = date.fromisoformat(sip["next_due_date"])
    result: dict = {"sip_id": sip_id, "user_id": sip["user_id"], "skipped": []}

    while due < as_of:
        existing = _instalment(conn, sip_id, due)
        if existing is None or existing["status"] == "PENDING_PRICE":
            status = "SKIPPED_MISSED" if existing is None else "SKIPPED_PRICE"
            _save_instalment(conn, sip_id, due, status)
            result["skipped"].append({"due_date": due.isoformat(), "status": status})
        due = schedule.next_due(frequency, anchor, due)

    existing = _instalment(conn, sip_id, as_of)
    status = "NOT_DUE"
    if existing is not None and existing["status"] != "PENDING_PRICE":
        status = "ALREADY_DONE"
        if due == as_of:
            due = schedule.next_due(frequency, anchor, due)
    elif due == as_of:
        if price is None:
            status = "PENDING_PRICE"
            _save_instalment(conn, sip_id, due, status)
        else:
            status = "SUCCESS"
            breakup = money.breakup_for_amount(
                money.from_paise(sip["amount_paise"]),
                price.rate,
                settings.min_order_inr,
                settings.max_order_inr,
            )
            txn_id = record_purchase(
                conn,
                user_id=sip["user_id"],
                source_type="SIP_INSTALMENT",
                source_id=f"{sip_id}:{due.isoformat()}",
                amount_paise=money.to_paise(breakup.amount),
                taxable_paise=money.to_paise(breakup.taxable),
                gst_paise=money.to_paise(breakup.gst),
                grams_e4=money.to_grams_e4(breakup.grams),
                rate_paise=money.to_paise(breakup.rate),
                created_at=clock.now().isoformat(),
            )
            _save_instalment(conn, sip_id, due, status, txn_id)
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?", (txn_id,)
            ).fetchone()
            result.update(txn_id=txn_id, price_source=price.source, **money_fields(row))
            due = schedule.next_due(frequency, anchor, due)

    conn.execute(
        "UPDATE sips SET next_due_date = ? WHERE id = ?", (due.isoformat(), sip_id)
    )
    result.update(status=status, next_due_date=due.isoformat())
    if status != "NOT_DUE":
        result["due_date"] = as_of.isoformat()
    return result


def run_due(
    conn: sqlite3.Connection,
    settings: Settings,
    prices: PriceService,
    as_of: str | None = None,
    *,
    due_only: bool = False,
) -> dict:
    today = clock.today()
    day = today if as_of is None else parse_date(as_of, "as_of")
    if day < today:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            "as_of cannot be in the past: purchases are never backdated",
        )
    if day > today and not settings.allow_time_travel:
        raise AppError(ErrorCode.INVALID_REQUEST, "A future as_of is not allowed")
    if day > today + timedelta(days=MAX_RUN_AHEAD_DAYS):
        raise AppError(ErrorCode.INVALID_REQUEST, "as_of is too far ahead")

    sips = conn.execute(
        "SELECT id, user_id, next_due_date FROM sips WHERE status = 'ACTIVE' "
        "AND (?=0 OR next_due_date <= ?) ORDER BY rowid",
        (int(due_only), day.isoformat()),
    ).fetchall()
    price: Price | None = None
    price_asked = False
    results = []
    for sip in sips:
        try:
            # Live reads are fresh for each instalment; demo/http share one run read.
            ask = not price_asked or (
                prices.live and sip["next_due_date"] <= day.isoformat()
            )
            if ask and sip["next_due_date"] <= day.isoformat():
                price_asked = True
                try:
                    price = prices.for_transaction()
                except AppError:  # the price service has logged why
                    price = None
            with transaction(conn):
                result = _process(conn, settings, sip["id"], day, price)
        except Exception as error:  # one bad SIP must not stop the others
            if isinstance(error, AppError):
                code = error.code
            elif is_busy(error):
                code = ErrorCode.DATABASE_BUSY
            else:
                code = ErrorCode.INTERNAL_ERROR
            obs.event(
                "instalment_failed",
                "error",
                user_id=sip["user_id"],
                sip_id=sip["id"],
                status="ERROR",
                error_code=code,
                error=type(error).__name__,
            )
            result = {
                "sip_id": sip["id"],
                "user_id": sip["user_id"],
                "status": "ERROR",
                "error_code": code,
            }
        if result is not None:
            if result["status"] != "ERROR":
                _log_instalment(result)
            results.append(result)
    obs.event("run_due", as_of=day.isoformat(), count=len(results))
    return {"as_of": day.isoformat(), "results": results}


def user_sips(conn: sqlite3.Connection, user_id: str) -> dict:
    sips = []
    for row in conn.execute(
        "SELECT * FROM sips WHERE user_id = ? ORDER BY rowid", (user_id,)
    ).fetchall():
        history = conn.execute(
            "SELECT due_date, status, txn_id, updated_at FROM sip_instalments "
            "WHERE sip_id = ? ORDER BY due_date",
            (row["id"],),
        ).fetchall()
        sips.append({**_view(row), "instalments": [dict(item) for item in history]})
    return {"user_id": user_id, "sips": sips}
