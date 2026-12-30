"""GET FFMPEG and MellowDLP's own update when the connection goes away: a short drop is
waited out and the download goes on from where it was, a long one ends with a clear error."""
import hashlib
import http.server
import io
import random
import ssl
import tarfile
import threading
import time
from unittest.mock import patch
from urllib.error import URLError

import pytest

from mellow import fetch, ffmpeg_install, ffmpeg_locate

NAME = "ffmpeg-n9.0-latest-linux64-gpl-9.0.tar.xz"
CHUNK = 64 * 1024


def ffmpeg_build(seed: int = 1, size: int = 3_000_000) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tf:
        for name, data in {"bin/ffmpeg": b'#!/bin/sh\necho "ffmpeg version 9.0-test"\n',
                           "bin/ffprobe": b'#!/bin/sh\necho "ffprobe version 9.0-test"\n',
                           "doc/x": random.Random(seed).randbytes(size)}.items():
            info = tarfile.TarInfo("ffmpeg-n9.0/" + name)
            info.size, info.mode = len(data), 0o755
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class BuildSite(http.server.ThreadingHTTPServer):
    """checksums.sha256 and one build. The connection goes away for `down` seconds: at the
    checksum list (at="sums") or once `at` (a share) of the build is sent. `hang`: nothing
    answers any more, instead of connections being closed. `ranges`: can go on part-way."""
    daemon_threads = True

    def __init__(self, build: bytes, down: float = 0, at: float | str = 0.5, hang=False, ranges=True, pace=0.0):
        self.build, self.down, self.at, self.hang, self.ranges, self.pace = build, down, at, hang, ranges, pace
        self.sums = f"{hashlib.sha256(build).hexdigest()}  {NAME}\n".encode()
        self.since, self.asked, self.sent, self.tag = None, [], 0, '"one"'
        self.on_drop = lambda: None
        super().__init__(("127.0.0.1", 0), BuildHandler)
        self.url = f"http://127.0.0.1:{self.server_address[1]}/"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def gone(self, now: bool) -> bool:
        if now and self.down and self.since is None:
            self.since = time.monotonic()
            self.on_drop()
        return self.since is not None and time.monotonic() < self.since + self.down

    def handle_error(self, request, client_address):
        pass    # the app hung up


class BuildHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _lose(self):
        while self.server.hang and self.server.gone(False):
            time.sleep(0.05)
        self.close_connection = True

    def do_GET(self):
        site, sums = self.server, self.path.endswith("sha256")
        start = self.headers.get("Range") if site.ranges else None
        site.asked.append("sums" if sums else self.headers.get("Range"))
        if site.gone(sums and site.at == "sums"):
            return self._lose()
        body = site.sums if sums else site.build
        begin = int(start[6:].split("-")[0]) if start else 0
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {begin}-{len(body) - 1}/{len(body)}")
        self.send_header("ETag", site.tag)
        self.send_header("Content-Length", str(len(body) - begin))
        self.end_headers()
        for i in range(begin, len(body), CHUNK):
            if site.gone(not sums and site.at != "sums" and i > len(body) * site.at):
                return self._lose()
            self.wfile.write(body[i:i + CHUNK])
            site.sent += len(body[i:i + CHUNK])
            time.sleep(0 if sums else site.pace)


@pytest.fixture
def site():
    made = []

    def make(*args, **kwargs) -> BuildSite:
        made.append(BuildSite(*args, **kwargs))
        return made[-1]
    yield make
    for s in made:
        s.down = 0
        s.shutdown()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(fetch, "RETRY_WAIT_SECS", 0.1, raising=False)
    monkeypatch.setattr(fetch, "DOWNLOAD_CHUNK_BYTES", CHUNK)


def _install(site) -> list[dict]:
    events = []
    with patch("mellow.ffmpeg_install.build_platform", return_value="linux64"), \
            patch("mellow.ffmpeg_install._probe", return_value="ffmpeg version 9.0-test"), \
            patch("mellow.ffmpeg_install._EXE", ""), \
            patch("mellow.ffmpeg_install.FFMPEG_BUILDS_URL", site.url):
        ffmpeg_install.install(events.append)
    return events


def _on_disk() -> list[str]:
    managed = ffmpeg_locate.MANAGED_DIR
    return sorted(p.name for p in managed.parent.glob(managed.name + "*"))


BUILD = ffmpeg_build()


@pytest.mark.parametrize("hang", [False, True])
def test_a_short_drop_goes_on_from_where_it_was(site, monkeypatch, hang):
    monkeypatch.setattr(fetch, "DOWNLOAD_READ_TIMEOUT_SECS", 0.4)
    s = site(BUILD, down=0.3 if not hang else 0.6, hang=hang)
    events = _install(s)
    assert events[-1]["stage"] == "done", events[-1]
    assert any(e.get("waiting") for e in events)
    assert s.sent < len(BUILD) * 1.2 + len(s.sums)         # not from the beginning again
    pcts = [e["pct"] for e in events if e["stage"] == "downloading"]
    assert pcts == sorted(pcts) and pcts[-1] == 100
    assert _on_disk() == ["ffmpeg"]


def test_a_drop_at_the_checksum_list_is_waited_out_too(site):
    events = _install(site(BUILD, down=0.3, at="sums"))
    assert events[-1]["stage"] == "done", events[-1]
    assert events[0]["stage"] == "downloading"             # the click shows at once


@pytest.mark.parametrize("at", ["sums", 0.5])
def test_a_long_outage_is_a_clear_error_and_the_next_click_works(site, at):
    s = site(BUILD, down=3600, at=at)
    events = _install(s)
    assert events[-1] == {"status": "ffmpeg_install", "stage": "error", "message": fetch.CONNECTION_LOST}
    assert _on_disk() == [] and not ffmpeg_install.installing()
    s.down = 0
    assert _install(s)[-1]["stage"] == "done"
    assert _on_disk() == ["ffmpeg"]


def test_a_server_that_cannot_go_on_part_way_sends_it_again(site):
    s = site(BUILD, down=0.3, ranges=False)
    assert _install(s)[-1]["stage"] == "done"
    assert s.sent > len(BUILD) * 1.4


def test_another_build_published_meanwhile_is_never_joined_to_the_first(site, tmp_path):
    s = site(BUILD, down=0.3)
    other = ffmpeg_build(2)

    def publish():
        s.build, s.tag = other, '"two"'
    s.on_drop = publish
    sha = fetch.download(s.url + NAME, tmp_path / "f", 0, lambda pct: None)
    assert (tmp_path / "f").read_bytes() == other and sha == hashlib.sha256(other).hexdigest()


def test_a_line_that_keeps_dropping_gets_there(site, tmp_path):
    """The retries are for one drop, not for the whole download."""
    s = site(BUILD, down=0.05, at=0)
    s.gone = lambda now, real=s.gone: s.sent // 300_000 > len(s.asked) - 1
    sha = fetch.download(s.url + NAME, tmp_path / "f", 0, lambda pct: None)
    assert sha == hashlib.sha256(BUILD).hexdigest() and len(s.asked) > 6


@pytest.mark.parametrize("failure", [
    URLError(ssl.SSLCertVerificationError("certificate has expired")), ValueError("a bug")])
def test_what_waiting_cannot_help_fails_at_once(tmp_path, failure):
    with patch("mellow.fetch.urlopen", side_effect=failure) as asked, pytest.raises(type(failure)):
        fetch.download("http://x/", tmp_path / "f", 0, lambda pct: None)
    assert asked.call_count == 1


def test_a_full_disk_is_not_a_lost_connection(site):
    s = site(BUILD)
    with patch("mellow.fetch.open", create=True) as opened:
        opened.return_value.__enter__.return_value.write.side_effect = OSError(28, "No space left on device")
        events = _install(s)
    assert events[-1]["message"] == "The download couldn't be saved: No space left on device"
    assert len(s.asked) == 2


@pytest.mark.parametrize("at", ["sums", 0.5])
@pytest.mark.parametrize("hang", [False, True])     # waiting to ask again / waiting for an answer
def test_cancel_ends_it_at_once(site, monkeypatch, client, at, hang):
    monkeypatch.setattr(fetch, "RETRY_WAIT_SECS", 30)
    s, took = site(BUILD, down=3600, at=at, hang=hang), []

    def cancel():
        time.sleep(0.3)
        took.append(time.monotonic())
        assert client.post("/api/ffmpeg/install/cancel", json={}).get_json() == {"cancelled": True}
    s.on_drop = lambda: threading.Thread(target=cancel).start()
    events = _install(s)
    assert time.monotonic() - took[0] < 1
    assert events[-1] == {"status": "ffmpeg_install", "stage": "cancelled"}
    assert _on_disk() == []
    assert client.post("/api/ffmpeg/install/cancel", json={}).get_json() == {"cancelled": False}
    s.down = 0
    assert _install(s)[-1]["stage"] == "done"       # an old CANCEL doesn't stop the next one


@pytest.mark.parametrize("ends", ["cancelled", "error", "done"])
def test_its_last_event_comes_when_it_is_really_over(site, ends):
    """The page offers GET FFMPEG again with that event: a click right then was told
    "already being installed" while the cancelled one still cleared up."""
    s = site(BUILD if ends != "error" else ffmpeg_build(size=1), down=3600 if ends == "cancelled" else 0)
    if ends == "error":
        s.sums = s.sums.replace(s.sums[:8], b"00000000")
    s.on_drop = ffmpeg_install.cancel
    seen = []

    def push(event):
        seen.append((event["stage"], ffmpeg_install.installing(), _on_disk()))
    with patch("mellow.ffmpeg_install.build_platform", return_value="linux64"), \
            patch("mellow.ffmpeg_install._probe", return_value="ffmpeg version 9.0-test"), \
            patch("mellow.ffmpeg_install._EXE", ""), \
            patch("mellow.ffmpeg_install.FFMPEG_BUILDS_URL", s.url):
        ffmpeg_install.install(push)
    assert seen[-1] == (ends, False, ["ffmpeg"] if ends == "done" else [])


def test_what_a_killed_install_left_is_tidied_at_the_next_start():
    managed = ffmpeg_locate.MANAGED_DIR
    old, new, part = (managed.with_name(managed.name + s) for s in (".old", ".new", ".download"))
    for folder in (old, new):
        folder.mkdir()
        (folder / "ffmpeg").write_text(folder.name)
    part.write_bytes(b"half")
    ffmpeg_install.tidy()       # killed between the swap's two renames: the one it had goes back
    assert _on_disk() == ["ffmpeg"] and (managed / "ffmpeg").read_text() == old.name
    ffmpeg_install.tidy()
    assert _on_disk() == ["ffmpeg"]
