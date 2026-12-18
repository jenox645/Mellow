"""RE-TAG while a sync downloads into the same folder (#147).

mutagen saves tags by rewriting the file in place. Hammering RE-TAG's write
path during an mp3 sync of /playlist-slow damaged the 40-second song in 3 of
3 runs: 39.9 s, and ffmpeg failed to decode it ("Header missing"), because
the tags went into the mp3 while ffmpeg was still writing it. Without RE-TAG
it was whole every time. RE-TAG is now refused while a download into the
folder is queued or running, like MOVE.
"""
import json
import re
import shutil
import subprocess
from urllib.request import Request, urlopen

import pytest
from conftest import signed_in
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SYNC_TIMEOUT_SECS = 180


def _api(app_url, path, body=None):
    req = Request(app_url + path, data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type": "application/json", **signed_in()},
                  method="GET" if body is None else "POST")
    with urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


def _decodes_whole(path):
    """(seconds, ffmpeg's complaints) for a decode of the whole file."""
    probe = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True, encoding="utf-8")
    errors = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", str(path), "-f", "null", "-"],
                            capture_output=True, text=True, encoding="utf-8").stderr
    return float(probe.stdout), errors.strip()


def test_retag_waits_for_the_sync_of_its_folder(page, app_url, media_site, downloads):
    from mellow import config, jobs
    folder = downloads / "Music"
    folder.mkdir()
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                    str(folder / "Old Song.mp3")], check=True)
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [f"{media_site}/playlist-slow"]}))
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Music").click()

    _api(app_url, "/api/vault/sync", {"path": str(folder), "sync_audio": True, "audio_format": "mp3"})
    page.locator("[data-tour=vault-retag]").click()
    page.locator("[data-tour=vault-retag-go]").click()
    toast = page.locator(".notif", has_text="Re-tag Failed")
    expect(toast).to_contain_text("download into this folder")
    dialog = page.locator(".modal-box", has_text="RE-TAG")
    dialog.get_by_role("button", name="CANCEL").click()
    expect(dialog).to_have_count(0)

    assert jobs.manager.wait_idle(SYNC_TIMEOUT_SECS)
    songs = sorted(p for p in folder.glob("*.mp3") if p.name != "Old Song.mp3")
    assert len(songs) == 3, songs
    page.locator("[data-tour=vault-retag]").click()
    page.locator("[data-tour=vault-retag-go]").click()
    expect(page.locator(".notif", has_text="Tags Updated")).to_contain_text(re.compile(r"\d+ files? tagged"))
    for song, seconds in zip(songs, (2, 3, 40)):
        length, errors = _decodes_whole(song)
        assert abs(length - seconds) < 0.2 and not errors, (song.name, length, errors)
