"""Shared constants — extension sets, numeric limits, and timing values.

Anything that reads like a tuning knob lives here, not inline at call sites.
"""
from __future__ import annotations

# ── File extensions ───────────────────────────────────────────────────────────
# A yt-dlp part ("Title.f399.mp4") a sync hasn't finished in this long is dropped
STALE_PART_DAYS: int = 7
# What the vault lists, plays and makes thumbnails for: every kind of file yt-dlp saves
# (a site's own .m4v, .mpg or .ogv is kept as it is) and the other formats ffmpeg reads
MEDIA_EXTS: frozenset[str] = frozenset({
    '.mp3', '.mp4', '.mkv', '.webm', '.flac', '.m4a',
    '.wav', '.opus', '.aac', '.ogg', '.avi', '.mov',
    '.mka', '.m4b', '.aiff', '.aif', '.wma',
    '.ts', '.m2ts', '.3gp', '.flv', '.wmv',
    '.m4v', '.mpg', '.mpeg', '.ogv', '.f4v', '.3g2', '.asf', '.divx', '.mk3d',
    '.oga', '.weba', '.ape', '.alac', '.f4a', '.f4b', '.m4r', '.ogx', '.spx', '.vorbis',
})
VIDEO_EXTS: frozenset[str] = frozenset({
    '.mp4', '.mkv', '.webm', '.avi', '.mov', '.ts', '.m2ts', '.3gp', '.flv', '.wmv',
    '.m4v', '.mpg', '.mpeg', '.ogv', '.f4v', '.3g2', '.asf', '.divx', '.mk3d',
})
AUDIO_EXTS: frozenset[str] = MEDIA_EXTS - VIDEO_EXTS
IMAGE_EXTS: frozenset[str] = frozenset({'.jpg', '.jpeg', '.png', '.webp'})
SUBTITLE_EXTS: frozenset[str] = frozenset({'.srt', '.vtt', '.ass', '.lrc'})  # "<stem>.<lang>.srt" sidecars
# What /api/vault/open-file hands the system's default app (#130): the files MellowDLP shows.
# Anything else (an .exe, .bat, .lnk or .desktop file) would be run, not opened
OPENABLE_EXTS: frozenset[str] = MEDIA_EXTS | IMAGE_EXTS | SUBTITLE_EXTS

# Formats an audio download can be converted to (FFmpegExtractAudio codecs)
AUDIO_FORMATS: tuple[str, ...] = ("mp3", "m4a", "aac", "flac", "opus", "wav")
# The nearest of them to a file of another type, for a folder that holds those (vault.infer_folder_format):
# the same codec family, lossless for lossless. The types left out (.wma, .mka) follow Config's default
AUDIO_FORMAT_LIKE: dict[str, str] = {
    "ogg": "opus", "oga": "opus", "ogx": "opus", "spx": "opus", "vorbis": "opus", "weba": "opus",
    "m4b": "m4a", "m4r": "m4a", "f4a": "m4a", "f4b": "m4a",
    "aiff": "flac", "aif": "flac", "alac": "flac", "ape": "flac",
}
# Containers a video download can be merged into
VIDEO_CONTAINERS: tuple[str, ...] = ("mp4", "mkv", "webm")

# Themes the UI can wear (config `ui_theme`, Config → APPEARANCE). "classic" is the look MellowDLP has
# always had; each other id has a gui/themes/<id>.css. The frontend keeps the same list (THEMES in
# gui/lib/constants.js, and index.html's early script): tests/test_themes.py fails when they disagree
# "classic-light" is Classic in light colours (one card with a Dark / Light switch in Config).
UI_THEMES: tuple[str, ...] = ("classic", "classic-light", "archive", "tactical", "studio")
# Ids a saved config may still hold, and the theme each became (config.load_config, index.html's early
# script): "whitetech" (picked in a build of the theme foundation) is Classic Light now
UI_THEME_RENAMED: dict[str, str] = {"whitetech": "classic-light"}
# Languages of the UI (config `ui_language`, Config → APPEARANCE): "auto" is the system's, else one of
# LANGUAGES in gui/lib/i18n.js, each a gui/i18n/<id>.json (tests/test_i18n.py checks they agree)
UI_LANGUAGES: tuple[str, ...] = ("auto", "en", "fr")
# Each theme's --bg (gui/index.html for Classic, gui/themes/<id>.css; tests/test_shell_channel.py
# checks them, and the desktop app's src-tauri/src/theme.rs): what /launch paints before the page
UI_THEME_BACKGROUNDS: dict[str, str] = {
    "classic": "#07090F", "classic-light": "#ECEEF1", "archive": "#F6F8FB", "tactical": "#0D0E10",
    "studio": "#F4F4F1",
}

# MIME types for streaming/preview
MEDIA_MIME: dict[str, str] = {
    '.mp4': 'video/mp4', '.webm': 'video/webm', '.mkv': 'video/x-matroska',
    '.avi': 'video/x-msvideo', '.mov': 'video/quicktime',
    '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac',
    '.flac': 'audio/flac', '.wav': 'audio/wav', '.opus': 'audio/opus',
    '.ogg': 'audio/ogg', '.mka': 'audio/x-matroska', '.m4b': 'audio/mp4', '.aiff': 'audio/aiff',
    '.aif': 'audio/aiff', '.wma': 'audio/x-ms-wma', '.ts': 'video/mp2t', '.m2ts': 'video/mp2t',
    '.3gp': 'video/3gpp', '.flv': 'video/x-flv', '.wmv': 'video/x-ms-wmv',
    '.m4v': 'video/mp4', '.f4v': 'video/mp4', '.mpg': 'video/mpeg', '.mpeg': 'video/mpeg', '.ogv': 'video/ogg',
    '.3g2': 'video/3gpp2', '.asf': 'video/x-ms-asf', '.divx': 'video/x-msvideo', '.mk3d': 'video/x-matroska',
    '.oga': 'audio/ogg', '.ogx': 'audio/ogg', '.spx': 'audio/ogg', '.vorbis': 'audio/ogg', '.weba': 'audio/webm',
    '.f4a': 'audio/mp4', '.f4b': 'audio/mp4', '.m4r': 'audio/mp4', '.alac': 'audio/mp4', '.ape': 'audio/x-ape',
}

# ── Thumbnails ────────────────────────────────────────────────────────────────
THUMB_CACHE_SECS: int = 86400        # browser cache lifetime for /api/vault/thumb (then revalidated: ETag)
THUMB_PREVIEW_LIMIT: int = 4         # max mosaic thumbnails per folder card
FILE_THUMBS_LIMIT: int = 100         # max paths per /api/vault/file-thumbs request
THUMB_FETCH_TIMEOUT_SECS: int = 15   # sidecar download timeout
THUMB_FFMPEG_TIMEOUT_SECS: int = 20  # on-demand frame extraction timeout
THUMB_FFMPEG_SEEK_SECS: int = 30     # frame position for generated thumbnails
THUMB_FFMPEG_WIDTH: int = 480        # generated thumbnail width
THUMB_COVER_RAW_MAX_BYTES: int = 200_000   # a bigger embedded cover is scaled down (when ffmpeg is there)
THUMB_DISK_CACHE_MAX_BYTES: int = 256 * 1024 * 1024  # the per-user thumbnail cache (datadir.cache_dir)
THUMB_DISK_CACHE_PRUNE_EVERY: int = 50     # check the cache's size every this many new thumbnails
THUMB_PREVIEW_PROBE_MAX: int = 12    # files without a sidecar a folder card looks into for a cover
THUMB_SMALL_MIN_BYTES: int = 60_000  # a bigger picture (a download's 1280 px sidecar) is served as a THUMB_FFMPEG_WIDTH copy
THUMB_WORKERS: int = 3               # background makers of frames, covers and small copies (ffmpeg)
THUMB_QUEUE_MAX: int = 300           # waiting jobs kept; the oldest (scrolled past) go first

# ── Job queue ─────────────────────────────────────────────────────────────────
MAX_DOWNLOAD_WORKERS: int = 3        # hard ceiling for concurrent downloads
DEFAULT_DOWNLOAD_WORKERS: int = 1    # config default (sequential, original behavior)
DEFAULT_SCHEDULE_START: str = "02:00"  # queued-for-later downloads start at (local time)
WORKER_POLL_SECS: float = 5.0       # idle download workers re-check the queue this often
JOB_HISTORY_KEEP: int = 20           # finished jobs retained in /api/queue/status
OUTCOMES_DONE_KEEP: int = 200         # finished / failed items a reopened window gets back; the page keeps as
OUTCOMES_FAILED_KEEP: int = 100       # many (COMPLETED_ITEMS_KEEP / FAILED_ITEMS_KEEP in gui/lib/constants.js)
SYNC_REPORT_ITEMS_KEEP: int = 200    # titles/failures listed per sync report
SYNC_REPORTS_KEEP: int = 10          # past sync reports kept per folder
# A sync's plan lists every item to download, but at most this many of the
# ones the folder already has (the count is always exact)
SYNC_PLAN_HAVE_LIST_MAX: int = 500
# The items of a Feed playlist kept with its job (jobs.py) for a window opened later: saved with
# the queue each time one is done. A longer list loses its end there, never its count
PLAYLIST_ITEMS_KEEP: int = 2000
SSE_QUEUE_MAXSIZE: int = 500         # per-subscriber event buffer
SSE_PING_INTERVAL_SECS: int = 25     # keepalive ping cadence

# ── Sign-in (session.py) ──────────────────────────────────────────────────────
LAUNCH_TOKEN_TTL_SECS: int = 60            # a window opens its launch page well within this
LAUNCH_TOKEN_TTL_NO_WINDOW_SECS: int = 600  # --no-window prints a link for you to open
LAUNCH_PAGE_KEEP_SECS: int = 600           # launch pages older than this are removed
SESSIONS_KEEP: int = 50                    # signed-in windows remembered (oldest dropped)
API_KEYS_MAX: int = 20                     # API keys one install may hold
API_KEY_LAST_USED_EVERY_SECS: int = 60     # a key's "last used" is saved at most this often
API_URL_MAX_CHARS: int = 2048              # the longest link /api/v1/downloads takes
API_PORT_MIN: int = 1024                   # Config's fixed port: an unprivileged one

# ── Scheduler (vault auto-sync) ───────────────────────────────────────────────
SCHEDULER_TICK_SECS: int = 300       # how often the auto-sync loop wakes up
SYNC_INTERVALS: dict[str, int] = {   # interval key → seconds
    "6h": 6 * 3600,
    "daily": 24 * 3600,
    "weekly": 7 * 24 * 3600,
}
SYNC_RETRY_BACKOFF_SECS: int = 3600  # first wait before auto-sync retries a failed folder (doubles each time)
SYNC_RETRY_BACKOFF_MAX_SECS: int = 24 * 3600   # ...up to this
DEFAULT_AUTO_SYNC_TIME: str = "03:00"  # "daily" folders sync at this local time (config auto_sync_time)
# A folder synced this shortly before its daily time (by hand) skips that day's run
SYNC_DAILY_MIN_GAP_SECS: int = 6 * 3600
# The loop sleeps in steps this long, against the wall clock: a computer that
# slept through the daily time notices it this soon after waking (time.sleep's
# clock stops while the computer sleeps, so one long sleep ran on after the wake)
SCHEDULER_WAKE_CHECK_SECS: int = 60
# A step that took this much longer (or shorter) on the wall clock than it slept:
# the computer was asleep, or the clock was changed
SCHEDULER_CLOCK_JUMP_SECS: int = 90
# After a wake, wait this long before syncing: the network comes back a few
# seconds after the computer does, and a sync tried at once failed and waited an hour
SCHEDULER_WAKE_GRACE_SECS: int = 60
# A last sync stamped further ahead than any time zone could put it (UTC-12 to
# UTC+14) was made with a wrong clock: once corrected, the folder would wait for
# that date. Such a stamp counts as never synced
SYNC_STAMP_FUTURE_SLACK_SECS: int = 26 * 3600

# ── Desktop shell (shell.py, src-tauri/) ──────────────────────────────────────
SHELL_STATE_MIN_INTERVAL_SECS: float = 0.25   # the tray and taskbar get a new state at most this often
SHELL_STATE_REFRESH_SECS: int = 30            # ...and this often anyway (a scheduled time comes)
SHELL_TITLE_MAX_CHARS: int = 80              # a title in the tray's tooltip or a notification
SHELL_NOTIFY_BODY_MAX_CHARS: int = 300       # a notification's text

# ── History / API limits ──────────────────────────────────────────────────────
HISTORY_MAX_LIMIT: int = 500
HISTORY_DEFAULT_LIMIT: int = 50
HISTORY_MAX_AGE_DAYS: int = 36500     # DELETE /api/history older_than_days: at most (a datetime stays in range)
# /api/stats is asked every 3 s while downloading: its answer is kept until the
# history, library or sync log changes, and at most this long (a 30-day range
# moves with the clock)
STATS_CACHE_SECS: float = 60
PAUSE_POLL_SECS: float = 0.2         # progress-hook pause loop cadence
# A download's `downloading` events to the page, at most one per this many seconds
# (plus each file's first and last): yt-dlp calls the progress hook for every
# block, 350 times a second on a fast DASH download, far more than a page can show
PROGRESS_EVENT_MIN_SECS: float = 0.25
# A clip smaller than this holds no media, only a container's header (262 bytes
# for an mp4 cut after the video's end)
EMPTY_CLIP_MAX_BYTES: int = 1024
# The ffmpeg (and aria2c…) processes yt-dlp runs for a download (ffmpeg_watch.py):
# how often a cancel is looked for, and a clip's progress reported
FFMPEG_WATCH_POLL_SECS: float = 0.25
# A clip or chapter shorter than asked by more than this (seconds, or this share of
# its length if more) didn't come out whole (downloader._ClipLengthPP)
CLIP_SHORT_TOLERANCE_SECS: float = 2.0
CLIP_SHORT_TOLERANCE_FRAC: float = 0.05
# Before a download asks again for what it didn't get, it waits this long, twice as long each
# time up to the most: Config's 3 retries outlast a connection gone for about 14 seconds
RETRY_WAIT_SECS: float = 2.0
RETRY_WAIT_MAX_SECS: float = 30.0
# Rate Limit is the whole app's: all downloads together may run this far
# ahead of it (in seconds of the limit) before their threads wait
RATE_LIMIT_BURST_SECS: float = 0.5

# ── SponsorBlock ──────────────────────────────────────────────────────────────
MAX_CHOSEN_CHAPTERS: int = 200       # chapters one download may pick
SEARCH_RESULTS: int = 15             # videos a Feed search lists
RECENT_OUTPUT_DIRS_KEEP: int = 10    # folders the Feed's SAVE TO remembers (↑/↓)
SEARCH_QUERY_MAX_LEN: int = 200
# STOP on an analysis (/api/analyze/cancel): the page names each analysis with
# at most this many characters, and a cancel that arrives before its analysis is
# remembered among the last ANALYSIS_CANCELLED_KEEP
ANALYSIS_ID_MAX_LEN: int = 64
ANALYSIS_CANCELLED_KEEP: int = 64
# DOWNLOAD starts from what ANALYZE extracted (downloader.analysed) when it comes
# within this many seconds, with the same cookie and network settings: the
# second extraction took seconds on YouTube (the player's JavaScript challenge)
ANALYSIS_REUSE_SECS: int = 600
ANALYSIS_REUSE_KEEP: int = 4         # analysed videos kept for that (a YouTube one: ~1 MB)
# Segment types the "SponsorBlock" option can cut out of a download, picked in Config
# (sponsorblock_categories; https://wiki.sponsor.ajay.app/w/Types), and those it cuts
# until somebody picks. SPONSORBLOCK_CATEGORIES in gui/lib/constants.js mirrors the list
SPONSORBLOCK_CATEGORIES: tuple[str, ...] = (
    "sponsor", "selfpromo", "interaction", "intro", "outro", "preview", "hook", "filler", "music_offtopic")
SPONSORBLOCK_REMOVE_CATEGORIES: tuple[str, ...] = ("sponsor", "intro", "outro", "selfpromo")

# ── Lyrics (lyrics.py) ────────────────────────────────────────────────────────
LYRICS_API: str = "https://lrclib.net/api/get"
LYRICS_TIMEOUT_SECS: int = 10
LYRICS_MAX_BYTES: int = 1024 * 1024
LYRICS_LENGTH_TOLERANCE_SECS: float = 3.0   # how far a song's length may be from its lyrics'
LYRICS_GAP_SECS: float = 4.0                # singing stops this long: an empty line clears the last one
# LRCLIB failing this often in a row isn't asked again for a while (a big sync
# would wait for the timeout at every song)
LYRICS_PAUSE_AFTER_FAILURES: int = 3
LYRICS_PAUSE_SECS: int = 600
LENGTH_CHECK_BUDGET_SECS: float = 3.0       # one /api/vault/short-files call; the page asks again until done
LENGTH_CHECK_WORKERS: int = 4               # ffprobes at once
LENGTH_SCAN_TIMEOUT_SECS: int = 120         # reading one file's sound through for holes
SOUND_HOLE_SECS: float = 1.0                # no sound packet for longer than this: a part is missing
LYRICS_FOLDER_BUDGET_SECS: float = 4.0      # one /api/vault/lyrics call; the page asks again until done
# "Normalize volume" (audio): EBU R128 to -14 LUFS, the level streaming services play at
LOUDNORM_FILTER: str = "loudnorm=I=-14:TP=-1.5:LRA=11"

# An exact cut re-encodes the clip with libx264. Its defaults ("medium", CRF 23) are
# slow; "veryfast" takes under half the time. At CRF 23 it loses some quality, so the
# CRF goes down to keep the picture at least as good, for a somewhat bigger file
CLIP_X264_PRESET: str = "veryfast"
CLIP_X264_CRF: int = 21

# ── Misc ──────────────────────────────────────────────────────────────────────
WEBHOOK_TIMEOUT_SECS: int = 5
SOCKET_TIMEOUT_SECS: int = 20        # yt-dlp per-connection timeout
PYPI_CHECK_TIMEOUT_SECS: int = 30
UPDATE_CHECK_TIMEOUT_SECS: int = 15  # GitHub releases lookup for a newer MellowDLP
APP_REPO: str = "jenox645/Mellow"
APP_RELEASES_API: str = f"https://api.github.com/repos/{APP_REPO}/releases/latest"
APP_RELEASES_PAGE: str = f"https://github.com/{APP_REPO}/releases/latest"
APP_REPO_PAGE: str = f"https://github.com/{APP_REPO}"
# Config's GET NODE.JS: a JavaScript runtime yt-dlp can solve YouTube's challenges with
NODEJS_DOWNLOAD_PAGE: str = "https://nodejs.org/en/download"
APP_DOWNLOADS_PREFIX: str = f"https://github.com/{APP_REPO}/releases/download/"
# Release asset names — written by .github/workflows/release.yml (a test keeps them in step)
APP_ASSET_NAMES: dict = {
    "windows-installer": "MellowDLP-{version}-windows-setup.exe",
    "windows-portable": "MellowDLP-{version}-windows-portable.exe",
    "linux-binary": "MellowDLP-{version}-linux-x86_64",
    "appimage": "MellowDLP-{version}-x86_64.AppImage",
}
APP_ASSET_SUMS: str = "SHA256SUMS.txt"
# The Tauri app's bundles (docs/TAURI_SWITCH.md), published next to the files above under names of
# their own: installed copies of today's app update only from APP_ASSET_NAMES (an NSIS installer under
# the Inno installer's name would open a wizard and install a second copy). The Tauri app updates itself
# from the Windows installer and the AppImage (tauri-plugin-updater, app_update "tauri"): each has a
# `<name>.sig` next to it, listed in TAURI_UPDATE_MANIFEST. release.yml publishes exactly these
# (tests/test_app_update.py)
TAURI_ASSET_NAMES: dict = {
    "windows-app-setup": "MellowDLP-{version}-windows-app-setup.exe",
    "app-appimage": "MellowDLP-{version}-app-x86_64.AppImage",
    "deb": "MellowDLP-{version}-linux-amd64.deb",
    "rpm": "MellowDLP-{version}-linux-x86_64.rpm",
}
# The bundles the Tauri app updates itself from, by tauri-plugin-updater's platform key
TAURI_UPDATE_BUNDLES: dict = {"windows-x86_64": "windows-app-setup", "linux-x86_64": "app-appimage"}
# The updater's manifest (scripts/updater_manifest.py writes it; src-tauri's tauri.bundle.conf.json
# points the shell at the latest release's copy)
TAURI_UPDATE_MANIFEST: str = "latest.json"
DOWNLOAD_READ_TIMEOUT_SECS: int = 20    # per read while downloading an update or ffmpeg
FETCH_RETRIES: int = 3                  # after a lost connection (RETRY_WAIT_SECS: about 14 s in all)
FETCH_CANCEL_POLL_SECS: float = 0.2
DOWNLOAD_CHUNK_BYTES: int = 256 * 1024
APP_UPDATE_EXIT_DELAY_SECS: float = 1.0  # lets the "restarting" event reach the page
DIALOG_TIMEOUT_SECS: int = 120       # how long a native file/folder dialog may stay open
# ... and the desktop shell's, which stays open whatever we do: a folder picked after two minutes was dropped
SHELL_DIALOG_TIMEOUT_SECS: int = 3600
PORTAL_REPLY_SECS: float = 10.0     # Linux: how long the desktop portal may take to answer a call (not the dialog itself)
WINDOW_PROBE_SECS: float = 2.0      # Linux/X11: xdotool / xprop finding MellowDLP's window to put a dialog on
SHELL_CLIPBOARD_TIMEOUT_SECS: float = 2.0   # the desktop shell reading the clipboard for the page
M3U8_TEMP_MAX_AGE_SECS: int = 86400  # playlist temp files older than this are swept
PRE_RESTORE_KEEP: int = 3            # backup restore: copies kept of the files it replaced, per file
# The analytics DB is written in the storage format of this DuckDB version, so an
# older MellowDLP (DuckDB 1.5: reinstalled, a backup restored into it) still opens it.
# DuckDB 2.0 alone writes a format 1.5 refuses, and the app would not start
DB_BUSY_WAIT_SECS: float = 10.0       # a backup or restore waits this long for running queries, then stops them
DUCKDB_STORAGE_VERSION: str = "v1.5.0"
# Files handed to a player on its command line up to this many characters, then as
# one .m3u8 (Windows refuses a command line over 32767; PLAY ALL of a big folder)
PLAYER_ARGV_MAX_CHARS: int = 24000
FFMPEG_RECHECK_SECS: int = 30        # how often a missing ffmpeg is looked for again
JS_RUNTIME_RECHECK_SECS: int = 60    # how often Config's JavaScript runtime line looks again
# GET FFMPEG: static builds with a published checksums.sha256 (Windows, Linux).
# The release tagged "latest", not GitHub's latest release (a dated daily build
# whose files are named differently)
FFMPEG_BUILDS_URL: str = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
FFMPEG_PROBE_TIMEOUT_SECS: int = 30   # `ffmpeg -version` after installing it
FFMPEG_START_TIMEOUT_SECS: int = 10   # does a found ffmpeg start? (slower isn't held against it)
FFMPEG_SWAP_ATTEMPTS: int = 20       # moving the new ffmpeg into place: an antivirus scan
FFMPEG_SWAP_RETRY_SECS: float = 0.5  # can hold its folder for a few seconds on Windows
LOG_MAX_BYTES: int = 1024 * 1024     # ~/.mellow_dlp.log rotates at this size
LOG_BACKUPS: int = 3                 # rotated log files kept
LOW_DISK_WARN_BYTES: int = 2 * 1024 ** 3  # warn when output drive has < 2 GB free
# File names: a title can be any length (a TikTok caption is the whole post).
# Free-text fields in the file name template are cut to fit these limits.
FILENAME_MAX: int = 255              # one file name: bytes on Linux and macOS, characters on Windows
WINDOWS_MAX_PATH: int = 259          # a whole path without long-path support (260 with the NUL)
LINUX_MAX_PATH: int = 4095           # bytes: PATH_MAX (4096 with the NUL); open() refuses a longer path
MACOS_MAX_PATH: int = 1023           # bytes: macOS's PATH_MAX is 1024
NAME_SUFFIX_RESERVE: int = 48        # what yt-dlp adds while working: .f<format>, .temp, .part, .en.vtt…
FILE_SWAP_WAITS: tuple = (0.05, 0.1, 0.2, 0.4, 0.8)   # Windows: a saved file's place held by a scan, tried again after each
NAME_WAIT_POLL_SECS: float = 0.5     # a download waiting for another run of the same video looks for a cancel this often
OWN_FILE_SLACK_SECS: float = 2.0     # a resumed job's own leftover was made at most this long before its first start (clock steps)
NAME_FIELD_RESERVE: int = 24         # any other field (an [id], a date) as it will be expanded
NAME_FIELD_MIN: int = 32             # never cut a title shorter than this (bytes or characters)
HELPER_START_CHECK_SECS: float = 0.5  # keep awake: a helper still running after this has its block
EXPLORER_FIND_SECS: float = 3.0      # how long to look for the Explorer window just opened
EXPLORER_POLL_SECS: float = 0.1
