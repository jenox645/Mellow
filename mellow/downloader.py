from __future__ import annotations

import copy
import hashlib
import itertools
import json
import logging
import os
import re
import sys
import threading
import time
from collections import OrderedDict, deque
from contextlib import contextmanager
from functools import lru_cache, partial
from pathlib import Path
from typing import Any, Callable, NamedTuple
from urllib.parse import unquote, urlsplit

import yt_dlp

from . import (
    analytics,
    errors,
    ffmpeg_locate,
    ffmpeg_watch,
    js_runtime,
    lyrics,
    music_tags,
    throttle,
)
from .constants import (
    ANALYSIS_CANCELLED_KEEP,
    ANALYSIS_ID_MAX_LEN,
    ANALYSIS_REUSE_KEEP,
    ANALYSIS_REUSE_SECS,
    AUDIO_FORMATS,
    CLIP_SHORT_TOLERANCE_FRAC,
    CLIP_SHORT_TOLERANCE_SECS,
    CLIP_X264_CRF,
    CLIP_X264_PRESET,
    EMPTY_CLIP_MAX_BYTES,
    FILENAME_MAX,
    LINUX_MAX_PATH,
    LOUDNORM_FILTER,
    MACOS_MAX_PATH,
    MAX_CHOSEN_CHAPTERS,
    MEDIA_EXTS,
    NAME_FIELD_MIN,
    NAME_FIELD_RESERVE,
    NAME_SUFFIX_RESERVE,
    OWN_FILE_SLACK_SECS,
    PAUSE_POLL_SECS,
    PROGRESS_EVENT_MIN_SECS,
    RETRY_WAIT_MAX_SECS,
    RETRY_WAIT_SECS,
    SEARCH_QUERY_MAX_LEN,
    SEARCH_RESULTS,
    SOCKET_TIMEOUT_SECS,
    SPONSORBLOCK_CATEGORIES,
    SPONSORBLOCK_REMOVE_CATEGORIES,
    THUMB_FETCH_TIMEOUT_SECS,
    WINDOWS_MAX_PATH,
)
from .ffmpeg_locate import find_ffmpeg
from .output_names import OutputNames

log = logging.getLogger(__name__)

_pause_event = threading.Event()
# CANCEL reaches the ffmpeg yt-dlp runs for a clip, a merge or a conversion
ffmpeg_watch.install()

GEO_BLOCK_PATTERNS = [
    "not made this video available in your country",
    "not available in your region",
    "blocked it in your country",
    "geo.restricted",
    "georestricted",
    "not available in your country",
    "this video is unavailable",
]


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
# "[download] <title> does not pass filter (media_type!=?short ...), skipping .."
_FILTERED_RE = re.compile(r"\[download\] (.+?) does not pass filter")
# "[download] Downloading item 3 of 12": a playlist's next item starts
_NEXT_ITEM_RE = re.compile(r"\[download\] Downloading item \d+ of \d+")


# The folder a run (or a job waiting for its turn) had isn't there any more; errors.py explains it
FOLDER_GONE = "The download folder is gone"


def stops_the_run(message: str | None, folder: str | None = None) -> bool:
    """An item's failure that every later item would repeat: the drive is full,
    or `folder` went away (a file that did inside a folder still there says the
    same). A playlist or sync then stops there (_RunStopped) instead of starting
    each remaining item, and every other link of its job (jobs.run_job)."""
    code = (errors.explain(message) or {}).get("code")
    return code == "disk_full" or (code == "folder_gone" and folder is not None and not os.path.isdir(folder))


class _RunStopped(yt_dlp.utils.DownloadCancelled):
    """Ends a playlist-like run (ignoreerrors) the way CANCEL does, as an error,
    once an item failed in a way the rest would too (stops_the_run) or its
    folder went away (_never_make_again): raised by
    _StopBeforeNextPP before the next item downloads. A subclass of yt-dlp's
    DownloadCancelled, which its ignoreerrors handling lets through."""


class _GeoBlockLogger:
    def __init__(self, progress_cb: Callable, library_id: str | None,
                 speed_tracker: dict | None = None) -> None:
        self._cb = progress_cb
        self._lid = library_id
        self._tracker = speed_tracker if speed_tracker is not None else {}
        self._seen: set[str] = set()
        self.last_error: str | None = None
        self.skipped = 0  # items the archive already had, or the skip filters removed

    def _emit_once(self, reason: str, msg: str) -> None:
        # yt-dlp logs several error lines per failed item (retries, final
        # error); dedupe so failedCount reflects items, not log lines. Per item
        # (debug() forgets them as the next one starts): two items failing alike
        # (the network down: "Got error: HTTP Error 503… Giving up") are two
        key = msg.strip()
        if not key or key in self._seen:
            # Blank: yt-dlp's to_stderr("\n") before a write error, no failure of its own
            return
        self._seen.add(key)
        event = {"status": "item_failed", "reason": reason, "message": msg, "library_id": self._lid}
        entry = self._tracker.get("entry") or {}
        if entry.get("title") or entry.get("url"):
            event["item"] = entry.get("title") or entry["url"]   # which one failed: the message rarely says
        # Not a list in the list (a channel's part): it isn't one item to retry
        url = entry.get("url") if entry.get("url") and not _names_a_list(entry["url"]) else item_url_from_error(msg)
        if url:
            event["url"] = url  # lets the Queue retry just this item
        self._cb(event)

    def item_over(self, item: dict, done: bool = False) -> None:
        """A playlist's item is finished (`done`), failed or passed over (_note_entries): it isn't waiting
        any more. For the job's own list (jobs.JobManager._not_waiting), no news for the page."""
        self._cb({"status": "item_over", "item": item, "done": done, "library_id": self._lid})

    def debug(self, msg: str) -> None:
        # yt-dlp's screen output: the items it skipped (for the sync report)
        text = _ANSI_RE.sub("", msg)
        if _NEXT_ITEM_RE.match(text):
            self._seen.clear()
            return
        if "has already been recorded in the archive" in text:
            self.skipped += 1
            self._cb({"status": "item_skipped", "reason": "archive", "library_id": self._lid})
            return
        if REMOVED_REASON in text:
            self.skipped += 1
            title = text.split("] ", 1)[-1].replace(" " + REMOVED_REASON, "")
            self._cb({"status": "item_skipped", "reason": "removed", "title": title,
                      "library_id": self._lid})
            return
        m = _FILTERED_RE.search(text)
        if m:
            self.skipped += 1
            self._cb({"status": "item_skipped", "reason": "filtered", "title": m.group(1),
                      "library_id": self._lid})

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        lmsg = msg.lower()
        if any(p in lmsg for p in GEO_BLOCK_PATTERNS):
            self._emit_once("geo_blocked", msg)

    def error(self, msg: str) -> None:
        self.last_error = msg
        if stops_the_run(msg):
            # Read by _StopBeforeNextPP, which ends the run before the next item
            self._tracker.setdefault("stop", msg)
        lmsg = msg.lower()
        if any(p in lmsg for p in GEO_BLOCK_PATTERNS):
            self._emit_once("geo_blocked", msg)
        else:
            self._emit_once("error", msg)


def pause() -> None:
    _pause_event.set()


def resume() -> None:
    _pause_event.clear()


def is_paused() -> bool:
    return _pause_event.is_set()

QUALITY_MAP: dict[str, str] = {
    "best":  "bestvideo+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
    "4k":    "bestvideo[height<=2160]+bestaudio[ext=m4a]/bestvideo[height<=2160]+bestaudio/best",
    "1080p": "bestvideo[height<=1080]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best",
    "720p":  "bestvideo[height<=720]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best",
    "480p":  "bestvideo[height<=480]+bestaudio[ext=m4a]/bestvideo[height<=480]+bestaudio/best",
    "360p":  "bestvideo[height<=360]+bestaudio[ext=m4a]/bestvideo[height<=360]+bestaudio/best",
}

# Without ffmpeg nothing can be merged or converted, so fall back to formats
# that already hold both streams in one file. Sites like YouTube only offer
# those at low resolution; the user is warned rather than left with a failed
# download.
_QUALITY_MAX_HEIGHT: dict[str, int] = {"4k": 2160, "1080p": 1080, "720p": 720, "480p": 480, "360p": 360}
NO_FFMPEG_AUDIO_FORMAT = "bestaudio[ext=m4a]/bestaudio/best"
NO_FFMPEG_ERROR_HINT = ("Note: ffmpeg isn't installed. Sites that serve video and audio "
                        "separately (YouTube) can't be saved as video without it. Click GET "
                        "FFMPEG (or install it: Windows winget install Gyan.FFmpeg) and try again.")


# Output name when no filename template is set
_DEFAULT_TEMPLATE = "%(title)s.%(ext)s"
# Ends every file name (before the extension): empty, or " [<id>]" when another
# video's file already has the name (_UniqueNamePP). Two "Intro" videos in a
# playlist overwrote each other, and the archive then skipped both for good.
DUP_FIELD = "mellow_dup"
DUP_ID_MAX_CHARS = 20   # within NAME_FIELD_RESERVE, which _fit_template keeps for it
DUP_LINK_HASH_CHARS = 8  # in its place when plain links share their id too (_id_is_from_the_link)


def _single_file_format(quality: str) -> str:
    height = _QUALITY_MAX_HEIGHT.get(quality)
    return f"best[height<={height}]/best" if height else "best"


def _merged_format(quality: str, container: str) -> tuple[str, str]:
    """(format selector, merge_output_format) for a video download with ffmpeg."""
    if container != "webm":
        return QUALITY_MAP.get(quality, "bestvideo+bestaudio/best"), container
    # webm only holds VP8/VP9/AV1 video with Opus/Vorbis audio. The m4a audio
    # QUALITY_MAP prefers cannot be muxed into it ("Conversion failed!"), so
    # ask for webm streams first and let an impossible merge land in mkv.
    height = _QUALITY_MAX_HEIGHT.get(quality)
    h = f"[height<={height}]" if height else ""
    fmt = (f"bestvideo{h}[ext=webm]+bestaudio[ext=webm]/"
           f"bestvideo{h}+bestaudio[ext=webm]/bestvideo{h}+bestaudio/best")
    return fmt, "webm/mkv"


AUDIO_FORMAT_MAP: dict[str, str] = {fmt: fmt for fmt in AUDIO_FORMATS}

# Audio quality choice -> FFmpegExtractAudio preferredquality ("0" = best VBR).
# Ignored by lossless targets (flac, wav).
AUDIO_QUALITY_MAP: dict[str, str] = {
    "best": "0",
    "320": "320",
    "256": "256",
    "192": "192",
    "128": "128",
}

def _make_progress_hook(progress_cb: Callable, library_id: str | None, speed_tracker: dict,
                        cancel_event: threading.Event, pause_event: threading.Event,
                        save_sidecar: bool = True, rate_limit: float | None = None) -> Callable:
    received = throttle.ByteCounter()
    # The last `downloading` event sent: when, and for which file
    sent: dict[str, Any] = {"at": None, "file": None}

    def due(filename: str, downloaded: int, total: int) -> bool:
        """Whether this block's progress goes to the page: a file's first and
        last block always do, the rest at most every PROGRESS_EVENT_MIN_SECS.
        yt-dlp calls the hook for every block it reads (fragment threads too);
        the page can show a few a second, and each one is an SSE message, a
        reducer pass and a redraw there."""
        now = time.monotonic()
        if (filename != sent["file"] or sent["at"] is None or (total and downloaded >= total)
                or now - sent["at"] >= PROGRESS_EVENT_MIN_SECS):
            sent.update(at=now, file=filename)
            return True
        return False

    def hook(d: dict) -> None:
        status = d.get("status")
        # Pause support: block here while paused
        while pause_event.is_set():
            if cancel_event.is_set():
                raise yt_dlp.utils.DownloadCancelled()
            time.sleep(PAUSE_POLL_SECS)
        if cancel_event.is_set():
            raise yt_dlp.utils.DownloadCancelled()
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            speed = d.get("speed") or 0
            if speed:
                speed_tracker["samples"].append(speed)
            if due(d.get("filename", ""), downloaded, total):
                info_dict = d.get("info_dict") or {}
                progress_cb({
                    "status": "downloading",
                    "pct": round((downloaded / total * 100) if total else 0, 1),
                    "downloaded": downloaded,
                    "total": total,
                    "speed": speed,
                    "eta": d.get("eta") or 0,
                    "filename": Path(d.get("filename", "")).name,
                    "library_id": library_id,
                    "current_item_title": info_dict.get("title") or Path(d.get("filename", "")).stem,
                    "current_item_thumb": info_dict.get("thumbnail"),
                })
            if rate_limit:
                # Every download's bytes count against the one limit
                throttle.limiter.take(received.new_bytes(d.get("filename", ""), d.get("downloaded_bytes")),
                                      rate_limit, cancel_event.is_set)
                if cancel_event.is_set():
                    raise yt_dlp.utils.DownloadCancelled()
        elif status == "finished":
            info_dict = d.get("info_dict") or {}
            filename = d.get("filename", "")
            if filename and not os.path.exists(filename):
                # yt-dlp says "finished" after a rename that failed, too (the folder deleted or its
                # drive gone): counted, a sync that saved nothing ended "complete"
                return
            thumb_url = info_dict.get("thumbnail")
            # Save sidecar immediately — filename and URL are live right now.
            # Skipped when yt-dlp writes the thumbnail itself (embedding): two
            # writers racing for the same .jpg can fail the ffmpeg conversion.
            if filename and save_sidecar:
                _save_thumbnail_sidecar(filename, thumb_url, cancel_event.is_set)
            # Per-item timing/speed so playlist entries don't all inherit the
            # whole playlist's elapsed time and shared average speed.
            now = time.monotonic()
            samples = speed_tracker["samples"]
            start_idx = speed_tracker.get("item_sample_start", 0)
            item_samples = samples[start_idx:]
            vid = _item_id(info_dict)
            # A merged download finishes once per stream (video, then audio);
            # only the first counts as the item being done.
            first_stream = not vid or vid not in speed_tracker.setdefault("items", {})
            speed_tracker["finished"] = speed_tracker.get("finished", 0) + 1
            if vid:
                speed_tracker.setdefault("items", {})[vid] = {
                    "elapsed": int(now - speed_tracker.get("item_t0", speed_tracker["t0"])),
                    "speed": int(sum(item_samples) / len(item_samples)) if item_samples else None,
                }
            speed_tracker["item_t0"] = now
            speed_tracker["item_sample_start"] = len(samples)
            if first_stream:
                if over := speed_tracker.get("over"):
                    over(done=True)     # before the event: a page that reads the list next doesn't find it there
                progress_cb({
                    "status": "item_done",
                    "title": info_dict.get("title") or Path(filename).stem,
                    "thumbnail": thumb_url,
                    "video_id": vid,
                    "playlist_index": info_dict.get("playlist_index"),
                    "library_id": library_id,
                })
            progress_cb({"status": "processing", "library_id": library_id})

    return hook


class _CurrentItemPP(yt_dlp.postprocessor.PostProcessor):
    """Notes the item about to be downloaded (when="before_dl", once per clip
    section or chapter): its title, picture and length for the progress of
    downloads yt-dlp hands to ffmpeg, which call no progress hook."""

    def __init__(self, downloader, current: dict):
        super().__init__(downloader)
        self._current = current

    def run(self, info):
        start, end = info.get("section_start"), info.get("section_end")
        duration = _number(info.get("duration"))
        length = None
        if start is not None or end is not None:
            end = _number(end) if end is not None else duration
            length = end - (_number(start) or 0) if end is not None else None
        self._current.clear()
        self._current.update(title=info.get("title"), thumbnail=info.get("thumbnail"),
                             length=length if length and length > 0 else duration,
                             # kbit/s of what ffmpeg reads (merged: both streams)
                             tbr=_number(info.get("tbr")), t0=time.monotonic())
        return [], info


class _StopBeforeNextPP(yt_dlp.postprocessor.PostProcessor):
    """Before each item downloads (when="before_dl"): ends the run there once an
    earlier item filled the drive (_GeoBlockLogger notes it in the tracker).
    Not the progress hook: an item whose first write fails calls none, so every
    item left was started and failed in turn."""

    def __init__(self, downloader, speed_tracker: dict):
        super().__init__(downloader)
        self._tracker = speed_tracker

    def run(self, info):
        if self._tracker.get("stop"):
            raise _RunStopped(self._tracker["stop"])
        return [], info


# The video's own length, noted before yt-dlp splits it into sections (which
# then carry only theirs)
FULL_DURATION_FIELD = "mellow_full_duration"


class _FullDurationPP(yt_dlp.postprocessor.PostProcessor):
    """when="pre_process": notes the video's length while the info still has it."""

    def run(self, info):
        info[FULL_DURATION_FIELD] = info.get("duration")
        return [], info


class _ClipLengthPP(yt_dlp.postprocessor.FFmpegPostProcessor):
    """A clip or chapter comes out as long as asked, or the download is an error.

    When ffmpeg's input ends early and every reconnect fails (the network gone for
    minutes, a link expired during a long PAUSE), ffmpeg exits 0 with what it had:
    a 2.5 s "complete" clip of 30 s. when="post_process", once per section. Only
    when the video's length is known (yt-dlp then ends a section at the video's
    end): without it a short clip may be all there is."""

    def run(self, info):
        start, end = _number(info.get("section_start")), _number(info.get("section_end"))
        path = info.get("filepath")
        if not info.get("__real_download"):
            return [], info   # a file that was there: not this run's to judge, or to remove
        if start is None or not end or not _number(info.get(FULL_DURATION_FIELD)) or not path:
            return [], info
        if not self.probe_available:
            return [], info
        got = self._get_real_video_duration(path, fatal=False)
        asked = end - start
        if got is None or got >= asked - max(CLIP_SHORT_TOLERANCE_SECS, asked * CLIP_SHORT_TOLERANCE_FRAC):
            return [], info
        try:
            os.remove(path)   # not what was asked for; RETRY makes it again under its own name
        except OSError as exc:
            log.warning(f"couldn't remove the short clip {path}: {exc}")
        raise yt_dlp.utils.PostProcessingError(
            f"The clip came out short: {got:.1f} s of {asked:.1f} s (its connection dropped)")


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _make_ffmpeg_progress(progress_cb: Callable, library_id: str | None, speed_tracker: dict,
                          current: dict) -> Callable:
    """on_progress for ffmpeg_watch: a clip (or an HLS stream) ffmpeg downloads
    reports the media time it has written against the clip's length. Without
    it the page showed no progress at all while ffmpeg cut a long clip."""
    def report(done: float | None, clip: float | None, written: int | None) -> None:
        length = clip or current.get("length")
        if done is None:
            return
        frac = min(done / length, 1.0) if length else 0.0
        elapsed = max(time.monotonic() - current.get("t0", time.monotonic()), 1e-6)
        rate = done / elapsed   # media seconds per second
        # What it reads per second: the streams' bitrate at the pace ffmpeg
        # goes through them. The file's growth isn't it (an encoder writes in
        # bursts: "11 B/s" while it read megabytes)
        tbr = current.get("tbr")
        speed = int(tbr * 125 * rate) if tbr else int((written or 0) / elapsed)
        eta = int((length - done) / rate) if length and rate > 0 else 0
        if speed:
            speed_tracker["samples"].append(speed)
        progress_cb({
            "status": "downloading",
            "pct": round(frac * 100, 1),
            # ffmpeg writes in bursts (an encoder's buffer, the muxer's): a
            # total guessed from the bytes so far read "48 B / 322 B". The
            # page shows the clip's time instead (clip_done / clip_length)
            "downloaded": written or 0,
            "total": 0,
            "clip_done": round(done, 1),
            "clip_length": round(length, 1) if length else None,
            "speed": speed,
            "eta": max(eta, 0),
            "filename": "",
            "library_id": library_id,
            "current_item_title": current.get("title"),
            "current_item_thumb": current.get("thumbnail"),
        })
    return report


def _in_history(path: Path) -> bool:
    return bool(analytics.sources_of(str(path)))


def _make_saved_hook(progress_cb: Callable, library_id: str | None, names: OutputNames) -> Callable:
    """yt-dlp post_hook: each item's final file, once every postprocessor ran.

    item_done fires when the download itself finishes, before conversion
    (its file may be a .webm about to become an .mp3); item_saved names the
    file that stays.
    """
    def hook(filepath: str) -> None:
        names.saved()
        try:
            size = Path(filepath).stat().st_size
        except OSError:
            return  # nothing kept (a failed or skipped item)
        progress_cb({"status": "item_saved", "file_path": filepath, "file_size": size,
                     "library_id": library_id})
    return hook


def _sub_langs(opts: dict) -> list[str]:
    """Subtitle languages from config sub_langs ("en,de", "en.*", "all")."""
    langs = [s.strip() for s in _opt_str(opts, "sub_langs", "en").split(",") if s.strip()]
    return langs or ["en"]


def _sponsor_categories(opts: dict) -> list[str]:
    """The segment types to cut (config sponsorblock_categories): known ones only,
    the usual ones for a job queued before they could be picked."""
    chosen = opts.get("sponsorblock_categories")
    if not isinstance(chosen, list):
        return list(SPONSORBLOCK_REMOVE_CATEGORIES)
    return [c for c in SPONSORBLOCK_CATEGORIES if c in chosen]


def _build_postprocessors(opts: dict, *, embed_subs: bool = False,
                          cut_sponsors: bool = False) -> list[dict]:
    """ffmpeg-backed postprocessors — only call this when ffmpeg is available.

    The order is the one yt-dlp's CLI uses (get_postprocessors in
    yt_dlp/__init__.py); several of these only work in that order.
    """
    pps: list[dict] = []
    keep_subs = embed_subs and bool(opts.get("keep_sub_files"))
    if cut_sponsors:
        # This one only looks the segments up (YouTube only) and must do so
        # before the download; ModifyChapters below is what cuts them out.
        pps.append({
            "key": "SponsorBlock",
            "categories": _sponsor_categories(opts),
            "when": "after_filter",
        })
    if keep_subs and _opt_str(opts, "container", "mp4").lower() != "webm":
        # The kept files as .srt, which every player reads (webm can only
        # embed WebVTT, so a webm download keeps its .vtt files)
        pps.append({"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
    if opts.get("embed_thumbnail"):
        # The embed step itself is attached in _download_video (it needs
        # writethumbnail and must never fail a download). Converting first
        # gives every container a format it accepts and a predictable .jpg.
        pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
    if embed_subs:
        # Before ModifyChapters, so the subtitles are cut along with the video
        # already_have_subtitle keeps the subtitle files after embedding them
        pps.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": keep_subs})
    if cut_sponsors:
        # Before FFmpegMetadata: it moves the chapters that follow a cut
        pps.append({
            "key": "ModifyChapters",
            "remove_sponsor_segments": _sponsor_categories(opts),
        })
    if opts.get("embed_chapters") or opts.get("embed_metadata"):
        pps.append({
            "key": "FFmpegMetadata",
            "add_chapters": bool(opts.get("embed_chapters")),
            "add_metadata": bool(opts.get("embed_metadata")),
        })
    if opts.get("split_chapters"):
        pps.append({"key": "FFmpegSplitChapters"})
    return pps


class _Fold(NamedTuple):
    """What a step after the merge hands the merge to do in the same ffmpeg run."""
    inputs: list[str]        # added after the merged streams (and the folds before it)
    options: list[str]
    temp_files: list[str]    # removed once the merge ran
    marker: Any              # set on the info under the step's MERGED key


def _merge_folds(info: dict, ydl, first_input: int) -> list[tuple[Any, _Fold]]:
    """The steps of this run that the merge of `first_input` files can do too,
    in their order, each with its _Fold."""
    folds = []
    for pp in getattr(ydl, "_pps", {}).get("post_process", []):
        if not isinstance(pp, (_EmbedSubtitlePP, _MetadataPP)):
            continue
        try:
            fold = pp.merge_options(info, first_input)
        except Exception as exc:
            log.debug(f"{pp.pp_key()} left to its own step: {exc}")
            fold = None
        if fold is not None:
            folds.append((pp, fold))
            first_input += len(fold.inputs)
    return folds


class _EmbedSubtitlePP(yt_dlp.postprocessor.FFmpegEmbedSubtitlePP):
    """FFmpegEmbedSubtitle that a merge can do instead (#179): the subtitles go
    into the merged file as it is written. Separately, embedding them rewrote
    the whole file once more (a 2 GB video: 2 GB written for a few kB of text)."""

    # Set on a merged item's info by _MergerPP: the subtitle files it embedded
    MERGED = "__mellow_subs_merged"

    @classmethod
    def replacing(cls, ydl: yt_dlp.YoutubeDL) -> bool:
        """Swap the FFmpegEmbedSubtitle that `postprocessors` set up for this one."""
        pps = ydl._pps["post_process"]
        for i, pp in enumerate(pps):
            if type(pp) is yt_dlp.postprocessor.FFmpegEmbedSubtitlePP:
                pps[i] = cls(ydl, already_have_subtitle=pp._already_have_subtitle)
                return True
        return False

    def run(self, info: dict) -> tuple[list, dict]:
        embedded = info.pop(self.MERGED, None)
        if embedded is not None:
            self.to_screen(f'Subtitles already embedded while merging "{info["filepath"]}"')
            # The files go (or stay, kept) as yt-dlp's step leaves them
            return ([] if self._already_have_subtitle else embedded), info
        return super().run(info)

    def merge_options(self, info: dict, first_input: int) -> _Fold | None:
        """The subtitles as more inputs of a merge whose own inputs come first,
        or None when this step has to run on its own."""
        pps = self._downloader._pps["post_process"]
        if any(isinstance(pp, yt_dlp.postprocessor.FFmpegPostProcessor) for pp in pps[:pps.index(self)]):
            return None   # something changes the merged file before the subtitles go in
        ext = info.get("ext")
        subtitles = info.get("requested_subtitles")
        if ext not in self.SUPPORTED_EXTS or not subtitles:
            return None
        files, options = [], (["-c:s", "mov_text"] if ext in ("mp4", "mov", "m4a") else [])
        for i, (lang, sub) in enumerate(subtitles.items()):
            path, sub_ext = sub.get("filepath") or "", sub.get("ext")
            if (not os.path.exists(path) or sub_ext == "json" or (ext == "webm" and sub_ext != "vtt")
                    or (ext == "mp4" and sub_ext == "ass")):
                return None   # the step's own warnings (and what it leaves out) say why
            files.append(path)
            lang_code = yt_dlp.utils.ISO639Utils.short2long(lang) or lang
            options += ["-map", f"{first_input + i}:0", f"-metadata:s:s:{i}", f"language={lang_code}"]
            if sub.get("name"):
                options += [f"-metadata:s:s:{i}", f"handler_name={sub['name']}",
                            f"-metadata:s:s:{i}", f"title={sub['name']}"]
        return _Fold(files, options, [], files)


class _MetadataPP(yt_dlp.postprocessor.FFmpegMetadataPP):
    """FFmpegMetadata (title, artist, date… and chapters) that a merge can do
    instead: one ffmpeg pass writes the merged file with its metadata (#179).

    Separately, merging and then adding metadata each rewrote the whole file,
    the second twice over (a copy, then `-movflags +faststart` moving the index
    to the front): 3 full writes of a 2 GB video where 1 does.
    """

    # Set on a merged item's info by _MergerPP when the merge also wrote what
    # FFmpegMetadata adds; this step then has nothing left to do
    MERGED = "__mellow_metadata_merged"
    # ffmpeg reads these and can't write them: the file is kept as it came, not reported as failed
    READ_ONLY = frozenset({".ape"})

    @classmethod
    def replacing(cls, ydl: yt_dlp.YoutubeDL) -> bool:
        """Swap the FFmpegMetadata that `postprocessors` set up for this one."""
        pps = ydl._pps["post_process"]
        for i, pp in enumerate(pps):
            if type(pp) is yt_dlp.postprocessor.FFmpegMetadataPP:
                pps[i] = cls(ydl, add_metadata=pp._add_metadata, add_chapters=pp._add_chapters,
                             add_infojson=pp._add_infojson)
                return True
        return False

    def run(self, info: dict) -> tuple[list, dict]:
        if info.pop(self.MERGED, False):
            self.to_screen(f'Metadata already added while merging "{info["filepath"]}"')
            return [], info
        if Path(info["filepath"]).suffix.lower() in self.READ_ONLY:
            self.to_screen(f'ffmpeg can\'t write tags into "{info["filepath"]}"')
            return [], info
        return super().run(info)

    def merge_options(self, info: dict, first_input: int) -> _Fold | None:
        """The ffmpeg options (and chapters file, as input `first_input`) this
        step adds to a merge, or None when it has to run on its own."""
        pps = self._downloader._pps["post_process"]
        if any(isinstance(pp, yt_dlp.postprocessor.ModifyChaptersPP) for pp in pps[:pps.index(self)]):
            return None   # SponsorBlock cuts the merged file and moves the chapters first
        if info.get("ext") in ("mkv", "mka") and (self._add_infojson is True or info.get("infojson_filename")):
            return None   # an info.json attachment: its stream numbers are the merged file's
        chapters = info.get("chapters") if self._add_chapters else None
        if chapters and not chapters[-1].get("end_time"):
            return None   # its end is the merged file's length
        options: list[str] = []
        meta_file = None
        if chapters:
            meta_file = yt_dlp.utils.replace_extension(info["filepath"], "meta")
            for opt in self._get_chapter_opts(chapters, meta_file):
                if tuple(opt) != ("-map_metadata", "1"):
                    _remove_quietly(meta_file)
                    return None   # not what this was written for (another yt-dlp)
                # The chapters file comes after the merged streams
                options += ["-map_metadata", str(first_input)]
        if self._add_metadata:
            for opt in self._get_metadata_opts(info):
                options += list(opt)
        extra = [meta_file] if meta_file else []
        return _Fold(extra, options, extra, True)


class _MergerPP(yt_dlp.postprocessor.FFmpegMergerPP):
    """FFmpegMerger that also embeds the subtitles and adds the metadata, when
    _EmbedSubtitlePP / _MetadataPP run later for this download (_run_ydl
    attaches them): one pass over the file. Else yt-dlp's own merge."""

    def run(self, info: dict):
        files = info.get("__files_to_merge") or []
        folds = _merge_folds(info, self._downloader, len(files)) if files else []
        if not folds:
            return super().run(info)
        inputs = [path for _, fold in folds for path in fold.inputs]
        options = [opt for _, fold in folds for opt in fold.options]
        add_args = self.run_ffmpeg_multiple_files

        def with_folds(input_paths, out_path, opts, **kwargs):
            return add_args([*input_paths, *inputs], out_path, [*opts, *options], **kwargs)
        self.run_ffmpeg_multiple_files = with_folds
        try:
            result = super().run(info)
        except yt_dlp.postprocessor.ffmpeg.FFmpegPostProcessorError as exc:
            # The steps on their own, as yt-dlp runs them: one that fails then
            # fails the way it always did (never a CANCEL: that isn't this error)
            log.warning(f"merge with {', '.join(pp.pp_key() for pp, _ in folds)} failed, "
                        f"merging alone: {exc}")
            del self.run_ffmpeg_multiple_files
            return super().run(info)
        finally:
            self.__dict__.pop("run_ffmpeg_multiple_files", None)
            for _, fold in folds:
                for path in fold.temp_files:
                    _remove_quietly(path)
        for pp, fold in folds:
            result[1][pp.MERGED] = fold.marker
        return result


def _remove_quietly(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _install_merger() -> None:
    """yt-dlp makes its merger (FFmpegMergerPP(self)) by name in YoutubeDL.py:
    point that name at _MergerPP, which is yt-dlp's own merge unless the run
    has an _EmbedSubtitlePP or a _MetadataPP. Like ffmpeg_watch.install, once, at import."""
    import sys
    module = sys.modules.get("yt_dlp.YoutubeDL")
    if module is not None and getattr(module, "FFmpegMergerPP", None) is yt_dlp.postprocessor.FFmpegMergerPP:
        module.FFmpegMergerPP = _MergerPP
    elif not (module is not None and getattr(module, "FFmpegMergerPP", None) is _MergerPP):
        log.warning("yt-dlp's merger wasn't found: subtitles and metadata are added in passes of their own")


_install_merger()


def _install_quiet_console() -> None:
    """Skip the console text yt-dlp builds for nobody (#145).

    yt-dlp renders its --print fields at every stage of every item (the file
    name, and the formats, thumbnails and subtitles tables) whether or not a
    --print asks for them, and formats its progress bar and window title at
    every progress callback (two output templates evaluated each time) even
    with noprogress and no console title. In a 1,000-item sync that was 13 %
    of the app's CPU. A run that does print (forceprint, print_to_file, a
    progress template, consoletitle) keeps yt-dlp's own behaviour. Like
    _install_merger, once, at import.
    """
    from yt_dlp.downloader.common import FileDownloader
    from yt_dlp.minicurses import QuietMultilinePrinter
    from yt_dlp.postprocessor.common import PostProcessor

    ydl_class = yt_dlp.YoutubeDL
    if getattr(ydl_class._forceprint, "_mellow", False):
        return   # installed already (the three go together)
    forceprint = ydl_class._forceprint

    def _forceprint(self, key, info_dict):
        if key != "video" and not (self.params.get("forceprint", {}).get(key)
                                   or self.params.get("print_to_file", {}).get(key)):
            return None   # run_all_pps ignores what it returns
        return forceprint(self, key, info_dict)
    _forceprint._mellow = True
    ydl_class._forceprint = _forceprint

    report_status = FileDownloader._report_progress_status

    def _report_progress_status(self, s, default_template):
        if (isinstance(getattr(self, "_multiline", None), QuietMultilinePrinter)
                and not self.params.get("consoletitle")):
            return   # noprogress: the bar is printed nowhere, the title not set
        return report_status(self, s, default_template)
    FileDownloader._report_progress_status = _report_progress_status

    pp_report = PostProcessor.report_progress

    def report_progress(self, s):
        if not (self.get_param("progress_template", {}).get("postprocess")
                or self.get_param("consoletitle")):
            s["_default_template"] = "%(postprocessor)s %(status)s" % s  # noqa: UP031
            return   # neither a line nor a window title to show it in
        return pp_report(self, s)
    PostProcessor.report_progress = report_progress


_install_quiet_console()


class _EmbedThumbnailBestEffort(yt_dlp.postprocessor.EmbedThumbnailPP):
    """Cover art is a nicety: a container that can't hold one (webm, wav) or a
    missing mutagen (opus/flac) must not turn a finished download into an error."""

    def run(self, info: dict) -> tuple[list, dict]:
        try:
            return super().run(info)
        except yt_dlp.utils.PostProcessingError as exc:
            self.report_warning(f"Thumbnail not embedded: {exc}")
            # A failed ffmpeg embed leaves its half-written output behind
            leftover = Path(yt_dlp.utils.prepend_extension(info["filepath"], "temp"))
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass
            return [], info


# Encoder for an audio file of each extension, when normalizing means re-encoding
_AUDIO_ENCODERS = {
    "mp3": "libmp3lame", "m4a": "aac", "aac": "aac", "opus": "libopus",
    "ogg": "libvorbis", "flac": "flac", "wav": "pcm_s16le",
}


class _UniqueNamePP(yt_dlp.postprocessor.PostProcessor):
    """Gives a video a file name of its own when another video's file has its
    name ("Intro.mp3" from two different videos): it gets " [<id>]".

    Runs just before yt-dlp names the file (when="video"). A file neither the
    history nor its own tags (_link_inside) say is this video counts as another's:
    a second file is better than an overwritten one. The same video downloaded again keeps its name, and yt-dlp
    finds it already there.

    It also holds the name while the file is written (output_names): a download
    running at the same time wrote into the same file.
    """

    def __init__(self, downloader, names: OutputNames, *, cancelled: Callable[[], bool] = lambda: False,
                 own_since: float | None = None, renames: bool = True, clip: str = "",
                 beside: bool = False):
        super().__init__(downloader)
        self._names = names
        self._cancelled = cancelled
        # A resumed job: files it made before the app stopped are its own (own_files_since)
        self._own_since = own_since
        self._renames = renames   # the template has DUP_FIELD
        self._beside = beside     # fetch_again: next to the file already there, the same video's too
        self._clip = clip         # a clip under a typed name: its times, for when the name is taken
        # Name -> the video this run gave it to. A page's videos share their link, so a file's
        # tags fit all of them: two with one title are told apart by who had the name first
        self._given: dict[Path, str] = {}

    def _take(self, info: dict, shared: bool = False) -> bool:
        free = self._names.take(Path(self._downloader.prepare_filename(info)), _video_key(info),
                                shared=shared, own=partial(_own_leftover, own_since=self._own_since))
        if self._cancelled():
            raise yt_dlp.utils.DownloadCancelled()
        return free

    def _taken(self, info: dict) -> bool:
        path = Path(self._downloader.prepare_filename(info))
        if self._clip:
            # Two clips of one video typed the same name: the history can't tell them apart
            return any(path.with_name(_stem(path) + ext).is_file() for ext in MEDIA_EXTS)
        if not info.get("id"):
            return False
        mine = self._given.get(path.with_name(_stem(path)), _video_key(info)) == _video_key(info)
        return _name_taken_by_another(path, info, self._own_since, partial(_link_inside, self._downloader) if mine else None)

    def _give(self, info: dict) -> None:
        path = Path(self._downloader.prepare_filename(info))
        self._given.setdefault(path.with_name(_stem(path)), _video_key(info))

    def _in_use(self, info: dict) -> bool:
        path = Path(self._downloader.prepare_filename(info))
        return any(not _own_leftover(f, self._own_since) for f in _media_named(path))

    def run(self, info):
        if not self._renames or info.get(DUP_FIELD) is not None:
            self._take(info, shared=True)
            return [], info
        info[DUP_FIELD] = ""
        if self._beside:
            n = 1
            while not self._take(info) or self._in_use(info):
                n += 1
                info[DUP_FIELD] = f" ({n})"
            return [], info
        if self._take(info) and not self._taken(info):
            self._give(info)
            return [], info
        vid = str(info.get("id") or "")
        info[DUP_FIELD] = f" {self._clip}" if self._clip else f" [{vid[:DUP_ID_MAX_CHARS]}]" if vid else ""
        if _id_is_from_the_link(info) and not self._clip and not (self._take(info) and not self._taken(info)):
            # A third link that ends alike: " [master]" is the second one's
            info[DUP_FIELD] = f" [{hashlib.sha256(_video_key(info).encode()).hexdigest()[:DUP_LINK_HASH_CHARS]}]"
        self._take(info, shared=True)
        self._give(info)
        self.to_screen(f"another video already has this name: saving as ...{info[DUP_FIELD]}")
        return [], info


def own_files_since(opts: dict) -> float | None:
    """A job restored after the app stopped: when it first started (jobs sets
    both), else None."""
    started = opts.get("started_at")
    return float(started) if opts.get("resumed") and isinstance(started, (int, float)) else None


def _name_taken_by_another(path: Path, info: dict, own_since: float | None = None,
                           link_inside: Callable[[Path], str | None] | None = None) -> bool:
    """Whether a media file named like `path` (any media extension: audio is
    converted, video merged) is there and isn't this video's.

    link_inside(file): the link its tags hold, asked only for a file the history
    doesn't have (it is turned off in Config, or was deleted): the same video
    downloaded again was saved a second time under " [<id>]".

    own_since (a resumed job's first start): an unrecorded file made after it is
    this job's own, left by the run the app stopped in (the downloaded video an
    audio conversion hadn't finished): yt-dlp carries on from it. Taken for
    another video's, the item was downloaded again under " [<id>]", the leftover
    staying next to it."""
    for existing in _media_named(path):
        sources = analytics.sources_of(str(existing))
        if _is_this_video(sources, info):
            continue
        if not sources and (_own_leftover(existing, own_since)
                            or (link_inside and _is_its_link(link_inside(existing), info))):
            continue
        return True
    return False


def _link_inside(ydl: yt_dlp.YoutubeDL, path: Path) -> str | None:
    """The video's link, which yt-dlp writes into the file's own tags (the Metadata option);
    None when there is none, or no ffprobe to read it. Only reads the file."""
    try:
        found = yt_dlp.postprocessor.FFmpegPostProcessor(ydl).get_metadata_object(str(path))
        # Ogg keeps the tags with its stream, the others with the file
        for holder in (found.get("format") or {}, *(found.get("streams") or [])):
            tags = {str(k).lower(): v for k, v in (holder.get("tags") or {}).items()}
            for name in ("purl", "comment"):
                if str(tags.get(name) or "").startswith(("http://", "https://")):
                    return tags[name]
    except yt_dlp.utils.DownloadCancelled:
        raise
    except Exception as exc:
        log.debug(f"no link read from {path.name}: {exc}")
    return None


def _is_its_link(link: str | None, info: dict) -> bool:
    return bool(link) and link in (info.get("webpage_url"), info.get("original_url"))


def _media_named(path: Path) -> list[Path]:
    """The media files there under `path`'s name, whatever their extension."""
    stem = _stem(path)
    return [f for f in (path.parent / (stem + ext) for ext in MEDIA_EXTS) if f.is_file()]


def _id_is_from_the_link(info: dict) -> bool:
    """A plain link or a page yt-dlp has no extractor for: its id is only the last part of the
    address, so every ".../master.m3u8" is "master"."""
    return info.get("extractor_key") == "Generic"


def _video_key(info: dict) -> str:
    """What tells two running downloads' videos apart: the id, with the link where the id alone says little."""
    vid = str(info.get("id") or "")
    return f"{vid} {info.get('webpage_url') or ''}" if _id_is_from_the_link(info) else vid


def _end_of_link(url: str) -> str:
    """The id yt-dlp gives a plain link."""
    return unquote(os.path.splitext(url.rstrip("/").split("/")[-1])[0])


def _end_of_link_id(info: dict) -> bool:
    """Whether the id is nothing but the end of the link. (A podcast's <guid>, or "page-2" for a
    page's second video, is one of its own.)"""
    return (_id_is_from_the_link(info) and bool(info.get("webpage_url"))
            and info.get("id") == _end_of_link(info["webpage_url"]))


def _own_title(title: str | None, vid: str) -> str:
    """The item's title, "" when it is only the end of its link again."""
    return title if title and title != vid else ""


def _link_path(url: str) -> str:
    """The link without its "?token=...", which may change from one day to the next."""
    parts = urlsplit(url)
    return parts.netloc + parts.path


def _item_id(info: dict) -> str | None:
    """The item's id; for one that is only the end of its link, "default#<hash of its link and title>"."""
    if not _end_of_link_id(info):
        return info.get("id")
    vid = info["id"]
    what = f"{_link_path(info['webpage_url'])}\n{_own_title(info.get('title'), vid)}"
    return f"{vid}#{hashlib.sha256(what.encode()).hexdigest()[:DUP_LINK_HASH_CHARS]}"


def _same_item(info: dict, url: str, title: str) -> bool:
    """Whether the history's download of `url`, whose item had the same end-of-link id, is this item.
    Its link may have moved (a signed address) or its title been edited, not both."""
    link, own, theirs = info["webpage_url"], _own_title(info.get("title"), info["id"]), _own_title(title, info["id"])
    if url == link or (own and own == theirs):
        return True
    # "get.mp3?ep=1" and "?ep=2" are two episodes when their titles differ
    return _link_path(url) == _link_path(link) and not (own and theirs)


def plain_link_info(entry: dict) -> dict | None:
    """What yt-dlp will make of a flat playlist entry that names no extractor (a podcast's episode),
    if it is a plain link: its id is the feed's <guid>, else the end of the link."""
    if entry.get("extractor_key") or entry.get("ie_key") or not entry.get("url"):
        return None
    link, extra = yt_dlp.utils.unsmuggle_url(entry["url"], {})
    return {"extractor_key": "Generic", "webpage_url": link, "title": entry.get("title"),
            "id": extra.get("force_videoid") or _end_of_link(link)}


def plain_link_key(info: dict) -> str:
    """The archive's own line for a plain link."""
    return f"generic {_item_id(info)}"


def plain_link_in_archive(info: dict, lines: set[str], folder: Path) -> bool:
    """Whether the archive of `folder` (its `lines`) has this plain link (_archive_tells_links_apart)."""
    line = f"generic {info['id']}"
    if line not in lines or not _end_of_link_id(info):
        return line in lines
    if plain_link_key(info) in lines:
        return True
    saved = analytics.downloads_of_id(folder, info["id"])
    if saved:
        return any(_same_item(info, url, title) for url, title in saved)
    return not any(other.startswith(f"{line}#") for other in lines)


def _archive_tells_links_apart(ydl: yt_dlp.YoutubeDL, folder: Path) -> None:
    """Have the folder's archive tell plain links that end alike apart.

    A podcast without episode ids, its files all named ".../default.mp3", had one line for all of
    them ("generic default"): the first episode was saved and every other one skipped for good. Each
    now gets a line of its own next to it (_item_id). Without that one, the history says whose the
    old line is; when it doesn't know, the line is believed."""
    recorded, record = ydl.in_download_archive, ydl.record_download_archive

    def in_archive(info: dict) -> bool:
        return plain_link_in_archive(info, ydl.archive, folder) if _end_of_link_id(info) else recorded(info)

    def keep(info: dict) -> None:
        if not _end_of_link_id(info):
            record(info)
            return
        if not recorded(info):
            record(info)
        record({**info, "id": _item_id(info)})

    ydl.in_download_archive, ydl.record_download_archive = in_archive, keep


def _is_this_video(sources: list[tuple[str, str | None]], info: dict) -> bool:
    """Whether a file's history rows (analytics.sources_of) say it is the video `info`."""
    vid = str(info.get("id") or "")
    urls = {u for u in (info.get("webpage_url"), info.get("original_url")) if u}
    if _id_is_from_the_link(info):
        # Several videos of one page share its link: the id has to agree too, where the history has it
        return any(url in urls and video_id in (vid, None, "") for url, video_id in sources)
    return any(video_id == vid or url in urls or (vid and vid in url) for url, video_id in sources)


def _saved_as(ydl: yt_dlp.YoutubeDL, path: Path, info: dict) -> bool:
    """Whether the file is the video `info`: by its history rows, by its own tags without any."""
    sources = analytics.sources_of(str(path))
    return _is_this_video(sources, info) if sources else _is_its_link(_link_inside(ydl, path), info)


def _stem(path: Path) -> str:
    return path.name[:-len(path.suffix)] if path.suffix else path.name


def _own_leftover(path: Path, own_since: float | None) -> bool:
    """Whether a file the history doesn't know was left by this resumed job's first run."""
    try:
        return (own_since is not None and _made_at(path) >= own_since - OWN_FILE_SLACK_SECS
                and not analytics.sources_of(str(path)))
    except OSError:
        return False


def _made_at(path: Path) -> float:
    """When a file was made. Not its mtime: yt-dlp sets that to the server's
    Last-Modified. Windows' st_birthtime; elsewhere st_ctime (the last rename or
    utime, which is later still)."""
    st = path.stat()
    return getattr(st, "st_birthtime", None) or st.st_ctime


class _ExtractAudioWhole(yt_dlp.postprocessor.FFmpegExtractAudioPP):
    """FFmpegExtractAudio that writes its file whole or not at all.

    yt-dlp's has ffmpeg write the final name ("Song.mp3") from the start: a run
    stopped mid-conversion (the app killed, the power cut) left a cut-short
    "Song.mp3" that looked finished. ffmpeg writes "Song.temp.mp3" here (the
    extension picks the format), renamed once it ends; a failed or stopped
    conversion removes it, and the next run overwrites one a power cut left.

    And it only deletes a source this download made. The audio of a video whose
    "Song.mp4" is there already is taken from that file, and yt-dlp deleted it
    afterwards as its own temporary one: the MP3 replaced the video.
    """

    own_since: float | None = None   # own_files_since

    def _found_there(self, info: dict) -> bool:
        return not info.get("__real_download") and not _own_leftover(Path(info["filepath"]), self.own_since)

    def run(self, info):
        if not self._found_there(info):
            return super().run(info)
        if Path(info["filepath"]).suffix.lower() == "." + str(self._downloader.params.get("final_ext")):
            return [], info   # the audio asked for, from an earlier download: converted already
        super().run(info)
        return [], info

    @classmethod
    def replacing(cls, ydl: yt_dlp.YoutubeDL, own_since: float | None = None) -> bool:
        """Swap the FFmpegExtractAudio that `postprocessors` set up for this one."""
        pps = ydl._pps["post_process"]
        for i, pp in enumerate(pps):
            if type(pp) is yt_dlp.postprocessor.FFmpegExtractAudioPP:
                pps[i] = cls(ydl, preferredcodec=pp.mapping, preferredquality=pp._preferredquality)
                pps[i].own_since = own_since
                return True
        return False

    def run_ffmpeg(self, path, out_path, codec, more_opts):
        temp = yt_dlp.utils.prepend_extension(out_path, "temp")
        try:
            super().run_ffmpeg(path, temp, codec, more_opts)
        except BaseException:
            try:
                os.remove(temp)
            except OSError:
                pass
            raise
        os.replace(temp, out_path)


class _ExtractAudioNormalized(_ExtractAudioWhole):
    """FFmpegExtractAudio that also evens out loudness (EBU R128, LOUDNORM_FILTER).

    The filter rides on the conversion itself, so a converted file is encoded
    once. Where yt-dlp would only copy the stream (already in the target
    format) it is re-encoded with its own codec instead.
    """

    def _encoder_args(self, ext: str) -> tuple[str | None, list[str]]:
        codec = _AUDIO_ENCODERS.get(ext)
        args = self._quality_args(codec) if codec else []
        if codec == "libopus" and not args:
            args = ["-b:a", "160k"]
        return codec, args

    def _sample_rate(self, path: str, codec: str | None) -> str:
        """loudnorm resamples to 192 kHz: go back to the source's rate (opus only takes 48 kHz)."""
        if codec == "libopus":
            return "48000"
        try:
            streams = self.get_metadata_object(path).get("streams") or []
            rate = next((int(s.get("sample_rate") or 0) for s in streams
                         if s.get("codec_type") == "audio"), 0)
        except Exception:
            rate = 0
        return str(rate) if 8000 <= rate <= 48000 else "48000"

    def run_ffmpeg(self, path, out_path, codec, more_opts):
        if codec == "copy":
            codec, more_opts = self._encoder_args(Path(out_path).suffix.lstrip(".").lower())
        super().run_ffmpeg(path, out_path, codec, [
            *more_opts, "-af", LOUDNORM_FILTER, "-ar", self._sample_rate(path, codec)])
        self._normalized = True

    def run(self, info: dict) -> tuple[list, dict]:
        self._normalized = False
        found_there = self._found_there(info)
        files, info = super().run(info)
        if not self._normalized and not found_there:
            # Already in the target format: yt-dlp left it as it was
            path = info["filepath"]
            codec, args = self._encoder_args(info.get("ext") or Path(path).suffix.lstrip("."))
            if not codec:
                self.report_warning(f"Volume not normalized: no encoder for {Path(path).suffix}")
                return files, info
            temp = yt_dlp.utils.prepend_extension(path, "temp")
            self.to_screen(f"Normalizing volume of {path}")
            self.run_ffmpeg(path, temp, codec, args)
            Path(temp).replace(path)
        return files, info


def _save_thumbnail_sidecar(filepath: str, thumb_url: str | None,
                            cancelled: Callable[[], bool] = lambda: False) -> None:
    if not thumb_url or not filepath:
        return
    p = Path(filepath)
    stem = p.stem
    # Strip only yt-dlp intermediate format codes (.f137, .f251-style) so
    # legitimate dotted titles ("Episode.10") keep their full stem and the
    # vault lookup (same stem + .jpg) actually finds the sidecar.
    clean_stem = re.sub(r'\.f\d{1,5}$', '', stem)
    sidecar = p.parent / ((clean_stem or stem) + ".jpg")
    if sidecar.exists():
        return

    def _fetch() -> None:
        try:
            from urllib.request import urlopen as _uo
            with _uo(thumb_url, timeout=THUMB_FETCH_TIMEOUT_SECS) as resp:
                data = resp.read()
            if not cancelled():   # it would stay behind alone
                sidecar.write_bytes(data)
        except Exception as e:
            log.warning(f"failed to save sidecar for {p.name}: {e}")

    # Off-thread: a slow thumbnail CDN must not stall the progress hook
    threading.Thread(target=_fetch, daemon=True).start()


def _detect_platform(url: str) -> str:
    url_lower = url.lower()
    if "youtube.com" in url_lower or "youtu.be" in url_lower:
        return "YouTube"
    if "twitter.com" in url_lower or "x.com" in url_lower:
        return "Twitter/X"
    if "instagram.com" in url_lower:
        return "Instagram"
    if "tiktok.com" in url_lower:
        return "TikTok"
    if "twitch.tv" in url_lower:
        return "Twitch"
    if "vimeo.com" in url_lower:
        return "Vimeo"
    if "reddit.com" in url_lower:
        return "Reddit"
    if "soundcloud.com" in url_lower:
        return "SoundCloud"
    return "Other"


# yt-dlp extractor key → reconstructable public URL, for archive files.
# soundcloud / tiktok / instagram / bandcamp store numeric IDs that can't be
# turned back into a working public URL; their entries are skipped.
_ARCHIVE_URL_TEMPLATES = {
    "youtube":     "https://www.youtube.com/watch?v={}",
    "vimeo":       "https://vimeo.com/{}",
    "twitter":     "https://twitter.com/i/status/{}",
    "twitch":      "https://www.twitch.tv/videos/{}",
    "twitchvod":   "https://www.twitch.tv/videos/{}",
    "bilibili":    "https://www.bilibili.com/video/{}",
    "dailymotion": "https://www.dailymotion.com/video/{}",
    "nicovideo":   "https://www.nicovideo.jp/watch/{}",
}


# yt-dlp error lines name the item: "ERROR: [youtube] dQw4w9WgXcQ: Video unavailable"
_ERROR_ITEM_RE = re.compile(r"\[([A-Za-z0-9_:]+)\] ([A-Za-z0-9_-]+): ")


def item_url_from_error(message: str) -> str | None:
    """Public URL of the playlist item a yt-dlp error is about, when the site's
    ids map back to one (the same sites archive files can be imported from)."""
    m = _ERROR_ITEM_RE.search(message or "")
    if not m:
        return None
    tmpl = _ARCHIVE_URL_TEMPLATES.get(m.group(1).lower())
    return tmpl.format(m.group(2)) if tmpl else None


def parse_url_file(content: str) -> tuple[list[str], str]:
    """URLs from a text file of URLs or a yt-dlp archive file ("youtube <id>").

    Returns (urls, "url_list" | "archive").
    """
    urls: list[str] = []
    fmt = "url_list"
    for line in content.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("http"):
            urls.append(line)
            continue
        parts = line.split()
        if len(parts) == 2:
            tmpl = _ARCHIVE_URL_TEMPLATES.get(parts[0].lower())
            if tmpl:
                urls.append(tmpl.format(parts[1]))
                fmt = "archive"
    return urls, fmt


_CLOCK_RE = re.compile(r"^(?:(\d+):)?(?:(\d+):)?(\d+(?:\.\d+)?)$", re.ASCII)


def _parse_time(s: str) -> float | None:
    """Seconds from "90", "1:30", "01:01:30" or "5.5"; None for anything else
    (a sign, nan, inf, 1e9: "-5" was a negative start, "nan" passed every check)."""
    m = _CLOCK_RE.match(s.strip())
    if not m:
        return None
    first, second, secs = m.groups()
    hours, minutes = (first, second) if second is not None else (None, first)
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(secs)


def _file_ext(path: str | None, fallback: str) -> str:
    """Extension of the file that actually landed on disk (the requested
    container is only a wish: no ffmpeg, or a site with a single format)."""
    return (Path(path).suffix.lstrip(".").lower() if path else "") or fallback


def _safe_int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def download_video(
    url: str,
    output_dir: str,
    opts: dict,
    progress_cb: Callable,
    library_id: str | None = None,
    cancel_event: threading.Event | None = None,
    pause_event: threading.Event | None = None,
) -> str:
    """Run one download. Returns terminal status: 'success' | 'cancelled' | 'error'.

    cancel_event is the job's own (the queue worker passes it; a direct call
    without one can't be cancelled). pause_event is the shared pause flag when the job queue passes it (the
    queue then owns clearing it); a direct call without one owns its pause.
    """
    try:
        return _download_video(url, output_dir, opts, progress_cb, library_id,
                               cancel_event, pause_event)
    except Exception as exc:
        # Setup failures (unwritable output folder, malformed options) happen
        # before yt-dlp runs; without a terminal event the UI waits forever.
        progress_cb({"status": "error", "message": str(exc), "url": url, "library_id": library_id})
        return "error"


def _opt_str(opts: dict, key: str, default: str = "") -> str:
    # Clients send null for unset fields; treat that like a missing key
    return str(opts.get(key) or default).strip()


def _clip_range(start_time: str, end_time: str) -> tuple[float, float]:
    """(start, end) seconds of a trimmed download; an open end is "to the last second"."""
    start = _parse_time(start_time) if start_time else 0.0
    end = _parse_time(end_time) if end_time else float("inf")
    for text, value in ((start_time, start), (end_time, end)):
        if value is None:
            # Silently reading it as "from the start"/"to the end" downloaded
            # the whole video when a clip was asked for
            raise ValueError(f"Can't read the clip time {text!r} (use seconds, mm:ss or hh:mm:ss).")
    if end <= start:
        raise ValueError(f"The clip ends ({end_time}) before it starts ({start_time or '0'}).")
    return start, end


def _clip_mark(opts: dict) -> str:
    """What a clip's file name ends with: its times, "[1.05-1.30]" ("" for no clip)."""
    start_time, end_time = _opt_str(opts, "start_time"), _opt_str(opts, "end_time")
    if opts.get("chapters") or not (start_time or end_time):
        return ""

    def text(secs: float) -> str:
        if secs == float("inf"):
            return "end"
        fraction = f"{secs % 1:.3f}"[2:].rstrip("0")   # 1:05.5 -> 1.05,5: a name can't hold ":"
        return _clock(secs).replace(":", ".") + ("," + fraction if fraction else "")
    start, end = _clip_range(start_time, end_time)
    return f"[{text(start)}-{text(end)}]"


def _chosen_chapters(value: Any) -> list[dict]:
    """The chapters a download asked for, checked: [{"index", "title", "start", "end"}]."""
    if not isinstance(value, list):
        return []
    chosen = []
    for c in value[:MAX_CHOSEN_CHAPTERS]:
        try:
            start, end = float(c["start"]), float(c["end"])
        except (TypeError, KeyError, ValueError):
            raise ValueError(f"Unreadable chapter: {c!r}") from None
        if not 0 <= start < end:
            raise ValueError(f"Chapter ends before it starts: {c!r}")
        chosen.append({"index": int(c.get("index") or len(chosen) + 1),
                       "title": str(c.get("title") or f"Chapter {len(chosen) + 1}")[:120],
                       "start": start, "end": end})
    return chosen


def _chapter_ranges(chapters: list[dict]) -> Callable:
    """yt-dlp download_ranges callable: one section per chosen chapter, carrying
    its number and title (section_number / section_title in the filename)."""
    def ranges(info_dict: dict, ydl: Any):
        for c in chapters:
            yield {"start_time": c["start"], "end_time": c["end"], "title": c["title"], "index": c["index"]}
    return ranges


def _within_video(ranges: Callable) -> Callable:
    """Refuses a section that starts after the video ends: ffmpeg wrote an
    empty 262-byte file and the download said it was complete."""
    def checked(info_dict: dict, ydl: Any):
        duration = info_dict.get("duration")
        for section in ranges(info_dict, ydl):
            start = section.get("start_time") or 0
            if isinstance(duration, (int, float)) and duration > 0 and start >= duration:
                raise yt_dlp.utils.DownloadError(
                    f"The clip starts at {_clock(start)}, after the video ends ({_clock(duration)}).")
            yield section
    return checked


def _clock(secs: float) -> str:
    secs = int(secs)
    h, m, s = secs // 3600, secs // 60 % 60, secs % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _rate_limit(value: Any) -> float | None:
    """The UI stores CLI-style strings ("5M"); the Python API needs bytes/sec."""
    if isinstance(value, (int, float)):
        return value or None
    parse_fn = getattr(yt_dlp.utils, "parse_bytes", None) or yt_dlp.utils.parse_filesize
    try:
        return parse_fn(str(value))
    except Exception:
        return None


def _build_ydl_opts(url: str, out_dir: Path, opts: dict, *, ffmpeg: str | None,
                    want_audio: bool, embed_thumb: bool,
                    warn: Callable[[str, str], None]) -> tuple[dict[str, Any], str | None]:
    """The yt-dlp options for one download, and the warning it is saved with (if any).

    warn(code, message) reports a limitation to the UI as it is decided.
    """
    chapters = _chosen_chapters(opts.get("chapters"))
    # Chosen chapters are the clip: start/end times don't apply then
    start_time = "" if chapters else _opt_str(opts, "start_time")
    end_time = "" if chapters else _opt_str(opts, "end_time")
    embed_subs = bool(opts.get("embed_subs")) and not want_audio
    # The Feed's FILE NAME names one video's file; a playlist's items keep the template
    name = None if _is_playlist_like(opts, url) else custom_file_name(_opt_str(opts, "file_name"), out_dir)
    outtmpl = str(out_dir / _fit_template(_output_template(opts, chapters, name), out_dir))
    log.debug(f"yt-dlp outtmpl={outtmpl!r} mode={_opt_str(opts, 'mode', 'video').lower()} "
              f"audio_format={_opt_str(opts, 'audio_format', 'mp3').lower()} "
              f"quality={_opt_str(opts, 'quality', 'best')} container={_opt_str(opts, 'container', 'mp4').lower()}")

    # noprogress: the page shows the progress (our progress hook); yt-dlp's
    # own bar went to a console the app doesn't have (_install_quiet_console)
    ydl_opts: dict[str, Any] = {"outtmpl": outtmpl, "windows_filenames": True, "noprogress": True}
    trimmed = bool(start_time or end_time or chapters)
    if ffmpeg:
        ydl_opts["ffmpeg_location"] = ffmpeg
        fmt, pps, merge, warning = _ffmpeg_format(opts, want_audio, embed_subs, trimmed, warn)
        if merge:
            ydl_opts["merge_output_format"] = merge
    else:
        fmt, pps, warning = _no_ffmpeg_format(opts, want_audio, trimmed, warn)
    ydl_opts["format"] = fmt
    ydl_opts["postprocessors"] = pps
    if ffmpeg and want_audio:
        # The extension the converted file ends with ("aac" → .m4a): yt-dlp
        # then finds an earlier download's "Song.mp3" already there instead
        # of downloading and converting it again (a resumed or re-run job).
        # Its command line sets this for -x; its Python API doesn't
        ydl_opts["final_ext"] = yt_dlp.postprocessor.ffmpeg.ACODECS[_audio_codec(opts)][0]
    log.debug(f"ydl format={fmt} postprocessors={pps}")
    if embed_thumb:
        # yt-dlp only embeds a thumbnail it wrote to disk itself. Kept after
        # embedding (already_have_thumbnail), that .jpg next to the media file
        # is also the vault's sidecar thumbnail.
        ydl_opts["writethumbnail"] = True
        ydl_opts["outtmpl"] = {"default": outtmpl, "pl_thumbnail": ""}
    # (fetch_again: the archive has it already, that is why it is asked for)
    if _opt_str(opts, "mode", "video").lower() == "library" and not opts.get("fetch_again"):
        _apply_archive(ydl_opts, out_dir)
    if embed_subs:
        # With ffmpeg, _build_postprocessors added the FFmpegEmbedSubtitle step
        ydl_opts["writesubtitles"] = True
        ydl_opts["writeautomaticsub"] = bool(opts.get("auto_subs", False))
        ydl_opts["subtitleslangs"] = _sub_langs(opts)
    _apply_cookie_opts(ydl_opts, opts)
    _apply_network_opts(ydl_opts, opts)
    _apply_tuning_opts(ydl_opts, opts)
    _apply_ranges(ydl_opts, chapters, start_time, end_time,
                  exact_cuts=bool(trimmed and ffmpeg) and _exact_cuts(
                      ffmpeg, want_audio, _opt_str(opts, "container", "mp4").lower(), warn))
    _apply_playlist_opts(ydl_opts, opts, url)
    return ydl_opts, warning


def _output_template(opts: dict, chapters: list[dict], name: str | None = None) -> str:
    """The file name template, relative to the output folder. `name` (already
    made safe by custom_file_name) replaces the template's file name; its
    folders stay."""
    template = _opt_str(opts, "filename_template") or _DEFAULT_TEMPLATE
    if name:
        template = "/".join([*_template_parts(template)[:-1], name.replace("%", "%%") + ".%(ext)s"])
    if not chapters:
        if template.endswith(".%(ext)s"):
            # A clip isn't the video: under the video's name, the next clip (or the whole video)
            # found that file "already downloaded". A name typed for it is kept (_UniqueNamePP)
            clip = "" if name or not _clip_mark(opts) else " " + _clip_mark(opts)
            return template[:-len(".%(ext)s")] + f"{clip}%({DUP_FIELD}|)s.%(ext)s"
        return template
    # One file per chapter: "<name> - 03 Chapter title.ext" (the same name for
    # every section would have each overwrite the last)
    stem = template[:-len(".%(ext)s")] if template.endswith(".%(ext)s") \
        else template.replace("%(ext)s", "").rstrip(".")
    return f"{stem} - %(section_number)02d %(section_title)s.%(ext)s"


_WINDOWS_RESERVED_NAMES = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                     *(f"LPT{i}" for i in range(1, 10))})


def custom_file_name(name: str, out_dir: Path, windows: bool | None = None) -> str | None:
    """A file name typed for one download (the Feed's FILE NAME), made safe: one
    name, no folders, without its extension (the download adds the real one).

    Characters a file name can't hold are replaced the way yt-dlp replaces them
    in titles ("/" → "⧸", ":" → "："); leading dots go (a hidden file the vault
    leaves out), and so do trailing ones (Windows drops them). It is cut to
    leave room for the same-title " [id]", chapter names and yt-dlp's working
    suffixes. None when nothing usable is left.
    """
    if windows is None:
        windows = os.name == "nt"
    name = yt_dlp.utils.sanitize_filename(str(name or "").strip())
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix in MEDIA_EXTS:   # also ".mp4" alone, which Path takes for a hidden file
        name = name[:-len(suffix)]
    name = name.strip(" .")
    if not name:
        return None
    if name.split(".")[0].upper() in _WINDOWS_RESERVED_NAMES:
        name = "_" + name
    size = _name_size(windows)
    cap = FILENAME_MAX - NAME_SUFFIX_RESERVE - NAME_FIELD_RESERVE - NAME_FIELD_MIN
    room = _max_path(windows) - size(str(out_dir)) - 1 - NAME_SUFFIX_RESERVE - NAME_FIELD_RESERVE
    cap = max(NAME_FIELD_MIN, min(cap, room))
    name = name[:cap] if windows else name.encode()[:cap].decode("utf-8", "ignore")
    return name.rstrip(" .") or None


def _name_size(windows: bool) -> Callable[[str], int]:
    """How a name's length counts: characters on Windows, UTF-8 bytes elsewhere."""
    return len if windows else (lambda text: len(text.encode("utf-8", "surrogateescape")))


def _max_path(windows: bool) -> int:
    """The longest whole path this system opens (a deep folder leaves less room for the name)."""
    if windows:
        return WINDOWS_MAX_PATH
    return MACOS_MAX_PATH if sys.platform == "darwin" else LINUX_MAX_PATH


def _visible_name(filename: str, template: str) -> str:
    """The name yt-dlp made from the template without the dots a title or a channel starts with
    ("...Baby One More Time"): a hidden file on Linux and macOS, which the Vault leaves out.
    A dot the template itself starts with stays, and so does the download folder's."""
    pieces = re.split(r"([/\\])" if os.name == "nt" else "(/)", filename)     # each name, and what separates them
    names, parts = pieces[::2], _template_parts(template)
    if len(names) != len(parts):
        return filename
    for i, (name, part) in enumerate(zip(names, parts)):
        if not (name.startswith(".") and part.startswith("%(")):
            continue
        stem, ext = name, ""
        if part.endswith(".%(ext)s"):
            stem, _, ext = name.rpartition(".")
            ext = "." + ext
        pieces[2 * i] = (stem.lstrip(". ") or "_") + ext
    return "".join(pieces)


def _name_visibly(ydl: yt_dlp.YoutubeDL) -> None:
    """Have `ydl` name every file of a download (video, thumbnail, subtitles) with _visible_name.

    A file this very video was saved as before, dots and all, keeps its name: under another one it
    would be downloaded again, next to it."""
    made = ydl._prepare_filename

    def prepare(info: dict, *, outtmpl: str | None = None, tmpl_type: str | None = None) -> str | None:
        filename = made(info, outtmpl=outtmpl, tmpl_type=tmpl_type)
        templates = ydl.params["outtmpl"]
        visible = filename and _visible_name(filename, outtmpl or templates.get(tmpl_type or "default", templates["default"]))
        if visible == filename:
            return filename
        there = _media_named(Path(ydl.get_output_path("", filename)))
        return filename if any(_saved_as(ydl, f, info) for f in there) else visible
    ydl._prepare_filename = prepare


def _own_link(entry: dict, list_url: str | None) -> str | None:
    """A playlist entry's own link, one that brings the same item when downloaded alone."""
    if entry.get("_type", "video") not in ("url", "url_transparent"):
        link = entry.get("webpage_url")     # extracted with its list: often the list's own page
        return link if link and link != list_url else None
    link, extra = yt_dlp.utils.unsmuggle_url(entry.get("url") or "", None)
    # A podcast's episode has its id (in `extra`) and its name from the feed only: alone it would
    # be another item, "default.mp3", next to the one the next sync downloads
    if extra or (entry["_type"] == "url_transparent" and not entry.get("ie_key")):
        return None
    return link if link.startswith(("http://", "https://")) else None


def _note_entries(ydl: yt_dlp.YoutubeDL, tracker: dict, item_over: Callable[..., None]) -> None:
    """Keep the playlist entry `ydl` is at in tracker["entry"] (its title and link), for the logger:
    a refused or dropped download's error names no item, on any site. And tell `item_over` of each
    item ({idx, id, url}, as _flat_items gave them to the Feed) once the run is through with it: saved,
    failed, there already, or passed over by the archive or a filter, which no other event names."""
    process, match = ydl.process_ie_result, ydl._match_entry
    inside: list[dict] = []     # the entries being processed, a list's in a list's

    def listed(entry: Any, index: int) -> dict:
        return {"idx": index, **{k: _flat_items([entry])[0][k] for k in ("id", "url")}}

    def matching(info: Any, incomplete: bool = False, silent: bool = False) -> str | None:
        reason = match(info, incomplete=incomplete, silent=silent)
        if reason is not None and incomplete and not inside and info.get("playlist_index"):
            item_over(listed(info, info["playlist_index"]))     # yt-dlp doesn't process it at all
        return reason

    def over(done: bool = False) -> None:
        # Not one in a list of the list: the rest of that is still to come. (An entry that is only a
        # link is inside twice: itself, then what the link gave)
        if inside and all(e is inside[0] for e in inside):
            item_over(inside[0]["item"], done)

    def noting(ie_result: dict, *args: Any, **kwargs: Any) -> dict:
        about = kwargs.get("extra_info") or (args[1] if len(args) > 1 else None) or {}
        if not about.get("playlist_index"):
            return process(ie_result, *args, **kwargs)      # the playlist itself
        key = (about.get("playlist_webpage_url"), about.get("playlist_id"), about["playlist_index"])
        outer = inside[-1] if inside else {}
        # The same entry comes again once its page is read: with its title, if the list had none
        entry = outer if outer.get("key") == key else {
            "key": key, "title": None, "url": _own_link(ie_result, key[0]) or outer.get("url"),
            "item": listed(ie_result, key[2])}
        entry["title"] = entry["title"] or ie_result.get("title")
        tracker["entry"] = entry    # stays after an exception: yt-dlp reports it further up
        inside.append(entry)
        try:
            result = process(ie_result, *args, **kwargs)
        except (yt_dlp.utils.DownloadCancelled, yt_dlp.utils.ReExtractInfo):
            raise                   # stopped in the middle of it, or about to read it again
        except Exception:
            if len(inside) == 1:
                over()
            raise
        else:
            if len(inside) == 1:
                over()
            return result
        finally:
            inside.pop()
    ydl.process_ie_result, ydl._match_entry = noting, matching
    tracker["over"] = over


def default_file_name(ydl: yt_dlp.YoutubeDL, info: dict, template: str = "") -> str | None:
    """The name, without folders or extension, a download of `info` gets from
    the file name template: what the Feed's FILE NAME starts with."""
    last = _template_parts(template or _DEFAULT_TEMPLATE)[-1]
    stem = last[:-len(".%(ext)s")] if last.endswith(".%(ext)s") else last.replace("%(ext)s", "").rstrip(".")
    try:
        name = Path(ydl.prepare_filename({**info, "ext": "x"}, outtmpl=stem + ".x")).name
        return _visible_name(name, stem + ".%(ext)s")[:-2] or None
    except Exception as exc:
        log.debug(f"default file name: {exc}")
        return None


# Fields whose value can be any length; written plainly ("%(title)s") they get
# a byte limit. A field with its own format ("%(title).50s") is left as it is.
_FREE_TEXT_FIELD_RE = re.compile(
    r"(?<!%)%\((title|fulltitle|alt_title|description|playlist|playlist_title|section_title"
    r"|track|album|artist|creator|uploader|channel)\)s")
# Any template field: %(name)s, %(name).50B, %(a,b|default)s, %(n)02d…
_ANY_FIELD_RE = re.compile(r"%\([^)]*\)[-#0 +]*\d*(?:\.\d+)?[a-zA-Z]")
# Any other field written plainly ("%(id)s"): usually short, but a site
# without ids of its own gives the link's last part (a 200-character slug),
# so it gets a limit too. Not the extension, which yt-dlp needs whole.
_PLAIN_FIELD_RE = re.compile(r"(?<!%)%\((?!ext\))(\w+)\)s")


def _template_parts(template: str) -> list[str]:
    """The template's folders and file name: split at / and \\ outside fields
    (a date format like "%(upload_date>%Y/%m)s" holds one)."""
    parts, start = [], 0
    for m in re.finditer(_ANY_FIELD_RE.pattern + r"|[/\\]", template):
        if m.group(0) in ("/", "\\"):
            parts.append(template[start:m.start()])
            start = m.end()
    return parts + [template[start:]]


def _fit_template(template: str, out_dir: Path, windows: bool | None = None) -> str:
    """The template with its plain fields cut so the names it makes fit.

    A file name may be 255 bytes on Linux and macOS; on Windows 255 characters.
    The whole path may be 259 characters on Windows (without long-path
    support), 1023 bytes on macOS and 4095 on Linux. A long title otherwise
    fails the download with "File name too long" or, on Windows, "No such file
    or directory". yt-dlp cuts a field after replacing the characters a name
    can't hold: ".NB" at N bytes (on a character boundary), ".Ns" at N characters.

    Free-text fields (a title) share what the rest leaves. Any other plain
    field (an id) is kept to NAME_FIELD_RESERVE beside them, which is what the
    rest is counted as; in a part without free text (a "%(id)s" name) such
    fields share the room themselves.
    """
    if windows is None:
        windows = os.name == "nt"
    size = _name_size(windows)
    parts = _template_parts(template)
    free = [len(_FREE_TEXT_FIELD_RE.findall(part)) for part in parts]
    plain = [len(_PLAIN_FIELD_RE.findall(part)) - n for part, n in zip(parts, free)]
    if not any(free) and not any(plain):
        return template

    def fixed_size(part: str, n_free: int) -> int:
        """What a path part takes besides its free-text fields."""
        others = len(_ANY_FIELD_RE.findall(part)) - n_free
        return size(_ANY_FIELD_RE.sub("", part)) + others * NAME_FIELD_RESERVE

    fixed = [fixed_size(part, n) for part, n in zip(parts, free)]
    room = _max_path(windows) - size(str(out_dir)) - len(parts) - NAME_SUFFIX_RESERVE - sum(fixed)
    # Who shares the room: every free-text field, and the plain fields of a part without one
    sharing = sum(free) + sum(k for n, k in zip(free, plain) if not n)
    path_share = room // sharing if sharing else 0
    unit = "s" if windows else "B"
    fitted = []
    for part, n, k, f in zip(parts, free, plain, fixed):
        name_room = FILENAME_MAX - NAME_SUFFIX_RESERVE - f
        if n:
            free_cap = max(NAME_FIELD_MIN, min(name_room // n, path_share))
            plain_cap = NAME_FIELD_RESERVE
        else:
            free_cap = 0
            # They were counted as NAME_FIELD_RESERVE each in `fixed`: theirs again
            plain_cap = max(NAME_FIELD_RESERVE,
                            NAME_FIELD_RESERVE + min(name_room // k if k else 0, path_share))
        part = _FREE_TEXT_FIELD_RE.sub(lambda m, cap=free_cap: f"%({m.group(1)}).{cap}{unit}", part)
        part = _PLAIN_FIELD_RE.sub(lambda m, cap=plain_cap: f"%({m.group(1)}).{cap}{unit}", part)
        fitted.append(part)
    return "/".join(fitted)


def _ffmpeg_format(opts: dict, want_audio: bool, embed_subs: bool, trimmed: bool,
                   warn: Callable[[str, str], None]) -> tuple[str, list[dict], str | None, str | None]:
    """(format, postprocessors, merge_output_format, warning) with ffmpeg available."""
    warning = None
    # Nothing picked in Config: nothing to cut (yt-dlp would look up every type)
    cut_sponsors = bool(opts.get("sponsorblock")) and bool(_sponsor_categories(opts))
    if cut_sponsors and trimmed:
        # SponsorBlock times refer to the whole video; yt-dlp would apply
        # them unshifted to the trimmed file and cut the wrong parts.
        cut_sponsors = False
        warning = ("SponsorBlock was skipped: it can't be combined with a clip "
                   "start/end time or chosen chapters.")
        warn("sponsorblock_skipped", warning)
    pps = _build_postprocessors(opts, embed_subs=embed_subs, cut_sponsors=cut_sponsors)
    if want_audio:
        pps.insert(0, {
            "key": "FFmpegExtractAudio",
            "preferredcodec": _audio_codec(opts),
            "preferredquality": AUDIO_QUALITY_MAP.get(_opt_str(opts, "audio_quality", "best").lower(), "0"),
        })
        return "bestaudio/best", pps, None, warning
    fmt, merge = _merged_format(_opt_str(opts, "quality", "best"), _opt_str(opts, "container", "mp4").lower())
    return _opt_str(opts, "custom_format") or fmt, pps, merge, warning


def _audio_codec(opts: dict) -> str:
    return AUDIO_FORMAT_MAP.get(_opt_str(opts, "audio_format", "mp3").lower(), "mp3")


def _no_ffmpeg_format(opts: dict, want_audio: bool, trimmed: bool,
                      warn: Callable[[str, str], None]) -> tuple[str, list[dict], str]:
    """(format, postprocessors, warning) without ffmpeg: single files, no conversion."""
    if trimmed:
        raise RuntimeError("Trimming (start/end time or chapters) needs ffmpeg, "
                           "which isn't installed.")
    if want_audio:
        fmt = NO_FFMPEG_AUDIO_FORMAT
        warning = (f"ffmpeg isn't installed, so the audio is saved in its original format "
                   f"instead of {_opt_str(opts, 'audio_format', 'mp3').upper()}, "
                   f"without embedded artwork or tags.")
    else:
        fmt = _opt_str(opts, "custom_format") or _single_file_format(_opt_str(opts, "quality", "best"))
        warning = ("ffmpeg isn't installed, so only a ready-made single file can be "
                   "downloaded. Sites that serve video and audio separately (YouTube) "
                   "will fail until ffmpeg is installed.")
    log.info(warning)
    warn("ffmpeg_missing", warning)
    return fmt, [], warning


def _apply_archive(ydl_opts: dict, out_dir: Path) -> None:
    """Library mode: mellow_archive.txt makes yt-dlp skip what the folder has."""
    # Migrates old hidden archive files and backfills from the media files on disk
    from . import vault as _vault
    _vault.generate_archive(str(out_dir))
    ydl_opts["download_archive"] = str(out_dir / "mellow_archive.txt")
    ydl_opts["ignoreerrors"] = True


def _apply_tuning_opts(ydl_opts: dict, opts: dict) -> None:
    """Config tuning: rate limit, external downloader, fragments, sleep, retries."""
    if opts.get("rate_limit"):
        rate = _rate_limit(opts["rate_limit"])
        if rate:
            ydl_opts["ratelimit"] = rate
        else:
            log.warning(f"ignoring unparsable rate_limit {opts['rate_limit']!r}")
    if _opt_str(opts, "external_downloader"):
        ydl_opts["external_downloader"] = _opt_str(opts, "external_downloader")
    frags = _safe_int(opts.get("concurrent_fragments", 4))
    if frags and frags > 1:
        ydl_opts["concurrent_fragment_downloads"] = frags
    sleep_i = _safe_int(opts.get("sleep_interval", 0))
    if sleep_i and sleep_i > 0:
        ydl_opts["sleep_interval"] = sleep_i
    retries = _safe_int(opts.get("retries"))
    if retries is not None:
        ydl_opts["retries"] = ydl_opts["fragment_retries"] = retries
    # A video that comes in pieces (HLS, DASH) is whole or an error: yt-dlp leaves
    # out a piece it didn't get and calls the shorter file finished
    ydl_opts["skip_unavailable_fragments"] = False


def _retry_wait(cancel_event: threading.Event, n: int) -> float:
    """yt-dlp's retry_sleep_functions: wait before retry `n` (from 0). Without one
    every retry is over within milliseconds, long before a connection is back.
    It waits here, where CANCEL ends it, and leaves yt-dlp nothing to sleep."""
    if cancel_event.wait(min(RETRY_WAIT_SECS * 2 ** n, RETRY_WAIT_MAX_SECS)):
        raise yt_dlp.utils.DownloadCancelled()
    return 0


# A run (or a sync's whole job, connection_lost) that lost the network; errors.py explains it
CONNECTION_LOST = "The connection was lost"


def connection_lost(terminal: dict) -> bool:
    """Whether a run's terminal event says it stopped because nothing answered any more."""
    return (terminal.get("message") or "").startswith(CONNECTION_LOST)


def _wait_out_drops(ydl: yt_dlp.YoutubeDL, link: str) -> None:
    """Have the run wait for a lost connection while it reads its links too.

    A download has yt-dlp's retries (_retry_wait); an item's page or address was asked for
    once. A connection gone for six seconds failed every item left of a playlist in two, and
    the sync counted as done until its next turn. Each request now waits as a download does.
    When the run's own link, read before, doesn't answer either, the run stops there
    (_RunStopped) and a sync is tried again soon; when it does, only that item's address is
    dead, and the next items there aren't waited for."""
    wait, retries = ydl.params["retry_sleep_functions"]["http"], ydl.params.get("retries") or 0
    ask, process = ydl.urlopen, ydl.process_info
    reading, answered, dead = True, False, set()

    def reachable() -> bool:
        try:
            ask(yt_dlp.networking.HEADRequest(link)).close()
        except yt_dlp.networking.exceptions.TransportError:
            return False
        except Exception:       # an answer, if not a page
            pass
        return True

    def urlopen(req):
        nonlocal answered
        if not reading:
            return ask(req)
        host = urlsplit(req if isinstance(req, str) else req.url).netloc
        for n in itertools.count():
            try:
                response = ask(req)
            except yt_dlp.networking.exceptions.CertificateVerifyError:
                raise
            except yt_dlp.networking.exceptions.TransportError as exc:
                if host in dead or n > retries:
                    dead.add(host)
                    raise
                if n < retries:
                    wait(n=n)
                elif answered and not reachable():
                    raise _RunStopped(f"{CONNECTION_LOST}: {exc}") from exc
                # else: the link answers (the connection may be back just now): a last try
            except yt_dlp.networking.exceptions.HTTPError:
                answered = True
                dead.discard(host)
                raise
            else:
                answered = True
                dead.discard(host)
                return response

    def process_info(info):
        nonlocal reading
        reading = False     # downloading and finishing a file have their own ways to retry
        try:
            return process(info)
        finally:
            reading = True

    ydl.urlopen, ydl.process_info = urlopen, process_info


def _apply_ranges(ydl_opts: dict, chapters: list[dict], start_time: str, end_time: str,
                  exact_cuts: bool = True) -> None:
    """Download only the chosen chapters, or the clip between start and end."""
    if chapters:
        ydl_opts["download_ranges"] = _within_video(_chapter_ranges(chapters))
    elif start_time or end_time:
        ydl_opts["download_ranges"] = _within_video(yt_dlp.utils.download_range_func(
            None, [_clip_range(start_time, end_time)]))
    else:
        return
    if exact_cuts:
        ydl_opts["force_keyframes_at_cuts"] = True
        # Output options of the ffmpeg that cuts: only an exact cut encodes anything
        ydl_opts["external_downloader_args"] = {
            "ffmpeg_o": ["-preset", CLIP_X264_PRESET, "-crf", str(CLIP_X264_CRF)]}


# Containers whose default video encoder is libx264 when the build has it
_X264_CONTAINERS = ("mp4", "mkv")


def _exact_cuts(ffmpeg: str, want_audio: bool, container: str,
                warn: Callable[[str, str], None]) -> bool:
    """Whether a clip is cut exactly (force_keyframes_at_cuts).

    That makes ffmpeg re-encode the whole clip with the container's default
    encoder, which is only right when that is libx264: webm's is libvpx-vp9
    (an hour for a 10-minute 1080p clip), and a build without libx264
    (Fedora's ffmpeg-free) falls back to MPEG-4 Part 2 at 200 kb/s. Audio
    needs none: its frames are a few milliseconds, so a plain cut is exact and
    the conversion encodes once instead of twice.
    """
    if want_audio:
        return False
    found = ffmpeg_locate.encoders(ffmpeg)
    if container in _X264_CONTAINERS and (found is None or "libx264" in found):
        return True
    why = ("re-encoding to WebM would take many times the clip's length" if container == "webm"
           else "this ffmpeg has no H.264 encoder (libx264) to re-encode it with")
    warn("clip_keyframes", f"The clip is cut at the video's keyframes, so it can start a few seconds "
                           f"before the time you set: {why}. Its picture is the original's.")
    return False


@lru_cache(maxsize=256)
def _names_a_list(url: str) -> bool:
    """Whether a link is a list's, going by its text and by what yt-dlp says its extractor
    returns (a SoundCloud set, a Bandcamp album, a showcase), without asking the site."""
    if "list=" in url or "/playlist" in url.lower():
        return True
    try:
        for ie in yt_dlp.extractor.gen_extractor_classes():
            if ie.suitable(url):
                # youtube:tab returns either: a channel, or the one video a list link names (list= above)
                return getattr(ie, "_RETURN_TYPE", None) == "playlist" or ie.ie_key() == "YoutubeTab"
    except Exception as exc:
        log.warning(f"couldn't tell what kind of link {url} is: {exc}")
    return False


def _is_playlist_like(opts: dict, url: str) -> bool:
    """A run that takes several items: a playlist, a channel, a sync.

    `is_playlist` is what is known about the link: the Feed analyzed it, a sync's links are
    lists, a retried item is one video. Without it (a job from before 2.18, /api/v1, a link
    downloaded unseen), the link itself has to tell."""
    if _opt_str(opts, "playlist_items"):
        return True
    known = opts.get("is_playlist")
    return known if isinstance(known, bool) else _names_a_list(url)


def _apply_playlist_opts(ydl_opts: dict, opts: dict, url: str) -> None:
    """Which playlist entries to take, and how a playlist-like run treats failures."""
    playlist_items = _opt_str(opts, "playlist_items")
    playlist_start = _safe_int(opts.get("playlist_start"))
    playlist_end = _safe_int(opts.get("playlist_end"))
    if playlist_items:
        ydl_opts["playlist_items"] = playlist_items
    elif playlist_start:
        ydl_opts["playliststart"] = playlist_start
    if playlist_end:
        ydl_opts["playlistend"] = playlist_end
    for key, ydl_key in (("date_before", "datebefore"), ("date_after", "dateafter")):
        if _opt_str(opts, key):
            ydl_opts[ydl_key] = _opt_str(opts, key).replace("-", "")
    # Playlist-like downloads skip geo-blocked/failed items instead of aborting
    if _is_playlist_like(opts, url):
        ydl_opts["ignoreerrors"] = True
    if ydl_opts.get("ignoreerrors"):
        # Playlists, channels and syncs only: a single pasted link is what the
        # user asked for, Short or live or not
        skip = _entry_filters(opts)
        base = yt_dlp.utils.match_filter_func(skip) if skip else None
        # The items ✕'d in the Queue: the job's own list, which grows while
        # this runs (JobManager.skip), so it is read at every entry
        removed = opts.get("skip_items")
        if base or removed is not None:
            ydl_opts["match_filter"] = _match_filter(base, removed)


REMOVED_REASON = "was removed from the queue"


def _match_filter(base: Callable | None, removed: list | None) -> Callable:
    """yt-dlp's match_filter: an item removed from the queue is skipped
    (before it is even extracted), then the skip filters apply."""
    def match(info: dict, *, incomplete: bool = False):
        if removed and is_removed(info, removed):
            return f"{info.get('title') or info.get('id')} {REMOVED_REASON}"
        return base(info, incomplete=incomplete) if base else None
    return match


def is_removed(info: dict, removed: list) -> bool:
    """Whether a playlist entry is one of the removed items (by id or link)."""
    keys = {info.get(k) for k in ("id", "url", "webpage_url", "original_url")} - {None, ""}
    return any(k in keys for k in removed)


def _entry_filters(opts: dict) -> str:
    """yt-dlp match filter for the entries a playlist-like download skips.

    "?" lets entries without the field through (other sites, flat listings).
    A finished stream's recording (live_status "was_live") is kept.
    """
    parts = []
    if opts.get("skip_shorts"):
        parts.append("media_type!=?short")
    if opts.get("skip_live"):
        parts += ["live_status!=?is_live", "live_status!=?is_upcoming"]
    return " & ".join(parts)


def _saved_file(info: dict | None) -> dict:
    """Title, uploader, duration, thumbnail, path and size of a single download.

    Defensive: a yt-dlp update changing the info_dict shape must degrade to
    "no file path recorded", not fail a finished download.
    """
    result: dict = {"title": None, "uploader": None, "duration": None,
                    "thumbnail": None, "path": None, "size": 0, "made": False}
    if not info:
        return result
    try:
        result.update(title=info.get("title"),
                      uploader=info.get("uploader") or info.get("channel"),
                      duration=info.get("duration"), thumbnail=info.get("thumbnail"))
        requested = info.get("requested_downloads") or [{}]
        if requested and isinstance(requested[0], dict):
            # The saved file's own length: shorter than the video when sponsor
            # segments were cut out of it
            result["duration"] = _part_length(requested[0], result["duration"])
            fp = requested[0].get("filepath") or requested[0].get("_filename")
            result["made"] = bool(requested[0].get("__real_download"))
            if fp:
                result["path"] = fp
                try:
                    result["size"] = Path(fp).stat().st_size
                except OSError:
                    result["size"] = info.get("filesize") or 0
    except Exception as shape_exc:
        log.warning(f"info_dict shape unexpected: {shape_exc}")
    return result


def _part_length(part: dict, whole: float | None) -> float | None:
    """Seconds of one saved file: a clip's or chapter's own, not the video's."""
    start, end = _number(part.get("section_start")), _number(part.get("section_end"))
    if end is not None and end != float("inf"):
        return end - (start or 0)
    return part.get("duration") or whole


def _playlist_records(info: dict, base: dict, item_stats: dict, wanted_ext: str,
                      avg_speed: int | None, elapsed: int) -> list[dict]:
    """One history row per playlist entry whose file is on disk."""
    rows = [_entry_record(entry, base, item_stats, wanted_ext, avg_speed, elapsed)
            for entry in info.get("entries") or [] if entry]
    return [row for row in rows if row]


def _entry_record(entry: dict, base: dict, item_stats: dict, wanted_ext: str,
                  avg_speed: int | None, elapsed: int) -> dict | None:
    """The history row of one playlist entry, or None when its file isn't on disk."""
    req = entry.get("requested_downloads") or [{}]
    fp = (req[0].get("filepath") or req[0].get("_filename")) if req else None
    if not fp:
        return None
    try:
        size = Path(fp).stat().st_size
    except OSError:
        # Extracted but never written: this item's download failed
        # (already reported as item_failed) or a filter skipped it.
        # It is not a successful download and gets no sidecar.
        return None
    thumb = entry.get("thumbnail")
    if thumb:
        _save_thumbnail_sidecar(fp, thumb)
    # Per-item timing captured by the progress hook — the playlist totals
    # would otherwise corrupt speed/duration stats.
    per_item = item_stats.get(_item_id(entry), {})
    return {
        **base,
        "_found_there": not req[0].get("__real_download"),
        "url": entry.get("webpage_url") or entry.get("url", ""),
        "video_id": entry.get("id"),
        "title": entry.get("title"),
        "uploader": entry.get("uploader") or entry.get("channel"),
        "duration_seconds": _part_length(req[0], entry.get("duration")),
        "file_size_bytes": size,
        "container": _file_ext(fp, wanted_ext),
        "file_path": fp,
        "thumbnail_url": thumb,
        "status": "success",
        "download_speed_avg_bps": per_item.get("speed", avg_speed),
        "elapsed_seconds": per_item.get("elapsed", elapsed),
    }


class _ItemHistoryPP(yt_dlp.postprocessor.PostProcessor):
    """Hands each video to `record` once it is saved (when="after_video": after
    every postprocessor and the move to its final name)."""

    def __init__(self, downloader, record: Callable[[dict], None]):
        super().__init__(downloader)
        self._record = record

    def run(self, info):
        try:
            self._record(info)
        except Exception as exc:   # the history never fails a download
            log.warning(f"history record failed: {exc}")
        return [], info


def _never_make_again(ydl, folder: Path) -> None:
    """yt-dlp makes a missing folder for every file it writes. Once `folder` was there, a missing one
    is an unplugged drive, a lost share or a folder moved away: made again, the rest of a playlist went
    to wherever its path now led (the system drive, under an empty mount point)."""
    make = ydl._ensure_dir_exists

    def ensure(path):
        if not folder.is_dir():
            raise _RunStopped(FOLDER_GONE)
        return make(path)
    ydl._ensure_dir_exists = ensure


def _finish_whole_parts(ydl) -> None:
    """A .part that is the whole file (its folder went away, or another program held it, when it was
    to get its name) has nothing left to resume: HTTP 416. yt-dlp then asks again without the range to
    compare the lengths, but both its requests share one headers object, so the range stayed in and
    the item failed at every later run."""
    urlopen = ydl.urlopen

    def opened(req):
        try:
            return urlopen(req)
        except yt_dlp.networking.exceptions.HTTPError as exc:
            if exc.status == 416 and isinstance(req, yt_dlp.networking.Request):
                req.headers.pop("Range", None)
            raise
    ydl.urlopen = opened


def _run_ydl(url: str, ydl_opts: dict, *, out_dir: Path, normalize_audio: bool, embed_thumb: bool,
             speed_tracker: dict, logger: _GeoBlockLogger | None,
             unique_name: Callable[..., _UniqueNamePP],
             tag_music: bool = False, save_lyrics: bool = False,
             record_item: Callable[[dict], None] | None = None,
             current_item: dict | None = None,
             own_since: float | None = None,
             analysed_info: tuple[dict, list] | None = None) -> dict | None:
    """Run yt-dlp for one download; raises DownloadError when nothing could be had.

    analysed_info: (what ANALYZE extracted, its cookies) to start from instead of
    extracting the video again (Analysed.take).
    """
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        _name_visibly(ydl)
        _never_make_again(ydl, out_dir)
        _finish_whole_parts(ydl)
        if ydl_opts.get("download_archive"):
            _archive_tells_links_apart(ydl, Path(ydl_opts["download_archive"]).parent)
        if current_item is not None:
            ydl.add_post_processor(_CurrentItemPP(ydl, current_item), when="before_dl")
        if logger is not None:
            _note_entries(ydl, speed_tracker, logger.item_over)
            ydl.add_post_processor(_StopBeforeNextPP(ydl, speed_tracker), when="before_dl")
        if record_item:
            ydl.add_post_processor(_ItemHistoryPP(ydl, record_item), when="after_video")
        if normalize_audio:
            if not _ExtractAudioNormalized.replacing(ydl, own_since):
                log.warning("normalize_audio: no audio extraction step to attach to")
        else:
            _ExtractAudioWhole.replacing(ydl, own_since)
        # The merge embeds the subtitles and adds the metadata too (_MergerPP):
        # one pass over the file, not three
        _EmbedSubtitlePP.replacing(ydl)
        _MetadataPP.replacing(ydl)
        if tag_music:
            # Album, track and artist for FFmpegMetadata, decided per item
            ydl.add_post_processor(music_tags.MusicTagsPP(ydl), when="pre_process")
        if save_lyrics:
            ydl.add_post_processor(lyrics.LyricsPP(ydl), when="after_video")
        ydl.add_post_processor(unique_name(ydl, renames=DUP_FIELD in str(ydl.params.get("outtmpl")),
                                           own_since=own_since), when="video")
        if ydl.params.get("download_ranges"):
            ydl.add_post_processor(_FullDurationPP(ydl), when="pre_process")
            ydl.add_post_processor(_ClipLengthPP(ydl), when="post_process")
        if embed_thumb:
            # Added last so it runs after audio extraction and metadata
            ydl.add_post_processor(
                _EmbedThumbnailBestEffort(ydl, already_have_thumbnail=True),
                when="post_process")
        _wait_out_drops(ydl, url)
        if analysed_info is not None:
            info = _download_analysed(ydl, *analysed_info)
        else:
            info = ydl.extract_info(url, download=True)
        if (getattr(ydl, "_download_retcode", 0) and not speed_tracker.get("finished")
                and not (logger and logger.skipped)):
            # ignoreerrors swallowed every failure (dead or private playlist,
            # or each item refused with e.g. HTTP 403). Surface it instead of
            # reporting an empty download as "complete". Items the archive (or
            # a skip filter) passed over prove the playlist is alive: an
            # up-to-date sync with one item gone private is a success with a
            # failed item, not a failure.
            raise yt_dlp.utils.DownloadError(
                (logger.last_error if logger else None)
                or "Nothing could be downloaded from this URL")
    return info


def _history_rows(info: dict | None, base: dict, saved: dict, wanted_ext: str,
                  speed_tracker: dict, elapsed: int) -> list[dict]:
    """The download history rows for a finished download (files on disk only)."""
    samples = speed_tracker["samples"]
    avg_speed = int(sum(samples) / len(samples)) if samples else None
    if info and ("entries" in info or info.get("_type") == "playlist"):
        return _playlist_records(info, base, speed_tracker.get("items", {}), wanted_ext,
                                 avg_speed, elapsed)
    return _single_records(info, base, saved, wanted_ext, avg_speed, elapsed)


def _single_records(info: dict | None, base: dict, saved: dict, wanted_ext: str,
                    avg_speed: int | None, elapsed: int) -> list[dict]:
    """History rows for a single video: one per file on disk (a video, or one
    per chosen chapter).

    Nothing on disk (the archive already had it — an up-to-date sync) is no
    row: a "success" without a file inflated the stats and made "already
    downloaded" report the file as moved.
    """
    rows = []
    for part in (info or {}).get("requested_downloads") or []:
        fp = part.get("filepath") or part.get("_filename") if isinstance(part, dict) else None
        if not fp or not Path(fp).is_file():
            continue
        if saved["thumbnail"]:
            _save_thumbnail_sidecar(fp, saved["thumbnail"])
        section = part.get("section_title")
        rows.append({
            **base,
            # yt-dlp found the file already there: it sets __real_download on
            # every path that downloads, and leaves it unset or False otherwise
            "_found_there": not part.get("__real_download"),
            "title": f"{saved['title']} — {section}" if section else saved["title"],
            "video_id": (info or {}).get("id"),
            "uploader": saved["uploader"],
            "duration_seconds": _part_length(part, (info or {}).get("duration") or saved["duration"]),
            "file_size_bytes": Path(fp).stat().st_size,
            "container": _file_ext(fp, wanted_ext), "file_path": fp,
            "thumbnail_url": saved["thumbnail"], "status": "success",
            "download_speed_avg_bps": avg_speed, "elapsed_seconds": elapsed,
        })
    return rows


def _download_video(
    url: str,
    output_dir: str,
    opts: dict,
    progress_cb: Callable,
    library_id: str | None,
    cancel_event: threading.Event | None,
    pause_event: threading.Event | None,
) -> str:
    owns_pause = pause_event is None
    if cancel_event is None:
        cancel_event = threading.Event()
    if pause_event is None:
        pause_event = _pause_event
    if owns_pause:
        # A pause left set by a previous download must never carry into this one
        pause_event.clear()
    t_start = time.monotonic()
    speed_tracker: dict = {"samples": [], "t0": t_start, "item_t0": t_start,
                           "item_sample_start": 0, "items": {}}

    def _record(meta: dict) -> None:
        if not opts.get("write_metadata", True):
            return
        try:
            analytics.record_download(meta)
        except Exception as rec_exc:
            log.warning(f"history record failed: {rec_exc}")

    progress_cb({"status": "starting", "url": url, "library_id": library_id})

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    mode = _opt_str(opts, "mode", "video").lower()
    quality = _opt_str(opts, "quality", "best")
    ffmpeg = find_ffmpeg()
    want_audio = mode == "audio" or (mode == "library" and bool(opts.get("sync_audio", False)))
    media_kind = "audio" if want_audio else "video"
    wanted_ext = (_opt_str(opts, "audio_format", "mp3") if want_audio
                  else _opt_str(opts, "container", "mp4")).lower()
    embed_thumb = bool(ffmpeg and opts.get("embed_thumbnail"))
    normalize_audio = bool(ffmpeg and want_audio and opts.get("normalize_audio"))
    # Written by the metadata step: nothing to add to without it
    tag_music = bool(ffmpeg and want_audio and opts.get("music_tags") and opts.get("embed_metadata"))
    ydl_opts, warning = _build_ydl_opts(
        url, out_dir, opts, ffmpeg=ffmpeg, want_audio=want_audio, embed_thumb=embed_thumb,
        warn=lambda code, message: progress_cb({"status": "warning", "code": code,
                                                "message": message, "library_id": library_id}))
    ydl_opts["progress_hooks"] = [_make_progress_hook(
        progress_cb, library_id, speed_tracker, cancel_event, pause_event,
        save_sidecar=not embed_thumb, rate_limit=ydl_opts.get("ratelimit"))]
    names = OutputNames(cancel_event.is_set)
    ydl_opts["post_hooks"] = [_make_saved_hook(progress_cb, library_id, names)]
    wait = partial(_retry_wait, cancel_event)
    ydl_opts["retry_sleep_functions"] = {"http": wait, "fragment": wait}
    logger: _GeoBlockLogger | None = None
    if ydl_opts.get("ignoreerrors"):
        # With ignoreerrors yt-dlp only logs failures; the logger turns them
        # into item_failed events and keeps the last message for reporting.
        logger = _GeoBlockLogger(progress_cb, library_id, speed_tracker)
        ydl_opts["logger"] = logger

    base = {"url": url, "platform": _detect_platform(url), "format": media_kind, "quality": quality}
    recorded: set[str] = set()   # files whose history row is already written

    def _record_item(entry: dict) -> None:
        """A playlist item's row as soon as its file is saved: a run that stops
        halfway (CANCEL, a crash, a power cut) keeps the rows of the files it
        finished. A single video's rows come when it ends, as before."""
        if entry.get("playlist_index") is None:
            return
        samples = speed_tracker["samples"]
        row = _entry_record(entry, base, speed_tracker.get("items", {}), wanted_ext,
                            int(sum(samples) / len(samples)) if samples else None,
                            int(time.monotonic() - t_start))
        if not row:
            return
        recorded.add(row["file_path"])
        if row.pop("_found_there", False) and analytics.is_recorded(row["file_path"]):
            return   # an earlier download's file, already in the history
        _record(row)
        names.release()   # another job may want this very video: it needn't wait for the whole list

    saved = _saved_file(None)
    current_item: dict = {}
    try:
        # yt-dlp's ffmpeg (a clip, a merge, a conversion) stops on CANCEL too
        with ffmpeg_watch.watching(cancel_event, _make_ffmpeg_progress(
                progress_cb, library_id, speed_tracker, current_item), pause_event):
            run = partial(_run_ydl, url, ydl_opts, out_dir=out_dir, normalize_audio=normalize_audio,
                          embed_thumb=embed_thumb, speed_tracker=speed_tracker, logger=logger,
                          unique_name=partial(_UniqueNamePP, names=names, cancelled=cancel_event.is_set,
                                              clip=_clip_mark(opts) if _opt_str(opts, "file_name") else "",
                                              beside=bool(opts.get("fetch_again"))),
                          tag_music=tag_music, save_lyrics=bool(want_audio and opts.get("lyrics")),
                          record_item=_record_item, current_item=current_item,
                          own_since=own_files_since(opts))
            # ANALYZE already extracted this video: no second extraction (#179).
            # Not with ignoreerrors (a vault folder's archive run): the logger
            # would report a first try's stale link as a failed item
            reused = (None if _is_playlist_like(opts, url) or ydl_opts.get("ignoreerrors")
                      else analysed.take(url, ydl_opts))
            try:
                info = run(analysed_info=reused)
            except Exception as exc:
                if (reused is None or cancel_event.is_set() or speed_tracker.get("finished")
                        or isinstance(exc, yt_dlp.utils.DownloadCancelled)):
                    raise
                # Its links went stale (a site whose links last minutes) or it
                # didn't suit this download: as it always was, from the URL
                log.info(f"the analysed video didn't download ({errors.printable(str(exc))}); "
                         f"extracting it again")
                analysed.forget(url, ydl_opts)
                info = run()
        if speed_tracker.get("stop") and not cancel_event.is_set():
            # The drive filled at the last item to download: no next item raised it
            raise _RunStopped(speed_tracker["stop"])
        if not cancel_event.is_set() and not out_dir.is_dir():
            raise _RunStopped(FOLDER_GONE)      # it went away at the last item
        saved = _saved_file(info)
        if "download_ranges" in ydl_opts and saved["made"] and saved["path"] and Path(saved["path"]).is_file() \
                and saved["size"] < EMPTY_CLIP_MAX_BYTES:
            # Only a container header: the clip starts after the video ends (a
            # site that doesn't give the length, so _within_video couldn't tell)
            Path(saved["path"]).unlink(missing_ok=True)
            raise yt_dlp.utils.DownloadError(
                "The clip came out empty: does it start after the end of the video?")
        if cancel_event.is_set():
            names.drop_unfinished(_is_playlist_like(opts, url), _in_history)
            progress_cb({"status": "cancelled"})
            _record({**base, "title": saved["title"], "uploader": saved["uploader"],
                     "duration_seconds": saved["duration"], "status": "cancelled",
                     "elapsed_seconds": int(time.monotonic() - t_start)})
            return "cancelled"
        progress_cb({
            "status": "complete",
            "title": saved["title"] or url,
            "file_path": saved["path"],
            "file_size": saved["size"],
            "library_id": library_id,
            "warning": warning,
        })
        for row in _history_rows(info, base, saved, wanted_ext, speed_tracker,
                                 int(time.monotonic() - t_start)):
            if row["file_path"] in recorded:
                continue   # written as the item finished
            if row.pop("_found_there", False) and analytics.is_recorded(row["file_path"]):
                continue   # an earlier download's file, already in the history: not a new download
            _record(row)
        return "success"

    except _RunStopped as exc:
        # Stopped at the next item after one filled the drive (the run's error is that
        # item's, already an item_failed) or its folder went away: the items left aren't tried
        msg = errors.printable(str(exc.msg or exc))
        log.info(f"stopped before the next item: {msg}")
        progress_cb({"status": "error", "message": msg, "url": url, "library_id": library_id})
        _record({**base, "title": saved["title"], "status": "error", "error_message": msg,
                 "elapsed_seconds": int(time.monotonic() - t_start)})
        return "error"
    except yt_dlp.utils.DownloadCancelled:
        names.drop_unfinished(_is_playlist_like(opts, url), _in_history)
        progress_cb({"status": "cancelled"})
        _record({**base, "title": saved["title"], "status": "cancelled",
                 "elapsed_seconds": int(time.monotonic() - t_start)})
        return "cancelled"
    except Exception as exc:
        msg = errors.printable(str(exc))
        event = {"status": "error", "message": msg, "url": url, "library_id": library_id}
        if not ffmpeg and not want_audio:
            # Without ffmpeg the usual cause is the missing merge step, not the site
            msg = f"{msg} — {NO_FFMPEG_ERROR_HINT}"
            event.update(message=msg, code="ffmpeg_missing")
        # url included so the frontend can offer a one-click retry
        progress_cb(event)
        _record({**base, "title": saved["title"], "uploader": saved["uploader"],
                 "status": "error", "error_message": msg,
                 "elapsed_seconds": int(time.monotonic() - t_start)})
        return "error"
    finally:
        names.release()   # after the history rows: who waited for the file sees whose it is
        if owns_pause:
            # Never leak pause state into the next download
            pause_event.clear()
        if logger is not None:
            _forget_streams()


def _forget_streams() -> None:
    """yt-dlp remembers every stream it printed to in an unbounded cache
    (`supports_terminal_sequences`, functools.cache), and with a `logger` the
    logger is that stream (minicurses.MultilineLogger): each playlist's or sync's
    logger, and through it its job, stayed alive for as long as the app ran."""
    clear = getattr(getattr(yt_dlp.utils, "supports_terminal_sequences", None), "cache_clear", None)
    if clear is not None:
        clear()   # stdout and stderr are asked again next time: an isatty() each


def _apply_network_opts(ydl_opts: dict, opts: dict) -> None:
    """Proxy and IP family — applied to analyze, playlist listing and
    downloads alike, so a proxy isn't bypassed just for the first request.
    Also the JavaScript engines YouTube's player challenges need (js_runtime)."""
    ydl_opts.setdefault("js_runtimes", js_runtime.ytdlp_opts())
    proxy = str(opts.get("proxy") or "").strip()
    if proxy:
        ydl_opts["proxy"] = proxy
    if opts.get("force_ipv4"):
        # A broken IPv6 route makes every request hang for minutes before
        # falling back; binding to 0.0.0.0 is yt-dlp's --force-ipv4
        ydl_opts["source_address"] = "0.0.0.0"
    ydl_opts.setdefault("socket_timeout", SOCKET_TIMEOUT_SECS)


def _apply_cookie_opts(ydl_opts: dict, cookie_opts: dict) -> None:
    browser = _opt_str(cookie_opts, "cookies_browser")
    profile = _opt_str(cookie_opts, "cookies_browser_profile") or None
    cookie_file = _opt_str(cookie_opts, "cookies_file")
    if browser and browser.lower() != "none":
        ydl_opts["cookiesfrombrowser"] = (browser.lower(), profile, None, None)
    elif cookie_file:
        ydl_opts["cookiefile"] = cookie_file


class _CollectingLogger:
    """yt-dlp logger that keeps every message (cookie loading reports what
    it could not decrypt only as a log line)."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def debug(self, msg: str) -> None:
        self.lines.append(msg)

    info = warning = error = debug


def test_cookies(cookie_opts: dict) -> dict:
    """Load the configured cookies the way a download would, and say what came of it.

    {"ok": True, "count", "youtube", "youtube_signed_in", "undecryptable"} or
    {"ok": False, "error"}.
    """
    ydl_opts: dict = {"quiet": True, "no_warnings": False}
    _apply_cookie_opts(ydl_opts, cookie_opts)
    if "cookiesfrombrowser" not in ydl_opts and "cookiefile" not in ydl_opts:
        return {"ok": False, "error": "No cookie source set: pick a browser or a cookies.txt file."}
    if "cookiefile" in ydl_opts and not Path(ydl_opts["cookiefile"]).is_file():
        return {"ok": False, "error": f"Cookie file not found: {ydl_opts['cookiefile']}"}
    logger = _CollectingLogger()
    ydl_opts["logger"] = logger
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            cookies = list(ydl.cookiejar)
    except Exception as exc:
        # CookieLoadError says only "failed to load cookies"; the cause is chained
        causes = [str(exc)]
        cause = exc.__cause__ or exc.__context__
        while cause is not None and len(causes) < 4:
            causes.append(str(cause))
            cause = cause.__cause__ or cause.__context__
        return {"ok": False, "error": errors.tidy(causes)}
    undecryptable = 0
    for line in logger.lines:
        m = re.search(r"(\d+) could not be decrypted", line)
        if m:
            undecryptable = int(m.group(1))
    youtube = [c for c in cookies if c.domain.endswith("youtube.com")]
    return {
        "ok": True,
        "count": len(cookies),
        "youtube": len(youtube),
        # YouTube sets these only for a signed-in session
        "youtube_signed_in": any(c.name in ("SID", "__Secure-3PSID", "LOGIN_INFO") for c in youtube),
        "undecryptable": undecryptable,
    }


# What a filename template is previewed with in Config
_SAMPLE_VIDEO = {
    "id": "dQw4w9WgXcQ", "title": "Never Gonna Give You Up (Official Video)", "ext": "mp4",
    "uploader": "Rick Astley", "channel": "Rick Astley", "upload_date": "20091025",
    "duration": 213, "height": 1080, "resolution": "1920x1080", "extractor": "youtube",
    "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "playlist": "80s Mix", "playlist_title": "80s Mix", "playlist_index": 3, "playlist_count": 25,
}


def preview_filename(template: str) -> dict:
    """{"ok": True, "example"} with a sample video's filename, or {"ok": False, "error"}.

    Catches the templates that break downloads or lose files: syntax errors,
    no %(ext)s (the file gets no extension and the vault never lists it) and
    absolute paths (they ignore the download folder).
    """
    template = (template or "").strip()
    if not template:
        return {"ok": True, "example": _preview(_DEFAULT_TEMPLATE)}
    error = yt_dlp.YoutubeDL.validate_outtmpl(template)
    if error:
        return {"ok": False, "error": f"Invalid template: {error}"}
    if "%(ext)s" not in template:
        return {"ok": False, "error": "The template must end with .%(ext)s, or files get no extension."}
    if Path(template).is_absolute() or template.startswith(("/", "\\")):
        return {"ok": False, "error": "Use a path relative to the download folder."}
    try:
        return {"ok": True, "example": _preview(template)}
    except Exception as exc:
        return {"ok": False, "error": f"Invalid template: {exc}"}


def _preview(template: str) -> str:
    with yt_dlp.YoutubeDL({"outtmpl": template, "windows_filenames": True, "quiet": True}) as ydl:
        return ydl.prepare_filename(dict(_SAMPLE_VIDEO))


class AnalysisStoppedError(Exception):
    """The page stopped this analysis (/api/analyze/cancel)."""


class Analyses:
    """The analyses the page can stop: /api/info, /api/playlist-items, /api/search (#147).

    The page names each analysis (`analysis_id`); STOP, an edited link and a newer
    analysis send /api/analyze/cancel with that name. Without it the page only
    ignored the answer while yt-dlp went on reading the link for nobody (a long
    playlist: one request per page of items). A cancel that arrives before its
    analysis (both in flight) is remembered, so that analysis stops at once.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: dict[str, list[threading.Event]] = {}
        self._cancelled: deque[str] = deque(maxlen=ANALYSIS_CANCELLED_KEEP)

    @staticmethod
    def valid(analysis_id: Any) -> bool:
        return isinstance(analysis_id, str) and 0 < len(analysis_id) <= ANALYSIS_ID_MAX_LEN

    @contextmanager
    def run(self, analysis_id: Any):
        """The stop event of one analysis (None: it has no name, nothing can stop it)."""
        if not self.valid(analysis_id):
            yield None
            return
        stop = threading.Event()
        with self._lock:
            if analysis_id in self._cancelled:
                stop.set()
            self._running.setdefault(analysis_id, []).append(stop)
        try:
            yield stop
        finally:
            with self._lock:
                events = self._running.get(analysis_id, [])
                if stop in events:
                    events.remove(stop)
                if not events:
                    self._running.pop(analysis_id, None)

    def cancel(self, analysis_id: str) -> None:
        with self._lock:
            if analysis_id not in self._cancelled:
                self._cancelled.append(analysis_id)
            for stop in self._running.get(analysis_id, []):
                stop.set()


analyses = Analyses()


def _stoppable(ydl: yt_dlp.YoutubeDL, stop: threading.Event | None) -> None:
    """Makes `ydl` give up at its next request once `stop` is set.

    Every request an extractor makes goes through YoutubeDL.urlopen; yt-dlp lets
    DownloadCancelled through its extraction error handling, so the analysis ends
    there (the request already on its way finishes first).
    """
    if stop is None:
        return
    urlopen = ydl.urlopen

    def checked(req):
        if stop.is_set():
            raise yt_dlp.utils.DownloadCancelled("analysis stopped")
        return urlopen(req)

    ydl.urlopen = checked


def _extract(ydl: yt_dlp.YoutubeDL, url: str, stop: threading.Event | None,
             keep: bool = False) -> dict | None:
    """ydl.extract_info(url) without downloading, stopped by `stop` (AnalysisStoppedError).

    keep: a single video's extraction is also kept for its DOWNLOAD (`analysed`).
    """
    if stop is not None and stop.is_set():
        raise AnalysisStoppedError()
    _stoppable(ydl, stop)
    try:
        if keep:
            info = ydl.extract_info(url, download=False, process=False)
            if info is not None:
                analysed.put(url, ydl.params, info, ydl.cookiejar)
                info = ydl.process_ie_result(info, download=False)
        else:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadCancelled:
        if stop is not None and stop.is_set():
            raise AnalysisStoppedError() from None
        raise
    if stop is not None and stop.is_set():
        raise AnalysisStoppedError()
    return info


def _request_key(params: dict) -> str:
    """The yt-dlp options an extraction depends on (cookies, network, JS
    runtimes), as one string: an analysis is reused only by a download that
    asks with the same ones. A cookie file counts with its size and time."""
    key = {k: params.get(k) for k in ("cookiesfrombrowser", "cookiefile", "proxy",
                                      "source_address", "socket_timeout", "js_runtimes")}
    if params.get("cookiefile"):
        try:
            st = os.stat(params["cookiefile"])
            key["cookiefile_stat"] = (st.st_size, st.st_mtime_ns)
        except OSError:
            key["cookiefile_stat"] = None
    return json.dumps(key, sort_keys=True, default=str)


def _reusable(info: dict) -> bool:
    """A single video with its formats, not live (a live stream's links and
    fragments change as it goes; a playlist's items are extracted one by one)."""
    return (isinstance(info, dict) and info.get("_type", "video") == "video"
            and bool(info.get("formats") or info.get("url"))
            and not info.get("is_live")
            and info.get("live_status") not in ("is_live", "is_upcoming", "post_live"))


class Analysed:
    """What ANALYZE extracted, for that video's DOWNLOAD to start from (#179).

    DOWNLOAD used to extract the video a second time: the same requests, and on
    YouTube the player's JavaScript challenge solved again, seconds before the
    first byte. A video's extraction (before format selection, which is the
    download's own) is kept for ANALYSIS_REUSE_SECS, keyed by its URL and the
    request options (_request_key), with the cookies the site set while it was
    read. Each download gets its own copy. A download that fails with it before
    any file finished extracts again from the URL (_download_video), and that
    entry is forgotten.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: OrderedDict[tuple[str, str], tuple[float, dict, list]] = OrderedDict()

    def put(self, url: str, params: dict, info: dict, cookiejar: Any = None) -> None:
        if not _reusable(info):
            return
        try:
            kept = copy.deepcopy(info)
            cookies = list(cookiejar or [])
        except Exception as exc:   # something in it can't be copied: extract again then
            log.debug(f"analysis not kept for reuse: {exc}")
            return
        with self._lock:
            key = (url, _request_key(params))
            self._items.pop(key, None)
            self._items[key] = (time.monotonic(), kept, cookies)
            while len(self._items) > ANALYSIS_REUSE_KEEP:
                self._items.popitem(last=False)

    def take(self, url: str, params: dict) -> tuple[dict, list] | None:
        """(a copy of the analysed info, its cookies), or None."""
        key = (url, _request_key(params))
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            if time.monotonic() - item[0] > ANALYSIS_REUSE_SECS:
                del self._items[key]
                return None
            info, cookies = item[1], item[2]
            try:
                return copy.deepcopy(info), list(cookies)
            except Exception:
                del self._items[key]
                return None

    def forget(self, url: str, params: dict) -> None:
        with self._lock:
            self._items.pop((url, _request_key(params)), None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


analysed = Analysed()


def _download_analysed(ydl: yt_dlp.YoutubeDL, info: dict, cookies: list) -> dict | None:
    """Download from an analysed (not yet processed) info: what
    ydl.extract_info(url, download=True) does once the extractor has answered."""
    for cookie in cookies:
        ydl.cookiejar.set_cookie(cookie)
    try:
        return ydl.process_ie_result(info, download=True)
    except (yt_dlp.utils.DownloadCancelled, yt_dlp.utils.DownloadError):
        raise
    except yt_dlp.utils.ExtractorError as exc:
        # As extract_info reports it (a format that isn't there, a geo block)
        ydl.report_error(str(exc), exc.format_traceback())
        raise


def get_video_info(url: str, cookie_opts: dict | None = None, filename_template: str = "",
                   stop: threading.Event | None = None) -> dict:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "noplaylist": False,
    }
    if cookie_opts:
        _apply_cookie_opts(ydl_opts, cookie_opts)
        _apply_network_opts(ydl_opts, cookie_opts)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = _extract(ydl, url, stop, keep=True)
        if not info:
            return {}
        is_playlist = info.get("_type") == "playlist" or "entries" in info
        estimates = None if is_playlist else _size_estimates(ydl, info)
        file_name = None if is_playlist else default_file_name(ydl, info, filename_template)
    playlist_count = 0
    thumbnail = info.get("thumbnail")
    if is_playlist:
        entries = info.get("entries") or []
        playlist_count = len(entries)
        # For playlists, yt-dlp may not return a playlist-level thumbnail; fall back to first entry
        if not thumbnail and entries:
            first = entries[0]
            if first:
                thumbnail = first.get("thumbnail") or ""
    return {
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "thumbnail": thumbnail,
        "duration": info.get("duration"),
        "platform": _detect_platform(url),
        "is_playlist": is_playlist,
        "playlist_count": playlist_count,
        "id": info.get("id"),
        "webpage_url": info.get("webpage_url") or url,
        "size_estimates": estimates,
        "file_name": file_name,
        "chapters": None if is_playlist else _chapter_list(info),
        # The same flat extraction /api/playlist-items does: spares the Feed a second one
        "items": _flat_items(info.get("entries") or []) if is_playlist else None,
    }


def _chapter_list(info: dict) -> list[dict] | None:
    """The video's chapters as [{"index", "title", "start", "end"}], or None."""
    chapters = [c for c in (info.get("chapters") or [])
                if isinstance(c, dict) and c.get("end_time") is not None]
    if not chapters:
        return None
    return [{"index": i, "title": c.get("title") or f"Chapter {i}",
             "start": float(c.get("start_time") or 0), "end": float(c["end_time"])}
            for i, c in enumerate(chapters, 1)]


def _size_estimates(ydl: yt_dlp.YoutubeDL, info: dict) -> dict | None:
    """Expected download size (bytes) per video quality, and of the audio stream.

    Runs yt-dlp's own format selector over the formats, with the same format
    strings a download uses, so the estimate is for what would be fetched.
    Sizes come from the site or from bitrate × duration; None when unknown.
    """
    formats = info.get("formats")
    if not formats:
        return None
    ffmpeg = find_ffmpeg()

    def pick(spec: str) -> dict | None:
        try:
            chosen = ydl._select_formats(formats, ydl.build_format_selector(spec))
        except Exception:
            return None
        return chosen[0] if chosen else None

    def size_of(fmt: dict | None) -> int | None:
        size = fmt and (fmt.get("filesize") or fmt.get("filesize_approx"))
        return int(size) if size else None

    picked = {q: pick(_merged_format(q, "mp4")[0] if ffmpeg else _single_file_format(q)) for q in QUALITY_MAP}
    video = {q: size_of(f) for q, f in picked.items()}
    audio = size_of(pick("bestaudio/best" if ffmpeg else NO_FFMPEG_AUDIO_FORMAT))
    # The height each choice really gets: 1080P on a video whose best is 720p
    # saves 720p, and the Feed says so instead of promising 1080P
    heights = {q: _safe_int(f.get("height")) for q, f in picked.items() if f and _safe_int(f.get("height"))}
    if not any(video.values()) and not audio and not heights:
        return None
    return {"video": video, "audio": audio, "heights": heights}


def get_playlist_items(url: str, cookie_opts: dict | None = None,
                       stop: threading.Event | None = None, positions: str = "") -> list[dict]:
    """The list's items (`positions`: only those, as yt-dlp's playlist_items; their `idx` then counts from 1)."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "noplaylist": False,
    }
    if positions:
        ydl_opts["playlist_items"] = positions
    if cookie_opts:
        _apply_cookie_opts(ydl_opts, cookie_opts)
        _apply_network_opts(ydl_opts, cookie_opts)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = _extract(ydl, url, stop)
    if not info:
        return []
    return _flat_items(info.get("entries") or [])


def find_picked(url: str, picked: list[dict], cookie_opts: dict,
                stop: threading.Event | None = None) -> tuple[str, list[dict]]:
    """Where the items ticked in the Feed are in the list now: (their positions, as yt-dlp's
    playlist_items; the ones that left the list). Between ANALYZE and the download's start (LATER, a
    queue, a restart) a channel gets new videos on top, and the positions of then are other videos'."""
    picked = sorted(picked, key=lambda i: i["idx"])
    before = ",".join(str(i["idx"]) for i in picked)

    def same(item: dict, pick: dict) -> bool:
        return item["url"] == pick["url"] if pick["url"] else item["id"] == pick["id"]

    def by_id(item: dict) -> tuple[str, str]:
        # With the link, without its "?token=…": a page's own videos have ids that are positions ("mix-2")
        return item["id"], str(item["url"]).split("?")[0]

    try:
        there = get_playlist_items(url, cookie_opts, stop, positions=before)
        if len(there) == len(picked) and all(map(same, there, picked)):
            return before, []       # as it was: a long channel isn't read to its end
        now = get_playlist_items(url, cookie_opts, stop)
    except AnalysisStoppedError:
        raise
    except Exception as exc:
        log.warning(f"couldn't look for the ticked items in {url}: {errors.printable(str(exc))}")
        return before, []           # the download reads the list too, and says what is wrong
    at = {i["idx"]: i for i in now}
    links = {i["url"]: i["idx"] for i in reversed(now) if i["url"]}
    ids = {by_id(i): i["idx"] for i in reversed(now) if i["id"]}
    found, gone = set(), []
    for pick in picked:
        idx = pick["idx"]
        if idx not in at or not same(at[idx], pick):
            idx = links.get(pick["url"]) or ids.get(by_id(pick))
        if idx:
            found.add(idx)
        else:
            gone.append(pick)
    return ",".join(map(str, sorted(found))), gone


def search(query: str, cookie_opts: dict | None = None,
           stop: threading.Event | None = None) -> list[dict]:
    """YouTube search: the top SEARCH_RESULTS videos for `query`, as playlist items."""
    query = " ".join(query.split())[:SEARCH_QUERY_MAX_LEN]
    if not query:
        return []
    ydl_opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True}
    if cookie_opts:
        _apply_cookie_opts(ydl_opts, cookie_opts)
        _apply_network_opts(ydl_opts, cookie_opts)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = _extract(ydl, f"ytsearch{SEARCH_RESULTS}:{query}", stop)
    items = _flat_items((info or {}).get("entries") or [])
    for item in items:
        # Flat search results may carry only the id
        if "://" not in item["url"] and item["id"]:
            item["url"] = f"https://www.youtube.com/watch?v={item['id']}"
    return items


def _flat_items(entries: list) -> list[dict]:
    """A flat playlist's entries for the UI. `idx` is the 1-based playlist position
    (unavailable entries keep their slot), as yt-dlp's playlist_items counts."""
    items = []
    for i, e in enumerate(entries):
        if not e:
            continue
        thumbs = e.get("thumbnails") or []
        thumb_url = e.get("thumbnail") or (thumbs[-1].get("url") if thumbs else "")
        items.append({
            "idx": i + 1,
            "id": e.get("id", ""),
            "title": e.get("title") or e.get("url", ""),
            "url": e.get("url") or e.get("webpage_url") or "",
            "thumbnail": thumb_url,
            "duration": e.get("duration"),
            "uploader": e.get("uploader") or e.get("channel", ""),
            "view_count": e.get("view_count"),
        })
    return items

