"""Vault business logic — folder listing, thumbnails, media player, mirror ops."""
from __future__ import annotations

import contextlib
import glob as _glob
import logging
import os
import re as _re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Callable, NamedTuple
from urllib.parse import quote

from . import analytics, covers, desktop, formats, thumb_cache
from .config import download_root, download_settings, load_config
from .constants import (
    AUDIO_FORMAT_LIKE,
    AUDIO_FORMATS,
    FILE_THUMBS_LIMIT,
    IMAGE_EXTS,
    M3U8_TEMP_MAX_AGE_SECS,
    MEDIA_EXTS,
    PLAYER_ARGV_MAX_CHARS,
    SUBTITLE_EXTS,
    SYNC_PLAN_HAVE_LIST_MAX,
    THUMB_COVER_RAW_MAX_BYTES,
    THUMB_FFMPEG_SEEK_SECS,
    THUMB_FFMPEG_TIMEOUT_SECS,
    THUMB_FFMPEG_WIDTH,
    THUMB_PREVIEW_LIMIT,
    THUMB_PREVIEW_PROBE_MAX,
    VIDEO_CONTAINERS,
    VIDEO_EXTS,
)
from .ffmpeg_locate import find_ffmpeg
from .library import folder_path_for_entry

log = logging.getLogger(__name__)

# yt-dlp downloads video and audio as separate parts ("Title.f399.mp4",
# "Title.f251.webm") and merges them. A part outlives a failed item in a
# playlist run (ignoreerrors): it isn't the media file, and the video one has
# no sound. The next sync finishes it from the part.
_FORMAT_PART_RE = _re.compile(r"\.f(\d+[\w-]*|(hls|dash|http)-[\w.=-]+)$", _re.IGNORECASE)
# The stream files yt-dlp merges: a "Ferrari.f40.mp3" or "Cars.f1.flac" is a
# title, not a part (it was hidden, then deleted as a stale part)
_FORMAT_PART_EXTS = frozenset({".mp4", ".webm", ".m4a"})


def is_format_part(path: Path) -> bool:
    return _is_part_name(path.name)


def _is_part_name(name: str) -> bool:
    stem, _, ext = name.rpartition(".")
    return ("." + ext).lower() in _FORMAT_PART_EXTS and bool(_FORMAT_PART_RE.search(stem))


def clean_stale_parts(folder: str, max_age_secs: float) -> int:
    """Delete yt-dlp parts no sync has finished for max_age_secs: the item
    left the playlist or stays unavailable, and the part (often the whole
    video) only takes space nobody sees. A younger part is kept: the next
    sync finishes the item from it. Returns how many were removed."""
    removed = 0
    cutoff = time.time() - max_age_secs
    # A finished download whose title looks like a part is a file, not a part
    downloaded = {name for name, _url, _id in _history_in(Path(folder))}
    try:
        for f in Path(folder).iterdir():
            if f.is_file() and is_format_part(f) and f.name not in downloaded \
                    and f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
    except OSError as exc:
        log.warning(f"stale part cleanup in {folder} stopped: {exc}")
    if removed:
        log.info(f"removed {removed} unfinished download part(s) from {folder}")
    return removed


def is_media(path: Path) -> bool:
    """A finished media file: a media extension, not hidden, not a yt-dlp part."""
    return _is_media_name(path.name)


def _is_media_name(name: str) -> bool:
    _, dot, ext = name.rpartition(".")
    return (bool(dot) and ("." + ext).lower() in MEDIA_EXTS and not name.startswith(".")
            and not _is_part_name(name))


def _entries(path: str | Path) -> list[os.DirEntry]:
    """One folder's entries in name order (as Path sorting has them), [] when
    unreadable. A DirEntry knows whether it is a file, and on Windows its
    size too, without another call per file: the vault reads big folders."""
    try:
        with os.scandir(path) as it:
            return sorted(it, key=lambda e: os.path.normcase(e.name))
    except OSError:
        return []


# A folder's download archive (yt-dlp's format)
ARCHIVE_NAME = "mellow_archive.txt"

# Matches yt-dlp's YouTube ID embedded in filenames: [dQw4w9WgXcW]
_YT_ID_RE = _re.compile(r'\[([A-Za-z0-9_-]{11})\]')

# ── Media player paths ────────────────────────────────────────────────────────

_VLC_PATHS = [
    r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
    "/usr/bin/vlc",
    "/usr/local/bin/vlc",
    "/snap/bin/vlc",
    "/var/lib/flatpak/exports/bin/org.videolan.VLC",
]
_MPV_PATHS = [
    "/usr/bin/mpv",
    "/usr/local/bin/mpv",
    "/snap/bin/mpv",
    r"C:\Program Files\mpv\mpv.exe",
    r"C:\Program Files (x86)\mpv\mpv.exe",
]
_MPC_PATHS = [
    r"C:\Program Files\MPC-HC\mpc-hc64.exe",
    r"C:\Program Files\MPC-HC\mpc-hc.exe",
    r"C:\Program Files (x86)\MPC-HC\mpc-hc.exe",
    r"C:\Program Files\MPC-BE x64\mpc-be64.exe",
    r"C:\Program Files (x86)\MPC-BE\mpc-be.exe",
]


# ── Vault folder list ─────────────────────────────────────────────────────────

def _unsorted_entries(path: str | Path) -> list[os.DirEntry]:
    """_entries() without the sorting, for counts: [] when unreadable."""
    try:
        with os.scandir(path) as it:
            return list(it)
    except OSError:
        return []


def _is_subfolder(entry: os.DirEntry) -> bool:
    """A folder the vault looks into: not a hidden one, nor a link to another place
    (a symlink, a Windows junction). Raises OSError."""
    return entry.is_dir(follow_symlinks=False) and not entry.is_junction() and not entry.name.startswith(".")


def _folders_under(path: str | Path) -> Iterator[tuple[Path, list[os.DirEntry]]]:
    """(folder, its entries in name order) for a folder, then each of its subfolders,
    also in name order. The same ones a card's count goes through."""
    pending = [Path(path)]
    while pending:
        here = pending.pop()
        entries = _entries(here)
        yield here, entries
        inside = []
        for entry in entries:
            with contextlib.suppress(OSError):
                if _is_subfolder(entry):
                    inside.append(here / entry.name)
        pending.extend(reversed(inside))


def get_folder_media_stats(path: str) -> dict:
    """Media files in a folder and its subfolders (_is_subfolder; an unreadable
    one is left out)."""
    total, count = 0, 0
    pending = [path]
    while pending:
        for entry in _unsorted_entries(pending.pop()):
            try:
                if _is_subfolder(entry):
                    pending.append(entry.path)
                elif _is_media_name(entry.name) and entry.is_file():
                    total += entry.stat().st_size
                    count += 1
            except OSError:
                pass
    return {"item_count": count, "size_bytes": total}


def _folder_record(path: str, name: str, counts: bool = True, **extra) -> dict:
    """One vault folder card: media count and size plus the folder's times."""
    try:
        st = Path(path).stat()
    except OSError:
        st = None
    return {
        "path": path, "name": name, **(get_folder_media_stats(path) if counts else {}),
        "created_at": st.st_ctime if st else None,
        "modified_at": st.st_mtime if st else None,
        **extra,
    }


def folder_gone(path: str, cfg: dict) -> bool:
    """A vault folder that was there and isn't now: its drive unplugged, a
    network share not mounted, or moved or deleted outside MellowDLP.

    Known to have been there: added with + WATCH (which makes it) or synced
    before. A linked folder that never synced isn't gone: its first sync makes it.
    """
    known = path in cfg.get("watched_folders", []) or path in cfg.get("vault_sync_times", {})
    return known and not os.path.isdir(path)


def _download_root_folders(base_path: str, counts: bool = True) -> list[dict]:
    """Every subfolder of the download folder."""
    root = Path(base_path)
    try:
        subdirs = sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))
    except OSError:
        return []
    return [_folder_record(str(d), d.name, counts) for d in subdirs]


def build_folder_list(base_path: str, cfg: dict, counts: bool = True) -> list[dict]:
    """Return the full vault folder list (download folder + watched + library-linked).
    counts=False: without each folder's media count and size (a walk of every
    folder), for callers that only need which folders there are."""
    all_folders = _download_root_folders(base_path, counts)
    by_path: dict[str, dict] = {f["path"]: f for f in all_folders}

    for wp in cfg.get("watched_folders", []):
        norm = str(Path(wp))
        if norm not in by_path:
            # One that isn't there (its drive unplugged) still has its card, marked
            # `missing`: its links and settings are still there, and it comes back
            extra = {} if Path(norm).is_dir() else {"missing": True}
            by_path[norm] = _folder_record(norm, Path(norm).name, counts, watched=True, **extra)
            all_folders.append(by_path[norm])

    root = download_root(cfg)
    for entry in analytics.get_library_entries():
        if not (entry.get("folder") or entry.get("folder_name")):
            continue
        actual_path = folder_path_for_entry(entry, root)
        norm = str(Path(actual_path))
        link = {"library_id": entry["id"], "library_name": entry["name"]}
        if norm in by_path:
            for key, value in link.items():
                by_path[norm].setdefault(key, value)
            continue
        # A library folder shows even before its first sync created it
        if folder_gone(norm, cfg):
            link["missing"] = True
        by_path[norm] = _folder_record(actual_path, entry.get("folder_name") or Path(actual_path).name,
                                       counts, **link)
        all_folders.append(by_path[norm])

    vault_names = cfg.get("vault_names", {})
    vault_hidden = set(cfg.get("vault_hidden", []))
    vault_sync_times = cfg.get("vault_sync_times", {})
    vault_playlists = cfg.get("vault_playlists", {})
    # Every linked folder's last syncs in one query, not one each
    outcomes = analytics.recent_sync_outcomes_of(
        [f["path"] for f in all_folders if vault_playlists.get(f["path"])])
    for f in all_folders:
        if f["path"] in vault_names:
            f["name"] = vault_names[f["path"]]
        f["playlist_count"] = len(vault_playlists.get(f["path"]) or [])
        if f["playlist_count"] and f["path"] in vault_sync_times:
            f["last_synced"] = vault_sync_times[f["path"]]
        if f["playlist_count"]:
            _add_sync_trouble(f, cfg, outcomes.get(f["path"], []))
    return [f for f in all_folders if f["path"] not in vault_hidden]


def _add_sync_trouble(folder: dict, cfg: dict, outcomes: list[tuple[str, float]]) -> None:
    """The card says when a folder's syncs keep failing, and when auto-sync tries again."""
    from . import scheduler
    interval = scheduler.interval_for(cfg, folder["path"]) or 0
    wait, failures = scheduler.hold_off(folder["path"], interval, outcomes)
    if failures:
        folder["sync_failures"] = failures
        if cfg.get("auto_sync_enabled") and interval:
            folder["sync_retry_in"] = int(wait)


# ── A folder's own files, subfolders included ─────────────────────────────────
# A file name template may make subfolders ("%(uploader)s/%(title)s.%(ext)s"), so what a
# folder holds isn't only its top level. But a vault folder may also sit inside another
# one, and its files are its own: the outer folder's mirror must never propose them.

def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _vault_folders_inside(folder: Path) -> set[str]:
    """The other vault folders in `folder` that somebody set up: watched, linked to a
    playlist, a library entry's (normalised paths)."""
    cfg = load_config()
    root = download_root(cfg)
    known = [str(root), *cfg.get("watched_folders", []), *cfg.get("vault_playlists", {}), *cfg.get("vault_sync_formats", {}),
             *cfg.get("vault_hidden", []),      # taken out of the Vault: its files stay the user's
             *(folder_path_for_entry(e, root) for e in analytics.get_library_entries()
               if e.get("folder") or e.get("folder_name"))]
    inside = _norm(folder).rstrip(os.sep) + os.sep
    return {n for n in map(_norm, filter(None, known)) if n.startswith(inside)}


class _Own(NamedTuple):
    files: list[Path]       # its media files
    folders: set[Path]      # it and its subfolders
    complete: bool          # all of it could be read


def _own_files(folder: Path, strict: bool = True) -> _Own:
    """What `folder` holds, subfolders included.

    Left out: hidden and symlinked folders, and other vault folders (_vault_folders_inside,
    or one with an archive of its own). Every subfolder of the download folder is a card of
    the Vault: `strict` leaves those out too. Not strict, one nobody set up counts as this
    folder's, since the template of a sync into the download folder may have made it.
    """
    others = _vault_folders_inside(folder)
    cards = strict and _norm(folder) == _norm(download_root(load_config()))
    own = _Own([], set(), True)
    pending = [folder]
    while pending:
        here = pending.pop(0)
        try:
            with os.scandir(here) as it:
                entries = sorted(it, key=lambda e: os.path.normcase(e.name))
        except OSError:
            own = own._replace(complete=False)
            continue
        if here != folder and any(e.name == ARCHIVE_NAME for e in entries):
            continue
        own.folders.add(here)
        for entry in entries:
            try:
                if entry.is_junction():     # Windows' folder links: never followed, like symlinks
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if not (cards or entry.name.startswith(".") or _norm(entry.path) in others):
                        pending.append(here / entry.name)
                elif _is_media_name(entry.name) and entry.is_file():
                    own.files.append(here / entry.name)
            except OSError:
                own = own._replace(complete=False)
    return own


def _youtube_files(folder: Path, own: _Own) -> dict[str, Path]:
    """YouTube id -> file, for the folder's own files that say it in their name or that the
    download history knows ("%(title)s", the default, says nothing)."""
    ids: dict[str, Path] = {}
    for f in own.files:
        m = _YT_ID_RE.search(f.name)
        if m:
            ids[m.group(1)] = f
    for f, url, video_id in _history_under(folder):
        found = _youtube_id(url, video_id)
        # By its folder, not its name: "Turbo.f150.mp4" looks like a yt-dlp part, but was downloaded
        if found and f.parent in own.folders:
            ids.setdefault(found, f)
    return ids


# ── Folder file listing ───────────────────────────────────────────────────────

def list_folder_files(path: str) -> list[dict]:
    """The media files its card counts: the folder's own, then its subfolders'.
    `folder` says which subfolder ("Artist/Album", "" for the folder itself)."""
    root = Path(path)
    files = []
    for here, entries in _folders_under(root):
        inside = "" if here == root else here.relative_to(root).as_posix()
        with_lyrics = {e.name[:-4] for e in entries if e.name.lower().endswith(".lrc")}
        for entry in entries:
            try:
                if not (_is_media_name(entry.name) and entry.is_file()):
                    continue
                stat = entry.stat()
            except OSError:
                continue
            f = here / entry.name
            files.append({
                "name": f.name,
                "path": str(f),
                "folder": inside,
                "size_bytes": stat.st_size,
                "modified": stat.st_mtime,
                "created": stat.st_ctime,
                "ext": f.suffix.lower().lstrip("."),
                "lyrics": f.stem in with_lyrics,
            })
    return files


# ── Thumbnail serving ─────────────────────────────────────────────────────────

# Media files no thumbnail could be made for. The vault grid asks for every
# file's thumbnail on each render; without this an audio file with no cover
# art spawned ffmpeg again every time.
_thumb_failed: set[tuple[str, float]] = set()

# Thumbnail files next to a media file, sharing its stem
_SIDECAR_EXTS = (".jpg", ".jpeg", ".png", ".webp")


def _no_window() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def _generate_thumb(media: Path, out: Path) -> bool:
    """Make a .jpg thumbnail at `out` with ffmpeg.

    Video: grab a frame. Audio: pull out the embedded cover art, if any (the
    formats mutagen can't read: Matroska audio, a damaged tag).
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return False
    scale = f"scale={THUMB_FFMPEG_WIDTH}:-1"
    kw: dict = {"capture_output": True, "timeout": THUMB_FFMPEG_TIMEOUT_SECS, **_no_window()}

    def made() -> bool:
        return out.exists() and out.stat().st_size > 0

    try:
        if media.suffix.lower() in VIDEO_EXTS:
            result = subprocess.run(
                [ffmpeg, "-ss", str(THUMB_FFMPEG_SEEK_SECS), "-i", str(media), "-frames:v", "1",
                 "-vf", scale, "-q:v", "4", "-y", str(out)], **kw)
            if result.returncode != 0 or not made():
                # Short clips: retry from the start
                result = subprocess.run(
                    [ffmpeg, "-i", str(media), "-frames:v", "1",
                     "-vf", scale, "-q:v", "4", "-y", str(out)], **kw)
        else:
            # The cover art of an audio file is its only "video" stream
            result = subprocess.run(
                [ffmpeg, "-i", str(media), "-map", "0:v:0", "-frames:v", "1",
                 "-vf", scale, "-q:v", "4", "-y", str(out)], **kw)
        ok = result.returncode == 0 and made()
    except Exception:
        ok = False
    if not ok:
        out.unlink(missing_ok=True)
    return ok


def _shrink_cover(data: bytes) -> bytes | None:
    """A big embedded cover (a 3000 px PNG) as a THUMB_FFMPEG_WIDTH jpg, or
    None without ffmpeg (the cover is then shown as it is)."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    try:
        result = subprocess.run(
            [ffmpeg, "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-vf", f"scale={THUMB_FFMPEG_WIDTH}:-1",
             "-q:v", "4", "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1"],
            input=data, capture_output=True, timeout=THUMB_FFMPEG_TIMEOUT_SECS, **_no_window())
    except Exception:
        return None
    return result.stdout if result.returncode == 0 and result.stdout[:3] == b"\xff\xd8\xff" else None


def _audio_cover(p: Path) -> tuple[bytes, str] | None | bool:
    """The cover inside an audio file (mutagen), scaled down when it's big.
    False: its tags were read and hold none (no need to ask ffmpeg)."""
    try:
        cover = covers.embedded_cover(p)
    except covers.NoCoverError:
        return False
    if cover is None:
        return None
    data, mime = cover
    if len(data) > THUMB_COVER_RAW_MAX_BYTES:
        small = _shrink_cover(data)
        if small:
            return small, "image/jpeg"
    return data, mime


def _media_thumb(p: Path) -> tuple[bytes, str] | None:
    """A thumbnail for a media file with no sidecar: from the cache, else made.

    Audio: the cover inside the file (mutagen, no ffmpeg needed), then ffmpeg
    for what mutagen can't read. Video: a frame (ffmpeg), kept as a sidecar
    next to the file like a downloaded thumbnail. Whatever can't be written
    next to the file (a read-only folder) goes to the user's cache.
    """
    try:
        st = p.stat()
    except OSError:
        return None
    key = (str(p), st.st_mtime)
    if key in _thumb_failed:
        return None
    hit = thumb_cache.get(p, st)
    if hit:
        return hit
    if p.suffix.lower() not in VIDEO_EXTS:
        found = _audio_cover(p)
        if found:
            thumb_cache.put(p, st, *found)
            return found
        if found is False:
            _thumb_failed.add(key)
            return None
    # ffmpeg writes into the cache folder (always ours to write), then the
    # frame of a video moves next to it when that folder can be written to
    made = None
    try:
        thumb_cache.folder().mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp_name = tempfile.mkstemp(dir=str(thumb_cache.folder()), suffix=".jpg")
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            if _generate_thumb(p, tmp):
                made = tmp.read_bytes()
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as exc:
        log.warning(f"no thumbnail for {p}: {exc}")
    if not made:
        _thumb_failed.add(key)
        return None
    if p.suffix.lower() in VIDEO_EXTS:
        try:
            (p.parent / (p.stem + ".jpg")).write_bytes(made)
            return made, "image/jpeg"
        except OSError:
            pass            # read-only folder: the cache keeps it
    thumb_cache.put(p, st, made, "image/jpeg")
    return made, "image/jpeg"


def get_thumb_bytes(path: str) -> tuple[bytes, str] | None:
    """Return (raw_bytes, mime_type) for a thumbnail, or None if not found."""
    p = Path(path)
    if p.suffix.lower() in IMAGE_EXTS and p.exists():
        mime = _mime_for_ext(p.suffix.lower())
        try:
            return p.read_bytes(), mime
        except Exception:
            return None
    if not p.exists():
        return None
    # Sidecars share the media file's full stem: "Episode.10.mp4" pairs with
    # "Episode.10.jpg" (with_suffix would look for "Episode.jpg", which is a
    # different video's thumbnail or nothing)
    for ext in _SIDECAR_EXTS:
        thumb = p.parent / (p.stem + ext)
        if thumb.exists():
            try:
                return thumb.read_bytes(), _mime_for_ext(ext)
            except Exception:
                return None
    # No sidecar (pre-existing file / watched folder): the cover inside, or a frame
    if p.suffix.lower() in MEDIA_EXTS:
        return _media_thumb(p)
    return None


def has_thumb(p: Path) -> bool:
    """Whether a media file without a sidecar has a picture to show, without
    running ffmpeg: one already made, or a cover inside (mutagen)."""
    try:
        st = p.stat()
    except OSError:
        return False
    if (str(p), st.st_mtime) in _thumb_failed:
        return False
    if thumb_cache.get(p, st) is not None:
        return True
    if p.suffix.lower() in VIDEO_EXTS:
        return False
    try:
        return covers.embedded_cover(p) is not None
    except covers.NoCoverError:
        return False


def _mime_for_ext(ext: str) -> str:
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".png":
        return "image/png"
    return "image/webp"


# ── Folder preview mosaics ────────────────────────────────────────────────────

def thumb_url(path: Path | str, entry: os.DirEntry | None = None) -> str:
    """The /api/vault/thumb URL of a picture or media file, with its version (mtime): a changed
    file gets a new URL, so the window never shows the old picture it kept (thumbs.py)."""
    try:
        version = (entry.stat() if entry is not None else os.stat(path)).st_mtime_ns
    except OSError:
        version = 0
    return f"/api/vault/thumb?path={quote(str(path))}&v={version}"


def get_folder_previews(path: str) -> list[str]:
    """Return up to THUMB_PREVIEW_LIMIT thumbnail URLs for a folder, its own files' first."""
    thumb_urls: list[str] = []
    probes = 0
    for here, entries in _folders_under(path):
        files: list[tuple[Path, os.DirEntry]] = []
        for entry in entries:
            try:
                if entry.is_file():
                    files.append((Path(entry.name), entry))
            except OSError:
                pass
        img_map = {f.stem.lower(): (f, e) for f, e in files if f.suffix.lower() in IMAGE_EXTS}
        for f, entry in files:
            if not is_media(f):
                continue
            match = img_map.get(f.stem.lower())
            if match:
                thumb_urls.append(thumb_url(here / match[0], match[1]))
            elif probes < THUMB_PREVIEW_PROBE_MAX:
                # No sidecar (a folder of FLACs copied in): its own cover, or one made before
                probes += 1
                if has_thumb(here / f):
                    thumb_urls.append(thumb_url(here / f, entry))
            if len(thumb_urls) >= THUMB_PREVIEW_LIMIT:
                return thumb_urls
    return thumb_urls


# ── File thumb resolution ─────────────────────────────────────────────────────

def resolve_file_thumbs(paths: list[str], get_conn: Callable) -> dict[str, str]:
    """Map file paths to their thumbnail URL (sidecar or DB fallback)."""
    result: dict[str, str] = {}
    _dir_cache: dict[str, dict] = {}

    def _dir_images(parent: Path) -> dict:
        key = str(parent)
        if key not in _dir_cache:
            images = {}
            for entry in _entries(parent):
                try:
                    if Path(entry.name).suffix.lower() in IMAGE_EXTS and entry.is_file():
                        images[Path(entry.name).stem.lower()] = entry
                except OSError:
                    pass
            _dir_cache[key] = images
        return _dir_cache[key]

    no_sidecar: list[str] = []
    for p in paths[:FILE_THUMBS_LIMIT]:
        fp = Path(p)
        match = _dir_images(fp.parent).get(fp.stem.lower())
        if match:
            result[p] = thumb_url(fp.parent / match.name, match)
        else:
            no_sidecar.append(p)
    if no_sidecar:
        # One query for the whole folder, not one per file
        with get_conn() as con:
            rows = con.execute(
                "SELECT file_path, any_value(thumbnail_url) FROM downloads "
                "WHERE list_contains(?, file_path) AND thumbnail_url IS NOT NULL GROUP BY file_path",
                [no_sidecar]).fetchall()
        result.update({path: url for path, url in rows if url})
    return result


# ── Folder stats ──────────────────────────────────────────────────────────────

def get_folder_stats(path: str, linked_playlists: list) -> dict:
    p = Path(path)
    # One os.scandir per folder, like the cards (get_folder_media_stats): the
    # listing knows file vs folder, and on Windows the size and mtime too, so
    # a big folder costs no extra call per file. Symlinked folders aren't
    # followed; an unreadable subfolder is left out, the rest still counts.
    file_count = 0
    media: list[tuple[str, int, float, str]] = []  # (name, size, mtime, ext)
    pending = [str(p)]
    while pending:
        for entry in _entries(pending.pop()):
            try:
                if _is_subfolder(entry):
                    pending.append(entry.path)
                    continue
                if entry.name.startswith(".") or not entry.is_file():
                    continue
                file_count += 1
                if _is_media_name(entry.name):
                    st = entry.stat()
                    media.append((entry.name, st.st_size, st.st_mtime,
                                  os.path.splitext(entry.name)[1].lower()))
            except OSError:
                pass
    total_size = sum(m[1] for m in media)
    video_count = sum(1 for m in media if m[3] in VIDEO_EXTS)
    audio_count = len(media) - video_count
    format_counts: dict = {}
    for m in media:
        ext = m[3].lstrip(".")
        if ext:
            format_counts[ext] = format_counts.get(ext, 0) + 1
    by_size = sorted(media, key=lambda m: m[1], reverse=True)
    avg_size = int(total_size / len(media)) if media else 0
    largest = {"name": by_size[0][0], "size": by_size[0][1]} if by_size else None
    smallest = {"name": by_size[-1][0], "size": by_size[-1][1]} if by_size else None
    by_mtime = sorted(media, key=lambda m: m[2])
    newest = {"name": by_mtime[-1][0], "ts": by_mtime[-1][2]} if by_mtime else None
    oldest = {"name": by_mtime[0][0], "ts": by_mtime[0][2]} if by_mtime else None
    return {
        "path": str(p),
        "file_count": file_count,
        "media_count": len(media),
        "video_count": video_count,
        "audio_count": audio_count,
        "total_size_bytes": total_size,
        "avg_size_bytes": avg_size,
        "formats": format_counts,
        "largest_file": largest,
        "smallest_file": smallest,
        "newest_file": newest,
        "oldest_file": oldest,
        "linked_playlists": len(linked_playlists),
    }


# ── Mirror preview & confirm ──────────────────────────────────────────────────

def _read_playlists(vp: list[str], request_opts: dict | None) -> tuple[list[dict], list[str]]:
    """([{title, entries}] for each linked playlist that could be read, [urls that couldn't]).

    A flat listing: ids, urls and titles in playlist order, no video pages.
    """
    import yt_dlp as _ydl

    from . import downloader
    ydl_opts: dict = {"quiet": True, "extract_flat": True, "skip_download": True}
    if request_opts:
        # Same cookies/proxy as the sync itself, so private playlists list
        downloader._apply_cookie_opts(ydl_opts, request_opts)
        downloader._apply_network_opts(ydl_opts, request_opts)
    lists: list[dict] = []
    fetch_errors: list[str] = []
    for playlist_url in vp:
        try:
            with _ydl.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(playlist_url, download=False)
            if not info:
                raise ValueError("no playlist data")
            lists.append({"title": info.get("title"),
                          "entries": [e for e in (info.get("entries") or []) if e]})
        except Exception as exc:
            log.warning(f"could not read playlist {playlist_url}: {exc}")
            fetch_errors.append(playlist_url)
    return lists, fetch_errors


def mirror_may_delete(path: str, files: list[str]) -> list[str]:
    """Those of `files` a mirror sync of the folder `path` may delete: media files right in it, and in
    its own subfolders the videos a preview can name. Never another vault folder's file, nor what a
    symlink leads to."""
    folder = Path(path)
    root = folder.resolve()
    below = {f.resolve() for f in _youtube_files(folder, _own_files(folder)).values()}
    allowed = []
    for file in files:
        with contextlib.suppress(OSError, ValueError):
            real = Path(file).resolve()
            if Path(file).suffix.lower() in MEDIA_EXTS and root in real.parents and (real.parent == root or real in below):
                allowed.append(file)
    return allowed


# Its host only: yt-dlp ends a feed's links with "#__youtubedl_smuggle=…"
_YT_HOST_RE = _re.compile(r'(?:\w+://)?[^/?#]*youtu', _re.I)


def _off_youtube(entry: dict) -> bool:
    """A playlist entry known to be another site's (one that says nothing of its site isn't)."""
    site, url = entry.get("ie_key") or entry.get("extractor_key") or "", entry.get("url") or ""
    return bool(site or url) and not site.lower().startswith("youtube") and not _YT_HOST_RE.match(url)


def get_mirror_preview(path: str, vp: list[str], request_opts: dict | None = None) -> dict:
    """Return local files not present in any linked playlist.

    `no_deletions_reason` is there only when nothing is offered because of the site:
    "not_youtube", files are matched to their playlist by YouTube id alone.
    """
    lists, fetch_errors = _read_playlists(vp, request_opts)
    playlist_ids = {e["id"] for pl in lists for e in pl["entries"] if e.get("id")}

    p = Path(path)
    try:
        os.scandir(p).close()
    except OSError as exc:
        return {"error": f"Cannot read {p}: {exc}"}
    # IDs backed by an actual file on disk (deletable) vs archive-only IDs
    # (no file — listing them as deletable produced size-0 phantom entries).
    # The history says which video a "%(title)s"-named file is, or mirror mode
    # could never remove anything.
    file_ids = _youtube_files(p, _own_files(p))
    # Only youtube entries can be matched against YouTube playlist IDs
    archive_ids = {key.split(" ", 1)[1] for key in _archive_keys(p) if key.startswith("youtube ")}

    to_delete = []
    # A playlist that failed to load would make its files look orphaned:
    # propose no deletions at all unless every linked playlist was read
    if playlist_ids and not fetch_errors:
        for vid_id, f_path in file_ids.items():
            if vid_id not in playlist_ids:
                if not f_path.exists():
                    continue
                to_delete.append({
                    "path": str(f_path),
                    # "Rick Astley/Song.mp3": which subfolder it is in, before it is deleted
                    "name": f_path.relative_to(p).as_posix(),
                    "size": f_path.stat().st_size, "video_id": vid_id,
                })
    known_ids = set(file_ids) | archive_ids
    preview = {
        "to_delete": to_delete,
        "to_add_count": len(playlist_ids - known_ids),
        "unchanged_count": len(playlist_ids & known_ids),
        "playlist_count": len(vp),
        "playlist_ids_found": len(playlist_ids),
        "fetch_errors": fetch_errors,
    }
    # With every playlist read, `lists` follows `vp`; an empty one is judged by its own link
    if not to_delete and not fetch_errors and any(
            _off_youtube(e) for url, pl in zip(vp, lists) for e in pl["entries"] or [{"url": url}]):
        preview["no_deletions_reason"] = "not_youtube"
    return preview


def _archive_keys(folder: Path) -> set[str]:
    """The folder's download archive as yt-dlp keys it: "<extractor> <id>",
    extractor lowercased (old hidden archives included)."""
    keys: set[str] = set()
    for archive_file in [folder / ARCHIVE_NAME, *folder.glob(".mellow_archive_*.txt")]:
        try:
            lines = archive_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            parts = line.strip().split(" ", 1)      # an id may have spaces of its own
            if len(parts) == 2:
                keys.add(f"{parts[0].lower()} {parts[1]}")
    return keys


def archive_key(entry: dict) -> str | None:
    """The line yt-dlp's download archive records for a playlist entry
    ("<extractor> <id>", as YoutubeDL._make_archive_id builds it), or None."""
    extractor = entry.get("extractor_key") or entry.get("ie_key")
    return f"{extractor.lower()} {entry['id']}" if extractor and entry.get("id") else None


def sync_plan(folder: str, urls: list[str], request_opts: dict | None = None) -> dict | None:
    """What a sync of `folder` will find, before it downloads anything.

    Reads the linked playlists the way the sync will (flat, same cookies) and
    marks each item `have` when the folder's archive records it, which is what
    makes yt-dlp skip it. Returns {items (to download, in playlist order),
    have_items (at most SYNC_PLAN_HAVE_LIST_MAX), total, have, new,
    failed_playlists}, or None when no playlist could be read.
    """
    from . import downloader
    lists, fetch_errors = _read_playlists(urls, request_opts)
    if not lists:
        return None
    p = Path(folder)
    if p.is_dir():
        generate_archive(folder)    # the backfill the sync itself starts with
    have_keys = _archive_keys(p)
    new: list[dict] = []
    have: list[dict] = []
    seen: set[str] = set()
    for pl in lists:
        entries = [e for e in pl["entries"] if e]
        for item, entry in zip(downloader._flat_items(entries), entries):
            key, there = archive_key(entry), False
            if key:
                there = key in have_keys
            elif link := downloader.plain_link_info(entry):     # a podcast's episode
                key, there = downloader.plain_link_key(link), downloader.plain_link_in_archive(link, have_keys, p)
            if key and key in seen:
                continue    # in two linked playlists: downloaded once
            if key:
                seen.add(key)
            (have if there else new).append(item)
    return {
        "items": new,
        "have_items": have[:SYNC_PLAN_HAVE_LIST_MAX],
        "total": len(new) + len(have),
        "have": len(have),
        "new": len(new),
        "failed_playlists": fetch_errors,
    }


_YT_URL_ID_RE = _re.compile(r'(?:[?&]v=|youtu\.be/|/shorts/)([A-Za-z0-9_-]{11})')


def _history_under(folder: Path) -> list[tuple[Path, str, str | None]]:
    """(file, source URL, item id) of the files in `folder` and below that the
    download history knows (the id is recorded from 2.10.0 on)."""
    # Only the rows under the folder (a big history is 50,000 rows: making a Path
    # of each took 400 ms). The prefix test is looser than the check below (case
    # and separators folded), never stricter
    prefix = str(folder).lower().replace("\\", "/").rstrip("/") + "/"
    try:
        with analytics.get_conn() as con:
            rows = con.execute(
                "SELECT file_path, url, video_id FROM downloads "
                "WHERE status='success' AND file_path IS NOT NULL "
                "AND starts_with(replace(lower(file_path), '\\', '/'), ?)", [prefix]
            ).fetchall()
    except Exception:
        return []
    found = []
    for file_path, url, video_id in rows:
        f = Path(file_path)
        if folder in f.parents and f.is_file():
            found.append((f, url or "", video_id))
    return found


def _history_in(folder: Path) -> list[tuple[str, str, str | None]]:
    """(file name, source URL, item id) of the history's files right in `folder`."""
    return [(f.name, url, video_id) for f, url, video_id in _history_under(folder) if f.parent == folder]


def _youtube_id(url: str, video_id: str | None) -> str | None:
    """The YouTube id of a history row, None when it isn't a YouTube video."""
    m = _YT_URL_ID_RE.search(url)
    if m:
        return m.group(1)
    return video_id if video_id and "youtu" in url else None     # an item recorded with its playlist's link


def _history_ids_in(folder: Path) -> dict[str, str]:
    """YouTube id -> file name, for files in `folder` that the download
    history knows the source URL of."""
    ids: dict[str, str] = {}
    for name, url, video_id in _history_in(folder):
        found = _youtube_id(url, video_id)
        if found:
            ids.setdefault(found, name)
    return ids


# ── Re-tag ────────────────────────────────────────────────────────────────────

def retag(path: str, vp: list[str], request_opts: dict | None = None,
          in_use: Callable[[], bool] | None = None) -> dict:
    """Tag a folder's audio files as one album, numbered in the linked
    playlist's current order (music_tags.retag_folder).

    The album is the playlist's name (the folder's name without a playlist,
    or with several). Files are matched to playlist items by the URL they
    were downloaded from, or the [id] in their name. Nothing is written when
    a linked playlist can't be read: its numbers would be wrong, nor when
    `in_use()` says a download has started writing into the folder since
    ({"in_use": True}).
    """
    from . import music_tags
    folder = Path(path)
    lists, fetch_errors = _read_playlists(vp, request_opts) if vp else ([], [])
    if fetch_errors:
        return {"error": "The linked playlist couldn't be read: nothing was changed. "
                         "Check the connection (and cookies for a private playlist), then try again."}
    if in_use and in_use():
        return {"in_use": True}
    album = lists[0]["title"] if len(lists) == 1 and lists[0]["title"] else folder.name

    history = _history_in(folder)
    by_id = {vid: name for name, _, vid in history if vid}
    for vid, name in _history_ids_in(folder).items():
        by_id.setdefault(vid, name)
    # A URL names one file only for sites that give each item its own page
    names_per_url: dict[str, set[str]] = {}
    for name, url, _ in history:
        names_per_url.setdefault(url, set()).add(name)
    by_url = {url: next(iter(names)) for url, names in names_per_url.items() if url and len(names) == 1}
    try:
        for f in folder.iterdir():
            m = _YT_ID_RE.search(f.name)
            if m and f.is_file():
                by_id.setdefault(m.group(1), f.name)
    except OSError as exc:
        return {"error": f"Cannot read {folder}: {exc}"}
    order: dict[str, int] = {}
    position = 0
    for pl in lists:
        for entry in pl["entries"]:
            position += 1
            name = (by_id.get(entry.get("id") or "")
                    or by_url.get(entry.get("url") or "") or by_url.get(entry.get("webpage_url") or ""))
            if name:
                order.setdefault(name, position)
    result = music_tags.retag_folder(folder, album, order)
    return {**result, "album": album, "numbered": len(order)}


def _subtitle_files(media: Path) -> list[Path]:
    """The media file's subtitles: "<stem>.<lang>.srt" or "<stem>.srt".

    "Song.mp4" must not claim "Song.part2.en.srt" (another file's), nor
    "Song.live.srt" when a "Song.live.mp4" sits in the same folder.
    """
    try:
        siblings = list(media.parent.iterdir())
    except OSError:
        return []
    media_stems = {f.stem for f in siblings if f.suffix.lower() in MEDIA_EXTS}
    prefix = media.stem + "."
    found = []
    for side in siblings:
        if side.suffix.lower() not in SUBTITLE_EXTS:
            continue
        base = side.name[:-len(side.suffix)]
        lang = base[len(prefix):] if base.startswith(prefix) else None
        if base == media.stem or (lang and "." not in lang and base not in media_stems):
            found.append(side)
    return found


def _unlink(path: Path, missing_ok: bool = False) -> None:
    """Path.unlink, read-only files too: Windows refuses to delete a file with
    the read-only attribute (WinError 5), which DELETE then reported as an
    error. The user asked for it to go, as Explorer's Delete would do."""
    try:
        path.unlink(missing_ok=missing_ok)
    except PermissionError:
        mode = path.stat().st_mode
        if mode & stat.S_IWRITE:
            raise                      # writable already: refused for another reason
        os.chmod(path, mode | stat.S_IWRITE)
        path.unlink(missing_ok=missing_ok)


def delete_media_file(path: Path) -> None:
    """Delete a media file, its thumbnail and subtitle sidecars and its history rows.

    Without the history rows going too, "you already have this" kept pointing
    at a deleted file. Raises OSError when the media file itself can't go.
    The sidecars stay while another media file has the name ("Song.mp4" next
    to "Song.mp3"): they are named alike, so they go with the last one.
    """
    _unlink(path)
    if not any(_is_media_name(e.name) and Path(e.name).stem.lower() == path.stem.lower() for e in _entries(path.parent)):
        for ext in _SIDECAR_EXTS:
            with contextlib.suppress(OSError):
                _unlink(path.with_suffix(ext), missing_ok=True)
        for side in _subtitle_files(path):
            with contextlib.suppress(OSError):
                _unlink(side)
    try:
        analytics.delete_history_by_path(str(path))
    except Exception as exc:
        log.warning(f"history cleanup failed for {path.name}: {exc}")


def confirm_mirror_delete(paths: list[str]) -> dict:
    deleted, errors = 0, []
    for fp in paths:
        f = Path(fp)
        if not f.is_file():
            continue
        try:
            delete_media_file(f)
            deleted += 1
        except OSError as exc:
            errors.append({"path": fp, "error": str(exc)})
    return {"deleted": deleted, "errors": errors}


# ── Archive file ──────────────────────────────────────────────────────────────

def generate_archive(folder: str, prune: bool = False) -> dict:
    """Create or update mellow_archive.txt.

    prune=False (default): only writes if the file is missing or empty —
      merges old hidden archives and backfills from media files on disk.
      Used by the downloader and initial vault-watch setup so yt-dlp can
      skip files that are already present.

    prune=True: always rewrites — backfills new entries AND removes entries
      whose files have been deleted. Only YouTube IDs can be verified from
      filenames; other extractor entries are left untouched.
    """
    p = Path(folder)
    archive_path = p / ARCHIVE_NAME

    file_has_content = archive_path.exists() and archive_path.stat().st_size > 0
    if not prune and file_has_content:
        return {"ok": True, "path": str(archive_path), "migrated": False, "backfilled": 0, "pruned": 0}

    # Read existing archive lines
    existing_lines: list[str] = []
    if archive_path.exists():
        existing_lines = [
            ln.strip()
            for ln in archive_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            if ln.strip()
        ]

    # Merge + remove all old hidden archives
    migrated = False
    seen = set(existing_lines)
    for old in sorted(_glob.glob(str(p / ".mellow_archive_*.txt"))):
        try:
            old_path = Path(old)
            for ln in old_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                ln = ln.strip()
                if ln and ln not in seen:
                    existing_lines.append(ln)
                    seen.add(ln)
            old_path.unlink()
            migrated = True
        except OSError:
            pass

    # Split YouTube entries (verifiable via filename) from everything else
    yt_in_archive: dict[str, str] = {}  # youtube_id → full line
    other_lines: list[str] = []
    for line in existing_lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0].lower() == "youtube":
            yt_in_archive[parts[1]] = line
        else:
            other_lines.append(line)

    # The videos on disk, by the [id] in their name or by the history for the ones
    # named by their title ("%(title)s", the default). Without those, or without
    # the subfolders a template makes, pruning dropped every such entry and the
    # next sync downloaded the whole playlist again
    disk_yt_ids = _youtube_files(p, _own_files(p))
    # An entry goes only when its file is surely gone: not while part of the
    # folder can't be read
    maybe_own = _own_files(p, strict=False)
    kept_yt_ids = {*disk_yt_ids, *_youtube_files(p, maybe_own)}
    prune = prune and maybe_own.complete

    # Keep or prune existing YouTube entries; backfill new ones
    pruned = 0
    backfilled = 0
    final_yt_lines: list[str] = []
    for vid_id, line in yt_in_archive.items():
        if prune and vid_id not in kept_yt_ids:
            pruned += 1
        else:
            final_yt_lines.append(line)
    for vid_id in disk_yt_ids:
        if vid_id not in yt_in_archive:
            final_yt_lines.append(f"youtube {vid_id}")
            backfilled += 1

    try:
        with archive_path.open("w", encoding="utf-8") as fh:
            for line in other_lines + final_yt_lines:
                fh.write(line + "\n")
    except OSError as exc:
        return {"ok": False, "error": str(exc)}

    return {"ok": True, "path": str(archive_path), "migrated": migrated, "backfilled": backfilled, "pruned": pruned}


# ── Storage budget ────────────────────────────────────────────────────────────

def get_cleanup_candidates(path: str, budget_bytes: int) -> dict:
    """When a folder exceeds its budget, suggest files to free the overage.

    Suggestion order: oldest first, ties broken by size (largest first).
    Never deletes anything — the UI presents the list for manual action.
    """
    p = Path(path)
    files: list[dict] = []
    total = 0
    try:
        for f in p.rglob("*"):
            if not f.is_file() or not is_media(f):
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            total += st.st_size
            files.append({"path": str(f), "name": f.name,
                          "size": st.st_size, "mtime": st.st_mtime})
    except PermissionError:
        pass

    over = total - budget_bytes
    candidates: list[dict] = []
    if over > 0:
        files.sort(key=lambda x: (x["mtime"], -x["size"]))
        freed = 0
        for f in files:
            if freed >= over:
                break
            candidates.append(f)
            freed += f["size"]
    return {
        "path": str(p),
        "total_bytes": total,
        "budget_bytes": budget_bytes,
        "over_bytes": max(0, over),
        "candidates": candidates,
    }


# ── Duplicate finder ──────────────────────────────────────────────────────────

def find_duplicates(folders: list[str]) -> list[dict]:
    """Scan vault folders for files sharing the same [videoID] across paths.

    Returns groups sorted by wasted bytes; each group lists every copy so the
    UI can offer to delete the smaller ones.
    """
    by_id: dict[str, list[dict]] = {}
    seen_paths: set[str] = set()
    for folder in folders:
        p = Path(folder)
        folder_str = str(p)
        # One listing per folder; a DirEntry knows it's a file without another
        # call (and its size too on Windows), and its path as a string: 300
        # folders took 220 ms with two stats and a Path per file
        for entry in _unsorted_entries(folder_str):
            if not _is_media_name(entry.name):
                continue
            m = _YT_ID_RE.search(entry.name)
            if not m:
                continue
            key = entry.path
            if key in seen_paths:
                continue
            try:
                if not entry.is_file():
                    continue
                size = entry.stat().st_size
            except OSError:
                continue
            seen_paths.add(key)
            by_id.setdefault(m.group(1), []).append(
                {"path": key, "name": entry.name, "folder": folder_str, "size": size})
    groups = []
    for vid_id, copies in by_id.items():
        if len(copies) < 2:
            continue
        copies.sort(key=lambda c: c["size"], reverse=True)
        groups.append({
            "video_id": vid_id,
            "copies": copies,
            # Everything except the largest copy is reclaimable
            "wasted_bytes": sum(c["size"] for c in copies[1:]),
        })
    groups.sort(key=lambda g: g["wasted_bytes"], reverse=True)
    return groups


# ── Media player launch ───────────────────────────────────────────────────────

class PlayerStartError(Exception):
    """A media player was found but didn't start (removed, not executable…)."""

    def __init__(self, player: str, error: OSError):
        super().__init__(f"Couldn't start {player}: {error}")
        self.player = player


def _start_player(player: str, args: list[str]) -> None:
    # Popen returns once the process has started: it doesn't wait for the player
    try:
        desktop.start(args)
    except OSError as e:
        raise PlayerStartError(player, e) from e


def launch_playlist(paths: list[str], open_file_fn: Callable[[str], None]) -> str:
    """Open media files in a player. Returns method name used ("no_files" when
    none of the paths exists); raises PlayerStartError when the player found
    can't be started."""
    valid = [p for p in paths if Path(p).exists()]
    if not valid:
        return "no_files"

    def _find(candidates: list[str]) -> str | None:
        return next((c for c in candidates if os.path.exists(c)), None)

    # Many files (PLAY ALL of a big folder) go to the player as one playlist
    # file: a command line that long fails to start on Windows
    def _items() -> list[str]:
        if sum(len(p) + 3 for p in valid) <= PLAYER_ARGV_MAX_CHARS:
            return valid
        return [_write_m3u8(valid)]

    vlc = _find(_VLC_PATHS) or shutil.which("vlc")
    if vlc:
        args = [vlc, "--playlist-enqueue", *_items()]
        _start_player("VLC", args)
        return "vlc_direct"

    mpv = _find(_MPV_PATHS) or shutil.which("mpv")
    if mpv:
        args = [mpv, *_items()]
        _start_player("mpv", args)
        return "mpv_direct"

    mpc = _find(_MPC_PATHS)
    if mpc:
        args = [mpc, *_items()]
        _start_player("MPC", args)
        return "mpc_direct"

    temp_path = _write_m3u8(valid)
    threading.Thread(target=open_file_fn, args=(temp_path,), daemon=True).start()
    return temp_path


def _write_m3u8(paths: list[str]) -> str:
    """A UTF-8 playlist of `paths` in the temp folder; returns its path."""
    # Sweep playlist temp files older than a day before writing a new one
    tmp_dir = Path(tempfile.gettempdir())
    try:
        cutoff = time.time() - M3U8_TEMP_MAX_AGE_SECS
        for old in tmp_dir.glob("mellow_*.m3u8"):
            if old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)
    except OSError:
        pass

    lines = ["#EXTM3U"] + [p.replace("\\", "/") for p in paths]
    content = "\n".join(lines)
    with tempfile.NamedTemporaryFile(mode="wb", prefix="mellow_", suffix=".m3u8", delete=False) as f:
        f.write(b"\xef\xbb\xbf" + content.encode("utf-8"))
        return f.name


# ── Sync opts builder ─────────────────────────────────────────────────────────

# Format choices a folder remembers between syncs (vault_sync_formats in config)
SYNC_FORMAT_KEYS = (*formats.CHOICES, *formats.TOGGLES)


def infer_folder_format(path: str) -> dict:
    """Guess what a folder holds from its media files: a folder of .mp3s syncs
    as MP3 audio, not as 1080p video. A type no download makes counts as the
    nearest one that is made (AUDIO_FORMAT_LIKE); with none near, the answer
    has no audio_format and Config's default is used."""
    audio: dict[str, int] = {}
    video: dict[str, int] = {}
    folder = Path(path)
    for f in _own_files(folder).files or _own_files(folder, strict=False).files:
        ext = f.suffix.lower().lstrip(".")
        bucket = video if f.suffix.lower() in VIDEO_EXTS else audio
        ext = AUDIO_FORMAT_LIKE.get(ext, ext)
        bucket[ext] = bucket.get(ext, 0) + 1
    if not audio and not video:
        return {}
    if sum(audio.values()) > sum(video.values()):
        fmt = max(audio, key=audio.get)
        return {"sync_audio": True, **({"audio_format": fmt} if fmt in AUDIO_FORMATS else {})}
    ext = max(video, key=video.get)
    return {"sync_audio": False, "container": ext if ext in VIDEO_CONTAINERS else "mp4"}


def remember_sync_format(cfg: dict, path: str, chosen: dict) -> None:
    """Store a folder's format choice (inside an update_config mutator), so
    auto-sync and "sync all", which have no dialog, keep using it."""
    chosen = {k: v for k, v in chosen.items() if k in SYNC_FORMAT_KEYS}
    if chosen:
        formats = cfg.setdefault("vault_sync_formats", {})
        formats[path] = {**formats.get(path, {}), **chosen}


def default_sync_format(path: str, lib: dict | None, cfg: dict) -> dict:
    """Format a sync of this folder uses when the request doesn't say.

    Last choice made for the folder, then its library entry, then a guess from
    the files already in it. Auto-sync and "sync all" have no dialog, so
    without this an audio folder was synced as 1080p video.
    """
    saved = (cfg.get("vault_sync_formats") or {}).get(path) if path else None
    if saved:
        return {k: v for k, v in saved.items() if k in SYNC_FORMAT_KEYS}
    if lib:
        return {
            "sync_audio": (lib.get("mode") or "").upper() == "AUDIO",
            "audio_format": lib.get("audio_format") or "mp3",
            "quality": lib.get("quality") or cfg.get("default_quality", "1080p"),
            "container": lib.get("container") or "mp4",
            **formats.toggles(lib),
        }
    return infer_folder_format(path) if path else {}


def shown_sync_format(path: str, lib: dict | None, cfg: dict) -> dict:
    """The whole format a sync of this folder uses, Config's defaults included:
    the sync dialog starts from it. default_sync_format() alone leaves out what
    it doesn't know, and the dialog filled that with choices of its own."""
    used = build_sync_opts({}, lib, cfg, path)
    return {k: used[k] for k in SYNC_FORMAT_KEYS}


def build_sync_opts(data: dict, lib: dict | None, cfg: dict, path: str = "") -> dict:
    """Build a yt-dlp opts dict for a vault sync request.

    Precedence per option: the request, then default_sync_format(), then the
    Config defaults.
    """
    base = default_sync_format(path, lib, cfg)

    def pick(key: str, fallback):
        value = data.get(key)
        if value is None or value == "":
            value = base.get(key)
        return fallback if value is None or value == "" else value

    return {
        "mode": "library",
        "quality": pick("quality", cfg.get("default_quality", "1080p")),
        "container": str(pick("container", cfg.get("default_container", "mp4"))).lower(),
        "sync_audio": bool(pick("sync_audio", False)),
        "audio_format": str(pick("audio_format", cfg.get("default_audio_format", "mp3"))).lower(),
        "audio_quality": pick("audio_quality", cfg.get("default_audio_quality", "best")),
        **formats.toggles(data, base),
        "filename_template": (lib or {}).get("filename_template") or cfg.get("filename_template", ""),
        **download_settings(cfg),
    }
