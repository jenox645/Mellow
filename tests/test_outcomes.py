"""What a window opened later is told finished and failed (mellow/outcomes.py)."""
import re
from pathlib import Path

import pytest

from mellow import constants, downloader, jobs, outcomes, server


def _kept(client):
    return [(e["status"], e.get("job_id"), e.get("url") or e.get("title")) for e in client.get("/api/queue/outcomes").get_json()["events"]]


def test_finished_and_failed_items_are_kept_until_they_are_cleared(client):
    for e in ({"status": "sync_plan", "job_id": "a", "title": "plan"}, {"status": "item_done", "job_id": "a", "title": "x"},
              {"status": "downloading", "job_id": "a"}, {"status": "item_failed", "job_id": "a", "url": "u"},
              {"status": "error", "job_id": "b", "url": "b"}):
        server._push_progress(e)
    assert _kept(client) == [("sync_plan", "a", "plan"), ("item_done", "a", "x"), ("item_failed", "a", "u"), ("error", "b", "b")]
    server._push_progress({"status": "complete", "job_id": "a"})     # its list goes with it
    client.post("/api/queue/outcomes/clear", json={"which": "completed"})
    assert _kept(client) == [("item_failed", "a", "u"), ("error", "b", "b")]
    client.post("/api/queue/outcomes/clear", json={"which": "failed"})
    assert _kept(client) == []
    assert client.post("/api/queue/outcomes/clear", json={"which": "all"}).status_code == 400


def test_a_page_hears_the_event_that_is_kept(client):
    q = server._sse_subscribe()
    try:
        server._push_progress({"status": "item_done", "job_id": "a", "title": "x"})
        assert q.get_nowait() == outcomes.recent.events()[0]
    finally:
        server._sse_unsubscribe(q)


def test_only_so_many_are_kept():
    o = outcomes.Outcomes()
    for i in range(500):
        o.note({"status": "item_failed", "job_id": "a", "url": str(i)})
        o.note({"status": "item_done", "job_id": "a", "title": str(i)})
    assert len(o.events()) == constants.OUTCOMES_FAILED_KEEP + 2 * constants.OUTCOMES_DONE_KEEP
    js = (Path(__file__).resolve().parent.parent / "gui" / "lib" / "constants.js").read_text(encoding="utf-8")
    assert int(re.search(r"COMPLETED_ITEMS_KEEP = (\d+)", js)[1]) == constants.OUTCOMES_DONE_KEEP
    assert int(re.search(r"FAILED_ITEMS_KEEP = (\d+)", js)[1]) == constants.OUTCOMES_FAILED_KEEP


@pytest.fixture
def manager():
    m = jobs.JobManager()
    heard = []
    m.start(lambda e: heard.append(outcomes.recent.note(e)))
    yield m, heard
    m.wait_idle(10)


@pytest.mark.parametrize("item, left", [("https://x.test/2", ["https://x.test/3", "https://x.test/list"]), (None, [])])
def test_retry_takes_what_runs_again_out_of_the_failed(manager, monkeypatch, item, left):
    m, heard = manager

    def fails(url, output_dir, opts, cb, *args, **kwargs):
        if url.endswith("list"):
            for n in (2, 3):
                cb({"status": "item_failed", "url": f"https://x.test/{n}", "message": "no"})
            cb({"status": "error", "message": "no", "url": url})
            return "error"
        cb({"status": "complete", "title": "saved"})
        return "success"
    monkeypatch.setattr(downloader, "download_video", fails)
    job = m.enqueue("https://x.test/list", "/tmp", {}, label="List")
    assert m.wait_idle(10)
    assert len(outcomes.recent.events()) == 3
    if item is None:
        monkeypatch.setattr(downloader, "download_video", lambda url, out, opts, cb, *a, **k: cb({"status": "complete"}) or "success")
    m.retry(job["id"], item)
    assert m.wait_idle(10)
    assert [e["url"] for e in outcomes.recent.events()] == left
    # The job list shows a job that runs again once, as what it is now
    assert [j["status"] for j in m.status()["jobs"]] == (["failed", "complete"] if item else ["complete"])


def test_a_type_ffmpeg_cannot_write_keeps_the_file_as_it_came(tmp_path):
    song = tmp_path / "song.ape"
    song.write_bytes(b"as it came")
    pp = downloader._MetadataPP(None)
    pp.to_screen = lambda *a, **k: None
    info = {"filepath": str(song), "title": "x"}
    assert pp.run(info) == ([], info)
    assert song.read_bytes() == b"as it came"
