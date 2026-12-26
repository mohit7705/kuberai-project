import sqlite3

import pytest

from app import db

NOW = "2026-12-25T10:00:00+05:30"
TXN = ("t1", "u1", "QUOTE", "q1", 50000, 48544, 1456, 323, 1500000, NOW)
INSERT_TXN = "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?)"


def add_quote(conn, quote_id, status="OPEN", user="u1"):
    conn.execute(
        "INSERT INTO quotes VALUES (?,?,50000,48544,1456,323,1500000,'static',?,?,?)",
        (quote_id, user, status, NOW, NOW),
    )


def add_sip(conn, sip_id, status="ACTIVE", frequency="daily", anchor=0):
    conn.execute(
        "INSERT INTO sips VALUES (?,'u1',10000,?,'2026-12-25',?,'2026-12-25',?,?)",
        (sip_id, frequency, anchor, status, NOW),
    )


def test_all_tables_and_columns_exist(conn):
    expected = {
        "users": "id created_at",
        "quotes": "id user_id amount_paise taxable_paise gst_paise grams_e4 "
        "rate_paise price_source status created_at expires_at",
        "transactions": "id user_id source_type source_id amount_paise "
        "taxable_paise gst_paise grams_e4 rate_paise created_at",
        "sips": "id user_id amount_paise frequency start_date anchor_day "
        "next_due_date status created_at",
        "sip_instalments": "id sip_id due_date status txn_id updated_at",
        "idempotency_keys": "user_id key operation request_hash response_json created_at",
        "pending_actions": "user_id type payload_json expires_at",
        "messages": "user_id message_id response_json created_at",
    }
    for table, columns in expected.items():
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        assert [row["name"] for row in rows] == columns.split()


def test_connection_settings(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_init_twice_is_harmless(db_path):
    db.init_db(db_path)


def test_foreign_keys_are_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        add_quote(conn, "q1", user="nobody")


def test_amount_columns_refuse_fractions(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(INSERT_TXN, TXN[:4] + ("500.5",) + TXN[5:])


def test_only_one_open_quote_per_user(conn):
    add_quote(conn, "q1")
    with pytest.raises(sqlite3.IntegrityError):
        add_quote(conn, "q2")
    add_quote(conn, "q3", status="SUPERSEDED")


@pytest.mark.parametrize(
    "frequency, anchor", [("daily", 0), ("weekly", 4), ("monthly", 31)]
)
def test_no_duplicate_live_sip(conn, frequency, anchor):
    add_sip(conn, "s1", "PAUSED", frequency, anchor)
    with pytest.raises(sqlite3.IntegrityError):
        add_sip(conn, "s2", "ACTIVE", frequency, anchor)


def test_cancelled_sip_does_not_block_a_new_one(conn):
    add_sip(conn, "s1", "CANCELLED")
    add_sip(conn, "s2")


@pytest.mark.parametrize(
    "frequency, anchor",
    [("daily", None), ("daily", 1), ("weekly", 7), ("monthly", 0)],
)
def test_bad_anchor_is_refused(conn, frequency, anchor):
    with pytest.raises(sqlite3.IntegrityError):
        add_sip(conn, "s1", frequency=frequency, anchor=anchor)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE transactions SET amount_paise = amount_paise",
        "DELETE FROM transactions",
        "INSERT OR REPLACE INTO transactions VALUES "
        "('t1','u1','QUOTE','q1',50000,48544,1456,323,1500000,'x')",
        "INSERT OR REPLACE INTO transactions VALUES "
        "('t2','u1','QUOTE','q1',50000,48544,1456,323,1500000,'x')",
    ],
)
def test_ledger_is_append_only(conn, statement):
    conn.execute(INSERT_TXN, TXN)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(statement)
    rows = conn.execute("SELECT * FROM transactions").fetchall()
    assert [tuple(row) for row in rows] == [TXN]


def test_replace_is_blocked_even_without_our_pragmas(conn, db_path):
    conn.execute(INSERT_TXN, TXN)
    other = sqlite3.connect(db_path)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        other.execute(INSERT_TXN.replace("INSERT", "INSERT OR REPLACE"), TXN)
    other.close()


def test_transaction_commits(conn, db_path):
    with db.transaction(conn):
        add_quote(conn, "q1")
    other = db.connect(db_path)
    assert other.execute("SELECT COUNT(*) FROM quotes").fetchone()[0] == 1
    other.close()


def test_transaction_rolls_back_everything(conn):
    with pytest.raises(RuntimeError):
        with db.transaction(conn):
            add_quote(conn, "q1")
            conn.execute(INSERT_TXN, TXN)
            raise RuntimeError("failure midway")
    assert conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    assert not conn.in_transaction


def test_transaction_takes_the_write_lock_immediately(conn, db_path):
    other = db.connect(db_path, busy_timeout_ms=50)
    with db.transaction(conn):
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            with db.transaction(other):
                pass
    other.close()


def test_nested_transaction_is_refused(conn):
    with db.transaction(conn):
        with pytest.raises(RuntimeError, match="Nested"):
            with db.transaction(conn):
                pass
