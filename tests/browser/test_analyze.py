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


def test_a_late_answer_for_an_edited_link_is_dropped(page, downloads):
    """Analyze A, change the link to B before A answers: A's answer is not shown (DOWNLOAD would
    send B with A's title, file name and chapters), and ENTER analyzes B at once."""
    expect = pytest.importorskip("playwright.sync_api").expect
    held = _hold_info(page)
    sent = []
    page.route("**/api/download", lambda r: (sent.append(r.request.post_data_json), r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"status": "started", "job_id": "j1"})))[1])
    box = page.locator(".url-input")
    box.fill(LINK_A)
    page.get_by_role("button", name=re.compile("ANALYZE")).click()
    _wait_for(page, lambda: len(held) == 1, "ANALYZE sent nothing")
    expect(page.get_by_role("button", name=re.compile("ANALYZING"))).to_be_visible()

    box.fill(LINK_B)
    # Editing the link let go of A's analysis: the button is ANALYZE again
    expect(page.get_by_role("button", name=re.compile("ANALYZE →"))).to_be_enabled()
    held[0].fulfill(status=200, content_type="application/json", body=_info(LINK_A, "Alpha Uploader"))
    page.wait_for_timeout(500)
    expect(page.get_by_text("Alpha Uploader")).to_have_count(0)

    box.press("Enter")
    _wait_for(page, lambda: len(held) == 2, "ENTER didn't analyze the new link")
    assert held[1].request.post_data_json == {"url": LINK_B}
    held[1].fulfill(status=200, content_type="application/json", body=_info(LINK_B, "Bravo Uploader"))
    expect(page.get_by_text("Bravo Uploader").first).to_be_visible()
    box.press("Enter")
    _wait_for(page, lambda: sent, "DOWNLOAD sent nothing")
    assert sent[0]["url"] == LINK_B
    expect(page.get_by_text("Alpha Uploader")).to_have_count(0)


def test_a_new_analysis_drops_the_one_before(page, downloads):
    """A's answer arriving after B's (two analyses in flight) never replaces B's."""
    expect = pytest.importorskip("playwright.sync_api").expect
    held = _hold_info(page)
    box = page.locator(".url-input")
    box.fill(LINK_A)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 1, "ENTER sent nothing")
    box.fill(LINK_B)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 2, "ENTER didn't analyze the new link")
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
    box = page.locator(".tf-url" if theme == "tactical" else ".url-input")
    box.fill(LINK_A)
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 1, "ENTER sent nothing")
    page.clock.fast_forward(16_000)   # ANALYZE_SLOW_MS (15 s)
    stop = page.get_by_role("button", name=re.compile("^stop$", re.I))
    expect(stop).to_be_visible()
    stop.click()
    expect(stop).to_have_count(0)
    expect(page.get_by_role("button", name=re.compile("ANALYZE →", re.I))).to_be_enabled()
    held[0].fulfill(status=500, content_type="application/json", body=json.dumps({"error": "Late failure"}))
    page.wait_for_timeout(500)
    expect(page.get_by_text("Late failure")).to_have_count(0)
    # The same link can be analyzed again, and this time its answer counts
    box.press("Enter")
    _wait_for(page, lambda: len(held) == 2, "ENTER didn't analyze again")
    held[1].fulfill(status=200, content_type="application/json", body=_info(LINK_A, "Alpha Uploader"))
    expect(page.get_by_text("Alpha Uploader").first).to_be_visible()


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
    assert held[1].request.post_data_json == {"url": LINK_B}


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
    assert held[1].request.post_data_json == {"url": LINK_B}
