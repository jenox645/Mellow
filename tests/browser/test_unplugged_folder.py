"""A vault folder whose drive is unplugged (#128), in the window: its card stays,
marked NOT FOUND (it used to vanish, its links still in the config), and SYNC ALL
leaves it out and says so instead of making it again wherever its path now leads."""
import shutil
from unittest.mock import patch

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def _usb_folder(downloads, site):
    """A watched folder on a "USB drive", synced once, then the drive unplugged;
    and a linked folder in the download folder that is there."""
    from mellow import config
    music = downloads.parent / "usb" / "Music"
    music.mkdir(parents=True)
    here = downloads / "Here"
    here.mkdir()
    config.update_config(lambda c: c.update(
        watched_folders=[str(music)],
        vault_playlists={str(music): [f"{site}/playlist"], str(here): [f"{site}/playlist-slow"]},
        vault_sync_times={str(music): "2026-12-01T10:00:00"}))
    shutil.rmtree(music.parent)
    return music, here


def test_an_unplugged_folder_stays_on_the_vault_and_sync_all_leaves_it_out(page, downloads, media_site):
    from mellow import jobs
    music, here = _usb_folder(downloads, media_site)
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    card = page.locator(".vault-folder-card", has_text="Music")
    expect(card).to_contain_text("NOT FOUND")
    expect(card).to_contain_text("0 MEDIA")
    expect(page.locator(".vault-folder-card", has_text="Here")).not_to_contain_text("NOT FOUND")

    with patch("mellow.downloader.download_video", return_value="success") as dl:
        page.locator("[data-tour=vault-sync-all]").click()
        expect(page.locator(".notif", has_text="Sync All Queued")).to_contain_text(
            "1 folder(s) queued. 1 not found: is the drive plugged in?")
        jobs.manager.wait_idle()
    assert [call.args[1] for call in dl.call_args_list] == [str(here)]
    assert not music.exists()


def test_tactical_shows_the_unplugged_bay_not_found(page, downloads, media_site):
    from mellow import config
    _usb_folder(downloads, media_site)
    config.update_config(lambda c: c.update(ui_theme="tactical"))
    page.evaluate("localStorage.setItem('mellow-theme', 'tactical')")
    page.reload()
    page.locator(".tac-tab.on").wait_for()
    page.keyboard.press("3")
    bay = page.locator(".tv-bay", has_text="Music")
    expect(bay.locator(".tv-lamp")).to_have_text("NOT FOUND")
    expect(bay.locator(".tv-lamp")).to_have_class("tv-lamp err")
