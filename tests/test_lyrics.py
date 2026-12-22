"""Synced lyrics (.lrc) next to audio files, from a stand-in for LRCLIB."""
import http.server
import json
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yt_dlp

from mellow import lyrics, vault
from mellow.constants import LYRICS_PAUSE_AFTER_FAILURES

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
SYNCED = "[00:00.50] First line\n[00:02.00] Second line"


@pytest.fixture
def lrclib(monkeypatch):
    """LRCLIB: .songs {(artist, title): answer or HTTP status}, .asked = the queries it got."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):  # noqa: N802 (http.server's name)
            url = urlsplit(self.path)
            if url.path == "/subs.vtt":
                status, body = 200, server.subs
            else:
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                server.asked.append(query)
                answer = server.songs.get((query["artist_name"], query["track_name"]), 404)
                if callable(answer):
                    answer = answer(query)
                status, body = (answer, "{}") if isinstance(answer, int) else (200, json.dumps(answer))
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body.encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.songs, server.asked, server.subs = {}, [], ""
    server.url = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(lyrics, "LYRICS_API", server.url + "/api/get")
    monkeypatch.setattr(lyrics, "breaker", lyrics._Breaker())
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "Mix").mkdir()
    return tmp_path / "Mix"


def _song(path: Path, secs=3, **tags) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=duration={secs}",
                    *(x for k, v in tags.items() for x in ("-metadata", f"{k}={v}")), str(path)], check=True)
    return path


@pytest.mark.parametrize("info, song", [
    ({"artists": ["Daft Punk", "Julian"], "track": "Instant Crush", "album": "RAM", "title": "x"},
     ("Daft Punk", "Instant Crush", "RAM")),
    ({"title": "Rick Astley - Never Gonna Give You Up (Official Video) [4K Remaster]", "uploader": "x"},
     ("Rick Astley", "Never Gonna Give You Up", "")),
    ({"title": "Never Gonna Give You Up", "uploader": "Rick Astley - Topic"}, ("Rick Astley", "Never Gonna Give You Up", "")),
    ({"title": "Jay-Z interview", "uploader": "Some channel"}, None),     # a guess: nobody is asked
    ({"title": "lofi hip hop radio", "uploader": "Lofi Girl"}, None)])
def test_the_song_is_read_from_what_the_site_says(info, song):
    assert lyrics.song_of(info) == song


def test_subtitles_become_lyrics():
    vtt = ("WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.500 align:start\n<c.pink>♪ Don&#39;t stop ♪</c>\n\n"
           "00:02.500 --> 00:04.000\nDon't stop\n\n00:10.000 --> 00:12.000\r\ntwo\r\nlines\n\n"
           "01:00:01.250 --> 01:00:02.000\nlate\n")
    assert lyrics.vtt_to_lrc(vtt) == ("[00:01.00] Don't stop\n[00:04.00]\n[00:10.00] two lines\n[00:12.00]\n"
                                      "[60:01.25] late")
    assert lyrics.vtt_to_lrc("WEBVTT\n\n00:01.000 --> 00:02.000\n♪♪\n") is None


def _run(path, **info):
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        lyrics.LyricsPP(ydl).run({"title": "A - B", "requested_downloads": [{"filepath": str(path)}], **info})
    lrc = lyrics.lrc_path(path)
    return lrc.read_text(encoding="utf-8") if lrc.exists() else None


@needs_ffmpeg
def test_a_download_gets_its_lyrics_only_when_the_length_fits(lrclib, folder):
    lrclib.songs = {("A", "B"): {"syncedLyrics": SYNCED, "duration": 3.4},
                    ("A", "Live"): {"syncedLyrics": SYNCED, "duration": 300},
                    ("A", "Plain"): {"syncedLyrics": None, "plainLyrics": "words", "duration": 3}}
    song = _song(folder / "B.mp3")
    assert _run(song) == f"[ar:A]\n[ti:B]\n{SYNCED}\n"
    assert lrclib.asked == [{"artist_name": "A", "track_name": "B", "duration": "3"}]
    for title in ("Live", "Plain", "Unknown"):
        assert _run(_song(folder / f"{title}.mp3"), title=f"A - {title}") is None
    # A clip's times aren't the song's
    assert _run(_song(folder / "Clip.mp3"), requested_downloads=[
        {"filepath": str(folder / "Clip.mp3"), "section_start": 10}]) is None


@needs_ffmpeg
def test_without_that_album_the_song_is_asked_for_alone(lrclib, folder):
    lrclib.songs = {("A", "B"): lambda q: 404 if "album_name" in q else {"syncedLyrics": SYNCED, "duration": 3}}
    assert _run(_song(folder / "B.opus"), track="B", artist="A", album="Hits")
    assert [q.get("album_name") for q in lrclib.asked] == ["Hits", None]


@needs_ffmpeg
def test_an_lrc_that_is_there_is_never_touched(lrclib, folder):
    lrclib.songs = {("A", "B"): {"syncedLyrics": SYNCED, "duration": 3}}
    song = _song(folder / "B.mp3")
    lyrics.lrc_path(song).write_text("mine", encoding="utf-8")
    assert _run(song) == "mine" and not lrclib.asked


@needs_ffmpeg
def test_a_music_videos_own_subtitles_come_first(lrclib, folder):
    lrclib.subs = "WEBVTT\n\n00:01.000 --> 00:02.000\nhello\n"
    subs = {"en": [{"ext": "vtt", "url": lrclib.url + "/subs.vtt"}], "live_chat": [{"ext": "json"}]}
    assert "[00:01.00] hello" in _run(_song(folder / "B.mp3"), categories=["Music"], subtitles=subs, duration=3)
    assert not lrclib.asked
    # A talk's subtitles aren't lyrics, and a cut song's no longer fit
    assert _run(_song(folder / "Talk.mp3"), subtitles=subs, duration=3) is None
    assert _run(_song(folder / "Cut.mp3"), categories=["Music"], subtitles=subs, duration=60) is None


@needs_ffmpeg
def test_lrclib_being_down_never_fails_a_download_nor_slows_a_sync(lrclib, folder):
    lrclib.songs = {("A", "B"): 503}
    song = _song(folder / "B.mp3")
    for _ in range(LYRICS_PAUSE_AFTER_FAILURES + 3):
        assert _run(song) is None
    assert len(lrclib.asked) == LYRICS_PAUSE_AFTER_FAILURES     # then it is left alone for a while


@needs_ffmpeg
def test_the_vault_fetches_a_folders_lyrics_bit_by_bit(client, lrclib, folder, monkeypatch):
    for name in "BCDE":
        lrclib.songs[("A", name)] = {"syncedLyrics": SYNCED, "duration": 3} if name != "D" else 404
        _song(folder / f"{name}.mp3", artist="A", title=f"A - {name} (Official Audio)")
    (folder / "B.lrc").write_text("mine", encoding="utf-8")
    (folder / "video.mp4").write_bytes(b"x")
    monkeypatch.setattr("mellow.server.LYRICS_FOLDER_BUDGET_SECS", 0)
    after, found, calls = "", 0, 0
    while after is not None:
        r = client.post("/api/vault/lyrics", json={"path": str(folder), "after": after}).get_json()
        after, found, calls = r["next"], found + r["found"], calls + 1
        assert calls < 10
    assert found == 2 and calls >= 3 and r["done"] == r["total"] == 4
    assert sorted(p.name for p in folder.glob("*.lrc")) == ["B.lrc", "C.lrc", "E.lrc"]
    assert (folder / "B.lrc").read_text(encoding="utf-8") == "mine"
    assert {f["name"]: f["lyrics"] for f in vault.list_folder_files(str(folder))} == {
        "B.mp3": True, "C.mp3": True, "D.mp3": False, "E.mp3": True, "video.mp4": False}


def test_songs_in_subfolders_get_their_lyrics_too(folder, monkeypatch):
    for name in ("z.mp3", "A/a.mp3", "A-b/c.mp3"):
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_bytes(b"x")
    asked = []
    monkeypatch.setattr(lyrics, "_song_in", lambda path: asked.append(path.relative_to(folder).as_posix()) or (None, None))
    after, calls = "", 0
    while after is not None:            # a call each: none skipped, none asked twice
        after = lyrics.fetch_folder(folder, after, {}, 0)["next"]
        calls += 1
    assert sorted(asked) == ["A-b/c.mp3", "A/a.mp3", "z.mp3"] and calls == 3


@needs_ffmpeg
def test_the_vault_says_when_lrclib_cant_be_asked(client, lrclib, folder):
    _song(folder / "A - B.mp3")
    lrclib.songs = {("A", "B"): 500}
    r = client.post("/api/vault/lyrics", json={"path": str(folder)})
    assert r.status_code == 502 and "LRCLIB" in r.get_json()["error"]
    assert client.post("/api/vault/lyrics", json={"path": "Mix"}).status_code == 400


def test_deleting_a_song_takes_its_lyrics_along(folder):
    for name in ("B.mp3", "B.lrc", "B 2.mp3", "B 2.lrc"):
        (folder / name).write_bytes(b"x")
    vault.delete_media_file(folder / "B.mp3")
    assert sorted(p.name for p in folder.iterdir()) == ["B 2.lrc", "B 2.mp3"]


def test_only_audio_downloads_ask_for_lyrics(monkeypatch, tmp_path):
    from mellow import downloader
    asked = []
    monkeypatch.setattr(downloader, "_run_ydl", lambda *a, save_lyrics, **k: asked.append(save_lyrics) or {"title": "x"})
    monkeypatch.setattr(downloader, "find_ffmpeg", lambda *a: "/usr/bin/ffmpeg")
    for opts in ({"mode": "audio", "lyrics": True}, {"mode": "audio"}, {"mode": "video", "lyrics": True}):
        downloader.download_video("https://youtu.be/dQw4w9WgXcQ", str(tmp_path), opts, lambda e: None)
    assert asked == [True, False, False]
