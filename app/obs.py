"""One JSON object per line, to stdout and to the log file.

json.dumps escapes every newline and every non-ASCII character, so text typed
by a user stays inside its own string and cannot start a new log line.
"""

import json
import os
import re
import sys
import threading
import uuid
from collections.abc import Iterator
from contextvars import ContextVar
from pathlib import Path

from app import clock, locking

MAX_TEXT = 2000
ROTATE_BYTES = 8 * 1024 * 1024
# Events that carry one ledger row: txn_id, amount_inr and grams.
PURCHASE_EVENTS = (
    "purchase_confirmed",
    "purchase_replayed",
    "instalment_success",
    "purchase_recovered",
)
_lock = threading.Lock()
_path: str | None = None
_secrets: tuple[str, ...] = ()
# A dict, so that a user_id set inside a worker thread is seen by the middleware.
_context: ContextVar[dict | None] = ContextVar("kuber_log_context", default=None)
_KEY_SHAPES = re.compile(r"sk-[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{20,}")


def configure(path: str, secrets: tuple[str, ...] = ()) -> None:
    """Choose the log file and the values that must never be written."""
    global _path, _secrets
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    _path = path
    _secrets = tuple(value for value in secrets if value)
    # A crash can leave half a line; do not let the next event join it.
    try:
        with open(path, "rb") as handle:
            handle.seek(-1, os.SEEK_END)
            torn = handle.read(1) != b"\n"
        if torn:
            with open(path, "ab") as handle:
                handle.write(b"\n")
    except OSError:  # no file yet, or an empty one
        pass


def new_trace() -> dict:
    """Start the context of one request or one job."""
    value = {"trace_id": f"tr_{uuid.uuid4().hex}", "user_id": None}
    _context.set(value)
    return value


def context() -> dict:
    return _context.get() or new_trace()


def trace_id() -> str:
    return context()["trace_id"]


def set_user(user_id: str) -> None:
    context()["user_id"] = user_id


def redact(value: object) -> object:
    if isinstance(value, str):
        for secret in _secrets:
            value = value.replace(secret, "[redacted]")
        return _KEY_SHAPES.sub("[redacted]", value)[:MAX_TEXT]
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def event(name: str, level: str = "info", **fields: object) -> None:
    """Write one event. A logging failure never fails the request."""
    current = context()
    record = {
        "ts": clock.now().isoformat(),
        "level": level,
        "event": name,
        "trace_id": current["trace_id"],
        "user_id": fields.pop("user_id", current["user_id"]),
        **fields,
    }
    line = json.dumps(redact(record), ensure_ascii=True, default=str) + "\n"
    with _lock:
        try:
            sys.stdout.write(line)
            sys.stdout.flush()
        except (OSError, ValueError) as error:
            sys.stderr.write(f"stdout_failed error={type(error).__name__}\n")
        if not _path:
            return
        try:
            path = Path(_path)
            with locking.log_writer(path):
                if path.is_file() and path.stat().st_size >= ROTATE_BYTES:
                    stamp = clock.now().strftime("%Y%m%d%H%M%S%f")
                    index = 0
                    while True:
                        dest = path.with_name(f"{path.name}.{stamp}.{index:032d}")
                        if not dest.exists():
                            path.replace(dest)
                            break
                        index += 1
                handle = os.open(_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                try:
                    data = memoryview(line.encode("ascii"))
                    while data:
                        count = os.write(handle, data)
                        if not count:
                            raise OSError("Write failed")
                        data = data[count:]
                finally:
                    os.close(handle)
        except (OSError, ValueError) as error:
            sys.stderr.write(f"log_write_failed error={type(error).__name__}\n")


def read_events(path: str) -> Iterator[dict]:
    """Every readable event in a log file. Damaged lines are skipped."""
    for part in log_files(path):
        yield from _read_one(part)


def log_files(path):
    current = Path(path)
    if current.parent.is_dir():
        for archive in sorted(current.parent.iterdir()):
            if re.fullmatch(
                re.escape(current.name) + r"\.\d{20}\.[0-9a-f]{32}", archive.name
            ):
                yield archive
    yield current


def _read_one(path):
    try:
        handle = open(path, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return
    with handle:
        for line in handle:
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                yield value
