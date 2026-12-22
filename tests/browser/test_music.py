"""An open folder's ≡ LYRICS and SAVE AS PLAYLIST in every theme, and Config's SponsorBlock types."""
import json
import os
import subprocess

import pytest

from mellow import config, lyrics

pytestmark = pytest.mark.browser


def _open(page, theme, key):
    config.update_config(lambda c: c.update(ui_theme=theme))
    page.evaluate("t => localStorage.setItem('mellow-theme', t)", theme)
    page.reload()
    page.locator(".content.active").wait_for(timeout=10_000)
    page.keyboard.press(key)


def _shot(page, name):
    if os.environ.get("MUSIC_SHOTS"):
        page.wait_for_timeout(900)
        page.screenshot(path=f"{os.environ['MUSIC_SHOTS']}/{name}.png")


@pytest.mark.parametrize("theme", ["classic", "tactical", "archive", "studio"])
def test_a_folder_gets_lyrics_and_a_playlist_file(page, downloads, monkeypatch, theme):
    folder = downloads / "Mix"
    folder.mkdir()
    for title in ("One", "Two", "Three"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-metadata", "artist=A",
                        "-metadata", f"title={title}", str(folder / f"{title}.mp3")], check=True)
    monkeypatch.setattr(lyrics, "_get", lambda ydl, url: json.dumps(
        {"duration": 2, "syncedLyrics": None if "Three" in url else "[00:00.10] la"}).encode())
    _open(page, theme, "3")
    page.get_by_text("Mix", exact=True).first.click()
    button = page.locator("[data-tour=vault-lyrics]")
    button.click()
    page.get_by_text("Saved for 2 songs · none found for 1").first.wait_for(timeout=10_000)
    assert sorted(p.name for p in folder.glob("*.lrc")) == ["One.lrc", "Two.lrc"]
    page.locator(".lyrics-mark").nth(1).wait_for(timeout=10_000)
    assert page.locator(".lyrics-mark").count() == 2 and button.is_visible()   # one song still has none
    page.locator("[data-tour=vault-playlist]").click()
    page.get_by_text("3 files in Mix.m3u8").first.wait_for(timeout=10_000)
    assert (folder / "Mix.m3u8").exists()
    _shot(page, theme)


def test_config_picks_what_sponsorblock_cuts(page):
    _open(page, "classic", "6")
    row = page.locator(".sponsor-types")
    row.scroll_into_view_if_needed()
    assert row.locator("input:checked").count() == 4
    row.get_by_text("Off-topic tangents").click()
    row.get_by_text("Sponsors", exact=True).click()
    _shot(page, "config")
    with page.expect_response(lambda r: r.url.endswith("/api/config") and r.request.method == "POST"):
        page.get_by_role("button", name="SAVE").first.click()
    assert config.load_config()["sponsorblock_categories"] == ["selfpromo", "intro", "outro", "filler"]
