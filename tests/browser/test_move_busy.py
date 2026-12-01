"""A download into a folder that is being moved, from the real Feed (#147).

Across drives a move copies, then deletes the original; a job queued into the folder meanwhile
lost its files with it. Now the server refuses it (409) and the Feed says why."""
from __future__ import annotations

import re

import pytest

from mellow import jobs

pytestmark = pytest.mark.browser


def test_the_feed_says_the_folder_is_being_moved(page, media_site, downloads):
    page.get_by_placeholder(re.compile("youtube", re.I)).fill(f"{media_site}/clip.mp4")
    page.get_by_text("ANALYZE →").click()
    download = page.locator(".info-actions .btn-primary")
    download.wait_for(timeout=30_000)

    with jobs.manager.moving(str(downloads)):
        download.click()
        toast = page.locator(".notif", has_text=re.compile("being moved"))
        toast.last.wait_for(timeout=10_000)
        assert not [j for j in jobs.manager.status()["jobs"] if j["status"] in ("queued", "active")]

    # once the move is over, the same click downloads
    download.click()
    page.locator(".notif", has_text=re.compile("Download Complete")).last.wait_for(timeout=60_000)
