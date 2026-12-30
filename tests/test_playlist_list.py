"""What a Feed playlist still has to download is kept with its job, for a window that is reloaded or opened
while it runs: a sync's list came back (its plan), a playlist's didn't, and its items couldn't be skipped."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mellow import constants, downloader, jobs, server


@pytest.fixture
def feed():
    """A list of links on a local server. "slow" isn't answered before release(); "gone" is a 404."""
    released = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        videos = []
        asked = threading.Event()       # "slow" is being downloaded

        def log_message(self, *args):
            pass

        def do_GET(self):
            name, body, kind = self.path.strip("/").split(".")[0], b"\0" * 2000, "video/mp4"
            if self.path == "/feed.xml":
                kind = "application/rss+xml"
                body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>Mix</title>' + "".join(
                    f'<item><title>Video {v}</title><guid>{v}</guid><enclosure url="http://{self.headers["Host"]}/{v}.mp4" '
                    'type="video/mp4"/></item>' for v in self.videos) + "</channel></rss>").encode()
            if name == "slow" and self.command == "GET":
                Handler.asked.set()
                released.wait(20)
            self.send_response(404 if name == "gone" else 200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)
        do_HEAD = do_GET        # noqa: N815

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Handler.base = f"http://127.0.0.1:{srv.server_address[1]}"
    Handler.url = f"{Handler.base}/feed.xml"
    Handler.release = released.set
    yield Handler
    released.set()
    jobs.manager.wait_idle(20)
    srv.shutdown()
    srv.server_close()


def _start(client, feed, folder, videos):
    """A playlist from the Feed: analyzed, then downloaded, as the page sends it. Its job's id."""
    feed.videos = videos
    items = client.post("/api/info", json={"url": feed.url}).get_json()["items"]
    return client.post("/api/download", json={
        "url": feed.url, "is_playlist": True, "items": items, "output_dir": str(folder),
        "embed_metadata": False, "embed_thumbnail": False}).get_json()["job_id"]


def _lists(client):
    """The lists a page that opens now is told: (titles still to come, done, total)."""
    return [([i["title"].removeprefix("Video ") for i in e["items"]], e["done"], e["total"])
            for e in client.get("/api/queue/outcomes").get_json()["events"] if e["status"] == "playlist_plan"]


def test_only_what_is_still_to_come(client, feed, tmp_path):
    """Finished, failed, already in the folder, ✕'d: none of them is waiting."""
    _start(client, feed, tmp_path / "out", ["there"])
    assert jobs.manager.wait_idle(20)
    assert _lists(client) == []                     # nothing runs any more

    job = _start(client, feed, tmp_path / "out", ["a", "there", "gone", "slow", "b", "c"])
    assert feed.asked.wait(20)
    b = next(i["url"] for i in client.get("/api/queue/outcomes").get_json()["events"][-1]["items"] if i["title"] == "Video b")
    assert _lists(client) == [(["slow", "b", "c"], 2, 6)]     # done: a, and the one it found there
    client.post(f"/api/queue/{job}/skip", json={"items": [b]})
    assert _lists(client) == [(["slow", "c"], 2, 6)]
    status = client.get("/api/queue/status").get_json()["jobs"]
    assert all("playlist" not in j for j in status)     # the job list, read every few seconds, doesn't carry it

    # The app is killed there: what the next start reads
    [saved] = jobs.JobManager().restorable
    assert ([i["title"] for i in saved["playlist"]["items"]], saved["playlist"]["done"]) == (["Video slow", "Video c"], 2)
    feed.release()
    assert jobs.manager.wait_idle(20)
    assert _lists(client) == []
    assert sorted(p.stem for p in (tmp_path / "out").glob("*.mp4")) == ["Video a", "Video c", "Video slow", "Video there"]


def test_a_new_video_on_top_doesnt_take_anothers_place(client, feed, tmp_path):
    """The list is read again when the download starts: positions have moved, the items are the same."""
    feed.videos = ["a", "slow", "b"]
    items = client.post("/api/info", json={"url": feed.url}).get_json()["items"]
    feed.videos = ["new", "a", "slow", "b"]
    client.post("/api/download", json={"url": feed.url, "is_playlist": True, "items": items,
                                       "output_dir": str(tmp_path / "out")})
    assert feed.asked.wait(20)
    assert _lists(client)[0][0] == ["slow", "b"]


def test_an_item_a_filter_or_the_archive_passes_over_is_said(feed, tmp_path):
    """yt-dlp goes past those before it "processes" them."""
    feed.videos = ["a", "b"]
    events = []
    downloader.download_video(feed.url, str(tmp_path), {"is_playlist": True, "skip_items": [f"{feed.base}/a.mp4"]}, events.append)
    over = [(e["item"]["idx"], e["item"]["url"].split("#")[0], e["done"]) for e in events if e["status"] == "item_over"]
    assert over == [(1, f"{feed.base}/a.mp4", False), (2, f"{feed.base}/b.mp4", True), (2, f"{feed.base}/b.mp4", False)]


def test_a_cancelled_item_isnt_over(feed, tmp_path):
    feed.videos = ["slow", "b"]
    events, cancel = [], threading.Event()
    run = threading.Thread(target=downloader.download_video, args=(feed.url, str(tmp_path), {"is_playlist": True}, events.append),
                           kwargs={"cancel_event": cancel})
    run.start()
    assert feed.asked.wait(20)
    cancel.set()
    feed.release()
    run.join(20)
    assert not run.is_alive()
    assert events[-1]["status"] == "cancelled"
    assert not [e for e in events if e["status"] == "item_over"]


@pytest.fixture
def manager():
    """start(download): a queue with its own workers, and what it tells the page."""
    made = []

    def start(monkeypatch, download):
        monkeypatch.setattr(downloader, "download_video", download)
        m, told = jobs.JobManager(), []
        m.start(told.append)
        made.append(m)
        return m, told
    yield start
    for m in made:
        assert m.wait_idle(10)


def _links(*names):
    return [{"idx": n, "id": "", "url": f"https://x.test/{v}", "title": v} for n, v in enumerate(names, 1)]


def _waiting(m):
    return [([i["title"] for i in p["items"]], p["done"], p["total"]) for p in m.playlists()]


def test_several_links_in_one_job(manager, monkeypatch, tmp_path):
    seen = []

    def download(url, folder, opts, cb, *args, **kwargs):
        seen.append(_waiting(m))
        if url.endswith("bad"):
            cb({"status": "error", "message": "no", "url": url})
            return "error"
        cb({"status": "item_done", "title": "its real title", "video_id": "v"})
        seen.append(_waiting(m))        # still being converted: it is in COMPLETED already
        cb({"status": "complete", "title": "t"})
        return "success"
    m, _ = manager(monkeypatch, download)
    items = _links("one", "bad", "three")
    m.enqueue(items[0]["url"], str(tmp_path), {}, multi_urls=[i["url"] for i in items], items=items)
    assert m.wait_idle(10)
    assert seen == [[(["one", "bad", "three"], 0, 3)], [(["bad", "three"], 1, 3)],
                    [(["bad", "three"], 1, 3)],
                    [(["three"], 1, 3)], [([], 2, 3)]]
    assert _waiting(m) == []


def test_a_resumed_job_tells_what_it_had_left(manager, monkeypatch, tmp_path):
    """The page is open before RESUME is clicked: it is told as the job starts."""
    playlist = {"items": _links("c", "d"), "total": 4, "done": 2}
    m, told = manager(monkeypatch, lambda url, folder, opts, cb, *a, **k: cb({"status": "complete"}) or "success")
    m.restorable = [{"url": "https://x.test/list", "output_dir": str(tmp_path), "type": "feed", "opts": {}, "playlist": playlist}]
    [job_id] = m.restore_pending()
    assert m.wait_idle(10)
    assert [{k: e[k] for k in ("items", "total", "done", "job_id")} for e in told if e["status"] == "playlist_plan"] == [
        {**playlist, "job_id": job_id}]


def test_a_job_saved_by_an_older_version_has_no_list(manager, monkeypatch, tmp_path):
    m, told = manager(monkeypatch, lambda url, folder, opts, cb, *a, **k: cb({"status": "item_done"}) or cb({"status": "complete"}) or "success")
    m.restorable = [{"url": "https://x.test/list", "output_dir": str(tmp_path), "type": "feed", "opts": {}}]
    m.restore_pending()
    assert m.wait_idle(10)
    assert [e["status"] for e in told] == ["item_done", "complete"]


def test_a_long_list_loses_its_end_not_its_count():
    m = jobs.JobManager()
    items = _links(*map(str, range(constants.PLAYLIST_ITEMS_KEEP + 5)))
    playlist = m.enqueue("https://x.test/list", "/tmp", {}, items=items)["playlist"]
    assert (len(playlist["items"]), playlist["total"]) == (constants.PLAYLIST_ITEMS_KEEP, len(items))


def test_which_item_is_which():
    listed = {"idx": 2, "id": "default", "url": "https://x/1/default.mp3"}
    assert jobs._is_item(listed, {"idx": 9, "id": "", "url": listed["url"]})
    assert not jobs._is_item(listed, {"idx": 3, "id": "default", "url": "https://x/2/default.mp3"})   # the end of its link
    assert jobs._is_item(listed, {"idx": 2, "id": "default", "url": listed["url"] + "?token=2"})      # signed anew
    assert not jobs._is_item({"idx": 1, "id": "", "url": ""}, {"idx": 1, "id": "", "url": ""})


def test_only_a_lists_own_fields_are_kept():
    good = {"idx": 1, "id": "a", "url": "u", "title": "A", "thumbnail": "t", "uploader": "me", "duration": 3.5}
    sent = [{**good, "selected": True}, {**good, "idx": 0}, {**good, "idx": True}, "junk", {"idx": 2, "id": None, "duration": "1"}]
    assert server._listed({"items": sent}) == [good, {"idx": 2, "id": "", "url": "", "title": "", "thumbnail": "",
                                                      "uploader": "", "duration": None}]
    assert server._listed({"items": "junk"}) == server._listed({}) == []
