"""The connection goes away for a few seconds while a video that comes in pieces (HLS, as
on many sites) downloads. The file is whole or the download failed: it was "complete" with
the pieces of those seconds missing. The app's server, yt-dlp and ffmpeg are the real ones."""
import http.server
import shutil
import subprocess
import threading
import time

import pytest

from mellow import downloader, server
from tests.browser.test_faults import _download, _terminal

pytestmark = pytest.mark.browser

SECS = 16   # one piece a second


class PieceSite(http.server.ThreadingHTTPServer):
    """/v.m3u8 and its pieces. `down`: from the first request for piece 5 on, every
    connection is dropped for that many seconds. `gone`: piece 5 is a 404."""
    daemon_threads = True

    def __init__(self, folder, down: float = 0, gone: bool = False):
        self.folder, self.down, self.gone = folder, down, gone
        self.since = None
        self.dropped = threading.Event()
        super().__init__(("127.0.0.1", 0), PieceHandler)
        self.link = f"http://127.0.0.1:{self.server_address[1]}/v.m3u8"
        threading.Thread(target=self.serve_forever, daemon=True).start()


class PieceHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        site, name = self.server, self.path.rsplit("/", 1)[-1]
        if name == "s05.ts" and site.since is None:
            site.since = time.monotonic()
        if site.since is not None and time.monotonic() < site.since + site.down:
            site.dropped.set()
            self.close_connection = True
            return   # no answer at all
        file = site.folder / name
        if not file.is_file() or (site.gone and name == "s05.ts"):
            self.send_error(404)
            return
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.apple.mpegurl" if name.endswith("m3u8") else "video/mp2t")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()


@pytest.fixture(scope="module")
def pieces(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pieces")
    subprocess.run([
        shutil.which("ffmpeg"), "-v", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc=size=160x120:rate=15:duration={SECS}",
        "-f", "lavfi", "-i", f"sine=duration={SECS}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "15", "-sc_threshold", "0",
        "-c:a", "aac", "-hls_time", "1", "-hls_list_size", "0", "-hls_segment_filename", "s%02d.ts", "v.m3u8",
    ], check=True, cwd=folder)
    return folder


def _length(file) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(file)],
                         capture_output=True, text=True, encoding="utf-8").stdout
    return float(out)


def _body(site, folder) -> dict:
    return {"url": site.link, "format": "video", "quality": "best", "output_dir": str(folder)}


# At once (Config's default is 4), or one after the other
@pytest.fixture(params=[1, 4])
def at_once(request, client):
    assert client.post("/api/config", json={"concurrent_fragments": request.param}).status_code == 200


def test_a_drop_of_a_few_seconds_is_waited_out(client, pieces, tmp_path, at_once):
    """The three retries used to be over within milliseconds."""
    site = PieceSite(pieces, down=4)
    try:
        end = _terminal(_download(client, _body(site, tmp_path)))
    finally:
        site.shutdown()
    assert site.dropped.is_set()
    assert end["status"] == "complete", end
    assert abs(_length(tmp_path / "v.mp4") - SECS) < 1


def test_a_longer_drop_is_an_error_and_retry_finishes_the_file(client, pieces, tmp_path, at_once, monkeypatch):
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 0.05)
    site = PieceSite(pieces, down=3600)
    try:
        end = _terminal(_download(client, _body(site, tmp_path)))
        assert (end["status"], end.get("code")) == ("error", "network"), end
        assert not (tmp_path / "v.mp4").exists()
        site.down = 0
        assert _terminal(_download(client, _body(site, tmp_path)))["status"] == "complete"
    finally:
        site.shutdown()
    assert abs(_length(tmp_path / "v.mp4") - SECS) < 1


def test_a_piece_the_site_no_longer_has_is_an_error(client, pieces, tmp_path, at_once, monkeypatch):
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 0.05)
    site = PieceSite(pieces, gone=True)
    try:
        end = _terminal(_download(client, _body(site, tmp_path)))
    finally:
        site.shutdown()
    assert (end["status"], end.get("code")) == ("error", "not_found"), end
    assert not (tmp_path / "v.mp4").exists()


def test_cancel_ends_the_wait_for_the_network(client, pieces, tmp_path, at_once, monkeypatch):
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 30)
    site = PieceSite(pieces, down=3600)
    pushed = []

    def cancel():
        assert site.dropped.wait(20)
        time.sleep(0.5)
        pushed.append(time.monotonic())
        for job in client.get("/api/queue/status").get_json()["jobs"]:
            client.post("/api/cancel", json={"job_id": job["id"]})

    t = threading.Thread(target=cancel)
    t.start()
    q = server._sse_subscribe()
    try:
        client.post("/api/download", json=_body(site, tmp_path))
        ended = None
        while ended is None and (not pushed or time.monotonic() < pushed[0] + 10):
            event = q.get(timeout=25)
            if event.get("status") in ("complete", "error", "cancelled"):
                ended = event["status"], time.monotonic()
    finally:
        t.join()
        server._sse_unsubscribe(q)
        site.shutdown()
    assert ended[0] == "cancelled" and ended[1] - pushed[0] < 3
