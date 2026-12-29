"""Retries wait for the network, and no download leaves out a piece it didn't get."""
import threading
import time
from pathlib import Path

import pytest
import yt_dlp

from mellow import downloader


def _opts(**opts) -> dict:
    return downloader._build_ydl_opts("https://example.com/v", Path("/tmp/out"), opts, ffmpeg=None,
                                      want_audio=False, embed_thumb=False, warn=lambda *a: None)[0]


def test_a_missing_piece_is_never_left_out():
    assert _opts()["skip_unavailable_fragments"] is False
    assert _opts(mode="library")["skip_unavailable_fragments"] is False


def test_pieces_are_retried_as_often_as_files():
    assert (_opts(retries=5)["retries"], _opts(retries=5)["fragment_retries"]) == (5, 5)
    assert _opts(retries=0)["fragment_retries"] == 0


def test_each_wait_is_longer_up_to_a_limit(monkeypatch):
    waited = []
    stop = threading.Event()
    monkeypatch.setattr(stop, "wait", lambda secs: waited.append(secs))
    for n in range(8):
        # What yt-dlp would sleep on top of it, deaf to CANCEL: nothing
        assert not downloader._retry_wait(stop, n=n)
    assert waited == [2, 4, 8, 16, 30, 30, 30, 30]


def test_cancel_ends_the_wait():
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    started = time.monotonic()
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        downloader._retry_wait(stop, n=5)
    assert time.monotonic() - started < 2
