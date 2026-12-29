"""A sync's failed items in the window: which ones, and a RETRY that gets each (tests/track_site.py)."""
import json
import time
from urllib.request import Request, urlopen

import pytest
import track_site
from conftest import signed_in
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
FAILED = ("refused", "gone", "cut")


@pytest.fixture
def site(media_site, monkeypatch):
    with urlopen(f"{media_site}/clip.mp4", timeout=30) as clip:
        monkeypatch.setattr(track_site.Site, "media", clip.read())
    monkeypatch.setattr(track_site.Site, "refused", {"refused.mp4"})
    monkeypatch.setattr(track_site.Site, "broken", {"cut.mp4"})
    with track_site.serving() as url:
        yield url


def _appears(path):
    deadline = time.monotonic() + 30
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    return path.exists()


@pytest.mark.usefixtures("short_waits")
def test_failed_items_are_named_and_retried(page, app_url, site, downloads):
    from mellow import config, jobs
    folder = downloads / "Tracks"
    folder.mkdir()
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [f"{site}/set/A"]}))
    urlopen(Request(app_url + "/api/vault/sync", data=json.dumps({"path": str(folder)}).encode(),
                    headers={"Content-Type": "application/json", **signed_in()}), timeout=30).close()
    assert jobs.manager.wait_idle(60)
    assert {p.stem for p in folder.glob("*.mp4")} == {"Song ok1", "Song ok2"}
    track_site.Site.refused.clear()
    track_site.Site.broken.clear()     # the site is itself again

    # The Queue's FAILED tab
    page.keyboard.press("2")
    page.get_by_text("FAILED (3)", exact=True).click()
    rows = page.locator(".content.active .pl-queue-list > div")
    for name in FAILED:
        expect(rows.filter(has_text=f"Listed {name}: ").get_by_text("RETRY")).to_have_count(1)
    rows.filter(has_text="Listed refused: ").get_by_text("RETRY").click()
    assert _appears(folder / "Song refused.mp4")
    assert jobs.manager.wait_idle(60)

    # The folder's sync report, still there after a restart
    page.keyboard.press("3")
    page.locator(".content.active").get_by_text("Tracks", exact=True).first.click()
    report = page.locator(".content.active [data-tour=vault-report]")
    report.get_by_text("DETAILS").click()
    for name in FAILED:
        expect(report.get_by_text(f"Listed {name}: ")).to_have_count(1)
    expect(report.get_by_text("RETRY")).to_have_count(3)
    report.get_by_text("RETRY").last.click()
    assert _appears(folder / "Song cut.mp4")
    assert jobs.manager.wait_idle(60)
