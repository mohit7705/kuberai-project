"""Match charges with confirmations in an unordered JSON Lines event stream."""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import money, obs
from app.errors import AppError

EVENTS = {
    "charge": "charge",
    "charged": "charge",
    "payment_debited": "charge",
    "confirmation": "confirm",
    "confirmed": "confirm",
    "purchase_confirmed": "confirm",
    "instalment_success": "confirm",
}


def inspect_events(rows):
    seen = {}
    matched = defaultdict(dict)
    orders = defaultdict(dict)
    issues = []

    def report(kind, line, **fields):
        issues.append({"type": kind, "line": line, **fields})

    for line, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get("event"), str):
            report("invalid_record", line)
            continue
        event = row["event"].lower()
        kind = EVENTS.get(event)
        if not kind:
            # Lifecycle and retry events do not represent another debit.
            continue
        user = row.get("user_id")
        txn = row.get("txn_id") or row.get("transaction_id")
        order = row.get("order_id") or row.get("quote_id") or row.get("source_id")
        if not order and row.get("sip_id") and row.get("due_date"):
            order = f"{row['sip_id']}:{row['due_date']}"
        if not all(isinstance(v, str) and v for v in (user, txn, order)):
            report("invalid_record", line)
            continue
        try:
            amount = money.to_paise(money.parse_rupees(row["amount_inr"]))
        except (KeyError, AppError):
            report("invalid_amount", line, txn_id=txn)
            continue
        key = user, txn
        info = dict(user_id=user, txn_id=txn, order_id=order)
        signature = (kind, order, amount)
        ident = row.get("event_id")
        if ident is not None:
            if not isinstance(ident, str) or not ident:
                report("invalid_record", line, **info)
                continue
            previous = seen.setdefault((user, ident), (txn, signature))
            if previous != (txn, signature):
                report("event_id_conflict", line, **info)
        if kind in matched[key]:
            previous = matched[key][kind]
            report(
                "duplicate"
                if previous[:2] == (order, amount)
                else "conflicting_record",
                line,
                first_line=previous[2],
                **info,
            )
            if previous[:2] == (order, amount):
                continue
        else:
            matched[key][kind] = (order, amount, line)
        if kind == "charge":
            charges = orders[user, order]
            if txn not in charges and charges:
                report("double_charge", line, previous_txns=list(charges), **info)
            charges[txn] = line

    for (user, txn), pair in matched.items():
        if len(pair) == 1:
            order, _, line = next(iter(pair.values()))
            report(
                "missing_confirmation" if "charge" in pair else "missing_charge",
                line,
                user_id=user,
                txn_id=txn,
                order_id=order,
            )
        elif pair["charge"][:2] != pair["confirm"][:2]:
            report(
                "confirmation_mismatch",
                pair["confirm"][2],
                user_id=user,
                txn_id=txn,
                charge_line=pair["charge"][2],
            )
    return sorted(issues, key=lambda i: i["line"])


def read(path):
    for part in obs.log_files(path):
        with part.open(encoding="utf-8", errors="replace") as file:
            for line in file:
                try:
                    yield json.loads(line)
                except ValueError:
                    yield None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    if not args.path.is_file():
        parser.error("Log file does not exist")
    issues = inspect_events(read(args.path))
    print(json.dumps({"count": len(issues), "anomalies": issues}, indent=2))
    return int(bool(issues))


if __name__ == "__main__":
    sys.exit(main())
