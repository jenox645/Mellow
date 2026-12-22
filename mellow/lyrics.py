"""Synced lyrics: a "<song>.lrc" next to an audio file, which music players show line by line.

Audio downloads with the `lyrics` option (formats.TOGGLES) get one after their file is
finished (LyricsPP), from the first of:

1. the video's own subtitles, when it is music and somebody wrote them (never the
   automatic captions): their times fit this very recording;
2. LRCLIB (https://lrclib.net), a free, open lyrics database without accounts: asked for
   the artist, the title and the file's length. The song's name is all it is sent.

fetch_folder() does the same for songs already on disk (the Vault's ≡ LYRICS), from
their tags. An .lrc that is there already is never touched, and nothing here fails a
download. The files are sidecars like subtitles: vault.delete_media_file removes them
with the song, a folder move takes them along.
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import yt_dlp
from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.postprocessor.common import PostProcessor

from . import music_tags
from .constants import (
    APP_REPO_PAGE,
    AUDIO_EXTS,
    LYRICS_API,
    LYRICS_GAP_SECS,
    LYRICS_LENGTH_TOLERANCE_SECS,
    LYRICS_MAX_BYTES,
    LYRICS_PAUSE_AFTER_FAILURES,
    LYRICS_PAUSE_SECS,
    LYRICS_TIMEOUT_SECS,
)

log = logging.getLogger(__name__)

# "(Official Video)", "[Lyrics]", "(4K Remaster)": what a video's title adds to the song's
_TITLE_NOISE_RE = re.compile(
    r"\s*[(\[][^()\[\]]*\b(official|video|audio|lyrics?|visuali[sz]er|clip|hd|hq|4k|m/?v|remaster(ed)?|"
    r"paroles|legendado|sub(title)?s?)\b[^()\[\]]*[)\]]", re.IGNORECASE)
_DASH_RE = re.compile(r"\s+[-–—]\s+")
_CUE_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s+-->\s+(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")
_LRC_LINE_RE = re.compile(r"^\[\d+:\d{2}(?:[.:]\d{1,3})?\]", re.MULTILINE)


class LyricsError(Exception):
    """LRCLIB couldn't be asked (no network, down); a song it doesn't have is None."""


# ── Whose song it is ──────────────────────────────────────────────────────────

def song_of(info: dict) -> tuple[str, str, str] | None:
    """(artist, title, album) of a downloaded item, or None when that's a guess."""
    artists = info.get("artists")
    artist = (artists[0] if isinstance(artists, list) and artists else info.get("artist")) or ""
    if info.get("track") and artist:
        return str(artist), str(info["track"]), str(info.get("album") or "")
    title = _TITLE_NOISE_RE.sub("", str(info.get("title") or "")).strip()
    parts = _DASH_RE.split(title, maxsplit=1)
    if len(parts) == 2 and all(p.strip() for p in parts):
        return parts[0].strip(), parts[1].strip(), ""
    # "Rick Astley - Topic", "RickAstleyVEVO": the channel is the artist
    channel = info.get("uploader") or info.get("channel")
    cleaned = music_tags.clean_artist(channel)
    if title and cleaned and cleaned != channel:
        return cleaned, title, ""
    return None


def _song_in(path: Path) -> tuple[tuple[str, str, str] | None, float | None]:
    """(artist, title, album) from a file's tags (its name without them) and its length."""
    audio = music_tags.open_easy(path)
    length = file_length(audio)
    if audio is not None:
        artist, title = music_tags.first(audio, "artist"), music_tags.first(audio, "title")
        if artist and title:
            # A YouTube title in the tag: "Artist - Song (Official Video)"
            named = song_of({"title": title})
            if named and named[0].casefold() == artist.casefold():
                return named, length
            clean = _TITLE_NOISE_RE.sub("", title).strip() or title
            return (music_tags.clean_artist(artist) or artist, clean, music_tags.first(audio, "album")), length
    return song_of({"title": re.sub(r"\s*\[[\w-]{11}\]$", "", path.stem)}), length


def file_length(audio) -> float | None:
    length = getattr(getattr(audio, "info", None), "length", None)
    return float(length) if length else None


# ── Where they come from ──────────────────────────────────────────────────────

def _get(ydl, url: str) -> bytes:
    """One request through yt-dlp, so with Config's proxy and network settings."""
    with ydl.urlopen(Request(url, headers={"User-Agent": f"MellowDLP ({APP_REPO_PAGE})"},
                             extensions={"timeout": LYRICS_TIMEOUT_SECS})) as resp:
        return resp.read(LYRICS_MAX_BYTES)


class _Breaker:
    """LRCLIB down: after a few failures in a row it isn't asked for a while, or a
    sync of a thousand songs would wait for the timeout a thousand times."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures = 0
        self._until = 0.0

    def closed(self) -> bool:
        with self._lock:
            return time.monotonic() >= self._until

    def note(self, ok: bool) -> None:
        with self._lock:
            self._failures = 0 if ok else self._failures + 1
            if self._failures >= LYRICS_PAUSE_AFTER_FAILURES:
                self._until = time.monotonic() + LYRICS_PAUSE_SECS
                self._failures = 0


breaker = _Breaker()


def from_lrclib(ydl, song: tuple[str, str, str], length: float | None) -> str | None:
    """LRCLIB's synced lyrics for a song this long, None when it has none.
    Raises LyricsError when it can't be asked."""
    if not length:
        return None   # the length is what tells the single from the live version
    if not breaker.closed():
        raise LyricsError("LRCLIB didn't answer; it is asked again later")
    artist, title, album = song
    # With an album LRCLIB only matches that album's entry, so without it second
    queries = [{"album_name": album}, {}] if album else [{}]
    for extra in queries:
        query = {"artist_name": artist, "track_name": title, "duration": round(length), **extra}
        try:
            data = json.loads(_get(ydl, f"{LYRICS_API}?{urlencode(query)}"))
        except HTTPError as exc:
            if exc.status in (400, 404):   # it doesn't have the song, or can't read its name
                breaker.note(True)
                continue
            breaker.note(False)
            raise LyricsError(f"LRCLIB answered {exc.status}") from exc
        except Exception as exc:
            breaker.note(False)
            raise LyricsError(f"LRCLIB: {exc}") from exc
        breaker.note(True)
        if not isinstance(data, dict):
            continue
        try:
            fits = abs(float(data.get("duration")) - length) <= LYRICS_LENGTH_TOLERANCE_SECS
        except (TypeError, ValueError):
            fits = False
        synced = data.get("syncedLyrics")
        if fits and isinstance(synced, str) and _LRC_LINE_RE.search(synced):
            return synced.strip()
    return None


def _written_subtitles(info: dict) -> dict | None:
    """The video's own subtitles in the song's language as WebVTT, if it is clear which."""
    if not info.get("track") and "Music" not in (info.get("categories") or []):
        return None   # a talk's subtitles aren't lyrics
    by_lang = {lang: subs for lang, subs in (info.get("subtitles") or {}).items() if lang != "live_chat"}
    language = str(info.get("language") or "").split("-")[0]
    chosen = [subs for lang, subs in by_lang.items() if language and lang.split("-")[0] == language]
    if not chosen and len(by_lang) == 1:
        chosen = list(by_lang.values())
    return next((s for s in (chosen[0] if chosen else []) if s.get("ext") == "vtt" and s.get("url")), None)


def vtt_to_lrc(vtt: str) -> str | None:
    """WebVTT cues as LRC lines; an empty line where the singing stops for a while."""
    def secs(h, m, s, ms) -> float:
        return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

    lines: list[tuple[float, str]] = []
    ended = None
    for block in re.split(r"\n\s*\n", vtt.replace("\r\n", "\n").replace("\r", "\n")):
        m = _CUE_RE.search(block)
        if not m:
            continue
        start, end = secs(*m.groups()[:4]), secs(*m.groups()[4:])
        text = block[m.end():].partition("\n")[2]   # the cue's settings end its first line
        text = html.unescape(re.sub(r"<[^>]*>", "", text))
        text = " ".join(re.sub(r"[♪♫♬#]", " ", text).split())
        if ended is not None and start - ended >= LYRICS_GAP_SECS:
            lines.append((ended, ""))
        if text and (not lines or lines[-1][1] != text):
            lines.append((start, text))
        ended = end
    if not any(text for _, text in lines):
        return None
    return "\n".join(f"[{int(t // 60):02d}:{t % 60:05.2f}] {text}".rstrip() for t, text in
                     ((min(t, 5999.99), text) for t, text in lines))


# ── The file ──────────────────────────────────────────────────────────────────

def lrc_path(media: Path) -> Path:
    return media.with_name(media.stem + ".lrc")


def _write(media: Path, song: tuple[str, str, str] | None, lyrics: str) -> bool:
    head = ""
    if song and "[ti:" not in lyrics:
        head = f"[ar:{song[0]}]\n[ti:{song[1]}]\n"
    try:
        with open(lrc_path(media), "x", encoding="utf-8", newline="\n") as f:   # never over one that's there
            f.write(head + lyrics + "\n")
    except FileExistsError:
        return False
    return True


class LyricsPP(PostProcessor):
    """when="after_video": the lyrics of each audio file the item left on disk."""

    def run(self, info):
        for part in info.get("requested_downloads") or []:
            path = Path(part.get("filepath") or "")
            try:
                # A clip's or chapter's times don't start where the song's do
                if part.get("section_start") is None and path.name and path.is_file() \
                        and not lrc_path(path).exists():
                    self._save(info, path)
            except LyricsError as exc:
                log.warning(f"lyrics for {path.name}: {exc}")
            except Exception as exc:   # lyrics never fail a download
                log.warning(f"lyrics for {path.name} failed: {exc!r}")
        return [], info

    def _save(self, info: dict, path: Path) -> None:
        song = song_of(info)
        whole = info.get("duration")
        length = file_length(music_tags.open_easy(path)) or whole
        found = None
        subs = _written_subtitles(info)
        # SponsorBlock cut something out: the subtitles' times no longer fit the file
        if subs and whole and length and abs(length - whole) <= LYRICS_LENGTH_TOLERANCE_SECS:
            try:
                found = vtt_to_lrc(_get(self._downloader, subs["url"]).decode("utf-8", "replace"))
            except Exception as exc:
                log.info(f"the subtitles of {path.name} couldn't be read: {exc}")
        if not found and song:
            found = from_lrclib(self._downloader, song, length)
        if found and _write(path, song, found):
            self.to_screen(f"Saved the lyrics of {path.name}")


def fetch_folder(folder: Path, after: str, ydl_opts: dict, budget_secs: float) -> dict:
    """Lyrics for a folder's songs that have none, for about `budget_secs`, from the
    file after `after` (its path in the folder) on ("" = the first). The page asks again with `next`
    until it is None, so it can show progress and stop.

    {found, missing, next, done, total} or {error, …} when LRCLIB can't be asked.
    """
    from .vault import list_folder_files  # (vault imports the downloader's side)
    # The songs the open folder shows, its subfolders' too, by their path in it
    songs = sorted((f"{f['folder']}/{f['name']}".lstrip("/"), Path(f["path"])) for f in list_folder_files(str(folder))
                   if f".{f['ext']}" in AUDIO_EXTS)
    result = {"found": 0, "missing": 0, "next": None, "done": 0, "total": len(songs)}
    until = time.monotonic() + budget_secs
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, **ydl_opts}) as ydl:
        for i, (name, path) in enumerate(songs):
            if after and name <= after:
                continue
            if time.monotonic() >= until:
                # At least one song a call, or a slow one would ask forever
                if i and result["found"] + result["missing"]:
                    return {**result, "next": songs[i - 1][0], "done": i}
            if lrc_path(path).exists():
                continue
            song, length = _song_in(path)
            try:
                lyrics = from_lrclib(ydl, song, length) if song else None
            except LyricsError as exc:
                return {**result, "done": i, "error": str(exc)}
            if lyrics and _write(path, song, lyrics):
                result["found"] += 1
            else:
                result["missing"] += 1
    return {**result, "done": len(songs)}
