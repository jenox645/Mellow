"""DOWNLOAD starts from what ANALYZE extracted (#179).

DOWNLOAD used to extract the video a second time: the same requests and, on
YouTube, the player's JavaScript challenge solved again, seconds before the
first byte. The site here counts the requests for a video's page: one ANALYZE
and one DOWNLOAD read it once. Its media links can go stale like a CDN's
(`expire()`): a download whose kept links fail extracts again from the URL."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mellow import analytics, config, downloader

MEDIA = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 64   # what is served, byte for byte


@pytest.fixture
def site():
    state = {"pages": 0, "token": 1, "refused": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server's name)
            if self.path.startswith("/watch/"):
                state["pages"] += 1
                name = self.path.rsplit("/", 1)[-1]
                body = (f"<html><head><title>{name}</title></head><body>"
                        f'<video src="/media/{name}.mp4?t={state["token"]}"></video></body></html>').encode()
                kind = "text/html"
            elif self.path.startswith("/media/"):
                if not self.path.endswith(f"?t={state['token']}"):
                    state["refused"] += 1
                    self.send_error(403)
                    return
                body, kind = MEDIA, "video/mp4"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def expire():
        state["token"] += 1   # every link handed out so far now answers 403
    yield base, state, expire
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def _empty_cache():
    downloader.analysed.clear()
    yield
    downloader.analysed.clear()


def _analyze(url, cfg=None):
    return downloader.get_video_info(url, cookie_opts=config.request_settings(cfg or config.load_config()))


def _download(url, folder, cfg=None, **opts):
    events = []
    cfg = cfg or config.load_config()
    status = downloader.download_video(url, str(folder), {
        "mode": "video", "quality": "best", "container": "mp4",
        # A plain file: nothing for ffmpeg to do, with or without it
        "embed_thumbnail": False, "embed_metadata": False, "embed_chapters": False,
        **config.download_settings(cfg), **opts}, events.append)
    return status, events


def test_download_after_analyze_reads_the_page_once(site, tmp_path):
    base, state, _ = site
    url = f"{base}/watch/clip"
    assert _analyze(url)["title"].startswith("clip")
    assert state["pages"] == 1
    status, events = _download(url, tmp_path)
    assert status == "success", events
    assert state["pages"] == 1, "DOWNLOAD extracted the video again"
    saved = next(e for e in events if e["status"] == "complete")
    assert open(saved["file_path"], "rb").read() == MEDIA
    # The history row as before
    assert analytics.find_previous_download([url], None)["file_path"] == saved["file_path"]


def test_the_same_file_comes_out_with_or_without_the_analysis(site, tmp_path):
    base, state, _ = site
    url = f"{base}/watch/same"
    _download(url, tmp_path / "fresh")
    _analyze(url)
    pages = state["pages"]
    _download(url, tmp_path / "reused")
    assert state["pages"] == pages
    fresh, reused = (sorted(p.name for p in (tmp_path / d).iterdir()) for d in ("fresh", "reused"))
    assert fresh == reused and len(fresh) == 1
    assert (tmp_path / "fresh" / fresh[0]).read_bytes() == (tmp_path / "reused" / fresh[0]).read_bytes() == MEDIA


def test_stale_links_are_extracted_again_from_the_url(site, tmp_path):
    base, state, expire = site
    url = f"{base}/watch/stale"
    _analyze(url)
    expire()
    status, events = _download(url, tmp_path)
    assert status == "success", events
    assert state["refused"] >= 1, "the kept link was never tried"
    assert state["pages"] == 2
    assert [e["status"] for e in events].count("complete") == 1
    assert not [e for e in events if e["status"] == "error"]
    assert [p.read_bytes() for p in tmp_path.glob("*.mp4")] == [MEDIA]
    # Forgotten: the next download doesn't try the stale links first
    refused = state["refused"]
    _download(url, tmp_path / "again")
    assert state["refused"] == refused and state["pages"] == 3


def test_other_network_settings_extract_again(site, tmp_path):
    base, state, _ = site
    url = f"{base}/watch/ipv4"
    _analyze(url)
    cfg = {**config.load_config(), "force_ipv4": True}
    assert _download(url, tmp_path, cfg)[0] == "success"
    assert state["pages"] == 2


def test_an_old_analysis_is_not_used(site, tmp_path, monkeypatch):
    base, state, _ = site
    url = f"{base}/watch/old"
    _analyze(url)
    later = time.monotonic() + downloader.ANALYSIS_REUSE_SECS + 1
    monkeypatch.setattr(downloader.time, "monotonic", lambda: later)
    assert _download(url, tmp_path)[0] == "success"
    assert state["pages"] == 2


def test_a_playlist_like_download_extracts_as_before(site, tmp_path):
    base, state, _ = site
    url = f"{base}/watch/vault"
    _analyze(url)
    # A Feed download into a vault folder runs in library mode (archive, ignoreerrors)
    assert _download(url, tmp_path, mode="library")[0] == "success"
    assert state["pages"] == 2


def test_only_single_videos_that_are_not_live_are_kept():
    params = {"socket_timeout": 20}
    for info in ({"_type": "playlist", "entries": []}, {"_type": "url", "url": "https://x/v"},
                 {"id": "a", "formats": [{"url": "u"}], "is_live": True},
                 {"id": "a", "formats": [{"url": "u"}], "live_status": "is_upcoming"},
                 {"id": "a", "formats": []}):
        downloader.analysed.put("https://x/v", params, info)
        assert downloader.analysed.take("https://x/v", params) is None, info
    video = {"id": "a", "title": "A", "formats": [{"url": "u", "format_id": "18"}]}
    downloader.analysed.put("https://x/v", params, video)
    video["title"] = "changed after"           # what was kept is a copy
    first, _ = downloader.analysed.take("https://x/v", params)
    first["formats"].clear()                   # and each download gets its own
    second, _ = downloader.analysed.take("https://x/v", params)
    assert second["title"] == "A" and second["formats"] == [{"url": "u", "format_id": "18"}]
    assert downloader.analysed.take("https://x/v", {"socket_timeout": 20, "proxy": "socks5://p"}) is None


def test_only_the_newest_analyses_are_kept():
    params = {}
    for i in range(downloader.ANALYSIS_REUSE_KEEP + 2):
        downloader.analysed.put(f"https://x/{i}", params, {"id": str(i), "url": "u"})
    kept = [i for i in range(downloader.ANALYSIS_REUSE_KEEP + 2)
            if downloader.analysed.take(f"https://x/{i}", params)]
    assert kept == list(range(2, downloader.ANALYSIS_REUSE_KEEP + 2))


def test_a_cookie_file_changed_since_the_analysis_is_read_again(tmp_path):
    jar = tmp_path / "cookies.txt"
    jar.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    params = {"cookiefile": str(jar)}
    downloader.analysed.put("https://x/v", params, {"id": "v", "url": "u"})
    assert downloader.analysed.take("https://x/v", params)
    jar.write_text("# Netscape HTTP Cookie File\n.x\tTRUE\t/\tFALSE\t0\tsid\tnew\n", encoding="utf-8")
    assert downloader.analysed.take("https://x/v", params) is None
