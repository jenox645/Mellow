"""CHECK LENGTHS' choices, with made-up lengths (tests/browser/test_short_files_ui.py has real files)."""
import pytest

from mellow import analytics, short_files, vault


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """add(name, video, length, expected) puts a file, its history row and its archive line there."""
    lengths, holes = {}, {}
    monkeypatch.setattr(short_files, "_ffprobe", lambda: "ffprobe")
    monkeypatch.setattr(short_files, "_length", lambda _probe, file: lengths[file.name])
    monkeypatch.setattr(short_files, "_hole", lambda _probe, file: holes.get(file.name, 0))

    def add(name, video, length, expected, url=None, archived=True, extractor="vimeo"):
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x")
        lengths[file.name] = length
        analytics.record_download({"url": url or f"https://vimeo.com/{video}", "title": name, "file_path": str(file),
                                   "video_id": video, "duration_seconds": expected, "status": "success"})
        if archived:
            with open(tmp_path / vault.ARCHIVE_NAME, "a", encoding="utf-8") as f:
                f.write(f"{extractor} {video}\n")
        return file

    add.path, add.holes = tmp_path, holes
    return add


def _names(folder) -> list[str]:
    return [f["name"] for f in short_files.check_folder(folder.path, "", 60)["short"]]


@pytest.mark.parametrize("length, expected, short", [
    (14, 40, True), (40.02, 40, False), (38.5, 40, False), (37, 40, True),
    (571, 600, False), (560, 600, True), (45, 40, False), (0.5, 1, False)])
def test_what_counts_as_short(length, expected, short):
    assert short_files.is_short(length, expected) is short


def test_only_videos_the_archive_has_as_done(folder):
    folder("done.mp4", "1", 14, 40)
    folder("not yet.mp4", "2", 14, 40, archived=False)     # a sync fetches this one itself
    folder("Sub/below.mp4", "3", 14, 40)
    assert sorted(_names(folder)) == ["below.mp4", "done.mp4"]


def test_a_video_with_a_whole_file_too_is_not_named(folder):
    folder("a.mp4", "1", 14, 40)
    folder("a (2).mp4", "1", 40, 40)
    assert _names(folder) == []


def test_what_cannot_be_told_is_counted_not_named(folder):
    folder("no length.mp4", "1", 14, None)
    folder("zero.mp4", "2", 14, 0)
    folder("unreadable.mp4", "3", None, 40)
    # One short file and one nobody can judge: the second may be the whole video
    folder("b.mp4", "4", 14, 40)
    folder("b (2).mp4", "4", None, 40)
    found = short_files.check_folder(folder.path, "", 60)
    assert (found["short"], found["unknown"], found["total"]) == ([], 4, 4)


def test_a_hole_inside_a_file_that_says_it_is_whole(folder):
    folder("hole.mp4", "1", 40, 40)
    folder("quiet second.mp4", "2", 40, 40)
    folder("unreadable inside.mp4", "3", 40, 40)
    folder.holes.update({"hole.mp4": 14, "quiet second.mp4": 1.2, "unreadable inside.mp4": None})
    found = short_files.check_folder(folder.path, "", 60)
    assert ([(f["name"], f["length"]) for f in found["short"]], found["unknown"]) == ([("hole.mp4", 26)], 1)


@pytest.mark.parametrize("times, hole", [
    ([i * 0.02 for i in range(500)], 0),                                        # no hole
    ([i * 0.02 for i in range(500)] + [24 + i * 0.02 for i in range(500)], 14),
    ([], 0), (["N/A", "N/A"], 0), ([0.0], 0)])                                   # no sound, no times
def test_holes_in_the_sound(monkeypatch, tmp_path, times, hole):
    monkeypatch.setattr(short_files, "_probe", lambda *a, **k: "\n".join(f"{t}," for t in times))
    assert abs(short_files._hole("ffprobe", tmp_path / "v.mp4") - hole) < 0.05


def test_a_file_that_is_gone_or_was_downloaded_again_in_place(folder):
    folder("gone.mp4", "1", 14, 40).unlink()
    folder("same.mp4", "2", 14, 40)
    folder("same.mp4", "2", 14, 14)    # the site's own video is shorter now
    assert _names(folder) == []


def test_the_link_fetches_that_video_alone(folder):
    folder("yt.mp4", "dQw4w9WgXcQ", 14, 40, url="https://www.youtube.com/playlist?list=PL1", extractor="youtube")
    folder("one.mp4", "page-1", 14, 40, url="https://a.test/page")
    folder("two.mp4", "page-2", 14, 40, url="https://a.test/page")
    links = {f["name"]: f["url"] for f in short_files.check_folder(folder.path, "", 60)["short"]}
    assert links == {"yt.mp4": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "one.mp4": "", "two.mp4": ""}


def test_a_big_folder_is_checked_in_turns_each_video_once(folder):
    for i in range(50):
        folder(f"{i:02d}.mp4", f"v{i}", 14 if i % 10 == 0 else 40, 40)
    names, after, calls = [], "", 0
    while after is not None:
        found = short_files.check_folder(folder.path, after, 0)
        names += [f["name"] for f in found["short"]]
        after, calls = found["next"], calls + 1
        assert found["total"] == 50
    assert sorted(names) == ["00.mp4", "10.mp4", "20.mp4", "30.mp4", "40.mp4"]
    assert calls == 13 and found["done"] == 50


def test_without_ffprobe_it_says_so(client, tmp_path, monkeypatch):
    monkeypatch.setattr(short_files.ffmpeg_locate, "find_ffmpeg", lambda: str(tmp_path / "ffmpeg"))
    r = client.post("/api/vault/short-files", json={"path": str(tmp_path)})
    assert (r.status_code, r.get_json()["error"]) == (409, short_files.NO_FFPROBE)
    assert client.post("/api/vault/short-files", json={"path": "nowhere"}).status_code == 400
