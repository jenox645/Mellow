"""What the window says while an update waits for a lost connection."""
import re
import sys
import threading
import time

import pytest
from playwright.sync_api import expect
from test_update_drops import APP_NAME, NEW_APP, OLD_APP, UpdateSite, zipapp

from mellow import app_update, server, ytdlp_update

pytestmark = [pytest.mark.browser, pytest.mark.skipif(sys.platform == "win32", reason="updates a Linux binary")]


@pytest.fixture
def sites(monkeypatch):      # its patches (_hand_over ends the app) stay until the update has ended
    made = []

    def make(*args, **kwargs):
        made.append(UpdateSite(*args, **kwargs))
        return made[-1]
    yield make
    for s in made:
        s.down = 0
    while app_update.installing() or ytdlp_update.updating():
        time.sleep(0.05)
    for s in made:
        s.shutdown()


@pytest.mark.parametrize("at", ["release", 0.5])
def test_the_apps_update_says_it_waits_and_goes_on(page, sites, tmp_path, monkeypatch, at):
    exe = tmp_path / "MellowDLP"
    exe.write_bytes(OLD_APP)
    monkeypatch.setattr(app_update, "_target", lambda: exe)
    monkeypatch.setattr(app_update, "install_kind", lambda: ("linux-binary", None))
    monkeypatch.setattr(app_update, "_hand_over", lambda cmd, env: None)
    s = sites(NEW_APP, APP_NAME, down=5, at=at)
    monkeypatch.setenv("MELLOW_UPDATE_FEED", s.url + "release.json")
    threading.Thread(target=app_update.install, args=(server._push_progress,), daemon=True).start()
    overlay = page.locator(".app-update-overlay")
    expect(overlay).to_contain_text("NO CONNECTION", timeout=4_000)
    expect(overlay).to_contain_text(re.compile("UPDATING TO v" + ("99" if at == 0.5 else "…")))
    expect(overlay).to_contain_text("RESTARTING", timeout=15_000)
    expect(overlay).not_to_contain_text("NO CONNECTION")
    assert exe.read_bytes() == NEW_APP


def test_update_ytdlp_survives_a_drop(page, sites, tmp_path, monkeypatch):
    monkeypatch.setattr(ytdlp_update, "OVERLAY_PATH", tmp_path / "ytdlp.zip")
    s = sites(zipapp(), "yt-dlp", down=5)
    monkeypatch.setattr(ytdlp_update, "RELEASE_URL", s.url)
    page.locator(".nav-item", has_text="CONFIG").click()
    row = page.locator('[data-tour="config-ytdlp"]')
    monkeypatch.setattr(ytdlp_update, "check", lambda: {
        "installed": "2026.01.01", "current": "2026.01.01", "latest": "2099.01.01", "update_available": True, "pending_restart": None})
    row.get_by_role("button", name="CHECK").click()
    row.get_by_role("button", name=re.compile("UPDATE")).click()
    expect(page.locator("body")).to_contain_text("yt-dlp 2099.01.01 downloaded. Restart MellowDLP", timeout=20_000)
