"""#233 B: a file name template with a folder in it ("%(uploader)s/%(title)s.%(ext)s") puts a folder's
files in subfolders. The archive's rebuild, the sync format's guess and the mirror preview only read the
top level: the rebuild emptied the archive (the next sync downloaded everything again) and a folder of
MP3s synced as MP4. Another vault folder nested inside keeps its files to itself."""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mellow import analytics, config, vault

ARCHIVE = "mellow_archive.txt"
IDS = {"One": "aaaaaaaaaaa", "Two": "bbbbbbbbbbb", "Three": "ccccccccccc"}


def _save(path: Path, video_id: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    if video_id:
        analytics.record_download({"url": f"https://www.youtube.com/watch?v={video_id}", "title": path.stem,
                                   "status": "success", "file_path": str(path)})
    return path


@pytest.fixture
def folder(tmp_path):
    """A linked folder outside the download folder, its three songs in their uploaders' subfolders."""
    music = tmp_path / "Music"
    for i, (name, video_id) in enumerate(IDS.items()):
        _save(music / f"Uploader {i % 2}" / f"{name}.mp3", video_id)
    (music / ARCHIVE).write_text("".join(f"youtube {i}\n" for i in IDS.values()) + "soundcloud 42\n",
                                            encoding="utf-8")
    config.update_config(lambda c: c.setdefault("vault_playlists", {}).update({str(music): ["https://x/list"]}))
    return music


def _archive(folder: Path) -> set[str]:
    return set((folder / ARCHIVE).read_text(encoding="utf-8").split("\n")) - {""}


def _preview(folder: Path, playlist: list[str]) -> dict:
    ydl = MagicMock()
    ydl.__enter__.return_value.extract_info.return_value = {"entries": [{"id": i} for i in playlist]}
    with patch("yt_dlp.YoutubeDL", return_value=ydl):
        return vault.get_mirror_preview(str(folder), ["https://x/list"])


def test_a_rebuild_keeps_what_is_in_subfolders(client, folder):
    before = _archive(folder)
    answer = client.post("/api/vault/archive-generate", json={"path": str(folder)}).get_json()
    assert (answer["pruned"], answer["backfilled"]) == (0, 0)
    assert _archive(folder) == before
    (folder / "Uploader 0" / "One.mp3").unlink()                       # really gone: its entry goes
    assert vault.generate_archive(str(folder), prune=True)["pruned"] == 1
    assert _archive(folder) == before - {"youtube aaaaaaaaaaa"}


def test_a_new_archive_records_subfolders_by_id_or_history(folder):
    (folder / ARCHIVE).unlink()
    _save(folder / "Uploader 0" / "Disc 2" / "Named [ddddddddddd].mp3")
    assert vault.generate_archive(str(folder))["backfilled"] == 4
    assert _archive(folder) == {f"youtube {i}" for i in [*IDS.values(), "ddddddddddd"]}


def test_nothing_is_pruned_while_a_subfolder_cant_be_read(folder):
    scandir = os.scandir

    def unreadable(path):
        if Path(path).name == "Uploader 1":
            raise PermissionError(13, "denied")
        return scandir(path)
    with patch("mellow.vault.os.scandir", side_effect=unreadable), patch("mellow.vault._history_under", create=True, return_value=[]):
        assert vault.generate_archive(str(folder), prune=True)["pruned"] == 0
    assert len(_archive(folder)) == 4


def test_a_folder_of_mp3s_in_subfolders_syncs_as_mp3(folder):
    assert vault.infer_folder_format(str(folder)) == {"sync_audio": True, "audio_format": "mp3"}
    assert vault.build_sync_opts({}, None, config.load_config(), str(folder))["sync_audio"] is True


def test_the_mirror_finds_an_orphan_in_a_subfolder_and_deletes_only_it(client, folder):
    preview = _preview(folder, ["aaaaaaaaaaa", "bbbbbbbbbbb", "eeeeeeeeeee"])
    three = folder / "Uploader 0" / "Three.mp3"
    assert [(f["name"], f["path"]) for f in preview["to_delete"]] == [("Uploader 0/Three.mp3", str(three))]
    assert (preview["unchanged_count"], preview["to_add_count"]) == (2, 1)
    answer = client.post("/api/vault/mirror-confirm", json={"path": str(folder), "paths": [str(three)]}).get_json()
    assert answer["deleted"] == 1 and not three.exists()
    assert (folder / "Uploader 1" / "Two.mp3").exists()


@pytest.mark.parametrize("how", ["watched", "linked", "library", "hidden", "archive"])
def test_a_vault_folder_nested_inside_keeps_its_files(client, folder, how):
    nested = folder / "Mixes"
    song = _save(nested / "Deep" / "Mine [fffffffffff].flac", "fffffffffff")
    if how == "watched":
        config.update_config(lambda c: c.update(watched_folders=[str(nested)]))
    elif how == "linked":
        config.update_config(lambda c: c["vault_playlists"].update({str(nested): ["https://x/other"]}))
    elif how == "library":
        analytics.upsert_library_entry({"id": "m1", "name": "Mixes", "url": "https://x/other", "folder": str(folder), "folder_name": "Mixes"})
    elif how == "hidden":
        config.update_config(lambda c: c.update(vault_hidden=[str(nested)]))
    else:
        (nested / ARCHIVE).write_text("youtube fffffffffff\n", encoding="utf-8")
    assert "fffffffffff" not in [f["video_id"] for f in _preview(folder, ["aaaaaaaaaaa"])["to_delete"]]
    answer = client.post("/api/vault/mirror-confirm", json={"path": str(folder), "paths": [str(song)]}).get_json()
    assert answer["deleted"] == 0 and song.exists()
    vault.generate_archive(str(folder), prune=True)
    assert "youtube fffffffffff" not in _archive(folder)               # or this folder's sync would skip it


def test_the_download_folders_own_subfolders_are_cards_the_mirror_leaves_alone(client, downloads_root):
    """A library entry may live in the download folder itself. Each subfolder there is a card of the Vault."""
    theirs = _save(downloads_root / "Holidays" / "Beach.mp3", "ggggggggggg")
    mine = _save(downloads_root / "Loose.mp3", "hhhhhhhhhhh")
    config.update_config(lambda c: c.update(vault_playlists={str(downloads_root): ["https://x/list"]}))
    assert [f["path"] for f in _preview(downloads_root, ["aaaaaaaaaaa"])["to_delete"]] == [str(mine)]
    client.post("/api/vault/mirror-confirm", json={"path": str(downloads_root), "paths": [str(theirs)]})
    assert theirs.exists()
    # Its archive keeps an entry whose file a template may have put there, and takes no new one from it
    archive = downloads_root / ARCHIVE
    archive.write_text("youtube ggggggggggg\nyoutube aaaaaaaaaaa\n", encoding="utf-8")
    assert vault.generate_archive(str(downloads_root), prune=True)["pruned"] == 1
    assert _archive(downloads_root) == {"youtube ggggggggggg", "youtube hhhhhhhhhhh"}
    archive.unlink()
    vault.generate_archive(str(downloads_root))
    assert _archive(downloads_root) == {"youtube hhhhhhhhhhh"}


@pytest.fixture
def downloads_root(tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    config.update_config(lambda c: c.update(output_dir=str(root)))
    return root


def test_a_symlinked_subfolder_is_not_followed(client, folder, tmp_path):
    outside = _save(tmp_path / "Elsewhere" / "Far [jjjjjjjjjjj].mp3")
    try:
        (folder / "link").symlink_to(outside.parent, target_is_directory=True)
    except OSError:
        pytest.skip("no symlinks here")
    assert [f["video_id"] for f in _preview(folder, list(IDS.values()))["to_delete"]] == []
    client.post("/api/vault/mirror-confirm", json={"path": str(folder), "paths": [str(folder / "link" / outside.name)]})
    assert outside.exists()


def test_a_downloaded_file_named_like_a_part_keeps_its_entry(folder):
    """"Turbo.f150.mp4" looks like a yt-dlp part, so the scan leaves it out; the history knows it."""
    _save(folder / "Uploader 0" / "Turbo.f150.mp4", "kkkkkkkkkkk")
    vault.generate_archive(str(folder), prune=True)
    assert "youtube kkkkkkkkkkk" in _archive(folder)


def test_the_download_folder_inside_a_mirrored_folder_keeps_its_files(client, tmp_path):
    """~/Music linked to a playlist, the downloads in ~/Music/MellowDLP: nobody set that one up as a vault folder."""
    music, root = tmp_path / "Music", tmp_path / "Music" / "MellowDLP"
    theirs = [_save(root / "Single.mp3", "sssssssssss"), _save(root / "Card" / "Song.mp3", "ccccccccccc")]
    mine = _save(music / "Old.mp3", "ooooooooooo")
    config.update_config(lambda c: c.update(output_dir=str(root), vault_playlists={str(music): ["https://x/list"]}))
    assert [f["path"] for f in _preview(music, ["aaaaaaaaaaa"])["to_delete"]] == [str(mine)]
    client.post("/api/vault/mirror-confirm", json={"path": str(music), "paths": [str(f) for f in theirs]})
    assert all(f.exists() for f in theirs)
    vault.generate_archive(str(music))
    assert _archive(music) == {"youtube ooooooooooo"}
