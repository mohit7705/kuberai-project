#!/usr/bin/env python3
"""Rebuild one user's journey from the log file alone. No database is opened.

Usage: python scripts/trace_user.py USER_ID [--log logs/app.jsonl]
"""

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.money import format_grams, format_rupees  # noqa: E402
from app.obs import PURCHASE_EVENTS, read_events  # noqa: E402

_USER_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_HIDDEN = ("ts", "level", "event", "trace_id", "user_id")


def trace(log_path: str, user_id: str) -> dict:
    """The user's events in order, and totals counted once per txn_id."""
    events = []
    purchases: dict[str, dict] = {}
    for item in read_events(log_path):
        if item.get("user_id") != user_id:
            continue
        events.append(item)
        if item.get("event") in PURCHASE_EVENTS:
            purchases.setdefault(item["txn_id"], item)
    amount = sum((Decimal(p["amount_inr"]) for p in purchases.values()), Decimal(0))
    grams = sum((Decimal(p["grams"]) for p in purchases.values()), Decimal(0))
    return {
        "user_id": user_id,
        "events": events,
        "txn_ids": list(purchases),
        "total_amount_inr": format_rupees(amount),
        "total_grams": format_grams(grams),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("user_id")
    parser.add_argument("--log", default=None)
    parser.add_argument(
        "--compact", action="store_true", help="Short event fields for screen sharing"
    )
    args = parser.parse_args(argv)
    if not _USER_ID.fullmatch(args.user_id):
        print("Invalid user_id", file=sys.stderr)
        return 2
    args.log = args.log or load_settings().log_path
    if not Path(args.log).is_file():
        print(f"No log file at {args.log}", file=sys.stderr)
        return 2
    result = trace(args.log, args.user_id)
    if not result["events"]:
        print(f"No events for {args.user_id}", file=sys.stderr)
        return 1
    for item in result["events"]:
        if args.compact:
            fields = (
                "text",
                "intent",
                "action",
                "amount_inr",
                "grams",
                "frequency",
                "due_date",
                "status",
                "txn_id",
                "sip_id",
                "quote_id",
            )
            parts = []
            for field in fields:
                value = item.get(field)
                if value is None:
                    continue
                if field.endswith("_id") and isinstance(value, str):
                    value = value[:10]
                parts.append(f"{field}={json.dumps(value)}")
            print(item.get("ts"), item.get("event"), *parts)
            continue
        details = " ".join(
            # JSON-encoded, so text typed by a user cannot control the terminal.
            f"{key}={json.dumps(value)}"
            for key, value in item.items()
            if key not in _HIDDEN and value is not None
        )
        print(f"{item.get('ts')} {item.get('event')} {item.get('trace_id')} {details}")
    print(
        f"TOTAL purchases={len(result['txn_ids'])} "
        f"amount_inr={result['total_amount_inr']} grams={result['total_grams']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
