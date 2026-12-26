"""Chat archive and restart recovery, with keyset pagination."""

import json
import sqlite3
from app import clock, obs


def store(conn, user, mid, text, response):
    conn.execute(
        "INSERT INTO chat_turns(user_id,message_id,trace_id,input_text,response_json,created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            user,
            mid,
            response["trace_id"],
            obs.redact(text),
            json.dumps(obs.redact(response)),
            clock.now().isoformat(),
        ),
    )


def page(conn: sqlite3.Connection, user: str, limit: int, before: int | None):
    rows = conn.execute(
        "SELECT * FROM chat_turns WHERE user_id=? AND seq<? ORDER BY seq DESC LIMIT ?",
        (user, before or 2**63 - 1, limit + 1),
    ).fetchall()
    pending = conn.execute(
        "SELECT * FROM pending_actions WHERE user_id=? AND expires_at>?",
        (user, clock.now().isoformat()),
    ).fetchone()
    current = None
    if pending:
        payload = json.loads(pending["payload_json"])
        current = payload.get("proposal_id")
        if "quote_id" in payload:
            active = conn.execute(
                "SELECT id FROM quotes WHERE id=? AND user_id=? AND status='OPEN' AND expires_at>?",
                (payload["quote_id"], user, clock.now().isoformat()),
            ).fetchone()
            current = active["id"] if active else None
    return {
        "turns": [
            {
                "seq": r["seq"],
                "message": r["input_text"],
                "response": json.loads(r["response_json"]),
                "created_at": r["created_at"],
            }
            for r in reversed(rows[:limit])
        ],
        "before": rows[limit - 1]["seq"] if len(rows) > limit else None,
        "pending_ref": current,
    }


def recover(conn, logged):
    for row in conn.execute("SELECT * FROM chat_turns ORDER BY seq"):
        if row["trace_id"] not in logged:
            obs.event(
                "turn_recovered",
                user_id=row["user_id"],
                original_trace_id=row["trace_id"],
                message_id=row["message_id"],
                text=row["input_text"],
                response=json.loads(row["response_json"]),
                created_at=row["created_at"],
            )
