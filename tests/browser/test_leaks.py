"""What a finished download leaves alive (#147, the 2-hour soak).

The soak's app grew about 0.15 MB a round. Playlists were the cause: each one left its
yt-dlp logger alive for good, and through it the job (its options, report and
events). yt-dlp keeps every stream it was given in an unbounded cache
(`supports_terminal_sequences`, functools.cache), and with a `logger` the logger is
that stream (minicurses.MultilineLogger).
"""
from __future__ import annotations

import gc
import json
from urllib.request import Request, urlopen

import pytest

from mellow import downloader, jobs

pytestmark = pytest.mark.browser


def _alive(cls) -> int:
    gc.collect()
    return sum(1 for o in gc.get_objects() if isinstance(o, cls))


def test_finished_playlists_leave_no_logger_alive(app_url, media_site, downloads):
    from conftest import signed_in
    headers = {**signed_in(), "Content-Type": "application/json"}
    before = _alive(downloader._GeoBlockLogger)
    for _ in range(5):
        req = Request(app_url + "/api/download", method="POST", headers=headers,
                      data=json.dumps({"url": f"{media_site}/playlist", "mode": "video"}).encode())
        urlopen(req, timeout=15).read()
        assert jobs.manager.wait_idle(60)
    assert len(list(downloads.glob("*.mp4"))) == 3
    assert _alive(downloader._GeoBlockLogger) <= before, "a finished playlist's logger is still alive"

