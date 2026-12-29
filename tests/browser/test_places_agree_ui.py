"""The same thing in two places of the app: a download and the Vault, a file's
preview and what the window can play, Config's defaults and the Vault's dialogs."""
import re
import subprocess

import pytest
from conftest import _serve
from flask import Flask, send_from_directory

from mellow import config, jobs

pytestmark = pytest.mark.browser


def _clip(path, *codec):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=1",
                    "-f", "lavfi", "-i", "sine=duration=1", *codec, str(path)], check=True)


def _vault(page):
    page.set_default_timeout(6000)
    page.locator(".nav-item", has_text=re.compile("vault", re.I)).first.click()


def _open(page, folder):
    _vault(page)
    page.locator(".vault-folder-card", has_text=folder).first.click()


def test_a_video_saved_as_mpg_is_in_the_vault(page, client, downloads, tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    _clip(site / "Old tape.mpg")
    app = Flask("site")
    app.add_url_rule("/<path:name>", "file", lambda name: send_from_directory(site, name))
    url, stop = _serve(app)
    try:
        client.post("/api/download", json={"url": f"{url}/Old%20tape.mpg", "output_dir": str(downloads / "Tapes")})
        jobs.manager.wait_idle(30)
    finally:
        stop()
    assert [f.name for f in (downloads / "Tapes").glob("*.mpg")] == ["Old tape.mpg"]
    page.reload()
    _open(page, "Tapes")
    page.locator(".vault-files-area").get_by_text("Old tape").first.wait_for(timeout=5000)


@pytest.mark.parametrize("name, codec, says", [
    ("Old.avi", ["-c:v", "mpeg4", "-c:a", "mp3"], "can't be played here"),
    ("Phone.mp4", ["-c:v", "mpeg4", "-c:a", "aac"], "Only the sound"),
    ("Fine.webm", ["-c:v", "libvpx", "-c:a", "libopus"], None),
])
def test_a_preview_the_window_cannot_play_says_so(page, downloads, name, codec, says):
    (downloads / "Films").mkdir()
    _clip(downloads / "Films" / name, *codec)
    page.reload()
    _open(page, "Films")
    page.locator(".vault-files-area .lib-menu").first.click()
    page.locator(".ctx-item", has_text="Preview in App").click()
    note = page.locator("[data-preview-note]")
    if says:
        note.wait_for(timeout=5000)
        assert says in note.inner_text()
        assert note.get_by_role("button", name="Open in Player").is_visible()
        # No dead player above a file it can't play; the one with sound stays
        assert page.locator("video").count() == (1 if says == "Only the sound" else 0)
    else:
        page.wait_for_function("document.querySelector('video').videoWidth > 0", timeout=5000)
        assert note.count() == 0


def _picked(page):
    return [p.strip() for p in page.locator(".modal-box .pill.active").all_inner_texts()]


def test_the_vault_dialogs_start_on_the_download_defaults(page, client, downloads):
    folder = downloads / "New one"
    folder.mkdir()
    config.update_config(lambda c: c.update(
        default_quality="720p", default_container="mkv", default_audio_format="flac",
        vault_playlists={str(folder): ["https://example.com/list"]}))
    page.reload()
    _vault(page)
    page.locator("[data-tour='vault-add']").first.click()
    assert _picked(page)[:2] == ["720P", "MKV"]
    page.locator(".opts-tab", has_text=re.compile("audio", re.I)).last.click()
    assert _picked(page)[0] == "FLAC"
    page.keyboard.press("Escape")
    # ... and a linked folder with nothing in it yet, whose sync would use them
    page.locator(".vfc-sync-btn").first.click(force=True)
    page.locator(".pill.active", has_text="MKV").first.wait_for(timeout=5000)
    assert _picked(page)[:2] == ["720P", "MKV"]
