"""Rapid theme and page switching while a playlist downloads (#147, "bully it").

The pages keep their state through theme switches (PageSlot / portals), the download
state lives at the App root, and every progress event goes through one reducer. A
switch must never lose an event, double one, or leave a page drawing a stale job."""
import re
import time

import pytest

pytestmark = pytest.mark.browser
expect = pytest.importorskip("playwright.sync_api").expect

THEME_CARDS = ["Tactical", "Classic"]   # Archive and Studio are hidden from the picker


def _files(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_file() and p.suffix not in (".jpg", ".txt"))


def _count_victories(page) -> None:
    """window.__victories: how many times a victory overlay was put on the page (a page
    switch key may dismiss one before the test looks)."""
    page.evaluate("""() => {
      window.__victories = 0;
      new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
        if (n.nodeType === 1 && (n.matches('.victory-overlay, [data-victory]') || n.querySelector('.victory-overlay, [data-victory]'))) window.__victories++;
      }))).observe(document.body, { childList: true, subtree: true });
    }""")


def test_switching_themes_and_pages_mid_download_loses_nothing(page, media_site, downloads):
    from mellow import jobs
    problems = []
    page.on("console", lambda m: m.type == "error" and problems.append(m.text))
    _count_victories(page)
    page.get_by_placeholder(re.compile("youtube", re.I)).fill(f"{media_site}/playlist-slow")
    page.get_by_text("ANALYZE →").click()
    page.locator(".info-actions .btn-primary").wait_for(timeout=30_000)
    page.locator(".info-actions .btn-primary").click()
    page.get_by_text("JUST DOWNLOAD").click()

    switches = 0
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        st = jobs.manager.status()
        if switches and not st["active"] and not st["queued"] and len(_files(downloads)) == 3:
            break
        page.keyboard.press("6")                          # Config
        card = page.locator(".theme-card", has_text=THEME_CARDS[switches % len(THEME_CARDS)])
        if card.count():
            card.first.click()
        for key in "12345":                               # every page, in the new theme
            page.keyboard.press(key)
            page.wait_for_timeout(40)
        switches += 1
    assert len(_files(downloads)) == 3, _files(downloads)
    assert switches >= 3, "the download ended before the switching really started"
    print(f"{switches} theme rounds, {switches * 6} page switches")

    # The page heard the end: one victory (shown even if a key took it away at once),
    # three done items, none pending, no second "complete"
    page.wait_for_function("window.__victories >= 1", timeout=15_000)
    page.wait_for_timeout(1000)
    assert page.evaluate("window.__victories") == 1
    page.keyboard.press("Escape")
    page.keyboard.press("6")
    page.locator(".theme-card", has_text="Classic").first.click()
    page.keyboard.press("2")
    page.locator(".q-tab", has_text="COMPLETED").click()
    expect(page.locator("[data-tour=queue-playlist] .psub")).to_have_text("3 DONE")
    page.locator(".q-tab", has_text="PENDING").click()
    expect(page.locator("[data-tour=queue-playlist] .psub")).to_have_text("0 PENDING")
    assert page.locator(".notif", has_text="Download Complete").count() <= 1
    assert not problems, problems
