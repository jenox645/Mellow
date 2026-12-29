"""Config's "Write Metadata to DB" off: downloading a video again leaves the same files as with the
history on, and nothing is written in it. Real yt-dlp and ffmpeg, against the local media site."""
import subprocess

import pytest

from mellow import analytics, config, jobs

pytestmark = pytest.mark.browser
VIDEO, AUDIO = {"mode": "video", "quality": "best"}, {"mode": "audio"}


def _content(path):
    """The sound and picture in it (yt-dlp writes a found file's tags again, in any order)."""
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "md5", "-"],
                          capture_output=True, text=True, check=True).stdout.strip()


def _files(folder):
    return {p.name: _content(p) for p in folder.iterdir() if p.suffix != ".jpg"}


def _run(client, folder, *steps):
    """The folder's files after each step ({request} or a file to delete)."""
    seen = []
    for step in steps:
        if isinstance(step, str):
            (folder / step).unlink()
        else:
            client.post("/api/download", json={"container": "mp4", "output_dir": str(folder), **step})
            assert jobs.manager.wait_idle(60)
            assert jobs.manager.status()["jobs"][-1]["status"] == "complete"
        seen.append(_files(folder))
    return seen


def _on_and_off(client, downloads, *steps):
    out = []
    for name, history in (("on", True), ("off", False)):
        config.update_config(lambda c, h=history: c.update(write_metadata=h))
        folder = downloads / name
        folder.mkdir()
        before = len(analytics.get_history())
        out.append(_run(client, folder, *steps))
        assert (len(analytics.get_history()) > before) is history
    on, off = out
    assert [sorted(files) for files in off] == [sorted(files) for files in on]
    return off


@pytest.mark.parametrize("options", [
    VIDEO, {**VIDEO, "container": "mkv"}, *({**AUDIO, "audio_format": f} for f in ("mp3", "m4a", "opus", "flac", "wav")),
], ids=["mp4", "mkv", "mp3", "m4a", "opus", "flac", "wav"])
def test_a_repeat_leaves_no_second_copy(client, downloads, media_site, options):
    again = {"url": f"{media_site}/clip.mp4", **options}
    first, second = _on_and_off(client, downloads, again, again)
    assert len(first) == 1
    assert second == first


def test_another_format_or_a_deleted_file_is_downloaded(client, downloads, media_site):
    url = {"url": f"{media_site}/clip.mp4"}
    steps = _on_and_off(client, downloads, {**url, **VIDEO}, {**url, **AUDIO, "audio_format": "mp3"}, "clip.mp4", {**url, **VIDEO})
    assert [sorted(s) for s in steps] == [["clip.mp4"], ["clip.mp3", "clip.mp4"], ["clip.mp3"], ["clip.mp3", "clip.mp4"]]


def test_another_video_of_that_title_still_gets_its_own_file(client, downloads, media_site):
    one, two = ({"url": f"{media_site}/intro/{n}", **VIDEO} for n in ("clip", "second"))
    first, both, *later = _on_and_off(client, downloads, one, two, one, two)
    assert len(first) == 1 and len(both) == 2
    assert first.items() <= both.items()   # the first wasn't overwritten
    assert later == [both, both]


def test_a_playlist_again_adds_nothing(client, downloads, media_site):
    mix = {"url": f"{media_site}/playlist", **VIDEO}
    first, second = _on_and_off(client, downloads, mix, mix)
    assert len(first) == 3 and second == first


def test_a_file_that_does_not_say_what_it_is_is_never_taken_for_the_video(client, downloads, media_site):
    """Without the Metadata option nothing tells: a second file, as before, and the first one kept."""
    config.update_config(lambda c: c.update(write_metadata=False))
    folder = downloads / "bare"
    folder.mkdir()
    again = {"url": f"{media_site}/clip.mp4", **VIDEO, "embed_metadata": False}
    first, second = _run(client, folder, again, again)
    assert len(second) == 2 and first.items() <= second.items()
