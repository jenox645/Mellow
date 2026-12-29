"""A sync whose folder goes away halfway (its drive unplugged, a network share dropped, moved or deleted) stops there.

yt-dlp makes a missing folder again at every item: the rest of the playlist went to wherever the path
now led (the system drive under an empty mount point), into a second folder beside the real one, and
the sync ended as done. A job still waiting in the queue did the same when its turn came."""
import shutil

import pytest
import track_site

from mellow import analytics, jobs
from mellow.config import load_config

OPTS = {"embed_metadata": False, "embed_thumbnail": False}


@pytest.fixture
def site():
    with track_site.serving() as url:
        yield url


@pytest.fixture
def drive(tmp_path):
    folder = tmp_path / "usb" / "Music"
    folder.mkdir(parents=True)
    return folder


def _unplug(folder):
    """The folder is gone, and what is on it stays on it. Its parent stays writable, as a mount point can be."""
    folder.rename(folder.parent.parent / "in a drawer")


def _when_asked_for(monkeypatch, name, then):
    """`then()` once, as the site is asked for `name`."""
    answer, done = track_site.Site.do_GET, []

    def do_get(self):
        if self.path.endswith(name) and not done:
            done.append(then())
        answer(self)
    monkeypatch.setattr(track_site.Site, "do_GET", do_get)


def _manager():
    events = []
    manager = jobs.JobManager()
    manager.start(events.append)
    return manager, events


def _sync(manager, folder, *links):
    return manager.enqueue(links[0], str(folder), dict(OPTS), job_type="sync", label="Music", sync_path=str(folder),
                           multi_urls=list(links))


def _stopped(folder, events, job):
    ends = [e for e in events if e["status"] in ("complete", "error", "cancelled") and e["job_id"] == job["id"]]
    assert not folder.exists(), sorted(p.name for p in folder.iterdir())
    assert [(e["status"], e.get("code")) for e in ends] == [("error", "folder_gone")]
    assert ends[0]["hint"] and job["status"] == "failed"
    assert str(folder) not in load_config().get("vault_sync_times", {})     # not synced: it is due again


# While an item is read, while one is written, and at the last one (no next item to stop at)
@pytest.mark.parametrize("at", ["/track/gone", "/media/cut.mp4", "/media/ok2.mp4"])
def test_a_sync_stops_when_its_folder_goes_away(site, drive, monkeypatch, at):
    _when_asked_for(monkeypatch, at, lambda: _unplug(drive))
    manager, events = _manager()
    # A second playlist: it must not make the folder again either
    job = _sync(manager, drive, f"{site}/set/A", f"{site}/set/B")
    assert manager.wait_idle(60)
    _stopped(drive, events, job)
    assert (drive.parent.parent / "in a drawer" / "Song ok1.mp4").is_file()
    assert analytics.get_sync_report(str(drive))["status"] == "failed"


def test_a_waiting_sync_doesnt_make_the_folder_that_went_away(site, drive, tmp_path, monkeypatch):
    """SYNC ALL queued both folders; the drive goes while the first one syncs."""
    monkeypatch.setattr(jobs, "configured_workers", lambda: 1)
    _when_asked_for(monkeypatch, "/track/ok2", lambda: _unplug(drive))
    manager, events = _manager()
    first, second = _sync(manager, tmp_path / "here", f"{site}/set/A"), _sync(manager, drive, f"{site}/set/B")
    assert manager.wait_idle(60)
    assert first["status"] == "complete"
    _stopped(drive, events, second)


def test_a_sync_resumed_without_its_drive_waits_for_it(site, drive):
    manager, _ = _manager()
    manager.restorable = [{"url": f"{site}/set/A", "output_dir": str(drive), "sync_path": str(drive), "type": "sync",
                           "label": "Music", "opts": {**OPTS, "started_at": 1.0}}]
    _unplug(drive)
    events = []
    manager.start(events.append)
    manager.restore_pending()
    assert manager.wait_idle(60)
    assert not drive.exists()


def test_a_folder_that_isnt_there_yet_is_still_made(site, drive):
    """SYNC NOW of a folder never synced, or deleted to get it all again."""
    shutil.rmtree(drive.parent)
    manager, _ = _manager()
    job = _sync(manager, drive, f"{site}/set/A")
    assert manager.wait_idle(60)
    assert job["status"] == "complete" and (drive / "Song ok2.mp4").is_file()


def test_a_file_that_only_missed_its_name_is_finished_by_the_next_sync(site, drive, monkeypatch):
    """What a folder that went away at the wrong moment leaves: the whole file, still called .part. The
    site has nothing after its end to resume with (HTTP 416), and every later sync failed on it."""
    answer = track_site.Site.do_GET

    def do_get(self):
        if self.headers.get("Range") == f"bytes={len(self.media)}-":
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(self.media)}")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            answer(self)
    monkeypatch.setattr(track_site.Site, "do_GET", do_get)
    (drive / "Song ok1.mp4.part").write_bytes(track_site.Site.media)
    manager, events = _manager()
    _sync(manager, drive, f"{site}/set/A")
    assert manager.wait_idle(60)
    assert "Listed ok1" not in [e.get("item") for e in events if e["status"] == "item_failed"]
    assert (drive / "Song ok1.mp4").read_bytes() == track_site.Site.media
