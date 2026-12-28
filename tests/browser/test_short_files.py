"""A folder synced before a lost connection was waited out can hold a video with pieces missing
that its archive has as done: no sync fetches it again. CHECK LENGTHS names it and fetches it
again, next to the short file. yt-dlp, ffmpeg, the files and the page are real."""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

from mellow import analytics, config, downloader, jobs, short_files
from tests.browser.test_network_drop import PieceHandler, PieceSite, _length

pytestmark = pytest.mark.browser

SECS, PIECE = 40, 2


class PageHandler(PieceHandler):
    """/video: a page that says how long its video is, as video sites do; its pieces from
    the 8th on are gone while `site.gone`. /shorter: another page, a whole 14 s video."""

    def do_GET(self):   # noqa: N802
        site, name = self.server, self.path.rsplit("/", 1)[-1]
        if name in ("video", "unsaid"):
            said = {"duration": f"PT{SECS}S"} if name == "video" else {}
            meta = {"@context": "https://schema.org", "@type": "VideoObject", "name": f"The {name}",
                    "contentUrl": site.link, "uploadDate": "2026-01-01", **said}
            body = ("<html><head><title>x</title><script type=\"application/ld+json\">"
                    f"{json.dumps(meta)}</script></head></html>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)
        elif site.gone and name.startswith("s") and int(name[1:3]) >= 7:
            self.send_error(404)
        else:
            gone, site.gone = site.gone, False
            super().do_GET()
            site.gone = gone


@pytest.fixture(scope="module")
def pieces(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pieces40")
    subprocess.run([
        shutil.which("ffmpeg"), "-v", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc=size=160x120:rate=15:duration={SECS}",
        "-f", "lavfi", "-i", f"sine=duration={SECS}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "30", "-sc_threshold", "0",
        "-c:a", "aac", "-hls_time", str(PIECE), "-hls_list_size", "0", "-hls_segment_filename", "s%02d.ts", "v.m3u8",
    ], check=True, cwd=folder)
    return folder


@pytest.fixture(scope="module")
def fragments(pieces, tmp_path_factory):
    folder = tmp_path_factory.mktemp("fragments")
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", str(pieces / "v.m3u8"), "-c", "copy",
                    "-bsf:a", "aac_adtstoasc", "-hls_segment_type", "fmp4", "-hls_time", str(PIECE),
                    "-hls_list_size", "0", "-hls_segment_filename", "s%02d.m4s", "f.m3u8"], check=True, cwd=folder)
    return folder


@pytest.fixture
def site(pieces):
    site = PieceSite(pieces, gone=True)
    site.RequestHandlerClass = PageHandler
    site.page = site.link.replace("v.m3u8", "")
    yield site
    site.shutdown()


@pytest.fixture
def synced(client, site, downloads, monkeypatch):
    """A folder linked to /video and synced by the app as it was: yt-dlp left the missing pieces out."""
    folder = downloads / "Set"
    folder.mkdir()
    tuning = downloader._apply_tuning_opts
    with monkeypatch.context() as before:
        before.setattr(downloader, "RETRY_WAIT_SECS", 0)
        before.setattr(downloader, "_apply_tuning_opts", lambda ydl_opts, opts: (
            tuning(ydl_opts, opts), ydl_opts.update(skip_unavailable_fragments=True, concurrent_fragment_downloads=1)))
        config.update_config(lambda c: c.update(vault_playlists={str(folder): [site.page + "video"]}))
        _sync(client, folder)
    site.gone = False       # the connection is back
    return folder


def _sync(client, folder):
    assert client.post("/api/vault/sync", json={"path": str(folder)}).status_code == 200
    jobs.manager.wait_idle(60)


def _check(client, folder) -> dict:
    return client.post("/api/vault/short-files", json={"path": str(folder)}).get_json()


def _state(folder) -> dict:
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.iterdir() if f.is_file()}


def test_a_short_file_recorded_as_done_is_named_and_fetched_again(client, site, synced):
    file = next(synced.glob("*.mp4"))
    assert abs(_length(file) - 14) < 0.5 and (synced / "mellow_archive.txt").read_text().strip()
    before = _state(synced)
    _sync(client, synced)
    assert _state(synced) == before     # the flaw: no sync ever fetches it again

    found = _check(client, synced)
    assert _state(synced) == before     # it only reads
    assert [(f["name"], f["expected"], round(f["length"])) for f in found["short"]] == [(file.name, SECS, 14)]
    assert (found["unknown"], found["next"], found["done"], found["total"]) == (0, None, 1, 1)

    body = {"path": str(synced), "url": found["short"][0]["url"], "again": True}
    with jobs.manager._cv:      # a double click
        first, second = (client.post("/api/vault/retry-item", json=body).get_json()["job_id"] for _ in range(2))
    assert first == second
    jobs.manager.wait_idle(60)
    after = _state(synced)
    assert {name: after[name] for name in before} == before       # the short file and the archive stay as they were
    whole = synced / f"{file.stem} (2).mp4"
    assert {f.name for f in synced.glob("*.mp4")} == {file.name, whole.name}
    assert abs(_length(whole) - SECS) < 0.5
    assert _check(client, synced)["short"] == []     # the folder has the whole video now

    # The user deletes the short one: the next sync still finds the video there
    file.unlink()
    _sync(client, synced)
    assert [f.name for f in synced.glob("*.mp4")] == [whole.name]


def test_whole_files_clips_and_unknown_lengths_are_not_named(client, site, downloads):
    site.gone = False
    folder = downloads / "Set"
    folder.mkdir()
    links = [site.page + "video", site.page + "unsaid"]
    config.update_config(lambda c: c.update(vault_playlists={str(folder): links}))
    _sync(client, folder)
    assert len(list(folder.glob("*.mp4"))) == 2
    assert client.post("/api/download", json={"url": links[0], "format": "video", "quality": "best",
                                              "output_dir": str(folder), "start_time": "4", "end_time": "12"}).status_code == 200
    jobs.manager.wait_idle(60)
    assert sorted(round(_length(f)) for f in folder.glob("*.mp4")) == [8, 40, 40]
    for gone in [f for f in folder.glob("*.mp4") if round(_length(f)) == 40 and "video" in f.name]:
        gone.unlink()       # only the clip of it is left, and the archive still has the video
    with analytics.get_conn() as con:       # a site that gave no length
        con.execute("UPDATE downloads SET duration_seconds = NULL WHERE url = ?", [links[1]])
    found = _check(client, folder)
    assert (found["short"], found["unknown"], found["total"]) == ([], 1, 2)


def test_a_sponsorblock_cut_is_not_a_short_file(client, site, downloads, monkeypatch):
    """yt-dlp notes the length that is left after the cut: that is what the history has."""
    import yt_dlp.postprocessor.sponsorblock as sb
    monkeypatch.setitem(sb.SponsorBlockPP.EXTRACTORS, "Generic", "YouTube")
    monkeypatch.setattr(sb.SponsorBlockPP, "_get_sponsor_segments", lambda self, vid, service: [
        {"segment": [10, 30], "category": "sponsor", "actionType": "skip", "videoDuration": SECS}])
    site.gone = False
    folder = downloads / "Set"
    folder.mkdir()
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [site.page + "video"]},
                                            vault_sync_formats={str(folder): {"sponsorblock": True}}))
    _sync(client, folder)
    assert abs(_length(next(folder.glob("*.mp4"))) - 20) < 3
    found = _check(client, folder)
    assert (found["short"], found["unknown"], found["total"]) == ([], 0, 1)


@pytest.mark.parametrize("ext", ["mp4", "mkv", "m4a", "opus", "mp3"])
def test_a_hole_in_fragmented_mp4_pieces_shows_too(fragments, tmp_path, ext):
    """These pieces carry their own times: most of these files say they last 40 s, 14 of them missing."""
    for gone, missing in ((), 0), (range(7, 14), 14):
        folder = tmp_path / str(missing)
        shutil.copytree(fragments, folder)
        for i in gone:
            (folder / f"s{i:02d}.m4s").unlink()
        site = PieceSite(folder)
        steps = {"mp4": [], "mkv": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mkv"}]}.get(
            ext, [{"key": "FFmpegExtractAudio", "preferredcodec": ext}])
        try:
            with downloader.yt_dlp.YoutubeDL({"quiet": True, "noprogress": True, "postprocessors": steps,
                                              "outtmpl": str(folder / "out.%(ext)s")}) as ydl:
                ydl.download([site.link.replace("v.m3u8", "f.m3u8")])
        finally:
            site.shutdown()
        judged = short_files._judge(short_files._ffprobe(), {"title": "f", "url": "", "files": [(folder / f"out.{ext}", SECS)]})
        assert judged is None if not missing else abs(judged["length"] - (SECS - missing)) < 0.5, (missing, judged)


@pytest.mark.parametrize("theme", ["classic", "tactical", "archive", "studio"])
def test_the_folder_names_them_and_a_click_fetches_them(page, synced, theme):
    config.update_config(lambda c: c.update(ui_theme=theme))
    page.evaluate("t => localStorage.setItem('mellow-theme', t)", theme)
    page.reload()
    page.locator(".content.active").wait_for(timeout=10_000)
    page.keyboard.press("3")
    page.get_by_text("Set", exact=True).first.click()
    page.locator("[data-tour=vault-lengths]").click()
    row = page.locator(".short-file")
    row.wait_for(timeout=10_000)
    assert "The video" in row.inner_text() and "0:14" in row.inner_text() and "0:40" in row.inner_text()
    if os.environ.get("SHORT_SHOTS"):
        page.wait_for_timeout(600)
        page.screenshot(path=f"{os.environ['SHORT_SHOTS']}/{theme}.png")
    row.get_by_role("button").click()
    page.wait_for_function("() => document.querySelector('.short-file button').disabled")
    jobs.manager.wait_idle(60)
    assert sorted(round(_length(f)) for f in synced.glob("*.mp4")) == [14, 40]
