"""CHECK LENGTHS: a synced folder's files that are shorter than their site said.

Until 2.17.0 a connection lost for a few seconds could save a video in pieces (HLS,
DASH) with those pieces missing and call it complete. The folder's archive then says it
is there, so no sync fetches it again. This only reads: it compares each file with the
length the download history has for it and names the short ones. Fetching one again is
the user's click (/api/vault/retry-item with `again`), and saves it next to the short
file: nothing here changes a file, the archive or the history.
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import analytics, ffmpeg_locate
from .constants import (
    CLIP_SHORT_TOLERANCE_FRAC,
    CLIP_SHORT_TOLERANCE_SECS,
    FFMPEG_PROBE_TIMEOUT_SECS,
    LENGTH_CHECK_WORKERS,
    LENGTH_SCAN_TIMEOUT_SECS,
    SOUND_HOLE_SECS,
)
from .vault import _archive_keys, _youtube_id

NO_FFPROBE = "MellowDLP reads how long a file is with ffprobe, which comes with FFmpeg: it wasn't found."


class CheckError(Exception):
    """The lengths can't be read here; the message is shown to the user."""


# Sound without times of its own: a missing part makes the file shorter, never leaves a hole
_NO_TIMES = (".mp3", ".flac", ".wav")


def _ffprobe() -> str:
    ffmpeg = ffmpeg_locate.find_ffmpeg()
    probe = Path(ffmpeg).with_name("ffprobe" + (".exe" if os.name == "nt" else "")) if ffmpeg else None
    if not probe or not probe.is_file():
        raise CheckError(NO_FFPROBE)
    return str(probe)


def _probe(ffprobe: str, file: Path, *what: str, timeout: float) -> str:
    return subprocess.run([ffprobe, "-v", "error", *what, str(file)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


def _length(ffprobe: str, file: Path) -> float | None:
    """Seconds a media file says it lasts, None when it can't be told."""
    try:
        out = _probe(ffprobe, file, "-show_entries", "format=duration", "-of", "json", timeout=FFMPEG_PROBE_TIMEOUT_SECS)
        return float(json.loads(out)["format"]["duration"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def _hole(ffprobe: str, file: Path) -> float | None:
    """Seconds missing inside a file, None when it can't be read through.

    Pieces that carry their own times (fragmented MP4) leave a file that says it lasts
    40 s with 14 of them missing: its sound stops and goes on 14 s later. Only the sound
    is asked: a picture may rightly stand still for long.
    """
    if file.suffix.lower() in _NO_TIMES:
        return 0
    try:
        out = _probe(ffprobe, file, "-select_streams", "a:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0",
                     timeout=LENGTH_SCAN_TIMEOUT_SECS)
    except (OSError, subprocess.SubprocessError):
        return None
    times = sorted(float(t) for t in out.replace(",", " ").split() if t != "N/A")
    steps = [b - a for a, b in zip(times, times[1:])]
    usual = statistics.median(steps) if steps else 0
    return sum(step - usual for step in steps if step - usual > SOUND_HOLE_SECS)


def is_short(length: float, expected: float) -> bool:
    """By more than a site's rounding (what a clip's own check allows)."""
    return length < expected - max(CLIP_SHORT_TOLERANCE_SECS, expected * CLIP_SHORT_TOLERANCE_FRAC)


def _recorded_items(folder: Path) -> list[dict]:
    """The videos the folder's archive has as done, each with its files still there:
    {key, url ("" when no link gives this video alone), title, files: [(file, expected seconds)]}."""
    prefix = str(folder).lower().replace("\\", "/").rstrip("/") + "/"
    with analytics.get_conn() as con:
        rows = con.execute(
            "SELECT file_path, url, video_id, title, duration_seconds FROM downloads "
            "WHERE status = 'success' AND file_path IS NOT NULL "
            "AND starts_with(replace(lower(file_path), '\\', '/'), ?) ORDER BY id", [prefix]).fetchall()
    archived = {key.split(" ", 1)[1] for key in _archive_keys(folder)}
    latest = {}     # a file downloaded again has the length of its last download
    videos_of: dict[str, set] = {}
    for file, url, video_id, title, expected in rows:
        youtube = _youtube_id(url or "", video_id)
        vid = youtube or video_id
        if not vid or vid not in archived:
            continue
        link = f"https://www.youtube.com/watch?v={youtube}" if youtube else url or ""
        videos_of.setdefault(link, set()).add(vid)
        latest[file] = (f"{vid} {link}", link, title, expected)
    items: dict[str, dict] = {}
    for file, (key, link, title, expected) in latest.items():
        path = Path(file)
        if folder in path.parents and path.is_file():
            # Several videos of one page: its link would fetch them all
            item = items.setdefault(key, {"key": key, "url": link if len(videos_of[link]) == 1 else "",
                                          "title": title or path.stem, "files": []})
            item["files"].append((path, expected))
    return sorted(items.values(), key=lambda item: item["key"])


def _judge(ffprobe: str, item: dict) -> dict | None:
    """The item's entry when every file of it is short, {} when that can't be told, None when it is whole."""
    short, unknown = None, False
    for file, expected in item["files"]:
        length = _length(ffprobe, file) if expected and expected > 0 else None
        if length is not None and not is_short(length, expected):
            hole = _hole(ffprobe, file)
            length = None if hole is None else length - hole
        if length is None:
            unknown = True
        elif not is_short(length, expected):
            return None     # a whole copy is there, whatever the other files are
        elif short is None or length > short["length"]:
            short = {"title": item["title"], "url": item["url"], "name": file.name, "path": str(file),
                     "length": round(length, 1), "expected": expected}
    return {} if unknown else short


def check_folder(folder: Path, after: str, budget_secs: float) -> dict:
    """The short files among the videos after `after`, for about `budget_secs`. The page
    asks again with `next` until it is None.

    {short: [{title, url, name, path, length, expected}], unknown, next, done, total}
    """
    ffprobe = _ffprobe()
    items = _recorded_items(folder)
    todo = [item for item in items if item["key"] > after]
    done = len(items) - len(todo)
    result = {"short": [], "unknown": 0, "next": None, "done": len(items), "total": len(items)}
    until = time.monotonic() + budget_secs
    step = LENGTH_CHECK_WORKERS
    with ThreadPoolExecutor(LENGTH_CHECK_WORKERS) as pool:
        for i in range(0, len(todo), step):
            if i and time.monotonic() >= until:
                return {**result, "next": todo[i - 1]["key"], "done": done + i}
            for found in pool.map(lambda item: _judge(ffprobe, item), todo[i:i + step]):
                if found:
                    result["short"].append(found)
                elif found is not None:
                    result["unknown"] += 1
    return result
