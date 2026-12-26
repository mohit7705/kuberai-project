"""The append-only purchase ledger."""

import sqlite3
import uuid

from app import obs
from app.money import format_grams, format_rupees, from_grams_e4, from_paise


def record_purchase(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    source_type: str,
    source_id: str,
    amount_paise: int,
    taxable_paise: int,
    gst_paise: int,
    grams_e4: int,
    rate_paise: int,
    created_at: str,
) -> str:
    """Insert one row. The caller owns the surrounding transaction."""
    if not conn.in_transaction:
        raise RuntimeError("A purchase must be recorded inside a transaction")
    txn_id = f"t_{uuid.uuid4().hex}"
    conn.execute(
        "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            txn_id,
            user_id,
            source_type,
            source_id,
            amount_paise,
            taxable_paise,
            gst_paise,
            grams_e4,
            rate_paise,
            created_at,
        ),
    )
    return txn_id


def money_fields(row: sqlite3.Row) -> dict[str, str]:
    """JSON strings for the money columns of a quote or transaction row."""
    return {
        "amount_inr": format_rupees(from_paise(row["amount_paise"])),
        "taxable_inr": format_rupees(from_paise(row["taxable_paise"])),
        "gst_inr": format_rupees(from_paise(row["gst_paise"])),
        "grams": format_grams(from_grams_e4(row["grams_e4"])),
        "rate_inr_per_gram": format_rupees(from_paise(row["rate_paise"])),
    }


def user_ledger(
    conn: sqlite3.Connection, user_id: str, limit: int | None = None, offset: int = 0
) -> dict:
    rows = conn.execute(
        "SELECT * FROM transactions WHERE user_id = ? ORDER BY created_at, rowid",
        (user_id,),
    ).fetchall()
    total_paise = sum(row["amount_paise"] for row in rows)
    total_e4 = sum(row["grams_e4"] for row in rows)
    page = {}
    if limit is not None:
        size = len(rows)
        rows = rows[::-1][offset : offset + limit][::-1]
        page = {
            "next_offset": offset + limit if offset + limit < size else None,
            "count": size,
        }
    return {
        **page,
        "user_id": user_id,
        "transactions": [
            {
                "txn_id": row["id"],
                "source_type": row["source_type"],
                "source_id": row["source_id"],
                **money_fields(row),
                "created_at": row["created_at"],
            }
            for row in rows
        ],
        "total_amount_inr": format_rupees(from_paise(total_paise)),
        "total_grams": format_grams(from_grams_e4(total_e4)),
    }


def log_missing_purchases(conn: sqlite3.Connection, logged: set[str]) -> int:
    """Log committed purchases the log does not have, after a crash or a full disk."""
    missing = 0
    for row in conn.execute("SELECT * FROM transactions ORDER BY rowid"):
        if row["id"] not in logged:
            missing += 1
            obs.event(
                "purchase_recovered",
                "warning",
                user_id=row["user_id"],
                txn_id=row["id"],
                source_type=row["source_type"],
                source_id=row["source_id"],
                created_at=row["created_at"],
                **money_fields(row),
            )
    return missing
