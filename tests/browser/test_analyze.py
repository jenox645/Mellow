"""Analyze in the Feed while the link changes under it, and STOP on a slow one (#147).

The app's /api/info answers are held by the test (page.route), so the order the
answers arrive in is the test's choice, as it is on a slow network."""
import json
import re

import pytest

pytestmark = pytest.mark.browser

LINK_A = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
LINK_B = "https://www.youtube.com/watch?v=bbbbbbbbbbb"


def _info(link: str, who: str) -> str:
    return json.dumps({"title": f"Video by {who}", "is_playlist": False, "platform": "YouTube",
                       "uploader": who, "duration": 95, "webpage_url": link, "file_name": f"Video by {who}"})


def _wait_for(page, cond, what: str, tries: int = 50) -> None:
    for _ in range(tries):
        if cond():
            return
        page.wait_for_timeout(100)
    raise AssertionError(what)


def _hold_info(page) -> list:
    """/api/info requests, unanswered until the test fulfills them."""
    held = []
    page.route("**/api/info", lambda r: held.append(r))
    return held


def _cancels(page) -> list:
    """The analysis ids the page asks the server to stop (/api/analyze/cancel goes through)."""
    sent = []

    def record(route):
        sent.append(route.request.post_data_json["analysis_id"])
        route.continue_()
    page.route("**/api/analyze/cancel", record)
    return sent


def _run_id(route) -> str:
    return route.request.post_data_json["analysis_id"]


def test_a_late_answer_for_an_edited_link_is_dropped(page, downloads):
    """Analyze A, change the link to B before A answers: A's answer is not shown (DOWNLOAD would
    send B with A's title, file name and chapters), and ENTER analyzes B at once."""
    expect = pytest.importorskip("playwright.sync_api").expect
    held = _hold_info(page)
    cancels = _cancels(page)
    sent = []
    page.route("**/api/download", lambda r: (sent.append(r.request.post_data_json), r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"status": "started", "job_id": "j1"})))[1])
    box = page.locator(".url-input")
    box.fill(LINK_A)
    page.get_by_role("button", name=re.compile("ANALYZE")).click()
    _wait_for(page, lambda: len(held) == 1, "ANALYZE sent nothing")
    expect(page.get_by_role("button", name=re.compile("ANALYZING"))).to_be_visible()

    box.fill(LINK_B)
    # Editing the link let go of A's analysis: the button is ANALYZE again, and the
    # server is told to stop reading A
    expect(page.get_by_role("button", name=re.compile("ANALYZE →"))).to_be_enabled()
    _wait_for(page, lambda: cancels == [_run_id(held[0])], "editing the link didn't stop A on the server")
    held[0].fulfill(status=200, content_type="application/json", body=_info(LINK_A, "Alpha Uploader"))
    page.wait_for_timeout(500)
    expect(page.get_by_text("Alpha Uploader")).to_have_count(0)

    box.press("Enter")
    _wait_for(page, lambda: len(held) == 2, "ENTER didn't analyze the new link")
    assert held[1].request.post_data_json["url"] == LINK_B
    assert _run_id(held[1]) != _run_id(held[0])
    held[1].fulfill(status=200, content_type="application/json", body=_info(LINK_B, "Bravo Uploader"))
    expect(page.get_by_text("Bravo Uploader").first).to_be_visible()
    box.press("Enter")
    _wait_for(page, lambda: sent, "DOWNLOAD sent nothing")
    assert sent[0]["url"] == LINK_B
    expect(page.get_by_text("Alpha Uploader")).to_have_count(0)
    # B had answered: editing the link now has nothing to stop
    box.fill(LINK_A)
    page.wait_for_timeout(300)
    assert cancels == [_run_id(held[0])]


def test_a_new_analysis_drops_the_one_before(page, downloads):
    """A's answer arriving after B's (two analyses in flight) never replaces B's."""
    expect = pytest.importorskip("playwright.sync_api").expect
    held = _hold_info(page)
    cancels = _cancels(page)
    box = page.locator(".url-input")
    box.fill(LINK_A)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 1, "ENTER sent nothing")
    box.fill(LINK_B)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 2, "ENTER didn't analyze the new link")
    _wait_for(page, lambda: cancels == [_run_id(held[0])], "A wasn't stopped on the server")
    held[1].fulfill(status=200, content_type="application/json", body=_info(LINK_B, "Bravo Uploader"))
    expect(page.get_by_text("Bravo Uploader").first).to_be_visible()
    held[0].fulfill(status=200, content_type="application/json", body=_info(LINK_A, "Alpha Uploader"))
    page.wait_for_timeout(500)
    expect(page.get_by_text("Alpha Uploader")).to_have_count(0)
    expect(page.get_by_text("Bravo Uploader").first).to_be_visible()


@pytest.mark.parametrize("theme", ["classic", "tactical"])
def test_stop_lets_go_of_a_slow_analysis(page, downloads, theme):
    """Past ANALYZE_SLOW_MS the hint offers STOP: the Feed is free again, the late answer is
    ignored, and an error of the dropped analysis isn't shown either."""
    expect = pytest.importorskip("playwright.sync_api").expect
    if theme != "classic":
        from mellow import config
        config.update_config(lambda c: c.update(ui_theme=theme))
        page.evaluate(f"localStorage.setItem('mellow-theme', '{theme}')")
        page.reload()
    page.clock.install()
    held = _hold_info(page)
    cancels = _cancels(page)
    box = page.locator(".tf-url" if theme == "tactical" else ".url-input")
    box.fill(LINK_A)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 1, "ENTER sent nothing")
    page.clock.fast_forward(16_000)   # ANALYZE_SLOW_MS (15 s)
    stop = page.get_by_role("button", name=re.compile("^stop$", re.I))
    expect(stop).to_be_visible()
    stop.click()
    expect(stop).to_have_count(0)
    _wait_for(page, lambda: cancels == [_run_id(held[0])], "STOP didn't stop the analysis on the server")
    expect(page.get_by_role("button", name=re.compile("ANALYZE →", re.I))).to_be_enabled()
    held[0].fulfill(status=500, content_type="application/json", body=json.dumps({"error": "Late failure"}))
    page.wait_for_timeout(500)
    expect(page.get_by_text("Late failure")).to_have_count(0)
    # The same link can be analyzed again, and this time its answer counts
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 2, "ENTER didn't analyze again")
    held[1].fulfill(status=200, content_type="application/json", body=_info(LINK_A, "Alpha Uploader"))
    expect(page.get_by_text("Alpha Uploader").first).to_be_visible()
    assert len(cancels) == 1


def test_stop_stops_the_servers_reading_of_the_link(page, downloads):
    """No answer held this time: the real server reads a slow link (one request per page,
    like a long playlist), the link is edited, and the server's requests stop there."""
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    hits = []

    class Chain(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            time.sleep(0.1)
            n = int(self.path.rsplit("/", 1)[-1] or 0)
            data = (f'<html><head><meta http-equiv="refresh" content="0; url=/hop/{n + 1}">'
                    f'<title>hop {n}</title></head></html>').encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_HEAD = do_GET  # noqa: N815

        def log_message(self, *args):
            pass

    site = ThreadingHTTPServer(("127.0.0.1", 0), Chain)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    try:
        box = page.locator(".url-input")
        box.fill(f"http://127.0.0.1:{site.server_address[1]}/hop/0")
        box.press("Enter")
        _wait_for(page, lambda: len(hits) >= 3, "the server didn't start reading the link")
        box.fill(LINK_B)
        page.wait_for_timeout(500)
        seen = len(hits)
        page.wait_for_timeout(1500)
        assert len(hits) <= seen + 1, f"the server read {len(hits) - seen} more pages after the link changed"
    finally:
        site.shutdown()
        site.server_close()


def test_enter_in_the_same_moment_as_the_edit_analyzes_the_new_link(page, downloads):
    """The edit and ENTER in one task: the effect that lets go of A's analysis hasn't
    run yet, and ENTER was ignored as "still analyzing" (CI's Chromium sometimes
    delivers a fill and the next key that close: the test above failed there)."""
    held = _hold_info(page)
    box = page.locator(".url-input")
    box.fill(LINK_A)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 1, "ENTER sent nothing")
    page.evaluate("""(link) => {
        const box = document.querySelector('.url-input');
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, link);
        box.dispatchEvent(new Event('input', { bubbles: true }));
        box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    }""", LINK_B)
    _wait_for(page, lambda: len(held) == 2, "ENTER right after the edit was ignored")
    assert held[1].request.post_data_json["url"] == LINK_B


def test_enter_in_the_same_moment_as_the_edit_never_downloads_the_old_analysis(page, downloads):
    """A's analysis is shown; the edit to B and ENTER in one task: ENTER analyzes B. It used to
    download B with A's analysis (title, file name, chapters), the effect that lets go of A's
    not having run yet: theme_shots.py's fill + press hit it in Studio."""
    expect = pytest.importorskip("playwright.sync_api").expect
    held = _hold_info(page)
    sent = []
    page.route("**/api/download", lambda r: (sent.append(r.request.post_data_json), r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"status": "started", "job_id": "j1"})))[1])
    box = page.locator(".url-input")
    box.fill(LINK_A)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 1, "ENTER sent nothing")
    held[0].fulfill(status=200, content_type="application/json", body=_info(LINK_A, "Alpha Uploader"))
    expect(page.get_by_text("Alpha Uploader").first).to_be_visible()
    page.evaluate("""(link) => {
        const box = document.querySelector('.url-input');
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, link);
        box.dispatchEvent(new Event('input', { bubbles: true }));
        box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    }""", LINK_B)
    _wait_for(page, lambda: len(held) == 2 or sent, "ENTER right after the edit did nothing")
    assert not sent, f"ENTER downloaded {sent[0]['url']} with the old analysis"
    assert held[1].request.post_data_json["url"] == LINK_B
