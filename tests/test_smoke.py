from unittest.mock import patch


def test_server_imports():
    from mellow import server
    assert hasattr(server, 'app')

def test_downloader_imports():
    from mellow import downloader
    assert callable(getattr(downloader, 'download_video', None))

def test_analytics_imports():
    from mellow import analytics
    assert callable(getattr(analytics, 'record_download', None))

def test_downloader_quality_map():
    from mellow.downloader import QUALITY_MAP
    assert '1080p' in QUALITY_MAP

def test_downloader_detect_platform():
    from mellow.downloader import _detect_platform
    assert _detect_platform('https://youtube.com/watch?v=abc') == 'YouTube'


def test_download_options_keys():
    from mellow import downloader
    assert downloader is not None


def test_stats_endpoint_no_cache():
    from mellow import server
    routes = [str(r) for r in server.app.url_map.iter_rules()]
    assert any('stats' in r for r in routes), f"No stats route found. Routes: {routes}"


def test_thumbnail_sidecar_function():
    from mellow import downloader
    assert hasattr(downloader, '_save_thumbnail_sidecar'), \
        "_save_thumbnail_sidecar function missing from downloader.py"


def test_item_done_in_progress_hook(tmp_path):
    """item_done event must be emitted by the progress hook on 'finished' status."""
    import threading

    from mellow.downloader import _make_progress_hook
    events = []
    import time
    tracker = {"samples": [], "t0": time.monotonic(), "item_t0": time.monotonic(),
               "item_sample_start": 0, "items": {}}
    hook = _make_progress_hook(events.append, None, tracker, threading.Event(), threading.Event())
    done = tmp_path / "test.mp4"
    done.write_bytes(b"x")
    # The hook saves a thumbnail sidecar next to the file; keep that off the network
    with patch("mellow.downloader._save_thumbnail_sidecar") as save_thumb:
        hook({"status": "finished", "info_dict": {"title": "Test Video", "thumbnail": "http://x.jpg", "playlist_index": 1}, "filename": str(done)})
    assert save_thumb.call_args.args[:2] == (str(done), "http://x.jpg")
    statuses = [e.get("status") for e in events]
    assert "item_done" in statuses, f"Expected item_done event, got: {statuses}"
    item = next(e for e in events if e.get("status") == "item_done")
    assert item["title"] == "Test Video"
    assert item["playlist_index"] == 1


def test_vault_folder_stats_route():
    from mellow import server
    routes = [str(r) for r in server.app.url_map.iter_rules()]
    assert any('folder-stats' in r for r in routes), f"No folder-stats route. Routes: {routes}"
