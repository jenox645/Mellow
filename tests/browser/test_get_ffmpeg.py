"""GET FFMPEG through the real window while the connection goes away, for seconds or for good."""
import re
import sys
import time

import pytest
from playwright.sync_api import expect
from test_fetch_drops import BuildSite, ffmpeg_build

from mellow import config, ffmpeg_install, ffmpeg_locate

pytestmark = [pytest.mark.browser, pytest.mark.skipif(sys.platform == "win32", reason="its ffmpeg is a shell script")]


@pytest.fixture
def site(monkeypatch):
    s = BuildSite(ffmpeg_build(size=6_000_000), pace=0.01)
    monkeypatch.setattr(ffmpeg_install, "FFMPEG_BUILDS_URL", s.url)
    monkeypatch.setattr(ffmpeg_install, "build_platform", lambda: "linux64")
    monkeypatch.setattr(ffmpeg_locate, "_candidates", lambda: iter([str(ffmpeg_locate.MANAGED_DIR / "ffmpeg")]))
    monkeypatch.setattr(ffmpeg_locate, "_cached", None)
    monkeypatch.setattr(ffmpeg_locate, "_last_miss", 0.0)
    yield s
    ffmpeg_install.cancel()
    while ffmpeg_install.installing():
        time.sleep(0.05)
    s.down = 0
    s.shutdown()


def _get(page):
    page.locator(".sb-ffmpeg-get").click()


def _installed(page):
    expect(page.locator("body")).to_contain_text("FFmpeg Installed", timeout=30_000)
    expect(page.locator(".sb-ffmpeg-get")).to_have_count(0)
    assert ffmpeg_locate.find_ffmpeg() == str(ffmpeg_locate.MANAGED_DIR / "ffmpeg")


def _on_disk():
    managed = ffmpeg_locate.MANAGED_DIR
    return sorted(p.name for p in managed.parent.glob(managed.name + "*"))


def test_a_drop_of_six_seconds_is_waited_out(site, page):
    site.down = 6
    expect(page.locator("body")).to_contain_text("FFmpeg Missing")
    _get(page)
    expect(page.locator("body")).not_to_contain_text("FFmpeg Missing")     # the offer goes with the click
    expect(page.locator(".sb-update").first).to_contain_text("NO CONNECTION", timeout=10_000)
    _installed(page)
    assert site.sent < len(site.build) * 1.2


@pytest.mark.usefixtures("short_waits")
def test_an_outage_ends_with_an_error_whose_button_works(site, page):
    site.down = 60
    _get(page)
    t = time.monotonic()
    expect(page.locator("body")).to_contain_text("The connection was lost and didn't come back", timeout=40_000)
    assert time.monotonic() - t < 25
    assert _on_disk() == []
    site.down = 0       # back
    page.get_by_role("button", name=re.compile("GET FFMPEG", re.I)).last.click()
    _installed(page)


@pytest.mark.parametrize("theme", ["classic", "tactical"])
def test_cancel_in_config_while_it_waits(site, page, theme):
    config.update_config(lambda c: c.update(ui_theme=theme))
    page.reload()     # the theme
    site.down = 3600
    _get(page)
    status = page.locator(".sb-update").first
    expect(status).to_contain_text("NO CONNECTION", timeout=10_000)
    status.click()      # goes to Config, where CANCEL is
    row = page.locator('[data-tour="config-ffmpeg"]')
    expect(row).to_contain_text("trying again")
    row.get_by_role("button", name="CANCEL").click()
    expect(row.get_by_role("button", name="GET FFMPEG")).to_be_enabled(timeout=3_000)
    assert _on_disk() == []
    site.down = 0
    row.get_by_role("button", name="GET FFMPEG").click()
    _installed(page)
