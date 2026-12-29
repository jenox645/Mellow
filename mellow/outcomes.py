"""What this run of the app finished and what failed, for a window that wasn't there to hear it.

Every page is told of a finished or failed item once, by an event, and kept its lists (and the
FAILED counter) to itself: reloaded, or opened again from the tray, it said nothing had finished
or failed while the job list below still said FAILED, and a running sync's list was gone. The
server keeps those events, and a page that connects reads them (/api/queue/outcomes) and builds
its lists from them with the same reducer (gui/lib/downloads.js, `recap`).

Like the job list, it holds this run of the app only.
"""
from __future__ import annotations

import threading
import time

from .constants import OUTCOMES_DONE_KEEP, OUTCOMES_FAILED_KEEP

TERMINAL = ("complete", "error", "cancelled")


class Outcomes:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done: list[dict] = []      # item_done, item_saved
        self._failed: list[dict] = []    # item_failed, and the error a job ended in
        self._plans: dict[str, dict] = {}   # each running sync's list (sync_plan)

    def note(self, event: dict) -> dict:
        """Remember an event about to be sent. The answer is the event to send: with `at` (when it
        happened, epoch seconds), by which a page knows one it has already heard."""
        status, job_id = event.get("status"), event.get("job_id")
        with self._lock:
            if job_id and status in TERMINAL:
                self._plans.pop(job_id, None)
            if status == "retried":
                self._failed = [e for e in self._failed if not self._is_retried(e, event)]
            elif status in ("item_done", "item_saved"):
                event = {**event, "at": time.time()}
                self._done = [*self._done, event][-2 * OUTCOMES_DONE_KEEP:]
            elif status in ("item_failed", "error") and job_id:
                event = {**event, "at": time.time()}
                self._failed = [*self._failed, event][-OUTCOMES_FAILED_KEEP:]
            elif status == "sync_plan" and job_id:
                event = {**event, "at": time.time()}
                self._plans[job_id] = event
        return event

    @staticmethod
    def _is_retried(failed: dict, retried: dict) -> bool:
        """The whole job runs again (no url), or that one item of it."""
        return failed.get("job_id") == retried.get("job_id") and (
            not retried.get("url") or failed.get("url") == retried["url"])

    def events(self) -> list[dict]:
        """In the order they happened."""
        with self._lock:
            return sorted([*self._plans.values(), *self._done, *self._failed], key=lambda e: e["at"])

    def clear(self, which: str) -> None:
        """CLEAR on the list of finished ("completed") or failed ("failed") items."""
        with self._lock:
            if which == "failed":
                self._failed = []
            else:
                self._done = []


recent = Outcomes()
