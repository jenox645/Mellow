"""#233 A: whether a download takes several items. It was guessed from the link's text ("list=",
"/playlist"), so one dead item stopped a SoundCloud set, a Bandcamp album or a channel, and ✕ on one of
its items did nothing. Now the Feed says what ANALYZE found, a sync's links are lists, a retried item is
one video, and only without any of that the link has to tell."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from mellow import downloader, jobs

LISTS = ["https://soundcloud.com/artist/sets/mix", "https://artist.bandcamp.com/album/first", "https://vimeo.com/showcase/123",
         "https://www.youtube.com/@channel/videos", "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv",
         "https://www.youtube.com/playlist?list=PLx", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLx"]
VIDEOS = ["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/shorts/dQw4w9WgXcQ",
          "https://soundcloud.com/artist/song", "https://artist.bandcamp.com/track/song", "https://vimeo.com/12345",
          "https://example.com/video.mp4", "not a link"]


def _ydl_opts(opts, url):
    made = {}
    downloader._apply_playlist_opts(made, opts, url)
    return made


@pytest.mark.parametrize("url", LISTS)
def test_a_link_nobody_analyzed_that_is_a_list(url):
    assert downloader._is_playlist_like({}, url)
    assert _ydl_opts({}, url)["ignoreerrors"] is True


@pytest.mark.parametrize("url", VIDEOS)
def test_a_link_nobody_analyzed_that_is_one_video(url):
    assert not downloader._is_playlist_like({}, url)
    assert _ydl_opts({"skip_shorts": True}, url) == {}        # a single pasted link is never filtered


def test_what_analyze_found_wins_over_the_links_text():
    a_set = "https://example.com/sets/S"
    assert not downloader._is_playlist_like({}, a_set)
    assert downloader._is_playlist_like({"is_playlist": True}, a_set)
    assert "match_filter" in _ydl_opts({"is_playlist": True, "skip_items": ["x"]}, a_set)     # ✕ works
    # "/playlist" in the name of one video's page
    assert not downloader._is_playlist_like({"is_playlist": False}, "https://example.com/playlist-of-the-week.mp4")
    assert downloader._is_playlist_like({"is_playlist": False, "playlist_items": "1,3"}, a_set)
    for junk in (None, "yes", 1):
        assert not downloader._is_playlist_like({"is_playlist": junk}, a_set)


def test_the_download_route_passes_on_what_the_feed_knows(client):
    seen = []
    with patch("mellow.downloader.download_video", side_effect=lambda url, d, opts, cb, *a, **k: seen.append(dict(opts)) or "success"):
        for sent in ({"is_playlist": True}, {"is_playlist": False}, {}, {"is_playlist": "yes"}):
            client.post("/api/download", json={"url": "https://example.com/sets/S", **sent})
        jobs.manager.wait_idle(10)
    assert [o.get("is_playlist") for o in seen] == [True, False, None, None]


def test_a_sync_is_a_list_and_a_retried_item_one_video(client, tmp_path):
    seen = []
    with patch("mellow.downloader.download_video", side_effect=lambda url, d, opts, cb, *a, **k: seen.append((url, dict(opts))) or "success"):
        manager = jobs.manager
        sync = manager.enqueue("https://example.com/sets/S", str(tmp_path), {"mode": "library"}, job_type="sync", label="Sync — S")
        feed = manager.enqueue("https://example.com/sets/S", str(tmp_path), {"is_playlist": True, "playlist_items": "1-3"})
        manager.wait_idle(10)
        manager.retry(sync["id"], "https://example.com/item")
        manager.retry(feed["id"], "https://example.com/item")
        manager.retry(feed["id"])                                            # the whole job, as it was
        manager.wait_idle(10)
    assert [(o["is_playlist"], o.get("playlist_items", "")) for _, o in seen] == [
        (True, ""), (True, "1-3"), (False, ""), (False, ""), (True, "1-3")]
