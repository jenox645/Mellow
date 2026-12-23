"""No download writes into, replaces or deletes another's file.

Real yt-dlp and ffmpeg against a local site: every case here lost or damaged a file in 2.17.0.
"""
import http.server
import json
import shutil
import subprocess
import threading
import time
from unittest.mock import patch
from urllib.parse import unquote

import pytest

from mellow import analytics, downloader, jobs
from mellow.output_names import OutputNames

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                  reason="needs ffmpeg and ffprobe")



@pytest.fixture
def folder(tmp_path):
    """Where the downloads go (the test's config and database are in tmp_path)."""
    (tmp_path / "DL").mkdir()
    return tmp_path / "DL"


# ── The names on their own ─────────────────────────────────────────────────────

def _names(cancelled=False):
    return OutputNames(lambda: cancelled)


def _none(_path):
    return False


def test_a_name_another_video_is_writing_is_refused_until_it_is_done(tmp_path):
    first, second = _names(), _names()
    assert first.take(tmp_path / "Intro.mp4", "a")
    assert not second.take(tmp_path / "Intro.webm", "b")   # the extension changes on the way
    assert second.take(tmp_path / "Intro [b].mp4", "b")
    assert second.take(tmp_path / "sub" / "Intro.mp4", "b")
    first.release()
    assert second.take(tmp_path / "Intro.mp4", "b")


def test_the_same_video_waits_for_the_download_that_runs(tmp_path):
    first, second = _names(), _names()
    first.take(tmp_path / "Intro.mp4", "a")
    took = threading.Event()
    waiting = threading.Thread(target=lambda: (second.take(tmp_path / "Intro.mp4", "a"), took.set()), daemon=True)
    waiting.start()
    assert not took.wait(0.2)
    first.release()
    assert took.wait(5)


def test_a_cancel_ends_the_wait_and_takes_nothing(tmp_path):
    first, second = _names(), _names(cancelled=True)
    first.take(tmp_path / "Intro.mp4", "a")
    second.take(tmp_path / "Intro.mp4", "a")
    (tmp_path / "Intro.mp4").write_bytes(b"x")
    second.drop_unfinished(False, _none)
    assert (tmp_path / "Intro.mp4").exists()


MADE = ["Song.mp4", "Song.temp.mp3", "Song.f137.mp4", "Song.f140.m4a.part", "Song.f140.m4a.part-Frag3.part",
        "Song.mp4.ytdl", "Song.jpg", "Song.en.srt"]


@pytest.mark.parametrize("keep_parts, left", [
    (False, []),
    (True, ["Song.f137.mp4", "Song.f140.m4a.part", "Song.f140.m4a.part-Frag3.part", "Song.mp4.ytdl", "Song.temp.mp3"])])
def test_a_cancel_takes_away_what_the_download_made_and_nothing_else(folder, keep_parts, left):
    others = ["Song.webm", "Song.txt", "Song.live.mp4", "Song 2.mp4", "Songs.mp4", "Song.f2.mp4"]
    (folder / "Song.webm").write_bytes(b"x")
    names = _names()
    names.take(folder / "Song.mp4", "a")
    for name in MADE + others:
        (folder / name).write_bytes(b"x")
    # "Song.f2.mp4" is a video by that title, which another job saved meanwhile
    names.drop_unfinished(keep_parts, lambda p: p.name == "Song.f2.mp4")
    assert sorted(p.name for p in folder.iterdir()) == sorted(others + left)


def test_a_saved_file_survives_a_cancel(folder):
    names = _names()
    names.take(folder / "Song.mp4", "a")
    (folder / "Song.mp4").write_bytes(b"x")
    names.saved()
    names.drop_unfinished(False, _none)
    assert (folder / "Song.mp4").exists()


@pytest.mark.parametrize("opts, mark", [
    ({"start_time": "1:05", "end_time": "1:30"}, "[1.05-1.30]"),
    ({"start_time": "0:01.5", "end_time": "1:00:02"}, "[0.01,5-1.00.02]"),
    ({"start_time": "90"}, "[1.30-end]"), ({"end_time": "4"}, "[0.00-0.04]"), ({}, ""),
    ({"start_time": "1", "chapters": [{"start": 0, "end": 4, "title": "One"}]}, "")])
def test_a_clip_is_named_by_its_times(opts, mark):
    assert downloader._clip_mark(opts) == mark


# ── Whole downloads ────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def media(tmp_path_factory):
    folder = tmp_path_factory.mktemp("media")
    made = {}
    for name, secs in (("short", 4), ("long", 12)):
        path = folder / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=160x120:rate=10:duration={secs}",
                        "-f", "lavfi", "-i", f"sine=duration={secs}", "-c:v", "libx264", "-preset", "ultrafast",
                        "-c:a", "aac", "-shortest", str(path)], check=True)
        made[name] = path.read_bytes()
    return made


@pytest.fixture
def site(media):
    """/v/<title>/<media>/<id>: a page with one video. /f/<anything>/<media>/<name>.mp4: the file itself. site.slow holds back each file's second half."""
    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):  # noqa: N802 (http.server's name)
            self.do_GET()

        def do_GET(self):  # noqa: N802 (http.server's name)
            _, kind, title, name, *_ = unquote(self.path).split("/")
            body = media[name.removesuffix(".mp4")]
            if kind == "v":
                body = (f'<html><head><title>{title}</title><meta property="og:title" content="{title}">'
                        f'<meta property="og:video" content="{server.url[:-2]}/f/x/{name}.mp4"></head></html>').encode()
            start = int(self.headers.get("Range", "bytes=0-").split("=")[1].split("-")[0]) if kind == "f" else 0
            self.send_response(206 if start else 200)
            self.send_header("Content-Type", "text/html" if kind == "v" else "video/mp4")
            self.send_header("Content-Length", str(len(body) - start))
            self.send_header("Accept-Ranges", "bytes")
            if start:
                self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                half = max(start, len(body) // 2) if kind == "f" else len(body)
                self.wfile.write(body[start:half])
                if kind == "f" and server.slow is not None:
                    server.waiting.release()
                    server.slow.wait(20)
                self.wfile.write(body[half:])
            except OSError:
                pass   # the download was cancelled

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.slow = None                          # an Event: files stop halfway until it is set
    server.waiting = threading.Semaphore(0)     # one per file waiting
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f"http://127.0.0.1:{server.server_address[1]}/v"
    yield server
    if server.slow is not None:
        server.slow.set()
    server.shutdown()
    server.server_close()


def _download(url, folder, cancel=None, **opts):
    events = []
    status = downloader.download_video(url, str(folder), {"mode": "video", "container": "mp4", **opts},
                                       events.append, cancel_event=cancel)
    return status, events


def _files(folder):
    return sorted(p.name for p in folder.iterdir() if p.suffix != ".jpg")


def _secs(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, encoding="utf-8")
    errors = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True).stderr
    assert not errors
    return round(float(out.stdout))


@needs_ffmpeg
def test_the_audio_of_a_video_that_is_there_keeps_the_video(site, folder):
    url = f"{site.url}/Song/short/a"
    for opts in ({}, {"mode": "audio", "audio_format": "mp3"}, {"mode": "audio", "audio_format": "m4a"},
                 {"mode": "audio", "audio_format": "opus", "normalize_audio": True}):
        assert _download(url, folder, **opts)[0] == "success"
    assert _files(folder) == ["Song.m4a", "Song.mp3", "Song.mp4", "Song.opus"]
    assert {_secs(folder / f) for f in _files(folder)} == {4}


@needs_ffmpeg
def test_clips_of_one_video_are_files_of_their_own(site, folder):
    url = f"{site.url}/Song/long/a"
    for clip in ({"start_time": "1", "end_time": "3"}, {"start_time": "4", "end_time": "10"}, {}):
        assert _download(url, folder, **clip)[0] == "success"
    assert {f: _secs(folder / f) for f in _files(folder)} == {
        "Song [0.01-0.03].mp4": 2, "Song [0.04-0.10].mp4": 6, "Song.mp4": 12}
    rows = {r["file_path"].rsplit("Song", 1)[1]: r["duration_seconds"] for r in analytics.get_history()}
    assert rows[" [0.01-0.03].mp4"] == 2 and rows[" [0.04-0.10].mp4"] == 6


@needs_ffmpeg
def test_a_name_typed_for_two_clips_gets_the_times_the_second_time(site, folder):
    url = f"{site.url}/Song/long/a"
    for clip in ({"start_time": "1", "end_time": "3"}, {"start_time": "4", "end_time": "10"}):
        assert _download(url, folder, file_name="Best bit", **clip)[0] == "success"
    assert _files(folder) == ["Best bit [0.04-0.10].mp4", "Best bit.mp4"]
    assert _secs(folder / "Best bit.mp4") == 2


def _at_once(site, *runs):
    """Run downloads at the same time: every file they open stands still at its half until all have started."""
    site.slow = threading.Event()
    done = [None] * len(runs)
    threads = [threading.Thread(target=lambda i=i, r=r: done.__setitem__(i, r()), daemon=True)
               for i, r in enumerate(runs)]
    for t in threads:
        t.start()
    assert site.waiting.acquire(timeout=20)
    site.waiting.acquire(timeout=3)     # the second one, unless it waits for the first
    site.slow.set()
    for t in threads:
        t.join(60)
    return [d and d[0] for d in done]


def _plain_link(site, show, media):
    return f"{site.url[:-2]}/f/{show}/{media}/master.mp4"


@needs_ffmpeg
@pytest.mark.parametrize("opts", [{}, {"mode": "audio", "audio_format": "mp3"}], ids=["video", "audio"])
def test_plain_links_that_end_alike_are_videos_of_their_own(site, folder, opts):
    """yt-dlp has no id for a plain link but the last part of its address: every ".../master.mp4" is "master".
    The second one answered "complete" with the first one's file."""
    links = [_plain_link(site, *of) for of in (("one", "short"), ("two", "long"), ("three", "short"))]
    saved = []
    for link in links:
        status, events = _download(link, folder, **opts)
        assert status == "success"
        saved.append(events[-1]["file_path"])
    assert [_secs(path) for path in saved] == [4, 12, 4]
    assert len(set(saved)) == len(_files(folder)) == 3
    # The same links again: found there, not saved a second time
    assert [_download(link, folder, **opts)[1][-1]["file_path"] for link in links] == saved
    assert len(_files(folder)) == len(analytics.get_history()) == 3


@needs_ffmpeg
def test_plain_links_that_end_alike_at_the_same_time(site, folder):
    assert _at_once(site, lambda: _download(_plain_link(site, "one", "short"), folder),
                    lambda: _download(_plain_link(site, "two", "long"), folder)) == ["success", "success"]
    assert sorted(_secs(folder / f) for f in _files(folder)) == [4, 12]


@needs_ffmpeg
def test_two_videos_of_one_title_at_the_same_time(site, folder):
    assert _at_once(site, lambda: _download(f"{site.url}/Intro/short/a", folder),
                    lambda: _download(f"{site.url}/Intro/long/b", folder)) == ["success", "success"]
    files = _files(folder)
    assert len(files) == 2 and "Intro.mp4" in files
    assert sorted(_secs(folder / f) for f in files) == [4, 12]


@needs_ffmpeg
def test_one_video_twice_at_the_same_time_is_downloaded_once(site, folder):
    url = f"{site.url}/Intro/long/a"
    assert _at_once(site, lambda: _download(url, folder), lambda: _download(url, folder)) == ["success"] * 2
    assert _files(folder) == ["Intro.mp4"] and _secs(folder / "Intro.mp4") == 12
    assert len(analytics.get_history()) == 1


@needs_ffmpeg
def test_a_cancelled_download_leaves_the_file_that_was_there(site, folder):
    (folder / "Song.webm").write_bytes(b"mine")
    analytics.record_download({"url": f"{site.url}/Song/long/a", "video_id": "a", "title": "Song",
                               "file_path": str(folder / "Song.webm"), "status": "success"})
    site.slow, cancel = threading.Event(), threading.Event()
    done = []
    run = threading.Thread(target=lambda: done.append(
        _download(f"{site.url}/Song/long/a", folder, cancel)[0]), daemon=True)
    run.start()
    assert site.waiting.acquire(timeout=20)
    cancel.set()
    site.slow.set()
    run.join(30)
    assert done == ["cancelled"] and [p.name for p in folder.iterdir()] == ["Song.webm"]


@needs_ffmpeg
def test_a_folder_that_vanished_is_not_a_complete_download(site, folder):
    site.slow = threading.Event()
    done = []
    run = threading.Thread(target=lambda: done.append(_download(f"{site.url}/Song/long/a", folder)), daemon=True)
    run.start()
    assert site.waiting.acquire(timeout=20)
    # Windows doesn't delete a file that is being written: there the drive goes instead
    shutil.rmtree(folder, ignore_errors=True)
    gone = not folder.exists()
    site.slow.set()
    run.join(30)
    if gone:
        status, events = done[0]
        assert status == "error" and "item_done" not in [e["status"] for e in events]


def test_an_item_whose_file_is_not_there_does_not_count_as_finished(tmp_path):
    """yt-dlp reports "finished" after a rename that failed too: a sync whose folder was
    deleted halfway ended "complete" and was stamped as synced."""
    events, tracker = [], {"samples": [], "t0": 0, "item_t0": 0, "item_sample_start": 0, "items": {}}
    hook = downloader._make_progress_hook(events.append, None, tracker, threading.Event(), threading.Event())
    hook({"status": "finished", "filename": str(tmp_path / "gone.mp4"), "info_dict": {"id": "a", "title": "A"}})
    assert events == [] and not tracker.get("finished")


# ── The queue ──────────────────────────────────────────────────────────────────

def test_a_folder_synced_twice_is_one_job(client, tmp_path):
    """SYNC NOW clicked twice, SYNC ALL over it: two syncs wrote the same files."""
    path = str(tmp_path / "Mix")
    client.post("/api/vault/playlists", json={"path": path, "url": "https://youtube.com/playlist?list=PL1"})
    go, started = threading.Event(), threading.Event()

    def download(*_a, **_k):
        started.set()
        go.wait(20)
        return "success"
    with patch("mellow.downloader.download_video", side_effect=download):
        try:
            def sync(**more):
                return client.post("/api/vault/sync", json={"path": path, **more}).get_json()["job_id"]
            first = sync()
            assert started.wait(10)
            assert sync() == first
            audio = sync(sync_audio=True, audio_format="mp3")   # another wish: a job of its own
            assert audio != first
            jobs.manager.cancel(first)
            assert sync() not in (first, None)                  # that one is ending
        finally:
            go.set()
        jobs.manager.wait_idle()


def test_an_unfinished_download_is_offered_until_somebody_answers(tmp_path):
    """Another download that ran before the resume prompt was answered erased the list."""
    state = tmp_path / "queue.json"
    left = {"id": "old", "type": "feed", "url": "https://youtu.be/left", "output_dir": str(tmp_path), "opts": {}}
    state.write_text(json.dumps([left]), encoding="utf-8")

    def offered():
        return [j["url"] for j in jobs.JobManager().restorable]
    with patch.object(jobs, "QUEUE_STATE_PATH", state), \
            patch("mellow.downloader.download_video", return_value="success"):
        m = jobs.JobManager()
        m.start(lambda e: None)
        m.enqueue("https://youtu.be/new", str(tmp_path), {})
        assert m.wait_idle()
        assert offered() == [left["url"]]
        waiting = m.enqueue("https://youtu.be/later", str(tmp_path), {}, not_before=time.time() + 3600)
        m.discard_restorable()
        assert offered() == ["https://youtu.be/later"]          # discarding the old ones keeps the queue's own
        m.cancel(waiting["id"])
        assert offered() == []


# ── The history while a backup is made ─────────────────────────────────────────

def test_a_backup_waits_for_running_queries_and_new_ones_for_the_backup(tmp_path):
    """A cursor in use kept the database open: the backup missed the newest rows, and rows
    written after a restore went into the replaced file."""
    analytics.init_db()
    order = []
    reading = analytics.get_conn()
    inside, leave = threading.Event(), threading.Event()

    def backup():
        with analytics.exclusive_file_access():
            order.append("backup")
            inside.set()
            leave.wait(10)

    def query():
        with analytics.get_conn() as con:
            con.execute("SELECT 1")
            order.append("query")
    exclusive = threading.Thread(target=backup, daemon=True)
    exclusive.start()
    assert not inside.wait(0.3)
    order.append("reading done")
    reading.close()
    assert inside.wait(5)
    late = threading.Thread(target=query, daemon=True)
    late.start()
    late.join(0.3)
    leave.set()
    late.join(5)
    exclusive.join(5)
    assert order == ["reading done", "backup", "query"]


def test_a_query_that_takes_too_long_is_stopped_for_the_backup(monkeypatch):
    monkeypatch.setattr(analytics, "DB_BUSY_WAIT_SECS", 1)
    analytics.init_db()
    ended = threading.Event()

    def forever():
        try:
            with analytics.get_conn() as con:
                con.execute("SELECT count(*) FROM range(100000000) a, range(100000) b").fetchall()
        except Exception:
            ended.set()
    threading.Thread(target=forever, daemon=True).start()
    time.sleep(0.3)
    with analytics.exclusive_file_access() as path:
        assert path.exists() and ended.wait(1)
