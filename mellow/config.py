"""Config persistence — load/save ~/.mellow_dlp.json.

Writes are atomic (temp file + os.replace) so a crash mid-write can never
corrupt the config. If the file does exist but fails to parse, it is backed
up to ~/.mellow_dlp.json.corrupt before defaults are returned, so a later
save can't silently wipe the user's vault playlists / watched folders.

Read-modify-write callers should use update_config(), which holds the module
lock across the whole cycle so concurrent updates (queue worker webhooks,
sync-all, UI saves) don't lose each other's changes.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Callable

from .constants import RECENT_OUTPUT_DIRS_KEEP, SPONSORBLOCK_REMOVE_CATEGORIES, UI_THEME_RENAMED
from .datadir import swap_in

log = logging.getLogger(__name__)

CONFIG_PATH = Path.home() / ".mellow_dlp.json"

_lock = threading.RLock()

_DEFAULTS: dict = {
    "output_dir": str(Path.home() / "Downloads" / "MellowDLP"),
    "cookies_browser": "none",
    "cookies_file": "",
    "cookies_browser_profile": "",
    "rate_limit": "",
    "proxy": "",
    "force_ipv4": False,              # work around a broken IPv6 route
    "external_downloader": "",
    "ffmpeg_location": "",            # ffmpeg binary or folder; empty = auto-detect
    "concurrent_fragments": 4,
    "sleep_interval": 0,
    "retries": 3,
    # Playlist / channel / sync downloads only (a pasted single link is always
    # downloaded): YouTube Shorts, and streams that are live or not started yet
    # (those record until the stream ends, holding up the rest of a sync)
    "skip_shorts": False,
    "skip_live": True,
    "write_metadata": True,
    "filename_template": "",
    # Subtitles (when a download asks for them)
    "sub_langs": "en",                # yt-dlp language list: "en,de", "en.*", "all"
    "auto_subs": False,               # fall back to auto-generated captions
    "keep_sub_files": False,          # also keep them as files next to the video
    # What the SponsorBlock option cuts out (constants.SPONSORBLOCK_CATEGORIES)
    "sponsorblock_categories": list(SPONSORBLOCK_REMOVE_CATEGORIES),
    # Download defaults applied when the Feed has no session state yet
    "default_mode": "video",
    "default_quality": "1080p",
    "default_container": "mp4",
    "default_audio_format": "mp3",
    "default_audio_quality": "best",  # best | 320 | 256 | 192 | 128 (kbps)
    "api_port": 0,  # 0 = a free port each start; else this one when free (main.py)
    # Behavior
    "download_workers": 1,            # concurrent downloads (1 = sequential)
    "schedule_start": "02:00",        # when a download queued "for later" starts (HH:MM, local)
    "on_queue_done": "nothing",       # nothing | open_folder — once the queue runs dry
    "keep_awake": True,               # no idle sleep while downloads run or wait (power.py)
    "auto_sync_enabled": False,       # vault auto-sync scheduler master switch
    "auto_sync_default_interval": "daily",
    "auto_sync_time": "03:00",        # "daily" folders sync at this local time (or as soon as the app runs after it)
    # The desktop app (src-tauri/, shell.py): closing the window keeps it in the
    # tray while it has work; starting with the system; notifying from the tray
    "run_in_background": True,
    "start_with_system": False,
    "background_notifications": True,
    "tray_notice_seen": False,        # the first close-to-tray was explained
    "global_shortcut": "Ctrl+Alt+D",  # desktop app: download the copied link from anywhere ("" = off)
    "vault_sync_schedule": {},        # per-folder interval overrides
    "vault_budgets": {},              # per-folder storage caps (bytes)
    "update_check_on_launch": True,   # look for a newer yt-dlp (at start, once a day) and MellowDLP (at start, every 6 h)
    "last_seen_version": "",          # What's new: the notes since this version show once
    "clipboard_watch": True,          # Feed banner when a media URL is copied
    "completion_sound": False,        # chime when a download finishes
    "desktop_notifications": False,   # system notification when unfocused
    "ui_victory_animation": True,     # celebration after a playlist download
    "ui_victory_sync": True,          # ... and after a vault sync
    "ui_theme": "classic",            # Config → APPEARANCE: one of constants.UI_THEMES
    "ui_language": "auto",            # ... and the words: one of constants.UI_LANGUAGES ("auto": the system's)
    "download_presets": [],           # saved option bundles for the Feed
    "recent_output_dirs": [],         # the Feed's SAVE TO history, newest first
}

# Kept by other modules once first used (no default: absent until then), with
# the type each must have. load_config() drops one saved as another type
_KEPT_TYPES: dict[str, type] = {
    "vault_playlists": dict, "vault_sync_formats": dict, "vault_sync_times": dict,
    "vault_names": dict, "watched_folders": list, "vault_hidden": list,
    "stat_overrides": dict, "webhooks": dict,
}
# ... and the lists of folders among them: only text items count
_FOLDER_LISTS = ("watched_folders", "vault_hidden", "recent_output_dirs")
_UNFIT = object()

# Defaults that hold the user's own data rather than a setting: RESET
# DEFAULTS leaves them alone
_USER_DATA_KEYS = frozenset({"vault_sync_schedule", "vault_budgets", "download_presets",
                             "recent_output_dirs", "last_seen_version", "tray_notice_seen"})


def load_config() -> dict:
    """Saved config layered over the defaults.

    Layering means a config written by an older version still yields every
    key a newer version expects, instead of each caller guessing a fallback.
    """
    with _lock:
        cfg = copy.deepcopy(_DEFAULTS)
        if CONFIG_PATH.exists():
            try:
                saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                if not isinstance(saved, dict):
                    raise ValueError("config root is not an object")
                cfg.update(saved)
            except Exception:
                _backup_corrupt()
        _repair_types(cfg)
        # a theme id an older build saved: the theme it became
        theme = cfg.get("ui_theme")
        if isinstance(theme, str) and theme in UI_THEME_RENAMED:
            cfg["ui_theme"] = UI_THEME_RENAMED[theme]
        return cfg


def _fitted(key: str, value: object) -> object:
    """value as the type key's setting has (a whole number written as "4" or
    4.0 is 4), or _UNFIT. Keys the app doesn't know are left as they are."""
    like = _DEFAULTS[key] if key in _DEFAULTS else _KEPT_TYPES[key]() if key in _KEPT_TYPES else value
    if isinstance(like, bool):
        return value if isinstance(value, bool) else _UNFIT
    if isinstance(like, int):
        if isinstance(value, bool):
            return _UNFIT
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                return _UNFIT
        return _UNFIT
    return value if isinstance(value, type(like)) else _UNFIT


def unfit_keys(values: dict) -> list[str]:
    """The keys of values whose type their setting can't take (a folder
    that is a number, a playlist map that is a list)."""
    return sorted(k for k, v in values.items() if _fitted(k, v) is _UNFIT)


def _repair_types(cfg: dict) -> None:
    """A value saved as the wrong type (a hand edit, another program) becomes
    the default: left in, it broke every page that reads it until the file
    was fixed by hand (the Vault, with vault_playlists a list)."""
    for key in list(cfg):
        value = _fitted(key, cfg[key])
        if value is not _UNFIT:
            cfg[key] = [v for v in value if isinstance(v, str)] if key in _FOLDER_LISTS else value
            continue
        log.warning(f"config {key!r} has the wrong type ({type(cfg[key]).__name__}): using the default")
        if key in _DEFAULTS:
            cfg[key] = copy.deepcopy(_DEFAULTS[key])
        else:
            del cfg[key]


def _backup_corrupt() -> None:
    backup = CONFIG_PATH.with_suffix(CONFIG_PATH.suffix + ".corrupt")
    try:
        if not backup.exists():
            backup.write_bytes(CONFIG_PATH.read_bytes())
            log.warning(f"parse failed — backed up to {backup}")
    except OSError:
        pass


def write_atomic(path: Path, data: bytes) -> None:
    """Write a file whole or not at all: a temp file next to it, then swapped in.
    A crash mid-write leaves the old file, never a torn one."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        swap_in(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_config(cfg: dict) -> None:
    with _lock:
        write_atomic(CONFIG_PATH, json.dumps(cfg, indent=2).encode("utf-8"))


def download_root(cfg: dict) -> str:
    """The download folder; an emptied Config field means the default one."""
    return cfg.get("output_dir") or _DEFAULTS["output_dir"]


def request_settings(cfg: dict) -> dict:
    """Cookies and network settings every yt-dlp request needs (analyze,
    playlist listing, mirror preview and downloads alike)."""
    return {
        "cookies_browser": cfg.get("cookies_browser", "none"),
        "cookies_file": cfg.get("cookies_file", ""),
        "cookies_browser_profile": cfg.get("cookies_browser_profile", ""),
        "proxy": cfg.get("proxy", ""),
        "force_ipv4": bool(cfg.get("force_ipv4", False)),
    }


def download_settings(cfg: dict) -> dict:
    """request_settings() plus the Config tuning every download uses.

    The one place these are copied into a job's opts: Feed downloads, vault
    syncs and library syncs each kept their own list, and the sync lists had
    drifted (no external downloader, for one).
    """
    return {
        **request_settings(cfg),
        "rate_limit": cfg.get("rate_limit", ""),
        "external_downloader": cfg.get("external_downloader", ""),
        "concurrent_fragments": cfg.get("concurrent_fragments", 4),
        "sleep_interval": cfg.get("sleep_interval", 0),
        "retries": cfg.get("retries", 3),
        "skip_shorts": bool(cfg.get("skip_shorts", False)),
        "skip_live": bool(cfg.get("skip_live", True)),
        "sub_langs": cfg.get("sub_langs", "en"),
        "auto_subs": bool(cfg.get("auto_subs", False)),
        "keep_sub_files": bool(cfg.get("keep_sub_files", False)),
        "sponsorblock_categories": cfg.get("sponsorblock_categories"),
    }


def reset_settings() -> dict:
    """Put every setting back to its default (per-folder data and playlists stay)."""
    def _reset(cfg: dict) -> None:
        for key, value in _DEFAULTS.items():
            if key not in _USER_DATA_KEYS:
                cfg[key] = copy.deepcopy(value)
    return update_config(_reset)


def remember_output_dir(path: str) -> list[str]:
    """Put a folder a download went to first in the SAVE TO history.

    The same folder written differently (case on Windows, a trailing slash)
    counts once. Returns the new history, newest first.
    """
    path = str(path or "").strip()
    if not path:
        return load_config().get("recent_output_dirs") or []
    key = os.path.normcase(os.path.normpath(path))

    def _remember(cfg: dict) -> None:
        old = [p for p in cfg.get("recent_output_dirs") or [] if isinstance(p, str)]
        rest = [p for p in old if os.path.normcase(os.path.normpath(p)) != key]
        cfg["recent_output_dirs"] = [path, *rest][:RECENT_OUTPUT_DIRS_KEEP]
    return update_config(_remember)["recent_output_dirs"]


def update_config(mutator: Callable[[dict], None]) -> dict:
    """Atomically load, mutate, and save the config. Returns the new config."""
    with _lock:
        cfg = load_config()
        mutator(cfg)
        save_config(cfg)
        return cfg
