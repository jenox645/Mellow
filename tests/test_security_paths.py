"""Security audit (#130), files by path: what the routes that take a path do with one they shouldn't.

Every route needs a signed-in window (test_access.py), and a window may name any folder: the
vault watches folders anywhere. So the checks here are about what a path can make happen: a file
run instead of opened, an option slipped onto a player's command line, a file read or deleted
that isn't media. Each attack tried is kept, the ones that were already refused too.
"""
from pathlib import Path
from unittest.mock import patch

import pytest

from mellow import desktop, vault


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "Music"
    folder.mkdir()
    made = {}
    for name in ("song.mp3", "cover.jpg", "song.en.srt", "setup.exe", "run.bat", "app.desktop",
                 "script.sh", "notes.txt", "list.m3u", "evil.lua"):
        (folder / name).write_bytes(b"x")
        made[name] = folder / name
    made["folder"] = folder
    return made


# ── OPEN (the system's default app) ──────────────────────────────────────────

@pytest.mark.parametrize("name", ["setup.exe", "run.bat", "app.desktop", "script.sh", "notes.txt",
                                  "list.m3u", "folder"])
def test_open_file_refuses_what_the_default_app_would_run(client, files, name):
    # Before #130 every one of these was handed to os.startfile / open / xdg-open
    with patch("mellow.desktop.open_file") as opened:
        r = client.post("/api/vault/open-file", json={"path": str(files[name])})
    assert r.status_code == 400
    assert "Only media files" in r.get_json()["error"]
    opened.assert_not_called()


def test_open_file_refuses_a_relative_path(client, files, monkeypatch):
    monkeypatch.chdir(files["folder"])
    with patch("mellow.desktop.open_file") as opened:
        r = client.post("/api/vault/open-file", json={"path": "song.mp3"})
    assert r.status_code == 400
    opened.assert_not_called()


@pytest.mark.parametrize("name", ["song.mp3", "cover.jpg", "song.en.srt"])
def test_open_file_still_opens_media_pictures_and_subtitles(client, files, name):
    with patch("mellow.server.threading.Thread") as thread:
        r = client.post("/api/vault/open-file", json={"path": str(files[name])})
    assert r.status_code == 200
    assert thread.call_args.kwargs == {"target": desktop.open_file, "args": (str(files[name]),), "daemon": True}


def test_open_file_on_a_file_that_is_gone_says_so(client, tmp_path):
    """It answered "ok" and nothing happened: OPEN looked broken (#142)."""
    with patch("mellow.desktop.open_file") as opened:
        r = client.post("/api/vault/open-file", json={"path": str(tmp_path / "gone.mp3")})
    assert r.status_code == 404 and r.get_json() == {"error": "File not found"}
    opened.assert_not_called()


def test_open_folder_shows_a_gone_files_folder_and_says_when_there_is_none(client, tmp_path):
    with patch("mellow.server.threading.Thread") as thread:
        assert client.post("/api/open-folder", json={"path": str(tmp_path / "gone.mp3")}).status_code == 200
        assert thread.call_args.kwargs["args"] == (str(tmp_path / "gone.mp3"),)
        thread.reset_mock()
        for path in (str(tmp_path / "no" / "gone.mp3"), str(tmp_path / "no" / "New") + "/", "gone.mp3", ""):
            r = client.post("/api/open-folder", json={"path": path})
            assert r.status_code == 404 and r.get_json() == {"error": "Folder not found"}
        thread.assert_not_called()


def test_open_folder_on_a_folder_not_made_yet_shows_its_parent(client, tmp_path):
    """The download folder before the first download. Config keeps the "/" it was typed with, and that
    path's own folder was then the missing folder itself: "Folder not found"."""
    with patch("mellow.server.threading.Thread") as thread:
        for path in (str(tmp_path / "New"), str(tmp_path / "New") + "/"):
            assert client.post("/api/open-folder", json={"path": path}).status_code == 200, path
            assert thread.call_args.kwargs["args"] == (path,)


# ── PLAY (a player's command line) ───────────────────────────────────────────

@pytest.fixture
def launched():
    seen = []
    with patch("mellow.vault.launch_playlist", side_effect=lambda paths, _open: seen.append(paths) or "vlc_direct"):
        yield seen


@pytest.mark.parametrize("bad", [
    "--lua-intf=dummy.mp3", "--fullscreen.mp4", "-I.mp3",        # read as options by VLC / mpv
    "song.mp3",                                                   # relative: whatever is in the cwd
])
def test_play_files_puts_no_option_or_relative_path_on_the_command_line(client, files, launched, bad, monkeypatch):
    # A file of that name in the server's working folder: it "exists", so it reached the player
    monkeypatch.chdir(files["folder"])
    (files["folder"] / bad).write_bytes(b"x")
    r = client.post("/api/vault/play-files", json={"paths": [bad, str(files["song.mp3"])]})
    assert r.status_code == 200
    assert launched == [[str(files["song.mp3"])]]


@pytest.mark.parametrize("name", ["evil.lua", "list.m3u", "setup.exe", "notes.txt", "folder"])
def test_play_files_hands_the_player_only_media(client, files, launched, name):
    r = client.post("/api/vault/play-files", json={"paths": [str(files[name])]})
    assert r.status_code == 400
    assert r.get_json()["error"] == "Only media files can be played"
    assert launched == []


@pytest.mark.parametrize("body", [{"paths": "/x.mp3"}, {"paths": [1, None, {"a": 1}]}])
def test_play_files_with_a_malformed_list_is_refused_not_a_crash(client, launched, body):
    r = client.post("/api/vault/play-files", json=body)
    assert r.status_code == 400
    assert launched == []


# ── SHOW IN FOLDER (macOS opens a bundle) ────────────────────────────────────

@pytest.mark.parametrize("name, expected", [
    ("Calculator.app", "-R"),        # `open Calculator.app` launched it
    ("Plain folder", None),
])
def test_show_in_folder_on_macos_never_launches_a_bundle(tmp_path, monkeypatch, name, expected):
    target = tmp_path / name
    target.mkdir()
    calls = []
    monkeypatch.setattr(desktop.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda args, *a, **kw: calls.append(args))
    desktop.show_in_folder(str(target))
    assert calls == [["open", "-R", str(target)]] if expected else [["open", str(target)]]


# ── Already refused before #130 (kept so they stay refused) ──────────────────

@pytest.mark.parametrize("name", ["setup.exe", "notes.txt", "cover.jpg", "folder"])
def test_delete_removes_only_media(client, files, name):
    r = client.delete("/api/vault/file", json={"path": str(files[name])})
    assert r.status_code == 400
    assert Path(files[name]).exists()


@pytest.mark.parametrize("path", ["{folder}/notes.txt", "{folder}/../Music/notes.txt", "/etc/passwd",
                                  "{folder}/setup.exe", "{folder}"])
def test_stream_serves_only_media_files(client, files, path):
    r = client.get("/api/vault/stream", query_string={"path": path.format(folder=files["folder"])})
    assert r.status_code == 404


@pytest.mark.parametrize("path", ["{folder}/notes.txt", "/etc/passwd", "{folder}/setup.exe"])
def test_thumb_serves_no_other_file(client, files, path):
    r = client.get("/api/vault/thumb", query_string={"path": path.format(folder=files["folder"])})
    assert r.status_code == 404


def test_mirror_confirm_deletes_nothing_outside_its_folder(client, files, tmp_path):
    outside = tmp_path / "elsewhere.mp3"
    outside.write_bytes(b"x")
    nested = files["folder"] / "sub"
    nested.mkdir()
    (nested / "deep.mp3").write_bytes(b"x")
    from mellow.config import update_config
    update_config(lambda c: c.setdefault("vault_playlists", {}).__setitem__(str(files["folder"]), ["https://x"]))
    r = client.post("/api/vault/mirror-confirm", json={"path": str(files["folder"]), "paths": [
        str(outside), str(files["folder"] / ".." / "elsewhere.mp3"), str(nested / "deep.mp3"),
        str(files["setup.exe"])]})
    assert r.get_json()["deleted"] == 0
    assert outside.exists() and (nested / "deep.mp3").exists() and files["setup.exe"].exists()


def test_a_symlink_named_like_media_is_deleted_not_its_target(client, files, tmp_path):
    target = tmp_path / "important.txt"
    target.write_text("keep", encoding="utf-8")
    link = files["folder"] / "link.mp3"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("no symlinks here")
    r = client.delete("/api/vault/file", json={"path": str(link)})
    assert r.status_code == 200
    assert not link.exists() and target.read_text(encoding="utf-8") == "keep"


def test_launch_playlist_is_given_what_the_route_kept():
    # The route filters; launch_playlist itself still drops paths that don't exist
    assert vault.launch_playlist(["/no/such/file.mp3"], lambda p: None) == "no_files"
