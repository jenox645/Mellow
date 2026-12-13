"""A download whose title is too long for a file name, with yt-dlp and ffmpeg
against the local media site (no browser; it needs the same site)."""
import json
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

import pytest
from conftest import LONG_TITLE, signed_in

pytestmark = pytest.mark.browser
DOWNLOAD_TIMEOUT_SECS = 60


def _api(app_url, path, body=None, method=None):
    req = Request(app_url + path, data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type": "application/json", **signed_in()},
                  method=method or ("GET" if body is None else "POST"))
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


@pytest.mark.parametrize("mode", ["video", "audio"])
def test_a_title_too_long_for_a_file_name_is_shortened(app_url, media_site, downloads, mode):
    from mellow import jobs
    _api(app_url, "/api/download", {"url": f"{media_site}/titled/clip", "mode": mode,
                                     "quality": "best", "container": "mp4", "audio_format": "mp3"})
    assert jobs.manager.wait_idle(DOWNLOAD_TIMEOUT_SECS)

    media = [p for p in downloads.iterdir() if p.suffix in (".mp4", ".mp3")]
    assert len(media) == 1, sorted(p.name for p in downloads.iterdir())
    name = media[0].name
    assert len(name.encode()) <= 255
    assert name.startswith(LONG_TITLE[:20])          # still the video's title, cut short
    # The history knows the file
    rows = _api(app_url, "/api/history?limit=5")
    assert [r["status"] for r in rows] == ["success"], rows


def test_a_long_id_is_shortened_too(app_url, media_site, downloads):
    """A site with no ids of its own gives the link's last part as the id: a
    200-character slug in "%(title)s [%(id)s]" failed with "File name too long"."""
    from mellow import config, jobs
    slug = "a-very-long-slug-for-a-video-" * 8
    config.update_config(lambda c: c.update(filename_template="%(title)s [%(id)s].%(ext)s"))
    _api(app_url, "/api/download", {"url": f"{media_site}/n/{slug}.mp4", "mode": "video",
                                     "quality": "best", "container": "mp4"})
    assert jobs.manager.wait_idle(DOWNLOAD_TIMEOUT_SECS)

    rows = _api(app_url, "/api/history?limit=5")
    assert [r["status"] for r in rows] == ["success"], rows
    [media] = [p for p in downloads.iterdir() if p.suffix == ".mp4"]
    assert len(media.name.encode()) <= 255
    assert media.name.startswith(slug[:40]) and f"[{slug[:20]}" in media.name


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' limit is 259 characters, tested in the unit tests")
def test_a_download_into_a_deep_folder_fits_the_whole_path(app_url, media_site, downloads):
    """Linux opens a path of at most 4095 bytes (macOS 1023): a title that fit a
    file name still failed in a folder that deep. Then the vault reads the folder
    and deletes the file."""
    from mellow import jobs
    deep = downloads
    while len(str(deep).encode()) < 3700:
        deep = deep / ("ディレクトリ" * 13)
    deep = deep / ("x" * (3950 - len(str(deep).encode()) - 1))     # room for 145 bytes
    deep.mkdir(parents=True)
    _api(app_url, "/api/download", {"url": f"{media_site}/titled/clip", "mode": "video", "quality": "best",
                                     "container": "mp4", "output_dir": str(deep)})
    assert jobs.manager.wait_idle(DOWNLOAD_TIMEOUT_SECS)

    rows = _api(app_url, "/api/history?limit=5")
    assert [r["status"] for r in rows] == ["success"], rows
    [media] = [p for p in deep.iterdir() if p.suffix == ".mp4"]
    assert len(str(media).encode()) <= 4095
    assert media.name.startswith(LONG_TITLE[:10])          # still the video's title, cut short

    listing = _api(app_url, "/api/vault/folder?path=" + quote(str(deep)))
    assert [f["name"] for f in listing["files"]] == [media.name], listing
    assert _api(app_url, "/api/vault/file", {"path": str(media)}, method="DELETE") == {"ok": True}
    assert not media.exists()
