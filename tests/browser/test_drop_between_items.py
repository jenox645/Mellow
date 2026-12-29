"""The connection goes away while a sync reads its next item, not while it downloads one.
Every item left failed within a second or two, and the sync counted as done until tomorrow.
The app's queue, yt-dlp and the files are the real ones."""
import http.server
import shutil
import subprocess
import threading
import time

import pytest

from mellow import analytics, config, downloader, jobs, scheduler

pytestmark = pytest.mark.browser

ITEMS = 8


class FeedSite(http.server.ThreadingHTTPServer):
    """/feed.xml lists /e0.mp4 … /e7.mp4. From the first request for `at` on, every
    connection is dropped for `down` seconds. `elsewhere`: items at another address."""
    daemon_threads = True

    def __init__(self, clip: bytes, down: float = 0, at: str = "e3.mp4", elsewhere: dict | None = None):
        self.clip, self.down, self.at, self.elsewhere = clip, down, at, elsewhere or {}
        self.since, self.asked, self.dropped = None, [], threading.Event()
        super().__init__(("127.0.0.1", 0), FeedHandler)
        self.root = f"http://127.0.0.1:{self.server_address[1]}"
        self.feed = f"{self.root}/feed.xml"
        threading.Thread(target=self.serve_forever, daemon=True).start()


class FeedHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        site, name = self.server, self.path.rsplit("/", 1)[-1]
        site.asked.append(name)
        if name == site.at and site.since is None and site.down:
            site.since = time.monotonic()
        if site.since is not None and time.monotonic() < site.since + site.down:
            site.dropped.set()
            self.close_connection = True
            return   # no answer at all
        if name == "feed.xml":
            links = [site.elsewhere.get(i, f"{site.root}/e{i}.mp4") for i in range(ITEMS)]
            body = ("<rss version=\"2.0\"><channel><title>Show</title>" + "".join(
                f"<item><title>Part {i}</title><guid>g{i}</guid><enclosure url=\"{link}\" type=\"video/mp4\"/></item>"
                for i, link in enumerate(links)) + "</channel></rss>").encode()
        else:
            body = site.clip
        self.send_response(200)
        self.send_header("Content-Type", "application/rss+xml" if name == "feed.xml" else "video/mp4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    file = tmp_path_factory.mktemp("clip") / "c.mp4"
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=15:duration=1",
                    "-pix_fmt", "yuv420p", str(file)], check=True)
    return file.read_bytes()


@pytest.fixture
def sync(client, downloads):
    """sync(*feeds) → the folder's report after a sync of it; .folder, .saved()"""
    folder = downloads / "Show"
    folder.mkdir()

    def run(*feeds) -> dict:
        config.update_config(lambda c: c.update(vault_playlists={str(folder): list(feeds)}))
        assert client.post("/api/vault/sync", json={"path": str(folder)}).status_code == 200
        assert jobs.manager.wait_idle(60)
        return analytics.get_sync_report(str(folder))

    run.folder = folder
    run.saved = lambda: sorted(f.stem for f in folder.glob("*.mp4"))
    return run


def _parts(*which) -> list[str]:
    return [f"Part {i}" for i in which]


def test_a_drop_of_a_few_seconds_loses_no_item(clip, sync):
    site = FeedSite(clip, down=4)
    try:
        report = sync(site.feed)
    finally:
        site.shutdown()
    assert site.dropped.is_set()
    assert (report["status"], report["failed"]) == ("complete", [])
    assert sync.saved() == _parts(*range(ITEMS))


def test_a_connection_that_stays_away_stops_the_sync_and_the_next_one_finishes_it(client, clip, sync, monkeypatch):
    """Failed, so auto-sync tries again after an hour, not at tomorrow's turn."""
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 0.05)
    site, other = FeedSite(clip, down=3600), FeedSite(clip)
    try:
        report = sync(site.feed, other.feed)
        assert report["status"] == "failed" and "connection was lost" in report["error"].lower()
        assert sync.saved() == _parts(0, 1, 2)
        assert report["failed"] == []                       # nor is the rest listed as failed one by one
        assert not {"e4.mp4", "e7.mp4"} & set(site.asked)   # or even tried
        assert other.asked == ["feed.xml"]                  # only the plan read the second list
        assert scheduler.hold_off(str(sync.folder), 86400)[0] <= 3600
        job = client.get("/api/queue/status").get_json()["jobs"][-1]
        assert (job["status"], downloader.errors.explain(job["error"])["code"]) == ("failed", "network")

        before = {f: f.stat() for f in sync.folder.glob("*.mp4")}
        site.down = 0
        report = sync(site.feed)
        assert (report["status"], sync.saved()) == ("complete", _parts(*range(ITEMS)))
        assert {f: f.stat() for f in before} == before      # nothing twice
    finally:
        site.shutdown()
        other.shutdown()


def test_one_dead_address_does_not_stop_the_others_or_wait_each_time(clip, sync, monkeypatch):
    waits = []
    monkeypatch.setattr(downloader, "_retry_wait", lambda _cancel, n: waits.append(n) or 0)
    closed = http.server.HTTPServer(("127.0.0.1", 0), FeedHandler)
    dead = f"http://127.0.0.1:{closed.server_address[1]}"
    closed.server_close()       # connection refused
    site = FeedSite(clip, elsewhere={i: f"{dead}/x{i}.mp4" for i in (1, 2, 5)})
    try:
        report = sync(site.feed)
    finally:
        site.shutdown()
    assert (report["status"], len(report["failed"])) == ("complete", 3)
    assert sync.saved() == _parts(0, 3, 4, 6, 7)
    assert waits == [0, 1, 2]       # the first of them only


def test_a_list_that_is_gone_does_not_stop_the_folders_other_lists(clip, sync, monkeypatch):
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 0.05)
    gone, site = FeedSite(clip, down=3600, at="feed.xml"), FeedSite(clip)
    try:
        report = sync(gone.feed, site.feed)
    finally:
        gone.shutdown()
        site.shutdown()
    assert (report["status"], sync.saved()) == ("complete", _parts(*range(ITEMS)))


def test_cancel_ends_the_wait_between_items(client, clip, sync, monkeypatch):
    monkeypatch.setattr(downloader, "RETRY_WAIT_SECS", 30)
    site = FeedSite(clip, down=3600)
    took = []

    def cancel():
        assert site.dropped.wait(20)
        time.sleep(0.3)
        took.append(time.monotonic())
        for job in client.get("/api/queue/status").get_json()["jobs"]:
            client.post(f"/api/queue/{job['id']}/cancel", json={})

    t = threading.Thread(target=cancel)
    t.start()
    try:
        sync(site.feed)
        assert time.monotonic() - took[0] < 3
    finally:
        t.join()
        site.shutdown()
    assert client.get("/api/queue/status").get_json()["jobs"][-1]["status"] == "cancelled"
