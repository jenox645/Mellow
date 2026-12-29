"""A synced podcast whose feed gives its episodes no id: yt-dlp takes the end of each episode's link, and
".../default.mp4" is every episode's. The archive then skipped all but the first, for good."""
import http.server
import shutil
import subprocess
import threading

import pytest

from mellow import analytics, downloader, vault

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clip") / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=1",
                    "-c:v", "libx264", "-preset", "ultrafast", str(path)], check=True)
    return path.read_bytes()


@pytest.fixture
def podcast(clip):
    """A feed at podcast.url with podcast.episodes: [(title, path of its file, guid or "")]."""
    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):  # noqa: N802 (http.server's name)
            self.do_GET()

        def do_GET(self):  # noqa: N802 (http.server's name)
            body, kind = clip, "video/mp4"
            if self.path == "/feed.xml":
                items = "".join(f'<item><title>{title}</title>{f"<guid>{guid}</guid>" if guid else ""}'
                                f'<enclosure url="{server.base}{path}" type="video/mp4"/></item>'
                                for title, path, guid in server.episodes)
                body = f'<?xml version="1.0"?><rss version="2.0"><channel><title>Pod</title>{items}</channel></rss>'.encode()
                kind = "application/rss+xml"
            else:
                server.fetched.add(self.path)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.base = f"http://127.0.0.1:{server.server_address[1]}"
    server.url, server.fetched = f"{server.base}/feed.xml", set()
    server.episodes = [("Ep 1", "/one/default.mp4", ""), ("Ep 2", "/two/default.mp4", ""), ("Ep 3", "/three/default.mp4", "")]
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "Pod").mkdir()
    return tmp_path / "Pod"


def _sync(podcast, folder):
    """The files after a sync, and how many it saved (and said it did)."""
    events = []
    podcast.fetched.clear()
    status = downloader.download_video(podcast.url, str(folder), {"mode": "library", "container": "mp4"}, events.append)
    assert status == "success"
    saved, done = ([e for e in events if e["status"] == kind] for kind in ("item_saved", "item_done"))
    # The report and the Queue count item_done, the page one per video_id
    assert len(saved) == len(done) == len({e["video_id"] for e in done})
    return sorted(p.name for p in folder.glob("*.mp4")), len(saved)


ALL = ["Ep 1.mp4", "Ep 2.mp4", "Ep 3.mp4"]


@pytest.mark.parametrize("link", ["/{}/default.mp4", "/get/default.mp4?ep={}"], ids=["path", "query"])
def test_every_episode_is_saved_once(podcast, folder, link):
    podcast.episodes = [(f"Ep {n}", link.format(n), "") for n in (1, 2, 3)]
    assert _sync(podcast, folder) == (ALL, 3)
    assert _sync(podcast, folder) == (ALL, 0)
    podcast.episodes.insert(0, ("Ep 4", link.format(4), ""))
    assert _sync(podcast, folder) == ([*ALL, "Ep 4.mp4"], 1)


def test_a_folder_that_missed_episodes_gets_them(podcast, folder):
    """2.17.0's archive: one line for all of them, and the first one's history."""
    (folder / vault.ARCHIVE_NAME).write_text("generic default\n", encoding="utf-8")
    (folder / "Ep 1.mp4").write_bytes(b"x")
    analytics.record_download({"url": f"{podcast.base}/one/default.mp4", "video_id": "default", "title": "Ep 1",
                               "file_path": str(folder / "Ep 1.mp4"), "status": "success"})
    assert _sync(podcast, folder) == (ALL, 2)
    assert (folder / "Ep 1.mp4").read_bytes() == b"x"


def test_an_old_archive_without_history_is_trusted(podcast, folder):
    (folder / vault.ARCHIVE_NAME).write_text("generic default\n", encoding="utf-8")
    assert _sync(podcast, folder) == ([], 0)


def test_an_episode_deleted_on_purpose_stays_away(podcast, folder):
    _sync(podcast, folder)
    vault.delete_media_file(folder / "Ep 2.mp4")
    assert _sync(podcast, folder) == (["Ep 1.mp4", "Ep 3.mp4"], 0)
    with analytics.get_conn() as con:       # a cleared history
        con.execute("DELETE FROM downloads")
    assert _sync(podcast, folder) == (["Ep 1.mp4", "Ep 3.mp4"], 0)


@pytest.mark.parametrize("moved", ["/one/ep1.mp4?token={}", "/signed-{}/ep1.mp4"], ids=["query", "path"])
def test_an_episode_whose_link_changes_each_time_is_saved_once(podcast, folder, moved):
    for turn, saved in ((1, 1), (2, 0), (3, 0)):
        podcast.episodes = [("Ep 1", moved.format(turn), "")]
        assert _sync(podcast, folder) == (["Ep 1.mp4"], saved)


def test_a_retitled_episode_is_the_same_one(podcast, folder):
    _sync(podcast, folder)
    podcast.episodes[1] = ("Ep 2 (fixed sound)", *podcast.episodes[1][1:])
    assert _sync(podcast, folder) == (ALL, 0)


def test_a_feed_with_ids_keeps_its_archive_as_it_was(podcast, folder):
    podcast.episodes = [("Ep 1", "/one/default.mp4", "id-1"), ("Ep 2", "/two/default.mp4", "id-2")]
    assert _sync(podcast, folder) == (["Ep 1.mp4", "Ep 2.mp4"], 2)
    assert (folder / vault.ARCHIVE_NAME).read_text(encoding="utf-8").split("\n") == ["generic id-1", "generic id-2", ""]


@pytest.mark.parametrize("ids", [("", "", ""), ("id-1", "https://pod.example/?p=2", "id 3")], ids=["no ids", "ids"])
def test_the_banner_says_what_a_sync_will_download(podcast, folder, ids):
    """It announced every episode of a podcast at every sync."""
    def plan():
        found = vault.sync_plan(str(folder), [podcast.url])
        return [item["title"] for item in found["items"]], found["new"], found["have"], found["total"]
    podcast.episodes = [(title, path, guid) for (title, path, _), guid in zip(podcast.episodes, ids)]
    assert plan() == (["Ep 1", "Ep 2", "Ep 3"], 3, 0, 3)
    assert _sync(podcast, folder) == (ALL, 3)
    assert plan() == ([], 0, 3, 3)
    podcast.episodes.append(("Ep 4", "/four/default.mp4", ids[0] and "id-4"))
    assert plan() == (["Ep 4"], 1, 3, 4)


def test_the_banner_for_a_folder_that_missed_episodes(podcast, folder):
    (folder / vault.ARCHIVE_NAME).write_text("generic default\n", encoding="utf-8")
    assert vault.sync_plan(str(folder), [podcast.url])["new"] == 0      # nothing says whose the line is: believed
    analytics.record_download({"url": f"{podcast.base}/one/default.mp4", "video_id": "default", "title": "Ep 1",
                               "file_path": str(folder / "Ep 1.mp4"), "status": "success"})
    assert [i["title"] for i in vault.sync_plan(str(folder), [podcast.url])["items"]] == ["Ep 2", "Ep 3"]
