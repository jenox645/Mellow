"""Faults during a real download (#147): the folder vanishes, the network drops, the drive
is read-only or full. Each ends in exactly one terminal event the UI can explain, and the
next download works. The yt-dlp, ffmpeg and files are real; the media comes from media_site."""
import http.server
import os
import queue
import shutil
import socketserver
import subprocess
import threading
import time
import urllib.request

import pytest

from mellow import server

pytestmark = pytest.mark.browser

TERMINAL = ("complete", "error", "cancelled")


def _download(client, body: dict, on_progress=None, timeout: float = 90) -> list[dict]:
    """POST /api/download and collect the job's events until its terminal one (and a
    moment after it: a second terminal event would be a bug)."""
    q = server._sse_subscribe()
    try:
        job_id = client.post("/api/download", json=body).get_json()["job_id"]
        events: list[dict] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                event = q.get(timeout=0.5)
            except queue.Empty:
                continue
            if event.get("job_id") != job_id:
                continue
            events.append(event)
            if on_progress and event.get("status") == "downloading":
                on_progress()
                on_progress = None
            if event.get("status") in TERMINAL:
                time.sleep(1.5)
                while not q.empty():
                    late = q.get()
                    if late.get("job_id") == job_id:
                        events.append(late)
                break
        return events
    finally:
        server._sse_unsubscribe(q)


def _terminal(events: list[dict]) -> dict:
    ends = [e for e in events if e.get("status") in TERMINAL]
    assert len(ends) == 1, [e.get("status") for e in events]
    return ends[0]


def _video(url: str, folder) -> dict:
    return {"url": url, "output_dir": str(folder), "mode": "video", "quality": "best", "container": "mp4"}


def _next_download_works(client, media_site, tmp_path) -> None:
    folder = tmp_path / "after"
    folder.mkdir()
    assert _terminal(_download(client, _video(f"{media_site}/clip.mp4", folder)))["status"] == "complete"
    assert (folder / "clip.mp4").stat().st_size > 0


@pytest.mark.parametrize("mode", ["video", "audio"])
def test_the_folder_deleted_mid_download_is_explained(client, media_site, tmp_path, mode):
    """Deleted, moved or its drive unplugged while the file was written: was a raw
    "Unable to rename file: [Errno 2] …" with no title, hint or code."""
    folder = tmp_path / "gone"
    folder.mkdir()
    body = {**_video(f"{media_site}/slow/long.mp4", folder), "mode": mode, "audio_format": "mp3"}
    end = _terminal(_download(client, body, on_progress=lambda: shutil.rmtree(folder)))
    assert (end["status"], end["code"]) == ("error", "folder_gone")
    assert end["title"] == "The download folder disappeared" and end["hint"]
    _next_download_works(client, media_site, tmp_path)


def _flaky_site(data: bytes, cut_after: int, cuts: int):
    """Serves one file; the first `cuts` answers stop after cut_after bytes (a dropped connection)."""
    left = {"cuts": cuts}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            asked = self.headers.get("Range")
            start = int(asked.split("=")[1].split("-")[0]) if asked else 0
            body = data[start:]
            self.send_response(206 if asked else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Accept-Ranges", "bytes")
            if asked:
                self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            self.end_headers()
            if left["cuts"] > 0:
                left["cuts"] -= 1
                self.wfile.write(body[:cut_after])
                self.wfile.flush()
                self.connection.shutdown(2)
                return
            self.wfile.write(body)

    site = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site


@pytest.mark.usefixtures("short_waits")
@pytest.mark.parametrize("cuts, ends", [(1, "complete"), (6, "error")])
def test_a_dropped_connection_is_retried_then_explained(client, media_site, tmp_path, cuts, ends):
    """One drop: yt-dlp's retries finish the file, whole (same length as an undisturbed one).
    More drops than retries: an error explained as a network problem; it was the raw
    "ERROR: \\r[download] Got error: … bytes read, … more expected", \\r and all."""
    data = urllib.request.urlopen(f"{media_site}/long.mp4").read()
    site = _flaky_site(data, 200_000, cuts)
    folder = tmp_path / "net"
    folder.mkdir()
    try:
        end = _terminal(_download(client, _video(f"http://127.0.0.1:{site.server_address[1]}/v.mp4", folder)))
    finally:
        site.shutdown()
    assert end["status"] == ends
    if ends == "complete":
        got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(folder / "v.mp4")], capture_output=True, text=True, encoding="utf-8").stdout
        assert abs(float(got) - 40) < 0.5
    else:
        assert end["code"] == "network" and "\r" not in end["message"]
        _next_download_works(client, media_site, tmp_path)


def _mount(args: list[str], folder) -> None:
    """Only as root (a developer's container, not CI's runner user)."""
    if os.geteuid() != 0:
        pytest.skip("needs root to mount")
    done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        pytest.skip(f"can't mount here: {done.stderr.strip()}")


def test_a_read_only_drive_is_explained(client, media_site, tmp_path):
    """A locked SD card, a disc, a Windows drive Linux mounted read-only: was unexplained."""
    folder = tmp_path / "ro"
    folder.mkdir()
    _mount(["sh", "-c", f"mount --bind '{folder}' '{folder}' && mount -o remount,ro,bind '{folder}'"], folder)
    try:
        end = _terminal(_download(client, _video(f"{media_site}/clip.mp4", folder)))
    finally:
        subprocess.run(["umount", str(folder)])
    assert (end["status"], end["code"]) == ("error", "read_only_drive")
    _next_download_works(client, media_site, tmp_path)


@pytest.mark.parametrize("mode", ["video", "audio"])
def test_a_full_drive_is_explained(client, media_site, tmp_path, mode):
    folder = tmp_path / "small"
    folder.mkdir()
    _mount(["mount", "-t", "tmpfs", "-o", "size=300k", "tmpfs", str(folder)], folder)
    try:
        body = {**_video(f"{media_site}/long.mp4", folder), "mode": mode, "audio_format": "mp3"}
        end = _terminal(_download(client, body))
    finally:
        subprocess.run(["umount", str(folder)])
    assert (end["status"], end["code"]) == ("error", "disk_full")
    _next_download_works(client, media_site, tmp_path)
