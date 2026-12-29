"""The items ticked in a list are the ones downloaded, also when the list has changed since ANALYZE.

A download for LATER, one waiting in the queue or one resumed after a restart reads its list again when it
starts. The Feed sent only positions ("2-3"): a new video on top of a channel moved them all by one, and
other videos than the ticked ones were downloaded, "Download Complete" and all."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mellow import downloader, jobs


@pytest.fixture
def feed():
    """A list of links on a local server; `videos` can change while a download waits."""
    class Handler(BaseHTTPRequestHandler):
        videos, reads = ["a", "b", "c", "d"], 0

        def log_message(self, *args):
            pass

        def do_GET(self):
            body, kind = b"\0" * 2000, "video/mp4"
            if self.path == "/feed.xml":
                Handler.reads += self.command == "GET"
                kind = "application/rss+xml"
                body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>Mix</title>' + "".join(
                    f'<item><title>Video {v}</title><guid>{v}</guid><enclosure url="http://{self.headers["Host"]}/{v}.mp4" '
                    'type="video/mp4"/></item>' for v in self.videos) + "</channel></rss>").encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)
        do_HEAD = do_GET        # noqa: N815

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{server.server_address[1]}/feed.xml"
    yield Handler
    server.shutdown()
    server.server_close()


@pytest.fixture
def ticked(client, feed, tmp_path):
    """Videos b and c ticked for LATER, as the Feed sends them; run() is the hour it starts."""
    from mellow.config import update_config
    update_config(lambda c: c.update(schedule_start="03:00"))
    items = client.post("/api/info", json={"url": feed.url}).get_json()["items"]
    picked = [{k: i[k] for k in ("idx", "id", "url", "title")} for i in items if i["title"] in ("Video b", "Video c")]
    folder = tmp_path / "out"
    job_id = client.post("/api/download", json={
        "url": feed.url, "is_playlist": True, "playlist_items": "2-3", "picked": picked, "output_dir": str(folder),
        "scheduled": True, "embed_metadata": False, "embed_thumbnail": False}).get_json()["job_id"]

    def run():
        assert client.post(f"/api/queue/{job_id}/start-now", json={}).get_json()["ok"]
        assert jobs.manager.wait_idle(30)
        job = next(j for j in jobs.manager.status()["jobs"] if j["id"] == job_id)
        return sorted(p.stem for p in folder.glob("*.mp4")), job["status"], job["report"]["failed"]
    run.job_id = job_id
    return run


def test_a_new_video_on_top_doesnt_move_the_choice(ticked, feed):
    feed.videos = ["new", "a", "b", "c", "d"]
    assert ticked() == (["Video b", "Video c"], "complete", [])


def test_a_list_in_another_order(ticked, feed):
    feed.videos = ["c", "d", "a", "b"]
    assert ticked() == (["Video b", "Video c"], "complete", [])


def test_the_list_as_it_was(ticked, feed):
    assert ticked() == (["Video b", "Video c"], "complete", [])


def test_one_taken_out_of_the_list_is_said_not_replaced(ticked, feed):
    feed.videos = ["a", "c", "d"]
    saved, status, failed = ticked()
    assert (saved, status) == (["Video c"], "complete")
    assert len(failed) == 1 and "Video b" in failed[0]["message"]


def test_all_of_them_gone_is_an_error(ticked, feed):
    feed.videos = ["a", "d"]
    saved, status, _ = ticked()
    assert (saved, status) == ([], "failed")


def test_a_retried_item_leaves_the_choice_behind(ticked, feed):
    ticked()
    again = jobs.manager.retry(ticked.job_id, feed.url.replace("feed.xml", "d.mp4"))
    assert jobs.manager.wait_idle(30)
    assert again["status"] == "complete" and not again["opts"]["picked"]


def test_a_choice_survives_a_restart(ticked, feed):
    after = jobs.JobManager()                   # what the next start reads
    assert [[i["title"] for i in j["opts"]["picked"]] for j in after.restorable] == [["Video b", "Video c"]]


def _find(monkeypatch, now, picked):
    monkeypatch.setattr(downloader, "get_playlist_items", lambda url, *a, positions="", **k: [
        {**i, "idx": n} for n, i in enumerate(now, 1) if not positions or str(n) in positions.split(",")])
    return downloader.find_picked("https://x/list", picked, {})


def _item(vid, url, idx=0):
    return {"id": vid, "url": url, "title": vid, "idx": idx}


def test_links_signed_anew_are_the_same_items(monkeypatch):
    now = [_item("n", "https://x/n?t=9"), _item("a", "https://x/a?t=9"), _item("b", "https://x/b?t=9")]
    assert _find(monkeypatch, now, [_item("b", "https://x/b?t=1", 2)]) == ("3", [])


def test_ids_that_are_only_positions_name_nobody(monkeypatch):
    """A page's own videos: "mix-1", "mix-2"… in whatever order they are now."""
    now = [_item("mix-1", "https://x/a.mp4"), _item("mix-2", "https://x/c.mp4")]
    gone = _item("mix-2", "https://x/b.mp4", 2)
    assert _find(monkeypatch, now, [gone, _item("mix-3", "https://x/c.mp4", 3)]) == ("2", [gone])


def test_the_same_video_twice_in_a_list_keeps_its_place(monkeypatch):
    now = [_item("a", "https://x/a"), _item("b", "https://x/b"), _item("a", "https://x/a")]
    assert _find(monkeypatch, now, [_item("a", "https://x/a", 3)]) == ("3", [])


def test_a_list_that_cant_be_read_leaves_it_to_the_download(monkeypatch):
    def fail(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(downloader, "get_playlist_items", fail)
    assert downloader.find_picked("https://x/list", [_item("a", "https://x/a", 2)], {}) == ("2", [])


def test_only_items_are_taken_from_the_request(client):
    from mellow import server
    good = {"idx": 2, "id": "b", "url": "https://x/b", "title": "B"}
    sent = [good, "junk", None, {"idx": "3"}, {"idx": True}, {"idx": 4, "id": None, "url": 5, "more": "x"}]
    assert server._picked({"picked": sent}) == [good, {"idx": 4, "id": "", "url": "", "title": ""}]
    assert server._picked({"picked": "junk"}) == server._picked({}) == []
