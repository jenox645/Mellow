"""Power cuts at random moments (#147): the app killed (SIGKILL) ten times while playlists
download, then started again. Slow (about a minute): by hand only, with another seed for
other moments:

    MELLOW_CRASH_SEED=2 python -m pytest tests/browser/test_crash_random.py -m slow
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from test_crash_recovery import _call, _kill, _start, _wait, app_env

from mellow.version import APP_VERSION

# Not `browser`: CI's browser job runs `-m browser`, and this takes over a minute
pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(sys.platform == "win32", reason="kills the app's process group (POSIX)")]


def test_killed_at_random_points_it_starts_again_every_time(media_site, tmp_path):
    """Ten power cuts at random moments while playlists download (history rows, the
    queue file and DuckDB's WAL being written): every start opens the app and its
    history, and the downloads resumed at the end finish. Slow (about a minute)."""
    import random
    rng = random.Random(int(os.environ.get("MELLOW_CRASH_SEED", 147)))   # another seed: other moments
    home = tmp_path / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    (home / ".mellow_dlp.json").write_text(json.dumps({
        "output_dir": str(downloads), "last_seen_version": APP_VERSION, "update_check_on_launch": False,
        "auto_sync_enabled": False, "keep_awake": False, "download_workers": 2,
    }), encoding="utf-8")
    env = app_env(str(home))
    port = None
    for i in range(10):
        proc, base, headers = _start(env, stale_port=port)
        port = int(base.rsplit(":", 1)[1])
        try:
            assert isinstance(_call(base, headers, "/api/history?limit=500"), list)
            assert _call(base, headers, "/api/stats")
            _call(base, headers, "/api/queue/restore", {})
            for name in ("playlist", "playlist-slow"):
                _call(base, headers, "/api/download", {"url": f"{media_site}/{name}", "mode": "audio",
                                                       "audio_format": "mp3", "output_dir": str(downloads / f"run{i}")})
            time.sleep(rng.uniform(0.3, 4.0))
        finally:
            _kill(proc)

    # Started once more: everything queued then is offered, and finishes
    proc, base, headers = _start(env, stale_port=port)
    try:
        _call(base, headers, "/api/queue/restore", {})
        _wait("the downloads to finish", lambda: not (s := _call(base, headers, "/api/queue/status"))["queued"]
              and not s["active"], timeout=300)
        status = _call(base, headers, "/api/queue/status")
        history = _call(base, headers, "/api/history?limit=500")
    finally:
        _kill(proc)
    assert not [j for j in status["jobs"] if j["status"] != "complete"], status["jobs"]
    saved = {h["file_path"] for h in history if h["status"] == "success"}
    on_disk = {str(p) for p in downloads.rglob("*.mp3")}
    odd = saved ^ on_disk
    rows = [{k: h.get(k) for k in ("file_path", "status", "title", "created_at")} for h in history
            if any(h.get("file_path") and Path(h["file_path"]).parent == Path(o).parent for o in odd)]
    assert saved == on_disk, (sorted(odd), rows)
    assert not list(downloads.rglob("*.part")) and not list(downloads.rglob("*.temp.*"))
