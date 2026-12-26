"""Poll due plans in IST. A tick only ever runs today's date."""

import threading
from contextlib import closing

from app import clock, db, obs, sips


class Scheduler:
    def __init__(self, settings, prices):
        self.settings = settings
        self.prices = prices
        self.stop_event = threading.Event()
        self.thread = threading.Thread(
            target=self.loop, name="sip-scheduler", daemon=True
        )

    def tick(self):
        obs.new_trace()
        try:
            with closing(db.connect(self.settings.database_path)) as conn:
                due = conn.execute(
                    "SELECT 1 FROM sips WHERE status = 'ACTIVE' AND next_due_date <= ? LIMIT 1",
                    (clock.today().isoformat(),),
                ).fetchone()
                if due:
                    return sips.run_due(conn, self.settings, self.prices, due_only=True)
        except Exception as exc:
            obs.event("scheduler_failed", "error", error=type(exc).__name__)

    def loop(self):
        while not self.stop_event.wait(self.settings.sip_poll_seconds):
            self.tick()

    def start(self):
        if self.settings.sip_poll_seconds:
            # Run synchronously once so a restart handles today's outstanding work.
            self.tick()
            self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join()
