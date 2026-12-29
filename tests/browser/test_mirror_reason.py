"""The mirror preview of a playlist that isn't from YouTube says why it offers no deletions; a YouTube one
looks as it always has. The other site is tests/track_site.py, read by the real yt-dlp."""
import pytest
import track_site
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
REASON = "Nothing will be deleted: mirror only recognises videos from YouTube, not from other sites."


def _preview(page, folder, link):
    from mellow import config
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [link]}))
    page.reload()
    page.locator(".nav-item").nth(2).click()        # VAULT
    page.locator(".vfc-menu-btn").first.click()
    page.locator(".vfc-menu-item", has_text="Sync").click()
    dialog = page.locator(".modal-box")
    dialog.locator(".pill", has_text="MIRROR").click()
    page.get_by_role("button", name="PREVIEW MIRROR").click()
    expect(dialog).to_contain_text("MIRROR DIFF")
    return dialog


def test_mirror_preview_says_why_nothing_is_offered(page, app_url, downloads, monkeypatch):
    from mellow import vault
    folder = downloads / "Tracks"
    folder.mkdir()
    (folder / "Left the playlist.mp4").write_bytes(b"x")
    with track_site.serving() as site:
        dialog = _preview(page, folder, f"{site}/set/A")
        expect(dialog.get_by_text(REASON)).to_be_visible()

    # YouTube: the same folder matches its playlist, then a video leaves it
    one, two = ({"id": c * 11, "ie_key": "Youtube", "url": f"https://www.youtube.com/watch?v={c * 11}"} for c in "ab")
    for video in (one, two):
        (folder / f"Song [{video['id']}].mp4").write_bytes(b"x")
    listed = [one, two]
    monkeypatch.setattr(vault, "_read_playlists", lambda *_: ([{"title": "Mix", "entries": listed}], []))
    dialog = _preview(page, folder, "https://www.youtube.com/playlist?list=PLmix")
    expect(dialog).to_contain_text("No changes — folder matches all linked playlists.")
    expect(dialog).not_to_contain_text("Nothing will be deleted")
    listed.remove(two)
    dialog = _preview(page, folder, "https://www.youtube.com/playlist?list=PLmix")
    expect(dialog).to_contain_text("will be deleted (not in any playlist)")
    expect(dialog).to_contain_text(f"Song [{two['id']}].mp4")
    expect(dialog).not_to_contain_text("Nothing will be deleted")
