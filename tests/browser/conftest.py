"""Fixtures for the browser smoke tests: the app, a media site, a browser.

The app (mellow.server) and a small media site run in this process on free
ports; the media site serves clips ffmpeg makes once per session, so no test
touches the network. Every test gets the root conftest's temp config/DB and
downloads into its own folder. Needs a built frontend (static/), ffmpeg and
Playwright's Chromium:

    python build_setup.py --frontend-only
    pip install playwright && python -m playwright install chromium
    python -m pytest tests/browser -m browser
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask, Response, abort, request, send_from_directory
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[2]
# The sandbox image ships a Chromium Playwright can drive; elsewhere the
# browser comes from `python -m playwright install chromium`
LOCAL_CHROMIUM = Path("/opt/pw-browsers/chromium")
SLOW_CHUNK = 64 * 1024
SLOW_CHUNK_DELAY_SECS = 0.25
CRAWL_CHUNK = 16 * 1024          # /crawl/: slow enough to stop the app mid-file
DROP_AFTER = 300 * 1024          # /drop/: each answer ends this far in

CLIPS = {            # name: (seconds, test pattern)
    "clip": (2, "testsrc"),
    "second": (3, "smptebars"),
    "third": (2, "rgbtestsrc"),
    "long": (40, "testsrc2"),     # served slowly, for cancel
}


CI_WORKERS = 3       # the runner has 4 cores; one after the other these tests took 19 of the job's 20 minutes


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config):
    """In CI several test files run at once, each worker with its own app, ports and folders.
    `-n 0` turns that off, `-n 4` does it anywhere."""
    if not os.environ.get("CI") or "PYTEST_XDIST_WORKER" in os.environ or hasattr(config, "workerinput"):
        return      # a worker starting workers of its own never ends
    if config.pluginmanager.hasplugin("xdist") and config.option.numprocesses is None:
        config.option.numprocesses = CI_WORKERS
        config.option.dist = "loadfile"


def signed_in() -> dict:
    """The headers the app's own page sends with an API call (session.py)."""
    from mellow import session
    sid, token = session.new_session()
    return {"Cookie": f"{session.COOKIE}={sid}", session.HEADER: token}


def _serve(app: Flask) -> tuple[str, callable]:
    server = make_server("127.0.0.1", 0, app, threaded=True)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return f"http://127.0.0.1:{server.server_port}", server.shutdown


def _make_clips(folder: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.fail("the browser tests need ffmpeg on PATH to make their media")
    for name, (secs, pattern) in CLIPS.items():
        subprocess.run([
            ffmpeg, "-v", "error", "-y",
            "-f", "lavfi", "-i", f"{pattern}=size=160x120:rate=15:duration={secs}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart",
            str(folder / f"{name}.mp4"),
        ], check=True)


# DASH videos: video and audio as separate streams, like YouTube, so a
# download merges two parts. Audio requests for the names in here fail (403).
DASH_CLIPS = ("dash-one", "dash-two")
DASH_AUDIO_REFUSED: set[str] = set()

# A title longer than a file name may be: 330 bytes in UTF-8 (the limit is
# 255 on Linux and macOS) and long enough to break Windows' 260-character path
LONG_TITLE = "とても長いタイトルのテスト動画です" * 6 + " – part ①"

# Saved as it is, this one is a hidden file on Linux and macOS
DOTTED_TITLE = "...Baby One More Time"


def _make_dash(folder: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    for i, name in enumerate(DASH_CLIPS):
        out = folder / name
        out.mkdir()
        subprocess.run([
            ffmpeg, "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=160x120:rate=15:duration=2",
            "-f", "lavfi", "-i", f"sine=frequency={440 + 220 * i}:duration=2",
            # A keyframe each second: the 1 s segments the manifest promises. Without, the video
            # came out as one segment and every later one asked for was a 404 (#133)
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "15", "-sc_threshold", "0",
            "-c:a", "aac", "-b:a", "64k", "-shortest", "-map", "0:v", "-map", "1:a",
            "-f", "dash", "-seg_duration", "1", "-use_template", "1", "-use_timeline", "0",
            "-adaptation_sets", "id=0,streams=v id=1,streams=a", "manifest.mpd",
        ], check=True, cwd=out)   # relative: on Windows the muxer wrote the segments next to where it ran, not next to the manifest


@pytest.fixture(scope="session")
def media_site(tmp_path_factory):
    """A tiny video site: /<name>.mp4, /slow/<name>.mp4, /playlist (three clips),
    /sets/<name> (three items, one gone: a list whose link doesn't say so),
    /playlist-slow (three clips served slowly), /playlist-long-first (a slow
    long clip, then two quick ones) and
    /playlist-dash (two videos with separate audio, see DASH_AUDIO_REFUSED),
    /playlist-crash (three quick clips, then the long one crawling) and
    /titled/<name> (a page whose one video is named LONG_TITLE), /dotted/<name> (DOTTED_TITLE),
    /drop/<name>.mp4 (every answer cut short: a dropped connection),
    /claims/<secs>/<name> (a page that says its video lasts `secs`) and
    /playlist-big/<count> (that many items, each the quick clip at its own link)."""
    folder = tmp_path_factory.mktemp("media")
    _make_clips(folder)
    _make_dash(folder)
    site = Flask("media_site")

    @site.route("/<name>.mp4")
    def media(name):
        return send_from_directory(folder, f"{name}.mp4", conditional=True)

    @site.route("/slow/<name>.mp4")
    def slow(name):
        path = folder / f"{name}.mp4"
        if not path.exists():
            abort(404)

        def chunks():
            with open(path, "rb") as f:
                while chunk := f.read(SLOW_CHUNK):
                    yield chunk
                    time.sleep(SLOW_CHUNK_DELAY_SECS)
        return Response(chunks(), mimetype="video/mp4",
                        headers={"Content-Length": str(path.stat().st_size)})

    @site.route("/crawl/<name>.mp4")
    def crawl(name):
        """Like /slow/, slower: the app can be stopped in the middle of the file"""
        path = folder / f"{name}.mp4"
        if not path.exists():
            abort(404)

        def chunks():
            with open(path, "rb") as f:
                while chunk := f.read(CRAWL_CHUNK):
                    yield chunk
                    time.sleep(SLOW_CHUNK_DELAY_SECS)
        return Response(chunks(), mimetype="video/mp4",
                        headers={"Content-Length": str(path.stat().st_size)})

    @site.route("/drop/<name>.mp4")
    def drop(name):
        """Every answer ends DROP_AFTER bytes in, before its Content-Length: a
        connection dropped mid-download (or gone stale during a long PAUSE).
        A client that asks again from where it got to (Range) gets the rest."""
        path = folder / f"{name}.mp4"
        if not path.exists():
            abort(404)
        data = path.read_bytes()
        m = re.match(r"bytes=(\d+)-", request.headers.get("Range", ""))
        start = int(m.group(1)) if m else 0
        headers = {"Content-Length": str(len(data) - start), "Accept-Ranges": "bytes",
                   "Connection": "close"}
        if m:
            headers["Content-Range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"
        return Response(iter([data[start:start + DROP_AFTER]]), status=206 if m else 200,
                        mimetype="video/mp4", headers=headers)

    @site.route("/claims/<int:secs>/<name>")
    def claims(secs, name):
        """A page that says (JSON-LD, as a video site does) its video lasts `secs`
        seconds, whatever /<name>.mp4 really lasts: a clip of it comes out as
        short as when ffmpeg's input ended early for good."""
        meta = {"@context": "https://schema.org", "@type": "VideoObject", "name": f"Claims {secs}s",
                "contentUrl": f"{request.host_url}{name}.mp4", "duration": f"PT{secs}S", "uploadDate": "2026-01-01"}
        return (f"<html><head><title>Claims {secs}s</title>"
                f'<script type="application/ld+json">{json.dumps(meta)}</script></head><body></body></html>')

    @site.route("/playlist-crash")
    def playlist_crash():
        return ("<html><head><title>Crash Mix</title></head><body>"
                '<video src="/clip.mp4"></video><video src="/second.mp4"></video>'
                '<video src="/third.mp4"></video><video src="/crawl/long.mp4"></video></body></html>')

    @site.route("/playlist")
    def playlist():
        return ("<html><head><title>Test Mix</title></head><body>"
                '<video src="/clip.mp4"></video><video src="/second.mp4"></video>'
                '<video src="/third.mp4"></video></body></html>')

    @site.route("/sets/<name>")
    def a_set(name):
        """A list whose link doesn't say so (a SoundCloud set, a channel): the second item is gone,
        ("slow") the first comes slowly, or ("middle") the third crawls in after a quick one and a dead one."""
        items = {"slow": ("/slow/long.mp4", "/second.mp4", "/third.mp4"),
                 "middle": ("/clip.mp4", "/gone.mp4", "/crawl/long.mp4", "/second.mp4", "/third.mp4"),
                 }.get(name, ("/clip.mp4", "/gone.mp4", "/third.mp4"))
        return (f"<html><head><title>Set {name}</title></head><body>"
                + "".join(f'<video src="{src}"></video>' for src in items) + "</body></html>")

    @site.route("/playlist-slow")
    def playlist_slow():
        return ("<html><head><title>Slow Mix</title></head><body>"
                '<video src="/slow/clip.mp4"></video><video src="/slow/second.mp4"></video>'
                '<video src="/slow/long.mp4"></video></body></html>')

    @site.route("/playlist-long-first")
    def playlist_long_first():
        return ("<html><head><title>Long First</title></head><body>"
                '<video src="/slow/long.mp4"></video><video src="/clip.mp4"></video>'
                '<video src="/second.mp4"></video></body></html>')

    @site.route("/playlist-big/<int:count>")
    def playlist_big(count):
        """`count` items, each its own link (/n/<i>.mp4, the quick clip): a big playlist"""
        return (f"<html><head><title>Big Mix {count}</title></head><body>"
                + "".join(f'<video src="/n/{i:04d}.mp4"></video>' for i in range(1, count + 1))
                + "</body></html>")

    @site.route("/n/<name>.mp4")
    def numbered(name):
        return send_from_directory(folder, "clip.mp4", conditional=True)

    @site.route("/titled/<name>")
    def titled(name):
        return (f"<html><head><title>{LONG_TITLE}</title></head><body>"
                f'<video src="/{name}.mp4"></video></body></html>')

    @site.route("/dotted/<name>")
    def dotted(name):
        """A page whose one video's title starts with dots: DOTTED_TITLE."""
        return (f"<html><head><title>{DOTTED_TITLE}</title></head><body>"
                f'<video src="/{name}.mp4"></video></body></html>')

    @site.route("/intro/<name>")
    def intro(name):
        """Every clip under one title: different videos, the same file name."""
        return ('<html><head><title>Intro</title></head><body>'
                f'<video src="/{name}.mp4"></video></body></html>')

    @site.route("/dash/<name>/<path:file>")
    def dash(name, file):
        if name not in DASH_CLIPS:
            abort(404)
        if name in DASH_AUDIO_REFUSED and "stream1" in file:
            abort(403)
        return send_from_directory(folder / name, file, conditional=True)

    @site.route("/playlist-dash")
    def playlist_dash():
        return ("<html><head><title>Dash Mix</title></head><body>"
                + "".join(f'<video src="/dash/{n}/manifest.mpd"></video>' for n in DASH_CLIPS)
                + "</body></html>")

    url, stop = _serve(site)
    yield url
    stop()


@pytest.fixture(scope="session")
def app_url(tmp_path_factory):
    if not (ROOT / "static" / "app.bundle.js").exists():
        pytest.fail("static/ isn't built: run `python build_setup.py --frontend-only` first")
    from mellow import server, session
    # This session-scoped fixture runs before the per-test isolation (tests/conftest.py), so
    # init_app()'s init_db() would migrate the developer's real ~/.mellow_dlp.duckdb (and fail
    # while MellowDLP is open, which holds it locked). Each test gets its own DB afterwards.
    with patch("mellow.analytics.DB_PATH", tmp_path_factory.mktemp("app") / "analytics.duckdb"):
        flask_app = server.init_app()
    url, stop = _serve(flask_app)
    session.start_instance(int(url.rsplit(":", 1)[1]), publish=False)
    yield url
    stop()


@pytest.fixture(scope="session")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        exe = os.environ.get("MELLOW_CHROMIUM") or (str(LOCAL_CHROMIUM) if LOCAL_CHROMIUM.exists() else None)
        b = pw.chromium.launch(executable_path=exe)
        yield b
        b.close()


@pytest.fixture
def downloads(isolated_user_files):
    """This test's download folder, set as the app's output_dir."""
    from mellow import config
    folder = isolated_user_files / "Downloads"
    folder.mkdir()
    # A settled install: What's new was already seen (its own test says otherwise)
    from mellow.version import APP_VERSION
    config.update_config(lambda c: c.update(output_dir=str(folder), last_seen_version=APP_VERSION))
    return folder


@pytest.fixture
def short_waits(monkeypatch):
    """The waits between retries are 2, 4, 8 s: for the tests of what comes after them, a
    twentieth of that. tests/browser/test_network_drop.py has the real ones."""
    from mellow import downloader, fetch
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 0.1)
    monkeypatch.setattr(fetch, "RETRY_WAIT_SECS", 0.1)


@pytest.fixture
def page(browser, app_url, downloads):
    """The app in a fresh browser context. Fails the test on any page error
    or a request that leaves this machine."""
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
    page.on("request", lambda r: r.url.startswith(("http://127.0.0.1", "data:", "blob:"))
            or problems.append(f"external request: {r.url}"))
    # Signed in as MellowDLP signs its own window in (session.py)
    from mellow import session
    page.goto(f"{app_url}/launch?t={session.launch_token()}")
    # A click skips the start screen's minimum time. It goes to that screen alone, never to the page
    page.locator(".loading-screen, .nav-item").first.wait_for()
    page.evaluate("document.querySelector('.loading-screen')?.click()")
    page.locator(".nav-item").first.wait_for()
    yield page
    context.close()
    assert not problems, "\n".join(problems)
