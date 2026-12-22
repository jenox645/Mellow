"""A Vault folder as a playlist file: "<folder>.m3u8" inside the folder, for any player.

Relative paths, so it goes on working when the folder is moved or copied to a phone;
length, artist and title come from the files' tags. The order is the album's (track
numbers, as MUSIC TAGS and RE-TAG write them) when every file has its own, else by
name with numbers in numeric order.

Once saved it is kept up to date: every finished sync and RE-TAG writes it again
(refresh). MARK tells a file MellowDLP wrote; somebody's own playlist of the same
name is never replaced.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from . import music_tags, vault
from .config import write_atomic

log = logging.getLogger(__name__)

MARK = "#MELLOWDLP-PLAYLIST"


def _is_ours(path: Path) -> bool:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(64).startswith(f"#EXTM3U\n{MARK}")
    except OSError:
        return False


def _saved(folder: Path) -> Path | None:
    """The playlist MellowDLP saved in this folder. Under another name when the
    folder was renamed since: still the one to keep up to date."""
    try:
        return next((p for p in sorted(folder.glob("*.m3u8")) if _is_ours(p)), None)
    except OSError:
        return None


def _target(folder: Path) -> Path:
    saved = _saved(folder)
    if saved:
        return saved
    name = folder.name or "playlist"
    path = folder / f"{name}.m3u8"
    n = 2
    while path.exists():   # somebody's own
        path = folder / f"{name} ({n}).m3u8"
        n += 1
    return path


def _by_number(name: str) -> list:
    """Name order with "2 - B" before "10 - A"."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part.casefold())
            for part in re.split(r"(\d+)", name) if part]


def _item(path: Path, folder: Path) -> tuple[Path, int | None, str]:
    """(file, track number, its two playlist lines, the path as seen from `folder`)."""
    audio = music_tags.open_easy(path)
    length = getattr(getattr(audio, "info", None), "length", None)
    title = track = artist = ""
    if audio is not None:
        title, artist, track = (music_tags.first(audio, k) for k in ("title", "artist", "tracknumber"))
    label = " ".join((f"{artist} - {title}" if artist and title else title or path.stem).split())
    number = track.split("/")[0].strip()
    # "./": a name that starts with # would be a comment. -1: a length nobody knows
    lines = f"#EXTINF:{round(length) if length else -1},{label}\n./{path.relative_to(folder).as_posix()}\n"
    return path, int(number) if number.isdecimal() else None, lines


def save(folder: Path) -> dict:
    """Write the folder's playlist: {path, count}. ValueError without a media file."""
    # A line break in a name (Linux allows it) can't be written in this format
    items = [_item(Path(f["path"]), folder) for f in vault.list_folder_files(str(folder))
             if not {"\n", "\r"} & set(f["folder"] + f["name"])]
    if not items:
        raise ValueError("There is nothing to play in this folder yet")
    numbers = [track for _, track, _ in items]
    if None not in numbers and len(set(numbers)) == len(numbers):
        items.sort(key=lambda item: item[1])
    else:
        # A folder's own files first, then each subfolder's together
        items.sort(key=lambda item: [_by_number(part) for part in (item[0].parent.relative_to(folder).as_posix(), item[0].name)])
    target = _target(folder)
    write_atomic(target, (f"#EXTM3U\n{MARK}\n" + "".join(lines for _, _, lines in items)).encode("utf-8", "surrogateescape"))
    return {"path": str(target), "count": len(items)}


def refresh(folder: str | Path) -> None:
    """Bring a saved playlist up to date; a folder without one stays without."""
    folder = Path(folder)
    if _saved(folder) is None:
        return
    try:
        save(folder)
    except (OSError, ValueError) as exc:
        log.warning(f"the playlist of {folder.name} wasn't updated: {exc}")
