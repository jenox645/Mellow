"""#233 A, in the real app: a list whose link doesn't say it is one (/sets/<name>: a SoundCloud set, a
channel). One dead item stopped all of it, and ✕ on an item answered "ok" and downloaded it anyway."""
import time

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
JOB_TIMEOUT_SECS = 60


def _analyze_and_download(page, url):
    page.locator(".url-input").fill(url)
    page.locator(".url-row .btn-primary").click()
    expect(page.locator(".info-card.open")).to_be_visible(timeout=30_000)
    page.get_by_role("button", name="DOWNLOAD", exact=True).click()
    page.get_by_role("button", name="JUST DOWNLOAD").click()


def _saved(downloads):
    return sorted(p.name for p in downloads.rglob("*.mp4"))


def test_a_dead_item_doesnt_stop_the_others(page, media_site, downloads):
    from mellow import jobs
    _analyze_and_download(page, f"{media_site}/sets/S")
    expect(page.locator(".notif", has_text="Download Complete")).to_be_visible(timeout=JOB_TIMEOUT_SECS * 1000)
    assert jobs.manager.wait_idle(JOB_TIMEOUT_SECS)
    assert len(_saved(downloads)) == 2, _saved(downloads)
    job = jobs.manager.status()["jobs"][-1]
    assert job["status"] == "complete"
    page.keyboard.press("2")
    page.get_by_text("FAILED (1)", exact=True).click()                   # the dead one, said and retriable
    expect(page.locator(".content.active")).to_contain_text("404")


def test_a_skipped_item_isnt_downloaded(page, media_site, downloads):
    from mellow import jobs
    _analyze_and_download(page, f"{media_site}/sets/slow")
    deadline = time.monotonic() + 20
    while not any(j["status"] == "active" for j in jobs.manager.status()["jobs"]) and time.monotonic() < deadline:
        time.sleep(0.05)
    page.keyboard.press("2")
    skip = page.locator(".content.active .pl-queue-remove")
    expect(skip).to_have_count(3)                                        # the first is still coming, slowly
    skip.last.click()
    expect(page.locator(".notif", has_text="Download Complete")).to_be_visible(timeout=JOB_TIMEOUT_SECS * 1000)
    assert jobs.manager.wait_idle(JOB_TIMEOUT_SECS)
    assert len(_saved(downloads)) == 2, _saved(downloads)
