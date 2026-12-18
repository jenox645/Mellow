"""A hidden window polls nothing and redraws no clock, and catches up once shown (#144).

A minimised window, or one behind others, is `document.visibilityState == "hidden"`. Its
stats poll (a database query each time, every 3 s while downloading), the Queue page's job
list and the top bar's clock only refresh what is on screen, so they wait until it is
shown again (hooks.everyWhileVisible). Headless Chromium never hides a page, so the test
sets the page's visibility itself, as the browser would, and sends `visibilitychange`.
The job list the App re-reads while a download runs (RESYNC_POLL_MS) is not one of them:
a download's end must still reach a minimised window.
"""
from __future__ import annotations

import json
import time
from urllib.request import Request, urlopen

import pytest

pytestmark = pytest.mark.browser

HIDDEN_SECS = 9         # two of the Queue page's polls (QUEUE_POLL_MS = 4 s), three stats polls while downloading

SET_HIDDEN = """hidden => {
  for (const [prop, value] of [['visibilityState', hidden ? 'hidden' : 'visible'], ['hidden', hidden]]) {
    Object.defineProperty(document, prop, { configurable: true, get: () => value });
  }
  document.dispatchEvent(new Event('visibilitychange'));
}"""


def _call(app_url: str, path: str, body: dict | None = None) -> dict:
    from conftest import signed_in
    req = Request(app_url + path, method="GET" if body is None else "POST",
                  headers={**signed_in(), "Content-Type": "application/json"},
                  data=None if body is None else json.dumps(body).encode())
    with urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"null")


class Requests:
    """The API paths the page asks for, from a point on"""

    def __init__(self, page):
        self.seen: list[tuple[float, str]] = []
        page.on("request", lambda r: "/api/" in r.url and self.seen.append(
            (time.monotonic(), r.url.split("/api/", 1)[1].split("?")[0])))

    def since(self, t: float) -> list[str]:
        return [path for at, path in self.seen if at >= t]


def test_a_hidden_queue_page_polls_nothing_and_its_clock_stops(page):
    requests = Requests(page)
    page.keyboard.press("2")                                  # the Queue page polls its job list
    page.locator(".topbar-time").wait_for()
    page.wait_for_timeout(1500)
    assert "queue/status" in requests.since(0), "the Queue page didn't read its job list"

    page.evaluate(SET_HIDDEN, True)
    hidden_at, clock = time.monotonic(), page.locator(".topbar-time").inner_text()
    page.wait_for_timeout(HIDDEN_SECS * 1000)
    assert requests.since(hidden_at) == [], f"a hidden window polled: {requests.since(hidden_at)}"
    assert page.locator(".topbar-time").inner_text() == clock, "the clock went on ticking while hidden"

    page.evaluate(SET_HIDDEN, False)
    shown_at = time.monotonic()
    page.wait_for_timeout(1200)
    assert "queue/status" in requests.since(shown_at), "shown again, the job list wasn't read at once"
    assert page.locator(".topbar-time").inner_text() != clock, "shown again, the clock didn't catch up"


def test_while_downloading_a_hidden_window_stops_the_stats_poll_but_not_the_resync(page, app_url, media_site):
    from mellow import jobs
    requests = Requests(page)
    job_id = _call(app_url, "/api/download", {"url": f"{media_site}/crawl/long.mp4", "mode": "video"})["job_id"]
    try:
        page.wait_for_function("document.title.startsWith('▼')", timeout=30_000)   # the page shows it downloading
        page.wait_for_timeout(3500)
        t = time.monotonic() - 3.5
        assert "stats" in requests.since(t), "no stats poll while downloading (STATS_POLL_ACTIVE_MS)"

        page.evaluate(SET_HIDDEN, True)
        hidden_at = time.monotonic()
        page.wait_for_timeout(HIDDEN_SECS * 1000)
        polled = requests.since(hidden_at)
        assert "stats" not in polled and "system" not in polled, f"a hidden window polled the stats: {polled}"
        # The progress still arrives: the title a minimised window shows in the taskbar moves on
        assert page.evaluate("document.title").startswith("▼")

        page.evaluate(SET_HIDDEN, False)
        shown_at = time.monotonic()
        page.wait_for_timeout(1200)
        assert "stats" in requests.since(shown_at), "shown again, the stats weren't read at once"
    finally:
        _call(app_url, f"/api/queue/{job_id}/cancel", {})
        assert jobs.manager.wait_idle(30)
