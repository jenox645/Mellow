"""RETRY on a sync of several playlists that crashed: the Queue's FAILED tab
re-runs the sync, every playlist, into its folder (#147).

Its `error` carries the job's url, which for a sync of several playlists is
the folder (server._enqueue_vault_sync); RETRY sent that, and the app queued
a plain "download" of a local path.
"""
import json
import re
import time
from urllib.request import Request, urlopen

import pytest
from conftest import signed_in
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SYNC_TIMEOUT_SECS = 120


def _api(app_url, path, body=None):
    req = Request(app_url + path, data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type": "application/json", **signed_in()},
                  method="GET" if body is None else "POST")
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def test_retry_of_a_crashed_sync_reruns_every_playlist(page, app_url, media_site, downloads):
    from unittest.mock import patch

    from mellow import config, jobs
    folder = downloads / "Two Mixes"
    folder.mkdir()
    links = [f"{media_site}/playlist", f"{media_site}/titled/second"]
    config.update_config(lambda c: c.update(vault_playlists={str(folder): links}))

    with patch("mellow.downloader.download_video", side_effect=RuntimeError("worker crashed")):
        _api(app_url, "/api/vault/sync", {"path": str(folder)})
        assert jobs.manager.wait_idle(SYNC_TIMEOUT_SECS)
    # Earlier tests' jobs stay in the queue history
    before = {j["id"] for j in _api(app_url, "/api/queue/status")["jobs"]}

    def retried():
        return [j for j in _api(app_url, "/api/queue/status")["jobs"] if j["id"] not in before]

    page.locator(".nav-item", has_text=re.compile("queue", re.I)).first.click()
    page.locator(".q-tab", has_text="FAILED").click()
    row = page.locator(".pl-queue-list > div", has_text="worker crashed")
    expect(row).to_have_count(1)
    row.get_by_text("RETRY").click()

    deadline = time.monotonic() + 10
    while not retried() and time.monotonic() < deadline:
        time.sleep(0.2)
    assert jobs.manager.wait_idle(SYNC_TIMEOUT_SECS)
    assert [(j["type"], j["status"]) for j in retried()] == [("sync", "complete")], retried()
    # Both playlists' videos are in the folder: three clips and the titled one
    media = sorted(p.name for p in folder.iterdir() if p.suffix == ".mp4")
    assert len(media) == 4, media
