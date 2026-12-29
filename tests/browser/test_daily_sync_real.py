"""#131 with the real downloader: a daily sync against a local site when the
drive fills, the network drops mid-sync and a playlist goes private.

The scheduler queues the sync (scheduler.tick, as its loop does), the app's
own queue runs yt-dlp against the media site, and the test checks the files,
the history and what the user sees (the sync's terminal event and report).
The fake-clock cases (sleep, restarts, clock changes, two folders, auto-sync
turned off): tests/test_daily_sync_life.py. A sync cut by a restart, resumed
with nothing downloaded twice: test_crash_recovery.py.
"""
from __future__ import annotations

import errno
import re
import time

import pytest
from conftest import _serve
from flask import Flask, abort, redirect

pytestmark = pytest.mark.browser
SYNC_TIMEOUT_SECS = 120


class _FullDrive:
    """A file whose writes fail as on a full drive."""

    def write(self, data):
        raise OSError(errno.ENOSPC, "No space left on device")

    def close(self):
        pass


@pytest.fixture
def full_after(monkeypatch):
    """The drive fills once `limit[0]` files were opened for writing (yt-dlp's
    own write error, its own message)."""
    from yt_dlp.downloader.common import FileDownloader
    real = FileDownloader.sanitize_open
    opened: list[str] = []
    limit = [None]

    def sanitize_open(self, filename, open_mode):
        opened.append(filename)
        if limit[0] is not None and len(opened) > limit[0]:
            return _FullDrive(), filename
        return real(self, filename, open_mode)

    monkeypatch.setattr(FileDownloader, "sanitize_open", sanitize_open)
    return limit, opened


@pytest.fixture
def mirror(media_site):
    """Another site whose videos are media_site's clips, and whose network can
    go down: /pl/<n> lists n videos, /v/<i>.mp4 answers 503 while `down` holds
    i (or "all"), /private is a playlist that refuses everyone."""
    down: set = set()
    site = Flask("mirror")

    @site.route("/pl/<int:count>")
    def playlist(count):
        return (f"<html><head><title>Mirror {count}</title></head><body>"
                + "".join(f'<video src="/v/{i}.mp4"></video>' for i in range(1, count + 1))
                + "</body></html>")

    @site.route("/v/<int:i>.mp4")
    def video(i):
        if i in down or "all" in down:
            abort(503)
        return redirect(f"{media_site}/n/{i:04d}.mp4")

    @site.route("/private")
    def private():
        abort(403)

    url, stop = _serve(site)
    yield url, down
    stop()


def _auto_sync(folder, links, by_hand=False):
    """Link the folder and let auto-sync queue it, as at its daily time (by_hand: the
    folder's SYNC NOW); waits for its end."""
    from mellow import config, jobs, scheduler, server
    config.update_config(lambda c: c.update(
        auto_sync_enabled=True, auto_sync_default_interval="daily",
        vault_playlists={str(folder): links}, vault_sync_times={}))
    scheduler._last_attempt.clear()
    events: list[dict] = []
    push = jobs.manager._push
    jobs.manager._push = lambda e: (events.append(e), push(e))
    try:
        if by_hand:
            assert server._enqueue_vault_sync(str(folder))
        else:
            assert scheduler.tick(server._auto_sync, jobs.manager.has_sync_for, now=time.time()) == [str(folder)]
        assert jobs.manager.wait_idle(SYNC_TIMEOUT_SECS)
    finally:
        jobs.manager._push = push
    return events


def _terminal(events):
    from mellow import jobs
    ends = [e for e in events if e.get("status") in jobs.TERMINAL_EVENTS and e.get("job_type") == "sync"]
    assert len(ends) == 1, ends
    return ends[0]


def _media(folder):
    return sorted(p.name for p in folder.iterdir() if p.suffix == ".mp4")


def _saved_rows(folder):
    from mellow import analytics
    return [h for h in analytics.get_history() if h["status"] == "success" and str(folder) in h["file_path"]]


def test_a_full_drive_stops_the_sync_at_once_and_the_next_one_finishes(media_site, downloads, full_after):
    from mellow import analytics, scheduler
    limit, opened = full_after
    folder = downloads / "Big Mix"
    folder.mkdir()
    links = [f"{media_site}/playlist-big/6", f"{media_site}/playlist"]
    limit[0] = 2
    err = _terminal(_auto_sync(folder, links))
    # Two files saved, the third failed to write, and nothing after it was started:
    # not the three items left, not the second playlist
    assert len(_media(folder)) == 2 and len(opened) == 3
    assert err["status"] == "error" and err["code"] == "disk_full"
    assert err["title"] == "The download drive is full" and "No space left" in err["message"]
    report = analytics.get_sync_report(str(folder))
    assert report["status"] == "failed" and len(report["added"]) == 2 and len(report["failed"]) == 1
    from mellow.config import load_config
    assert str(folder) not in load_config().get("vault_sync_times", {})      # not synced: tried again
    assert scheduler.hold_off(str(folder), 86400)[1] == 1                    # the card: failed once
    # Space freed: the next sync (SYNC NOW, or auto-sync an hour later) downloads the rest, nothing twice
    limit[0] = None
    done = _terminal(_auto_sync(folder, links, by_hand=True))
    assert done["status"] == "complete" and done["sync_summary"]["new"] == 7
    assert len(_media(folder)) == 9 and len(_saved_rows(folder)) == 9


@pytest.mark.usefixtures("short_waits")
def test_the_network_dropping_mid_sync_fails_those_items_and_the_next_sync_gets_them(downloads, mirror):
    base, down = mirror
    folder = downloads / "Mirror"
    folder.mkdir()
    down.update({3, 4})
    done = _terminal(_auto_sync(folder, [f"{base}/pl/4"]))
    # A sync that ran: complete, the two it couldn't get listed (toast: failed 2), stamped
    assert done["status"] == "complete" and done["sync_summary"]["new"] == 2
    assert done["sync_summary"]["failed"] == 2
    assert len(_media(folder)) == 2
    down.clear()
    done = _terminal(_auto_sync(folder, [f"{base}/pl/4"]))
    assert done["sync_summary"] == {"new": 2, "already": 2, "failed": 0}
    assert len(_media(folder)) == 4 and len(_saved_rows(folder)) == 4


@pytest.mark.usefixtures("short_waits")
def test_no_network_at_all_is_one_error_and_no_file(downloads, mirror):
    from mellow import analytics
    base, down = mirror
    folder = downloads / "Mirror Offline"
    folder.mkdir()
    down.add("all")
    err = _terminal(_auto_sync(folder, [f"{base}/pl/3"]))
    assert err["status"] == "error" and _media(folder) == []
    assert analytics.get_sync_report(str(folder))["status"] == "failed"


def test_a_playlist_gone_private_is_reported_and_the_other_still_syncs(media_site, downloads, mirror):
    from mellow import analytics
    base, _down = mirror
    folder = downloads / "Two Lists"
    folder.mkdir()
    done = _terminal(_auto_sync(folder, [f"{base}/private", f"{media_site}/playlist"]))
    assert done["status"] == "complete" and done["sync_summary"]["new"] == 3
    assert "1 of 2 links could not be downloaded" in done["warning"]
    assert len(_media(folder)) == 3
    failed = analytics.get_sync_report(str(folder))["failed"]
    assert len(failed) == 1 and "403" in failed[0]["message"]


def test_what_the_window_shows_after_a_full_drive_and_a_good_sync(page, media_site, downloads, full_after):
    """The toast of an auto-sync that hit a full drive, its folder card (failed,
    retry in an hour) and a synced folder's card read from its new stamp (UTC offset)."""
    import os

    from playwright.sync_api import expect
    limit, _opened = full_after
    good, full = downloads / "Good Mix", downloads / "Full Mix"
    good.mkdir()
    full.mkdir()
    assert _terminal(_auto_sync(good, [f"{media_site}/playlist"]))["status"] == "complete"
    limit[0] = 1
    from mellow import config
    synced = config.load_config()["vault_sync_times"]
    err = _terminal(_auto_sync(full, [f"{media_site}/playlist"]))
    config.update_config(lambda c: c.update(
        vault_playlists={str(good): [f"{media_site}/playlist"], str(full): [f"{media_site}/playlist"]},
        vault_sync_times=synced))
    assert err["code"] == "disk_full"
    expect(page.locator(".notif", has_text="The download drive is full")).to_contain_text(
        "Free up some space")
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    expect(page.locator(".vault-folder-card", has_text="Full Mix")).to_contain_text(
        re.compile(r"LAST SYNC FAILED · RETRY IN (60 MIN|1 H)"))
    expect(page.locator(".vault-folder-card", has_text="Good Mix")).to_contain_text("SYNCED just now")
    shots = os.environ.get("MELLOW_SHOTS")
    if shots:
        page.screenshot(path=f"{shots}/daily-sync-cards.png")
