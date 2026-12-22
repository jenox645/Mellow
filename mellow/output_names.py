"""Which file name each running download writes to, so no two write the same one.

yt-dlp looks at the disk only: two jobs whose videos share a title both wrote
"Intro.mp4.part", and the "finished" file was a mix of the two; a folder synced twice
at once came out damaged the same way, and its archive then skipped the items for good.

A run holds a name from just before yt-dlp uses it (downloader._UniqueNamePP) until its
next item, or its end once the history knows the file. Another video that wants the name
is told so and takes one of its own; another run of the same video waits, then finds the
file there. What was in the folder under that name before is noted, so a cancelled
download can take away everything it made and nothing else.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path

from .constants import IMAGE_EXTS, MEDIA_EXTS, NAME_WAIT_POLL_SECS

log = logging.getLogger(__name__)

_cv = threading.Condition()
_held: dict[str, OutputNames] = {}   # folder and name, without the extension -> its run

# After "<name>": a file still being written (its .part, its fragments, yt-dlp's resume note) ...
_WORKING_RE = re.compile(r"\.(?:f[\w+-]+\.)?(?:temp\.)?\w{2,5}(?:\.part(?:-Frag\d+(?:\.part)?)?|\.ytdl)", re.IGNORECASE)
# ... one of a video's streams, and what comes with a file
_STREAM_RE = re.compile(r"\.(?:f[\w+-]+\.|temp\.)+\w{2,5}", re.IGNORECASE)
_SUBTITLE_RE = re.compile(r"\.(?:[\w-]{2,12}\.)?(?:srt|vtt|ass)", re.IGNORECASE)


def _split(path: Path) -> tuple[Path, str]:
    return path.parent, path.name[:-len(path.suffix)] if path.suffix else path.name


def _key(folder: Path, stem: str) -> str:
    name = os.path.join(os.path.abspath(folder), stem)
    # "Song" and "SONG" are one file on Windows and (usually) macOS
    return name if os.name == "posix" and os.uname().sysname != "Darwin" else name.casefold()


class OutputNames:
    """The name one download run holds, one at a time."""

    def __init__(self, cancelled: Callable[[], bool]):
        self._cancelled = cancelled
        self._key: str | None = None
        self._folder = Path()
        self._stem = ""
        self._video = ""
        self._before: dict[str, set[str]] = {}
        self._saved = False

    def take(self, path: Path, video: str, *, shared: bool = False,
             own: Callable[[Path], bool] = lambda _path: False) -> bool:
        """Hold the name of `path`. False when another video's download holds it (with
        `shared`, a name that can't change, it is waited for instead). Waits while another
        run downloads the same video; gives up holding it when this run is cancelled.
        own(file): a file already there that is this job's own leftover, not somebody's."""
        folder, stem = _split(path)
        key = _key(folder, stem)
        self.release()   # never wait for one name while holding another
        with _cv:
            holder = _held.get(key)
            if holder and holder._video != video and not shared:
                return False
            if holder:
                log.info(f"waiting for the other download of {path.name}")
            while _held.get(key):
                if self._cancelled():
                    return True
                _cv.wait(NAME_WAIT_POLL_SECS)
            _held[key] = self
        self._key, self._folder, self._stem, self._video, self._saved = key, folder, stem, video, False
        if key not in self._before:   # a second try of the run: what the first one left is its own
            self._before[key] = {p.name for p in self._files() if not own(p)}
        return True

    def release(self) -> None:
        with _cv:
            if self._key and _held.get(self._key) is self:
                del _held[self._key]
                _cv.notify_all()
            self._key = None

    def saved(self) -> None:
        """The file is finished: a cancel after this keeps it."""
        self._saved = True

    def _files(self) -> list[Path]:
        try:
            with os.scandir(self._folder) as entries:
                return [self._folder / e.name for e in entries if e.name.startswith(self._stem + ".")]
        except OSError:
            return []

    def drop_unfinished(self, keep_parts: bool, known: Callable[[Path], bool]) -> None:
        """Take away what the cancelled download made: everything under its name that wasn't
        there before. keep_parts (a playlist, a sync) leaves what its next run carries on
        from; the video of an unfinished conversion isn't that: the next run took it for
        somebody's file and made a second one. known(file): the history has it."""
        if self._key is None or self._saved:
            return
        before = self._before.get(self._key, set())
        for path in self._files():
            rest = path.name[len(self._stem):]
            if _WORKING_RE.fullmatch(rest) or _STREAM_RE.fullmatch(rest):
                if keep_parts or (path.name in before and not _WORKING_RE.fullmatch(rest)):
                    continue
            elif path.name in before or not (rest.lower() in MEDIA_EXTS | IMAGE_EXTS or _SUBTITLE_RE.fullmatch(rest)):
                continue
            with _cv:
                others = _held.get(_key(*_split(path)))
            if others not in (None, self) or known(path):
                continue   # "Song.f1.mp4": a video of its own, by that title
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                log.warning(f"cancelled: couldn't remove {path.name}: {exc}")
