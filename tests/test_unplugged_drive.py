"""A vault folder whose drive is unplugged (#128): its card stays, marked NOT FOUND,
and nothing syncs into where it was until it's back.

A sync used to make the folder again wherever its path now led (another USB drive
given the same letter, an empty mount point on the system disk) and download its
whole playlist into it; where it couldn't, auto-sync failed every few hours in a
folder the Vault no longer showed."""
import shutil
import time
from unittest.mock import patch

import pytest

from mellow import analytics, jobs, scheduler, vault
from mellow.config import load_config, update_config


@pytest.fixture
def drive(tmp_path):
    """A watched folder on a "USB drive", linked to a playlist and synced once."""
    music = tmp_path / "usb" / "Music"
    music.mkdir(parents=True)
    (music / "song.mp3").write_bytes(b"x" * 100)
    path = str(music)
    update_config(lambda c: c.update(
        output_dir=str(tmp_path / "dl"), auto_sync_enabled=True, auto_sync_default_interval="6h",
        watched_folders=[path], vault_playlists={path: ["https://x/pl"]},
        vault_sync_times={path: "2020-01-01T00:00:00"}))
    scheduler._last_attempt.clear()
    scheduler._gone.clear()
    return music


NOW = time.time()


def unplug(music):
    shutil.rmtree(music.parent)


def test_a_folder_is_gone_only_when_it_was_there(drive, tmp_path):
    cfg = load_config()
    assert not vault.folder_gone(str(drive), cfg)
    unplug(drive)
    assert vault.folder_gone(str(drive), cfg)
    # Synced before, not watched (inside the download folder): gone too
    assert vault.folder_gone(str(drive), {**cfg, "watched_folders": []})
    # Linked but never synced: its first sync makes it
    assert not vault.folder_gone(str(drive), {**cfg, "watched_folders": [], "vault_sync_times": {}})


def test_its_card_stays_marked_not_found_and_comes_back(drive, tmp_path):
    def card():
        return next(f for f in vault.build_folder_list(str(tmp_path / "dl"), load_config())
                    if f["path"] == str(drive))
    assert card()["item_count"] == 1 and "missing" not in card()
    unplug(drive)
    gone = card()           # was left out of the Vault, its links still in the config
    assert gone["missing"] is True and gone["item_count"] == 0
    assert gone["playlist_count"] == 1 and gone["last_synced"]
    drive.mkdir(parents=True)
    (drive / "song.mp3").write_bytes(b"x" * 100)
    assert card()["item_count"] == 1 and "missing" not in card()


def test_a_library_folder_not_synced_yet_isnt_missing(tmp_path):
    root = tmp_path / "dl"
    update_config(lambda c: c.update(output_dir=str(root)))
    entry_id = "e1"
    analytics.upsert_library_entry({"id": entry_id, "name": "Chill", "url": "https://x/pl", "folder": "", "folder_name": "Chill"})
    path = str(root / "Chill")
    card = next(f for f in vault.build_folder_list(str(root), load_config()) if f.get("library_id") == entry_id)
    assert card["path"] == path and "missing" not in card
    update_config(lambda c: c.update(vault_sync_times={path: "2020-01-01T00:00:00"}))
    card = next(f for f in vault.build_folder_list(str(root), load_config()) if f.get("library_id") == entry_id)
    assert card["missing"] is True


def test_auto_sync_waits_for_the_drive(drive, caplog):
    queued = []
    unplug(drive)
    with caplog.at_level("INFO", logger="mellow.scheduler"):
        for now in (NOW, NOW + 3600, NOW + 7200):
            assert scheduler.tick(lambda p: queued.append(p) or True, lambda p: False, now=now) == []
    assert queued == [] and not drive.exists()
    assert sum("isn't there" in r.getMessage() for r in caplog.records) == 1   # logged once, not every tick
    drive.mkdir(parents=True)          # plugged back in: the next tick syncs it
    assert scheduler.tick(lambda p: queued.append(p) or True, lambda p: False, now=NOW + 10800) == [str(drive)]
    assert not scheduler._gone


def test_sync_all_leaves_out_a_folder_that_isnt_there(drive, client, tmp_path):
    here = tmp_path / "dl" / "Here"
    here.mkdir(parents=True)
    update_config(lambda c: c["vault_playlists"].update({str(here): ["https://x/other"]}))
    unplug(drive)
    calls = []
    with patch("mellow.downloader.download_video", side_effect=lambda *a, **k: calls.append(a[1]) or "success"):
        d = client.post("/api/vault/sync-all", json={}).get_json()
        jobs.manager.wait_idle()
    assert d["queued"] == [str(here)] and d["count"] == 1 and d["missing"] == [str(drive)]
    assert calls == [str(here)] and not drive.exists()


def test_the_tray_s_sync_all_says_the_folder_isn_t_there(drive):
    from mellow import server
    unplug(drive)
    with patch("mellow.server.shell.notify") as notify, \
            patch("mellow.downloader.download_video", side_effect=lambda *a, **k: pytest.fail("synced")):
        server._shell_sync_all({})
        jobs.manager.wait_idle()
    assert notify.call_args.args == ("nothingSynced",) and notify.call_args.kwargs == {"folders": "Music"}
    assert not drive.exists()


def test_the_folder_s_own_sync_now_still_makes_it(drive, client):
    """Asked for that one folder by hand (deleted on purpose, to download it again)."""
    unplug(drive)
    with patch("mellow.downloader.download_video", return_value="success") as dl:
        assert client.post("/api/vault/sync", json={"path": str(drive)}).status_code == 200
        jobs.manager.wait_idle()
    assert dl.call_args.args[1] == str(drive)
