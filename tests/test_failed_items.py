"""An item of a playlist or sync that fails says which one it is, and RETRY gets it, on every site.

The item was only looked for in yt-dlp's error text: "[youtube] <id>: …" on eight known sites. A refused
or dropped download ("unable to download video data: HTTP Error 403") names nobody, on any site."""
import pytest
import track_site

from mellow import analytics, downloader, jobs


@pytest.fixture
def site():
    with track_site.serving() as url:
        yield url


def _failed(url, folder, **opts):
    events = []
    downloader.download_video(url, str(folder), {"is_playlist": True, "embed_metadata": False, "embed_thumbnail": False,
                                                 **opts}, events.append)
    assert events[-1]["status"] in ("complete", "error"), events[-1]
    return [(e.get("item"), e.get("url")) for e in events if e["status"] == "item_failed"]


def test_every_failed_item_has_its_name_and_link(site, tmp_path):
    assert _failed(f"{site}/set/A", tmp_path) == [(f"Listed {i}", f"{site}/track/{i}") for i in ("refused", "gone", "cut")]
    assert sorted(p.name for p in tmp_path.glob("*.mp4")) == ["Song ok1.mp4", "Song ok2.mp4"]


def test_a_list_without_titles_names_the_item_as_soon_as_it_is_known(site, tmp_path):
    assert _failed(f"{site}/untitled/A", tmp_path) == [
        ("Song refused", f"{site}/track/refused"), (f"{site}/track/gone", f"{site}/track/gone"),
        ("Song cut", f"{site}/track/cut")]


def test_a_list_in_a_list(site, tmp_path):
    """A channel's part that fails is named, but no single item to retry; the items of the next part are."""
    assert _failed(f"{site}/channel/A", tmp_path) == [
        ("Old uploads", None), *((f"Listed {i}", f"{site}/track/{i}") for i in ("refused", "gone", "cut"))]


def test_a_podcast_episode_is_named(site, tmp_path):
    """Its name and id are only in the feed: from its link alone it would come as another file (refused.mp4),
    so there is no RETRY for it; the next sync gets it."""
    assert _failed(f"{site}/feed.xml", tmp_path) == [("Episode refused", None)]


def test_the_sync_report_keeps_them_and_retry_gets_the_item(site, tmp_path):
    events = []
    manager = jobs.JobManager()
    manager.start(events.append)
    job = manager.enqueue(f"{site}/set/A", str(tmp_path), {"embed_metadata": False, "embed_thumbnail": False},
                          job_type="sync", label="A", sync_path=str(tmp_path))
    assert manager.wait_idle(60)
    failed = analytics.get_sync_report(str(tmp_path))["failed"]
    assert [(f["item"], f["url"]) for f in failed] == [(f"Listed {i}", f"{site}/track/{i}") for i in ("refused", "gone", "cut")]
    again = manager.retry(job["id"], failed[0]["url"])
    assert again["url"] == f"{site}/track/refused" and again["opts"]["is_playlist"] is False
    assert manager.wait_idle(60)
