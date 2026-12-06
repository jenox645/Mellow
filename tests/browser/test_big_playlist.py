"""A 1,000-item playlist from the real Feed (#147, stress). Slow: by hand only.

    python -m pytest tests/browser/test_big_playlist.py -m slow     (about 80 s)

Measured when it was written (Linux, Chromium): analyzed and listed in 3.3 s, 1,000 files in
68 s, no long task in the page during the download, JS heap at most 40 MB, one queue-file
write per change of the queue (not per item)."""
from __future__ import annotations

import re

import pytest

from mellow import analytics, jobs

# Not `browser`: CI's browser job runs `-m browser`, and this takes over a minute
pytestmark = pytest.mark.slow
COUNT = 1000
LONG_TASKS = """window.__longTasks = [];
new PerformanceObserver(l => { for (const e of l.getEntries()) window.__longTasks.push(e.duration); })
  .observe({type: 'longtask', buffered: true});"""


def test_a_thousand_item_playlist(page, media_site, downloads):
    page.get_by_placeholder(re.compile("youtube", re.I)).fill(f"{media_site}/playlist-big/{COUNT}")
    page.get_by_text("ANALYZE →").click()
    page.locator(".info-actions .btn-primary").wait_for(timeout=60_000)
    assert f"{COUNT} OF {COUNT} SELECTED" in page.locator(".queue-list-header").first.inner_text()

    page.evaluate(LONG_TASKS)
    persisted = []
    real_persist = jobs.manager._persist
    jobs.manager._persist = lambda: (persisted.append(1), real_persist())[1]
    try:
        page.locator(".info-actions .btn-primary").click()
        page.get_by_text("JUST DOWNLOAD").click()
        overlay = page.locator(".victory-overlay")
        overlay.wait_for(timeout=600_000)
    finally:
        del jobs.manager._persist

    assert f"{COUNT} ITEMS DOWNLOADED" in overlay.inner_text()
    files = sorted(p.name for p in downloads.glob("*.mp4"))
    assert len(files) == COUNT and len(set(files)) == COUNT
    assert not list(downloads.glob("*.part"))
    assert len([h for h in analytics.get_history(limit=COUNT * 2) if h["status"] == "success"]) == COUNT
    # The page kept up: nothing froze it while a thousand items finished
    long_tasks = page.evaluate("window.__longTasks")
    assert max(long_tasks, default=0) < 200, sorted(long_tasks)[-5:]
    # The queue file is written when the queue changes, not for every item
    assert len(persisted) < 10, len(persisted)

    overlay.click()
    page.locator(".nav-item", has_text=re.compile("queue", re.I)).first.click()
    job = page.locator(".main").get_by_text(f"{media_site}/playlist-big/{COUNT}")
    job.wait_for(timeout=10_000)
    assert "COMPLETE" in page.locator(".main").inner_text()
