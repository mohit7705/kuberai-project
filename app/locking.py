"""Serialize related chat messages without holding SQLite writes over HTTP."""

import hashlib
import threading
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None

_stripes = tuple(threading.Lock() for _ in range(256))


@contextmanager
def turn(database, user):
    stripe = hashlib.sha256(user.encode()).digest()[0]
    with _stripes[stripe]:
        if fcntl is None:
            yield
            return
        directory = Path(database).parent / ".turn-locks"
        directory.mkdir(exist_ok=True)
        with (directory / str(stripe)).open("ab") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield


@contextmanager
def log_writer(path):
    if fcntl is None:
        yield
        return
    with path.with_name(path.name + ".lock").open("ab") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
