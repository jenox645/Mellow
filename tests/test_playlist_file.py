"""SAVE AS PLAYLIST: a Vault folder as an .m3u8 any player opens."""
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from mellow import jobs, playlist_file

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "Mix").mkdir()
    return tmp_path / "Mix"


def _files(playlist: Path) -> list[str]:
    return [line[2:] for line in playlist.read_text(encoding="utf-8").splitlines() if line.startswith("./")]


def _song(path: Path, **tags):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=2",
                    *(x for k, v in tags.items() for x in ("-metadata", f"{k}={v}")), str(path)], check=True)


@needs_ffmpeg
def test_an_album_keeps_its_order_and_says_who_plays(folder):
    _song(folder / "Alpha.mp3", artist="A", title="Alpha", track="2")
    _song(folder / "Beta.mp3", artist="A", title="Beta", track="10/12")
    _song(folder / "Zeta.mp3", artist="A", title="Zeta", track="1")
    result = playlist_file.save(folder)
    assert result == {"path": str(folder / "Mix.m3u8"), "count": 3}
    text = Path(result["path"]).read_text(encoding="utf-8")
    assert text.startswith("#EXTM3U\n") and "#EXTINF:2,A - Zeta\n./Zeta.mp3\n" in text
    assert _files(Path(result["path"])) == ["Zeta.mp3", "Alpha.mp3", "Beta.mp3"]
    # One file without a number: there is no album order
    _song(folder / "New.mp3", title="New")
    playlist_file.save(folder)
    assert _files(folder / "Mix.m3u8") == ["Alpha.mp3", "Beta.mp3", "New.mp3", "Zeta.mp3"]


def test_names_with_numbers_a_hash_or_a_foreign_script(folder):
    names = ["#1 hit.mp3", "10 - ten.mp3", "2 - two.mp3", "שלום.mp4"]
    for name in [*names, "cover.jpg", "2 - two.f399.mp4"]:
        (folder / name).write_bytes(b"x")
    playlist_file.save(folder)
    assert _files(folder / "Mix.m3u8") == ["2 - two.mp3", "10 - ten.mp3", "#1 hit.mp3", "שלום.mp4"]


def test_somebody_elses_playlist_is_never_replaced(folder):
    (folder / "a.mp3").write_bytes(b"x")
    (folder / "Mix.m3u8").write_text("#EXTM3U\nmine.mp3\n", encoding="utf-8")
    playlist_file.refresh(folder)                                   # nothing of ours to update
    assert [p.name for p in folder.glob("*.m3u8")] == ["Mix.m3u8"]
    for _ in range(2):
        assert playlist_file.save(folder)["path"].endswith("Mix (2).m3u8")
    assert "mine.mp3" in (folder / "Mix.m3u8").read_text(encoding="utf-8")


def test_a_renamed_folder_goes_on_with_the_same_file(folder):
    (folder / "a.mp3").write_bytes(b"x")
    playlist_file.save(folder)
    moved = folder.rename(folder.with_name("Better mix"))
    (moved / "b.mp3").write_bytes(b"x")
    playlist_file.refresh(moved)
    assert [p.name for p in moved.glob("*.m3u8")] == ["Mix.m3u8"] and _files(moved / "Mix.m3u8") == ["a.mp3", "b.mp3"]


def test_a_finished_sync_updates_it(client, folder):
    (folder / "a.mp3").write_bytes(b"x")
    assert client.post("/api/vault/playlist-file", json={"path": str(folder)}).get_json()["count"] == 1

    def download(*_a, **_k):
        (folder / "b.mp3").write_bytes(b"x")
        return "success"
    with patch("mellow.downloader.download_video", side_effect=download):
        jobs.manager.enqueue("https://youtube.com/playlist?list=PL1", str(folder), {}, job_type="sync",
                             sync_path=str(folder))
        assert jobs.manager.wait_idle()
    assert _files(folder / "Mix.m3u8") == ["a.mp3", "b.mp3"]


def test_an_empty_or_unknown_folder_says_so(client, folder, tmp_path):
    empty = client.post("/api/vault/playlist-file", json={"path": str(folder)})
    assert empty.status_code == 400 and "nothing to play" in empty.get_json()["error"]
    assert not list(folder.iterdir())
    for path in ("", "Mix", str(tmp_path / "gone")):
        assert client.post("/api/vault/playlist-file", json={"path": path}).status_code == 400


def test_songs_in_subfolders_are_in_the_playlist(tmp_path):
    from mellow import playlist_file
    folder = tmp_path / "Mix"
    for name in ("10.mp3", "2.mp3", "B/b.mp3", "A/2.mp3", "A/10.mp3"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"x")
    saved = playlist_file.save(folder)
    lines = Path(saved["path"]).read_text(encoding="utf-8").splitlines()
    assert saved["count"] == 5
    assert [line for line in lines if not line.startswith("#")] == ["./2.mp3", "./10.mp3", "./A/2.mp3", "./A/10.mp3", "./B/b.mp3"]


def test_every_module_loaded_by_name_is_in_the_build():
    """mellow/lazy.py imports by name, which PyInstaller can't see: a module missing from the
    spec only fails in the packaged app, at its first use."""
    root = Path(__file__).resolve().parent.parent
    spec = (root / "packaging" / "MellowDLP.spec").read_text(encoding="utf-8")
    names = {name for p in (root / "mellow").glob("*.py")
             for name in re.findall(r'LazyModule\("([\w.]+)"\)', p.read_text(encoding="utf-8"))}
    assert names and all(f'"{name}"' in spec for name in names)
