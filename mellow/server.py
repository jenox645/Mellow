from __future__ import annotations

import errno
import json
import logging
import os
import queue
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException, InternalServerError

from . import (
    analytics,
    api_keys,
    app_update,
    applog,
    changelog,
    desktop,
    errors,
    ffmpeg_install,
    ffmpeg_locate,
    folder_move,
    formats,
    jobs,
    js_runtime,
    outcomes,
    scheduler,
    session,
    shell,
    words,
    ytdlp_update,
)
from . import backup as _backup
from . import library as _library
from . import short_files as _short_files
from . import thumbs as _thumbs
from . import vault as _vault
from .config import (
    download_root,
    download_settings,
    load_config,
    remember_output_dir,
    request_settings,
    reset_settings,
    unfit_keys,
    update_config,
)
from .constants import (
    API_URL_MAX_CHARS,
    APP_RELEASES_PAGE,
    APP_REPO_PAGE,
    AUDIO_FORMATS,
    HISTORY_DEFAULT_LIMIT,
    HISTORY_MAX_AGE_DAYS,
    HISTORY_MAX_LIMIT,
    LENGTH_CHECK_BUDGET_SECS,
    LOW_DISK_WARN_BYTES,
    LYRICS_FOLDER_BUDGET_SECS,
    MEDIA_EXTS,
    MEDIA_MIME,
    NODEJS_DOWNLOAD_PAGE,
    OPENABLE_EXTS,
    SPONSORBLOCK_CATEGORIES,
    SSE_PING_INTERVAL_SECS,
    SSE_QUEUE_MAXSIZE,
    THUMB_CACHE_SECS,
    UI_LANGUAGES,
    UI_THEMES,
    VIDEO_CONTAINERS,
    WEBHOOK_TIMEOUT_SECS,
)
from .ffmpeg_locate import find_ffmpeg
from .lazy import LazyModule
from .version import APP_VERSION

log = logging.getLogger(__name__)

# yt-dlp comes with it: loaded on first use, not before the server answers (mellow/lazy.py)
downloader = LazyModule("mellow.downloader")
lyrics = LazyModule("mellow.lyrics")
playlist_file = LazyModule("mellow.playlist_file")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = Flask(__name__, static_folder=None)

# ── SSE broadcast ──────────────────────────────────────────────────────────────
# One queue per connected client. A single shared queue meant each event went
# to exactly one consumer, so a second EventSource (Signal page live stream,
# or a stale generator after reconnect) silently ate half the UI's events.
_sse_subscribers: list[queue.Queue] = []
# Programs following /api/v1/events: not pages (open_pages), and they get a
# filtered copy of each event (_v1_event)
_sse_external: list[queue.Queue] = []
_sse_lock = threading.Lock()


def _sse_subscribe(external: bool = False) -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=SSE_QUEUE_MAXSIZE)
    with _sse_lock:
        if not external:
            _deliver([(q, event) for event in _paused_now()])
        (_sse_external if external else _sse_subscribers).append(q)
    return q


def _sse_unsubscribe(q: queue.Queue) -> None:
    with _sse_lock:
        for subs in (_sse_subscribers, _sse_external):
            if q in subs:
                subs.remove(q)


def open_pages() -> int:
    """How many app pages are connected (each keeps an /api/progress stream open)."""
    with _sse_lock:
        return len(_sse_subscribers)


# ── Download job queue ────────────────────────────────────────────────────────
# Owned by jobs.JobManager (worker pool, reordering, persistence). The alias
# keeps call sites readable.
_enqueue_job = jobs.manager.enqueue


def _fire_webhooks(event_type: str, payload: dict) -> None:
    try:
        cfg = load_config()
        urls = cfg.get("webhooks", {}).get(event_type, [])
        body = json.dumps({"event": event_type,
                           "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                           "data": payload}).encode()
        for wh_url in urls:
            try:
                req = Request(wh_url, data=body, method="POST",
                              headers={"Content-Type": "application/json"})
                urlopen(req, timeout=WEBHOOK_TIMEOUT_SECS)
            except Exception as wh_exc:
                log.warning(f"webhook {event_type} → {wh_url} failed: {wh_exc}")
    except Exception as exc:
        log.warning(f"webhooks for {event_type} not sent: {exc}")


# Each running job's last progress, for a page that wasn't there to hear it (_paused_now)
_last_progress: dict[str, dict] = {}


def _paused_now() -> list[dict]:
    """What a page has to hear to show the paused downloads. PAUSE is said once and a paused
    download sends nothing more: a page opened (or reconnected) since showed nothing running, and
    no RESUME. Nothing running: nothing; not paused: that alone. Read and queued under _sse_lock:
    a RESUME pressed meanwhile is then heard after it, never before."""
    running = [{**event, "speed": 0, "eta": None} for event in _last_progress.values()]
    if not running:
        return []
    return [*running, {"status": "paused"}] if downloader.is_paused() else [{"status": "resumed"}]


def _tell_paused() -> None:
    """A job began or ended while the others are paused: the page took its end for the pause's."""
    with _sse_lock:
        if downloader.is_paused():
            _deliver([(q, event) for event in _paused_now() for q in _sse_subscribers])


def _push_progress(event: dict) -> None:
    event = outcomes.recent.note(event)
    external = _v1_event(event)
    status, job_id = event.get("status"), event.get("job_id")
    with _sse_lock:
        if job_id and status in ("starting", "downloading"):
            _last_progress[job_id] = event
        elif job_id and status in jobs.TERMINAL_EVENTS:
            _last_progress.pop(job_id, None)
        deliveries = [(q, event) for q in _sse_subscribers]
        if external is not None:
            deliveries += [(q, external) for q in _sse_external]
    _deliver(deliveries)
    if job_id and (status == "starting" or status in jobs.TERMINAL_EVENTS):
        _tell_paused()
    if status in ("complete", "error"):
        threading.Thread(target=_fire_webhooks, args=(status, event), daemon=True).start()
    # The desktop shell's tray and taskbar button, and its notifications when no window is open
    shell.observe(event)


def _deliver(deliveries: list[tuple[queue.Queue, dict]]) -> None:
    for q, item in deliveries:
        try:
            q.put_nowait(item)
        except queue.Full:
            # Stalled client: drop oldest so live consumers aren't blocked
            try:
                q.get_nowait()
                q.put_nowait(item)
            except (queue.Empty, queue.Full):
                pass


# What /api/v1/events passes on: the progress of jobs, never file paths,
# thumbnails or raw error text (which can name local files)
_V1_EVENT_STATUSES = frozenset({"starting", "downloading", "processing", "item_done", "item_failed",
                                "warning", "complete", "error", "cancelled", "paused", "resumed",
                                "queue_done"})
_V1_EVENT_KEYS = ("status", "job_id", "job_type", "job_label", "pct", "speed", "eta", "title",
                  "current_item_title", "playlist_index", "video_id", "reason", "code", "hint")


def _v1_event(event: dict) -> dict | None:
    if event.get("status") not in _V1_EVENT_STATUSES:
        return None
    return {k: event[k] for k in _V1_EVENT_KEYS if k in event}


def _queue_finished(done: list[dict]) -> None:
    """The queue ran dry after downloading something: tell the UI, and open
    the folder when Config asks for it."""
    _push_progress({"status": "queue_done", "count": len(done),
                    "folders": sorted({j["output_dir"] for j in done})})
    shell.queue_finished(done, open_pages())
    if load_config().get("on_queue_done") == "open_folder":
        # Not in front of whatever the user is doing when the queue runs dry
        desktop.show_in_folder(done[-1]["output_dir"], bring_forward=False)


jobs.manager.start(_push_progress, on_idle=_queue_finished, on_change=shell.changed)


def _library_entry_for(path: str, cfg: dict) -> dict | None:
    """The library entry whose download folder is `path`, if any."""
    root = download_root(cfg)
    return next((e for e in analytics.get_library_entries()
                 if _library.folder_path_for_entry(e, root) == path), None)


_sync_lock = threading.Lock()


def _enqueue_vault_sync(path: str, data: dict | None = None,
                        requested_urls: list | None = None, auto: bool = False) -> dict | None:
    """Build sync opts and enqueue a sync job for a linked vault folder.

    Shared by the sync endpoints and the auto-sync scheduler (auto: its
    `complete` event says so, for the tray's notification). Returns the job,
    or None when the folder has no (matching) linked playlists.
    """
    data = data or {}
    cfg = load_config()
    vp = cfg.get("vault_playlists", {}).get(path, [])
    if not vp:
        return None
    playlist_urls = [u for u in list(vp) if u in requested_urls] if requested_urls else list(vp)
    if not playlist_urls:
        return None
    lib = _library_entry_for(path, cfg)
    opts = _vault.build_sync_opts(data, lib, cfg, path)
    if auto:
        opts["auto_sync"] = True
    # Every sync job only adds. A folder saved as MIRROR mirrors from its sync
    # dialog (preview, then confirm), which sends a mode; a sync without one
    # (the folder's SYNC NOW, SYNC ALL, auto-sync) says at its end it only added.
    if _library.wants_mirror(lib) and not data.get("mode"):
        opts["mirror_not_applied"] = True
    library_id = lib["id"] if lib else None
    if any(k in data for k in _vault.SYNC_FORMAT_KEYS):
        update_config(lambda c: _vault.remember_sync_format(c, path, data))
    label = f"Sync — {Path(path).name} ({len(playlist_urls)} playlist(s))"
    # SYNC NOW clicked twice, or SYNC ALL over it: one sync, not two into the same files
    with _sync_lock:
        running = jobs.manager.same_sync(path, playlist_urls, opts)
        if running:
            return running
        return _queue_vault_sync(path, playlist_urls, opts, library_id, label)


def _queue_vault_sync(path: str, playlist_urls: list[str], opts: dict, library_id: str | None, label: str) -> dict:
    # Its url is its first link (multi_urls holds them all), never the folder's path: the url goes
    # to /api/v1/queue and to a crashed job's error, whose RETRY downloads it
    return _enqueue_job(playlist_urls[0], path, opts, library_id, job_type="sync", label=label,
                        multi_urls=playlist_urls, sync_path=path)


def _try_vault_sync(path: str, auto: bool = False) -> dict | None:
    """_enqueue_vault_sync, or None while the folder is being moved (its turn comes again)."""
    try:
        return _enqueue_vault_sync(path, auto=auto)
    except jobs.FolderBusyError:
        return None


def _auto_sync(path: str) -> bool:
    return _try_vault_sync(path, auto=True) is not None


scheduler.start(
    sync_fn=_auto_sync,
    is_syncing_fn=jobs.manager.has_sync_for,
)


# ── The desktop shell's tray (shell.py) ───────────────────────────────────────
# The commands its tray menu and global shortcut send over the pipe

def _pause_all(_message: dict | None = None) -> bool:
    """Pause every running download; False when nothing runs."""
    if not jobs.manager.has_active():
        # Nothing to pause; a stray flag would only desync the UI
        return False
    downloader.pause()
    _push_progress({"status": "paused"})
    return True


def _resume_all(_message: dict | None = None) -> None:
    downloader.resume()
    _push_progress({"status": "resumed"})


def _link(text: str) -> str | None:
    """One http(s) link, or None."""
    url = str(text or "").strip()
    parsed = urlparse(url)
    if (parsed.scheme not in ("http", "https") or not parsed.netloc or len(url) > API_URL_MAX_CHARS
            or any(c.isspace() for c in url)):
        return None
    return url


def _feed_defaults(url: str, cfg: dict) -> dict:
    """A download of `url` as the Feed starts it when nothing is changed."""
    return {"url": url, "mode": cfg.get("default_mode", "video"), "quality": cfg.get("default_quality", "best"),
            "container": cfg.get("default_container", "mp4"),
            "audio_format": cfg.get("default_audio_format", "mp3"),
            "audio_quality": cfg.get("default_audio_quality", "best")}


def _shell_download(message: dict) -> None:
    """Download a link (the tray's "download the copied link", the global
    shortcut) with the Feed's defaults into the download folder."""
    url = _link(message.get("url", ""))
    if url is None:
        shell.notify("noLink")
        return
    cfg = load_config()
    _enqueue_job(url, download_root(cfg), _download_opts(_feed_defaults(url, cfg), cfg),
                 job_type="feed", label=url)
    log.info(f"download queued from the desktop shell: {url}")
    shell.notify("downloading", url=url)


def _sync_folders(paths: list[str]) -> tuple[list[str], list[str]]:
    """SYNC ALL (the Vault's, the tray's): (the folders queued, the folders
    left out because they aren't there). A sync would make such a folder again
    wherever its path now leads (another drive given its letter, an empty mount
    point) and download its whole playlist into it."""
    cfg = load_config()
    missing = [path for path in paths if _vault.folder_gone(path, cfg)]
    queued = [path for path in paths if path not in missing and _try_vault_sync(path) is not None]
    return queued, missing


def _shell_sync_all(_message: dict) -> None:
    linked = [path for path, urls in (load_config().get("vault_playlists") or {}).items() if urls]
    queued, missing = _sync_folders(linked)
    if missing and not queued:
        shell.notify("nothingSynced", folders=_folder_names(missing))
    elif not queued:
        shell.notify("nothingToSync")


def _folder_names(paths: list[str]) -> str:
    return ", ".join(Path(p).name for p in paths[:3]) + ("…" if len(paths) > 3 else "")


def _shell_open_vault(_message: dict) -> None:
    desktop.show_in_folder(download_root(load_config()))


def _shell_setting(key: str):
    """A setting the shell reports back: the first close to the tray was
    explained, or what "start with the system" really is."""
    def _set(message: dict) -> None:
        value = bool(message.get("value", True))
        update_config(lambda cfg: cfg.update({key: value}))
    return _set


# A mellowdlp:// link (the shell): the Feed analyzes it. With no page connected
# yet (the window is still opening) it waits for the next one (api_progress).
# One lock around "is a page there? else keep it" and "subscribe, take what's kept":
# a page connecting in between would otherwise miss the link
_pending_open_link: list[str] = []
_open_link_lock = threading.Lock()


def _shell_open_link(message: dict) -> None:
    url = _link(message.get("url", ""))
    if url is None:
        return
    with _open_link_lock:
        if open_pages():
            _push_progress({"status": "open_link", "url": url})
        else:
            _pending_open_link[:] = [url]


shell.register("open_link", _shell_open_link)
# The Tauri app installing an update (app_update "tauri"): its progress, as the page's app_update events
shell.register("app_update", lambda message: app_update.shell_progress(message, _push_progress))
shell.register("pause", _pause_all)
shell.register("resume", _resume_all)
shell.register("download", _shell_download)
shell.register("sync_all", _shell_sync_all)
shell.register("open_vault", _shell_open_vault)
shell.register("tray_notice_seen", _shell_setting("tray_notice_seen"))
shell.register("start_with_system", _shell_setting("start_with_system"))


# ── Cross-origin write protection ─────────────────────────────────────────────
# All endpoints parse JSON with force=True, which also accepts text/plain —
# the content type a cross-origin "simple" POST can send without a CORS
# preflight. Requiring a JSON content type (and a local Origin when present)
# stops any website you visit from poking /api/download, /api/config, etc.

# Endpoints that legitimately receive non-JSON bodies (file uploads). They
# are still covered by the Origin check above.
_MULTIPART_ALLOWED_PATHS = frozenset({"/api/backup/restore"})
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


@app.before_request
def _local_host_guard() -> Response | None:
    """Answer only requests addressed to this machine.

    DNS rebinding: a web page whose domain is switched to 127.0.0.1 can make
    same-origin GETs to this server and read the answers (config, clipboard,
    history). Its requests still carry its own name in the Host header.
    """
    try:
        host = urlparse("//" + request.host).hostname
    except ValueError:
        host = None
    if host not in _LOCAL_HOSTS:
        return jsonify({"error": "Requests must be addressed to localhost"}), 403
    return None


@app.before_request
def _cross_site_guard() -> Response | None:
    """Nothing for pages from other sites (the browser's Fetch Metadata).

    A web page you visit can point an <img>, <video> or <iframe> at this
    server: it would show your own pictures and videos inside its page (the
    vault serves them by path), make a thumbnail request run ffmpeg and write
    a sidecar, or frame the app to trick you into clicking. Browsers say where
    a request comes from; a link you open or type says "none".
    """
    # The launch page is a file the browser opened, so its link to /launch
    # counts as coming from another site; the token it carries is the check
    if request.headers.get("Sec-Fetch-Site") == "cross-site" and request.endpoint != "launch":
        return jsonify({"error": "Requests from other sites are not allowed"}), 403
    return None


# ── Sign-in (session.py) ──────────────────────────────────────────────────────
# Deny by default: every endpoint not listed here needs a signed-in window
# (tests/test_access.py calls every route the app has without one).

# The app's own files (no data in them), signing in and the second-launch check
PUBLIC_ENDPOINTS = frozenset({"index", "static_files", "static_root", "launch", "instance_hello"})
# Loaded by the page itself (EventSource, <video>, <img>), which can't add a
# header: the session cookie plus the browser saying the app's own page asked
BROWSER_LOADED_ENDPOINTS = frozenset({"api_progress", "api_vault_stream", "api_vault_thumb"})
NOT_SIGNED_IN = ("Not signed in. Open MellowDLP from its icon (a second launch signs this "
                 "window in again). Other programs use /api/v1 with an API key "
                 "(Config → API access).")
# The API for other programs: an API key (api_keys.py) with this scope, and
# nothing else. None: any valid key
API_V1_SCOPES: dict[str, str | None] = {
    "api_v1_status": None,
    "api_v1_downloads": "downloads:create",
    "api_v1_queue": "queue:read",
    "api_v1_events": "events:read",
}
NO_API_KEY = ("This needs an API key: send 'Authorization: Bearer mlw_…'. Make one in MellowDLP's "
              "Config → API access.")


@app.before_request
def _session_guard() -> Response | None:
    endpoint = request.endpoint
    if endpoint is None or endpoint in PUBLIC_ENDPOINTS:   # None: no such route (404/405)
        return None
    if endpoint in API_V1_SCOPES:
        return _api_key_guard(API_V1_SCOPES[endpoint])
    token = session.header_token(request.cookies.get(session.COOKIE))
    if token is not None:
        sent = request.headers.get(session.HEADER)
        if sent is not None:
            if session.same(sent, token):
                return None
        elif (endpoint in BROWSER_LOADED_ENDPOINTS and request.method == "GET"
              # Browsers too old to say are let through on the cookie alone
              and request.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"):
            return None
    # Where to get MellowDLP by hand, should signing in itself ever be broken
    return jsonify({"error": NOT_SIGNED_IN, "signed_in": False, "download": APP_RELEASES_PAGE}), 401


def _api_key_guard(scope: str | None) -> Response | None:
    """/api/v1: a valid key with `scope`; never a session (a window has the full API)."""
    auth = request.headers.get("Authorization", "")
    key = api_keys.check(auth[7:].strip()) if auth[:7].lower() == "bearer " else None
    if key is None:
        return jsonify({"error": NO_API_KEY}), 401
    if scope is not None and scope not in key["scopes"]:
        return jsonify({"error": f"This key may not {api_keys.SCOPES[scope].lower()} ({scope})."}), 403
    return None


@app.after_request
def _isolation_headers(resp: Response) -> Response:
    """For browsers that send no Sec-Fetch-Site (and pages on another port of
    this machine): no answer may be used by another origin's page, and no
    page may frame the app."""
    resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    resp.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    return resp


def _same_origin(origin: str) -> bool:
    """Whether a request's Origin is this server itself: a local host on this port."""
    try:
        sent, here = urlparse(origin), urlparse("//" + request.host)
        default = {"http": 80, "https": 443}.get(sent.scheme)
        return (sent.hostname in _LOCAL_HOSTS and here.hostname in _LOCAL_HOSTS
                and (sent.port or default) == (here.port or 80))
    except ValueError:
        return False


@app.before_request
def _api_write_guard() -> Response | None:
    if request.method not in ("POST", "PUT", "DELETE") or not request.path.startswith("/api/"):
        return None
    origin = request.headers.get("Origin")
    if origin and not _same_origin(origin):
        # Another site, or another program's page on this machine (another port).
        # The session token already stops them; this refuses them before it
        return jsonify({"error": "Cross-origin requests are not allowed"}), 403
    if request.path in _MULTIPART_ALLOWED_PATHS:
        return None
    if request.content_length and not request.is_json:
        return jsonify({"error": "Content-Type must be application/json"}), 415
    if request.content_length and not request.path.startswith("/api/v1/"):
        # Every route reads its body as an object: anything else was a crash (a list
        # has no .get). /api/v1 answers with its own words
        try:
            body = json.loads(request.get_data(cache=True))
        except ValueError:
            return jsonify({"error": "The request body isn't valid JSON"}), 400
        if body is not None and not isinstance(body, dict):
            return jsonify({"error": "Send a JSON object"}), 400
    return None


def _text(data: dict, key: str) -> str:
    """A JSON body's text field: "" when it's missing or isn't text (null, a number, a list)."""
    value = data.get(key)
    return value if isinstance(value, str) else ""


def _bad_path(exc: Exception) -> bool:
    """A path no system can open: a NUL byte, a name too long (Windows: an invalid one)."""
    if isinstance(exc, ValueError):
        return "null byte" in str(exc) or "null character" in str(exc)
    return isinstance(exc, OSError) and (
        exc.errno == errno.ENAMETOOLONG or getattr(exc, "winerror", None) in (123, 206))


@app.errorhandler(Exception)
def _api_error(exc: Exception) -> Response | HTTPException:
    """An /api/ request that failed answers JSON {error}, as every route's own
    errors do: Flask's HTML page reached the UI as "INTERNAL SERVER ERROR"."""
    if isinstance(exc, HTTPException):
        if not request.path.startswith("/api/"):
            return exc
        return jsonify({"error": exc.description or exc.name}), exc.code or 500
    if _bad_path(exc):
        return jsonify({"error": "Not a usable path"}), 400
    log.exception(f"{request.method} {request.path} failed")
    if not request.path.startswith("/api/"):
        return InternalServerError()
    return jsonify({"error": f"Unexpected error ({type(exc).__name__}): {exc}"}), 500


# ── Static ────────────────────────────────────────────────────────────────────

def _launch_refused_page() -> str:
    return (
        f'<!DOCTYPE html><html lang="{words.language()}"><head><meta charset="utf-8"><title>MellowDLP</title></head>'
        '<body style="font-family:sans-serif;background:#07090F;color:#D8ECF5;padding:40px">'
        f"<h2>{words.say('link_used')}</h2><p>{words.say('link_used_text')}</p></body></html>")


@app.route("/launch")
def launch() -> Response:
    """Sign a window in with a one-time launch token (session.py)."""
    signed = session.redeem(request.args.get("t", ""))
    if signed is None:
        resp = Response(_launch_refused_page(), 403, mimetype="text/html")
    else:
        sid, token = signed
        resp = Response(session.signed_in_page(token, str(load_config().get("ui_theme") or "")),
                        mimetype="text/html")
        resp.set_cookie(session.COOKIE, sid, httponly=True, samesite="Strict", path="/")
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.route("/api/instance/hello")
def instance_hello() -> Response:
    """A second launch checks the copy on this port is ours: only it knows the secret."""
    nonce = request.args.get("nonce", "")
    if not 16 <= len(nonce) <= 128:
        return jsonify({"error": "nonce required"}), 400
    try:
        proof = session.instance_proof(nonce)
    except RuntimeError:
        return jsonify({"error": "not started"}), 503
    return jsonify({"proof": proof, "app_version": APP_VERSION})


@app.route("/")
def index() -> Response:
    return send_from_directory(str(STATIC_DIR), "index.html")


@app.route("/static/<path:filename>")
def static_files(filename: str) -> Response:
    return send_from_directory(str(STATIC_DIR), filename)


@app.route("/<path:filename>")
def static_root(filename: str) -> Response:
    target = STATIC_DIR / filename
    if target.exists() and target.is_file():
        return send_from_directory(str(STATIC_DIR), filename)
    return send_from_directory(str(STATIC_DIR), "index.html")


# ── System ────────────────────────────────────────────────────────────────────

@app.route("/api/clipboard")
def api_clipboard() -> Response:
    return jsonify({"text": desktop.clipboard_text()})


@app.route("/api/open-folder", methods=["POST"])
def api_open_folder() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path")
    # A file that is gone still shows its folder (show_in_folder); with neither, there is nothing to show
    # (normpath: of "…/New/", dirname alone is "…/New")
    if not path or not (os.path.exists(path) or os.path.isdir(os.path.dirname(os.path.normpath(path)))):
        return jsonify({"error": "Folder not found"}), 404
    threading.Thread(target=desktop.show_in_folder, args=(path,), daemon=True).start()
    return jsonify({"ok": True})


_NO_DIALOGS = ("File dialogs unavailable: install zenity (or kdialog) or Python's tkinter"
               if sys.platform.startswith("linux") else "File dialogs unavailable (tkinter missing)")


@app.route("/api/browse-file", methods=["POST"])
def api_browse_file() -> Response:
    if not desktop.dialogs_available():
        return jsonify({"path": "", "error": _NO_DIALOGS}), 501
    data = request.get_json(force=True) or {}
    return jsonify({"path": desktop.ask_open_file(_text(data, "filter"), data.get("initial") or "")})


@app.route("/api/read-url-file", methods=["POST"])
def api_read_url_file() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path or not os.path.isfile(path):
        return jsonify({"error": "File not found"}), 400
    if Path(path).suffix.lower() != ".txt":
        return jsonify({"error": "Only .txt files are supported"}), 400
    try:
        content = open(path, encoding="utf-8", errors="ignore").read()
        urls, fmt = downloader.parse_url_file(content)
        return jsonify({"urls": urls, "format": fmt, "count": len(urls)})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/browse-folder", methods=["POST"])
def api_browse_folder() -> Response:
    if not desktop.dialogs_available():
        return jsonify({"path": "", "error": _NO_DIALOGS}), 501
    data = request.get_json(force=True) or {}
    # Opens where the field already points (the page sends it), else in the download folder
    return jsonify({"path": desktop.ask_folder(data.get("initial") or str(download_root(load_config())))})


@app.route("/api/system")
def api_system() -> Response:
    ytdlp_version = "unknown"
    try:
        import yt_dlp
        ytdlp_version = yt_dlp.version.__version__
    except Exception:
        pass
    # Same lookup the downloader uses, so the status light can't disagree
    # with what a download will actually do.
    ffmpeg_path = find_ffmpeg()
    disk_free = _free_bytes_near(download_root(load_config()))
    return jsonify({
        "ffmpeg": ffmpeg_path is not None,
        "ffmpeg_path": ffmpeg_path,
        # GET FFMPEG: offered where a build exists (reason says why not)
        "ffmpeg_installable": ffmpeg_install.unavailable_reason() is None,
        "ffmpeg_install_note": ffmpeg_install.unavailable_reason(),
        "ffmpeg_installed_by_app": ffmpeg_install.installed_here(ffmpeg_path),
        # One was found but won't start (a library it needs is gone): {path, reason}
        "ffmpeg_unusable": None if ffmpeg_path else ffmpeg_locate.unusable(),
        "ytdlp_version": ytdlp_version,
        # What solves YouTube's player challenges (Config's JavaScript row)
        "js_runtime": js_runtime.found(),
        "python_version": sys.version.split()[0],
        "app_version": APP_VERSION,
        "db_size_bytes": analytics.get_db_size(),
        "disk_free_bytes": disk_free,
        "disk_low": disk_free is not None and disk_free < LOW_DISK_WARN_BYTES,
        "disk_low_bytes": LOW_DISK_WARN_BYTES,
        "log_path": str(applog.LOG_PATH),
        # The desktop app (src-tauri/) is this page's window: Config shows its settings
        "shell": "tauri" if shell.active() else None,
        # "custom": a frameless window, the page draws the title bar (titlebar.jsx)
        "window_frame": os.environ.get("MELLOW_SHELL_FRAME") if shell.active() else None,
    })


# The desktop app's title bar buttons (gui/components/titlebar.jsx), done by the shell
WINDOW_OPS = ("minimize", "maximize", "close")


@app.route("/api/window", methods=["POST"])
def api_window() -> Response:
    op = (request.get_json(force=True) or {}).get("op")
    if op not in WINDOW_OPS:
        return jsonify({"error": f"op must be one of: {', '.join(WINDOW_OPS)}"}), 400
    if not shell.send("window_op", op=op):
        return jsonify({"error": "No desktop window to act on"}), 409
    return jsonify({"ok": True})


@app.route("/api/whats-new")
def api_whats_new() -> Response:
    """After an update: the notes since the version last seen (?all=1: every release)."""
    if request.args.get("all"):
        return jsonify({"current": APP_VERSION, "show": True, "entries": changelog.load()})
    return jsonify(changelog.whats_new())


@app.route("/api/whats-new/seen", methods=["POST"])
def api_whats_new_seen() -> Response:
    changelog.mark_seen()
    return jsonify({"ok": True})


@app.route("/api/ffmpeg/install", methods=["POST"])
def api_ffmpeg_install() -> Response:
    """GET FFMPEG: download, verify and install it (ffmpeg_install events)."""
    if ffmpeg_install.installing():
        return jsonify({"error": "ffmpeg is already being installed."}), 409
    reason = ffmpeg_install.unavailable_reason()
    if reason:
        return jsonify({"error": reason}), 400
    threading.Thread(target=ffmpeg_install.install, args=(_push_progress,), daemon=True).start()
    return jsonify({"status": "installing"})


@app.route("/api/ffmpeg/install/cancel", methods=["POST"])
def api_ffmpeg_install_cancel() -> Response:
    """CANCEL while GET FFMPEG downloads (its last event is stage `cancelled`)."""
    return jsonify({"cancelled": ffmpeg_install.cancel()})


@app.route("/api/open-log", methods=["POST"])
def api_open_log() -> Response:
    """Open the log file (Config → About) — what to attach to a bug report."""
    if not applog.LOG_PATH.exists():
        return jsonify({"error": "No log file yet"}), 404
    threading.Thread(target=desktop.open_file, args=(str(applog.LOG_PATH),), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/check-app-update")
def api_check_app_update() -> Response:
    return jsonify(app_update.check())


@app.route("/api/app-update/install", methods=["POST"])
def api_app_update_install() -> Response:
    """Download and install the latest release, then restart (app_update events).

    Running downloads are saved and offered again after the restart, but the
    UI asks first: without `force` a busy queue answers 409.
    """
    if app_update.installing():
        return jsonify({"error": "An update is already running."}), 409
    running = jobs.manager.status()["active"]
    if running and not (request.get_json(force=True) or {}).get("force"):
        return jsonify({"error": f"{running} download(s) running", "running": running}), 409
    threading.Thread(target=app_update.install, args=(_push_progress,), daemon=True).start()
    return jsonify({"status": "updating"})


@app.route("/api/open-release", methods=["POST"])
def api_open_release() -> Response:
    """Open the latest release page, the project's page (`page: "repo"`) or
    Node.js' download page (`page: "nodejs"`): fixed URLs, this can't open
    arbitrary pages."""
    page = (request.get_json(force=True, silent=True) or {}).get("page", "release")
    url = {"release": APP_RELEASES_PAGE, "repo": APP_REPO_PAGE, "nodejs": NODEJS_DOWNLOAD_PAGE}.get(page)
    if url is None:
        return jsonify({"error": "unknown page"}), 400
    threading.Thread(target=desktop.open_url, args=(url,), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/check-ytdlp-update")
def api_check_ytdlp_update() -> Response:
    return jsonify(ytdlp_update.check())


@app.route("/api/update-ytdlp", methods=["POST"])
def api_update_ytdlp() -> Response:
    if ytdlp_update.updating():
        return jsonify({"error": "yt-dlp is already being updated."}), 409
    threading.Thread(target=ytdlp_update.run_update, args=(_push_progress,), daemon=True).start()
    return jsonify({"status": "updating"})


# ── Config ────────────────────────────────────────────────────────────────────

@app.route("/api/config", methods=["GET"])
def api_config_get() -> Response:
    return jsonify(load_config())


@app.route("/api/config", methods=["POST"])
def api_config_post() -> Response:
    data = request.get_json(force=True) or {}
    if "ui_theme" in data and data["ui_theme"] not in UI_THEMES:
        return jsonify({"error": f"ui_theme must be one of: {', '.join(UI_THEMES)}"}), 400
    if "ui_language" in data and data["ui_language"] not in UI_LANGUAGES:
        return jsonify({"error": f"ui_language must be one of: {', '.join(UI_LANGUAGES)}"}), 400
    categories = data.get("sponsorblock_categories", [])
    if not isinstance(categories, list) or any(c not in SPONSORBLOCK_CATEGORIES for c in categories):
        return jsonify({"error": f"sponsorblock_categories takes: {', '.join(SPONSORBLOCK_CATEGORIES)}"}), 400
    unfit = unfit_keys(data)
    if unfit:
        # Saved, it would break every page that reads it (load_config would drop it)
        return jsonify({"error": f"Wrong type for {', '.join(unfit)}"}), 400
    update_config(lambda cfg: cfg.update(data))
    _drop_unscheduled_auto_syncs()
    shell.changed()     # the tray's tooltip, "start with the system"…
    return jsonify({"ok": True})


def _drop_unscheduled_auto_syncs() -> None:
    """Auto-sync (or one folder's) turned off while its sync waits in the queue:
    that sync doesn't run (jobs.JobManager.drop_waiting_auto_syncs)."""
    cfg = load_config()
    jobs.manager.drop_waiting_auto_syncs(
        lambda path: bool(cfg.get("auto_sync_enabled") and scheduler.interval_for(cfg, path)))


@app.route("/api/cookies/test", methods=["POST"])
def api_cookies_test() -> Response:
    """Load cookies with the settings in the request (the unsaved Config form)."""
    data = request.get_json(force=True) or {}
    result = downloader.test_cookies(request_settings(data))
    if not result["ok"]:
        return jsonify({**result, **(errors.explain(result["error"]) or {})}), 400
    return jsonify(result)


@app.route("/api/filename-preview", methods=["POST"])
def api_filename_preview() -> Response:
    result = downloader.preview_filename(_text(request.get_json(force=True) or {}, "template"))
    return jsonify(result), 200 if result["ok"] else 400


@app.route("/api/config/reset", methods=["POST"])
def api_config_reset() -> Response:
    cfg = reset_settings()
    _drop_unscheduled_auto_syncs()
    shell.changed()
    return jsonify(cfg)


# ── Download ──────────────────────────────────────────────────────────────────

@app.route("/api/info", methods=["POST"])
def api_info() -> Response:
    data = request.get_json(force=True) or {}
    url = _text(data, "url").strip()
    if not url:
        return jsonify({"error": "No URL"}), 400
    try:
        cfg = load_config()
        with downloader.analyses.run(data.get("analysis_id")) as stop:
            info = downloader.get_video_info(url, cookie_opts=request_settings(cfg),
                                             filename_template=cfg.get("filename_template", ""), stop=stop)
    except downloader.AnalysisStoppedError:
        return _analysis_stopped()
    except Exception as exc:
        return jsonify({"error": str(exc), **(errors.explain(str(exc)) or {})}), 500
    if info and not info.get("is_playlist"):
        # "You already have this": saves re-downloading the same video
        try:
            info["previous_download"] = analytics.find_previous_download(
                [url, info.get("webpage_url")], info.get("id"))
        except Exception as exc:
            log.warning(f"history lookup failed: {exc}")
    return jsonify(info)


def _analysis_stopped() -> tuple[Response, int]:
    """The answer of an analysis the page stopped (nobody reads it)."""
    return jsonify({"error": "Analysis stopped", "stopped": True}), 409


@app.route("/api/analyze/cancel", methods=["POST"])
def api_analyze_cancel() -> Response:
    """STOP, an edited link or a newer analysis: the named analysis stops at its next request."""
    analysis_id = (request.get_json(force=True) or {}).get("analysis_id")
    if not downloader.analyses.valid(analysis_id):
        return jsonify({"error": "No analysis named"}), 400
    downloader.analyses.cancel(analysis_id)
    return jsonify({"ok": True})


@app.route("/api/search", methods=["POST"])
def api_search() -> Response:
    """Words typed into the Feed instead of a link: a YouTube search."""
    data = request.get_json(force=True) or {}
    query = str(data.get("query", "")).strip()
    if not query:
        return jsonify({"error": "Nothing to search for"}), 400
    try:
        with downloader.analyses.run(data.get("analysis_id")) as stop:
            items = downloader.search(query, cookie_opts=request_settings(load_config()), stop=stop)
    except downloader.AnalysisStoppedError:
        return _analysis_stopped()
    except Exception as exc:
        return jsonify({"error": str(exc), **(errors.explain(str(exc)) or {})}), 500
    return jsonify({"query": query, "items": items})


@app.route("/api/download", methods=["POST"])
def api_download() -> Response:
    data = request.get_json(force=True) or {}
    url = _text(data, "url").strip()
    if not url:
        return jsonify({"error": "No URL provided"}), 400
    cfg = load_config()
    output_dir = data.get("output_dir") or download_root(cfg)
    log.info(f"download queued: {url} -> {output_dir}")
    opts = _download_opts(data, cfg)
    # "Later": held until the Config start time (see jobs.next_time_of_day)
    not_before = jobs.next_time_of_day(cfg.get("schedule_start", "")) if data.get("scheduled") else None
    multi_urls = data.get("multi_urls")
    if multi_urls and isinstance(multi_urls, list) and len(multi_urls) > 1:
        job = _enqueue_job(multi_urls[0], output_dir, opts, job_type="feed",
                           label=multi_urls[0], multi_urls=multi_urls, not_before=not_before,
                           items=_listed(data))
    else:
        job = _enqueue_job(url, output_dir, opts, job_type="feed", label=url, not_before=not_before,
                           items=_listed(data))
    resp = {"status": "scheduled" if not_before else "started", "job_id": job["id"],
            "not_before": not_before}
    if data.get("output_dir"):
        # A folder picked in the Feed's SAVE TO: offered again with ↑/↓
        resp["recent_output_dirs"] = remember_output_dir(data["output_dir"])
    free = _free_bytes_near(output_dir)
    if free is not None and free < LOW_DISK_WARN_BYTES:
        # Queued anyway; the user decides whether it will fit
        resp["disk_warning"] = f"Only {free / 1024 ** 3:.1f} GB free on the download drive."
    return jsonify(resp)


def _picked(data: dict) -> list[dict]:
    """The items ticked in the Feed: [{idx, id, url, title}]."""
    items = data.get("picked")
    return [{"idx": i["idx"], **{k: _text(i, k) for k in ("id", "url", "title")}}
            for i in (items if isinstance(items, list) else [])
            if isinstance(i, dict) and type(i.get("idx")) is int and i["idx"] > 0]


def _listed(data: dict) -> list[dict]:
    """The items of a Feed playlist to download, as its list shows them: kept with the job for a
    window that is reloaded or opened meanwhile (jobs.playlists)."""
    items = data.get("items")
    return [{"idx": i["idx"], **{k: _text(i, k) for k in ("id", "url", "title", "thumbnail", "uploader")},
             "duration": i["duration"] if type(i.get("duration")) in (int, float) else None}
            for i in (items if isinstance(items, list) else [])
            if isinstance(i, dict) and type(i.get("idx")) is int and i["idx"] > 0]


def _download_opts(data: dict, cfg: dict) -> dict:
    """A download's options from a request (the Feed's, or /api/v1's narrower one)."""
    return {
        "mode": data.get("mode", "video"),
        "quality": data.get("quality", "best"),
        "container": data.get("container", "mp4"),
        "audio_format": data.get("audio_format", "mp3"),
        "audio_quality": data.get("audio_quality") or cfg.get("default_audio_quality", "best"),
        # A Feed download saved into a vault folder runs in library mode;
        # without this an AUDIO choice was downloaded as video
        "sync_audio": bool(data.get("sync_audio", False)),
        **formats.toggles(data),
        "split_chapters": data.get("split_chapters", False),
        "custom_format": data.get("custom_format", ""),
        "start_time": data.get("start_time", ""),
        "end_time": data.get("end_time", ""),
        "chapters": data.get("chapters") or [],
        "playlist_start": data.get("playlist_start"),
        "playlist_end": data.get("playlist_end"),
        "playlist_items": data.get("playlist_items", ""),
        # The items those positions were at ANALYZE: the list may have changed when it starts (jobs.run_job)
        "picked": _picked(data),
        # What ANALYZE found the link to be (absent: not analyzed): one dead item doesn't stop a
        # list, and its items can be skipped (downloader._is_playlist_like)
        **({"is_playlist": data["is_playlist"]} if isinstance(data.get("is_playlist"), bool) else {}),
        "date_before": data.get("date_before", ""),
        "date_after": data.get("date_after", ""),
        "filename_template": data.get("filename_template", "") or cfg.get("filename_template", ""),
        # The Feed's FILE NAME for this one video (downloader.custom_file_name makes it safe)
        "file_name": _text(data, "file_name"),
        **download_settings(cfg),
    }


def _free_bytes_near(path: str) -> int | None:
    """Free space on the drive holding `path` (or its nearest existing parent)."""
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(str(p)).free
    except OSError:
        return None


@app.route("/api/cancel", methods=["POST"])
def api_cancel() -> Response:
    jobs.manager.cancel_active()
    return jsonify({"status": "cancelled"})


@app.route("/api/queue/<job_id>", methods=["DELETE"])
@app.route("/api/queue/<job_id>/cancel", methods=["POST"])
def api_queue_cancel_job(job_id: str) -> Response:
    job = jobs.manager.cancel(job_id)
    if job is None:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] == "cancelled":
        return jsonify({"ok": True, "status": "cancelled"})
    # Active job: the downloader notices this job's own cancel event via its
    # progress hook
    return jsonify({"ok": True, "status": "cancelling"})


@app.route("/api/queue/<job_id>/retry", methods=["POST"])
def api_queue_retry(job_id: str) -> Response:
    """Run a finished job again, or one item of it (`url`), with the job's options."""
    url = ((request.get_json(force=True) or {}).get("url") or "").strip() or None
    job = jobs.manager.retry(job_id, url)
    if job is None:
        return jsonify({"error": "That job is no longer in the queue history"}), 404
    return jsonify({"ok": True, "job_id": job["id"]})


@app.route("/api/queue/<job_id>/skip", methods=["POST"])
def api_queue_skip(job_id: str) -> Response:
    """Items ✕'d in a pending list: {"items": [id or link, ...]}."""
    items = (request.get_json(force=True) or {}).get("items")
    if not isinstance(items, list) or not items:
        return jsonify({"error": "No items"}), 400
    job = jobs.manager.skip(job_id, items)
    if job is None:
        return jsonify({"error": "That download has already finished"}), 404
    return jsonify({"ok": True, "skipped": len(job["opts"]["skip_items"])})


@app.route("/api/queue/<job_id>/start-now", methods=["POST"])
def api_queue_start_now(job_id: str) -> Response:
    """Run a job queued for later without waiting for its time."""
    if not jobs.manager.start_now(job_id):
        return jsonify({"error": "Job not queued (already running or unknown)"}), 404
    return jsonify({"ok": True})


@app.route("/api/queue/<job_id>/reorder", methods=["POST"])
def api_queue_reorder(job_id: str) -> Response:
    data = request.get_json(force=True) or {}
    try:
        new_index = int(data.get("index"))
    except (TypeError, ValueError):
        return jsonify({"error": "index (integer) required"}), 400
    if not jobs.manager.reorder(job_id, new_index):
        return jsonify({"error": "Job not queued (already running or unknown)"}), 404
    return jsonify({"ok": True})


@app.route("/api/queue/restorable", methods=["GET"])
def api_queue_restorable() -> Response:
    return jsonify({"jobs": [
        {"id": j.get("id"), "label": j.get("label"), "type": j.get("type"),
         "url": j.get("url")}
        for j in jobs.manager.restorable
    ]})


@app.route("/api/queue/restore", methods=["POST"])
def api_queue_restore() -> Response:
    """Re-enqueue jobs that were still pending when the app last exited."""
    restored = jobs.manager.restore_pending()
    return jsonify({"ok": True, "restored": len(restored), "job_ids": restored})


@app.route("/api/queue/restorable", methods=["DELETE"])
def api_queue_restorable_discard() -> Response:
    jobs.manager.discard_restorable()
    return jsonify({"ok": True})


@app.route("/api/download/pause", methods=["POST"])
def api_pause() -> Response:
    return jsonify({"status": "paused" if _pause_all() else "idle"})


@app.route("/api/download/resume", methods=["POST"])
def api_resume() -> Response:
    _resume_all()
    return jsonify({"status": "resumed"})


# Sent first on every event stream: the server sends a streamed answer's headers with its first
# chunk, so a stream that started with nothing to say kept the page's EventSource from opening
# (and the App's resync on open from running) until the first ping, 25 s later (#144). A line
# starting with ":" is a comment: EventSource and the spec's readers ignore it
SSE_OPENED = ": open\n\n"


@app.route("/api/progress")
def api_progress() -> Response:
    def generate():
        with _open_link_lock:
            q = _sse_subscribe()
            if _pending_open_link:
                q.put_nowait({"status": "open_link", "url": _pending_open_link.pop()})
        try:
            yield SSE_OPENED
            while True:
                try:
                    event = q.get(timeout=SSE_PING_INTERVAL_SECS)
                    data = json.dumps(event)
                    yield f"data: {data}\n\n"
                except queue.Empty:
                    yield 'data: {"status":"ping"}\n\n'
        finally:
            # Client went away (GeneratorExit) — stop receiving events
            _sse_unsubscribe(q)
    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/queue/status")
def api_queue_status() -> Response:
    return jsonify(jobs.manager.status())


@app.route("/api/queue/outcomes")
def api_queue_outcomes() -> Response:
    """What finished and failed since the app started, for a page that wasn't there (outcomes.py),
    and what a running sync or Feed playlist still has to download."""
    # Read first: an item that finishes in between is then told after the list that still has it
    lists = jobs.manager.playlists()
    return jsonify({"events": sorted([*outcomes.recent.events(), *lists], key=lambda e: e["at"])})


@app.route("/api/queue/outcomes/clear", methods=["POST"])
def api_queue_outcomes_clear() -> Response:
    which = (request.json or {}).get("which")
    if which not in ("completed", "failed"):
        return jsonify({"error": "which must be 'completed' or 'failed'"}), 400
    outcomes.recent.clear(which)
    return jsonify({"status": "cleared"})


# ── Webhooks ──────────────────────────────────────────────────────────────────

@app.route("/api/webhooks", methods=["GET"])
def api_webhooks_get() -> Response:
    cfg = load_config()
    return jsonify(cfg.get("webhooks", {"complete": [], "error": []}))


@app.route("/api/webhooks", methods=["POST"])
def api_webhooks_post() -> Response:
    data = request.get_json(force=True) or {}
    update_config(lambda cfg: cfg.__setitem__("webhooks", data))
    return jsonify({"ok": True})


# ── History ───────────────────────────────────────────────────────────────────

def _int_arg(name: str, default: int, lo: int = 0, hi: int = 10000) -> int:
    try:
        return max(lo, min(hi, int(request.args.get(name, default))))
    except (TypeError, ValueError):
        return default


@app.route("/api/history")
def api_history() -> Response:
    limit = _int_arg("limit", HISTORY_DEFAULT_LIMIT, 1, HISTORY_MAX_LIMIT)
    offset = _int_arg("offset", 0)
    type_filter = request.args.get("type", "all")
    search = request.args.get("search", "").strip() or None
    rows = analytics.get_history(limit, offset, type_filter if type_filter != "all" else None, search)
    return jsonify(rows)


@app.route("/api/history", methods=["DELETE"])
def api_history_delete() -> Response:
    data = request.get_json(force=True) or {}
    # Only a real true deletes everything ("all": "no" did too)
    delete_all = data.get("all") is True
    ids, days = data.get("ids"), data.get("older_than_days")
    if ids is not None and not (isinstance(ids, list) and all(
            isinstance(i, int) and not isinstance(i, bool) for i in ids)):
        return jsonify({"error": "ids must be a list of history ids"}), 400
    if days is not None and (isinstance(days, bool) or not isinstance(days, int)
                             or not 1 <= days <= HISTORY_MAX_AGE_DAYS):
        # 0 or less was "older than now or later": the whole history
        return jsonify({"error": f"older_than_days must be a whole number from 1 to {HISTORY_MAX_AGE_DAYS}"}), 400
    count = analytics.delete_history(ids=ids, older_than_days=days, delete_all=delete_all)
    if delete_all:
        # The history and the stats built on it. The library (folders linked to
        # playlists, their sync settings and log) isn't history: it stays
        update_config(lambda cfg: cfg.__setitem__("stat_overrides", {}))
    return jsonify({"deleted": count})


# ── Stats / Analytics ─────────────────────────────────────────────────────────

@app.route("/api/stats")
def api_stats() -> Response:
    time_range = request.args.get("range", "30d")
    result = analytics.get_stats(time_range)
    # Fix library count: combine library entries + vault_playlists with URLs
    cfg = load_config()
    vault_playlists = cfg.get("vault_playlists", {})
    vault_pl_count = sum(1 for urls in vault_playlists.values() if urls)
    # Use the larger of the two counts (library table vs vault_playlists config)
    result["library_playlists"] = max(result.get("library_playlists", 0), vault_pl_count)
    resp = jsonify(result)
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/api/analytics/export")
def api_analytics_export() -> Response:
    csv_data = analytics.export_csv()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=mellow_downloads.csv"},
    )


@app.route("/api/analytics/query", methods=["POST"])
def api_analytics_query() -> Response:
    data = request.get_json(force=True) or {}
    sql = _text(data, "sql").strip()
    if not sql:
        return jsonify({"error": "No SQL provided", "columns": [], "rows": []}), 400
    result = analytics.run_query(sql)
    return jsonify(result)


@app.route("/api/analytics/overrides", methods=["GET"])
def api_analytics_overrides_get() -> Response:
    cfg = load_config()
    return jsonify(cfg.get("stat_overrides", {}))


@app.route("/api/analytics/overrides", methods=["POST"])
def api_analytics_overrides_post() -> Response:
    data = request.get_json(force=True) or {}
    cfg = update_config(lambda c: c.setdefault("stat_overrides", {}).update(data))
    return jsonify({"ok": True, "overrides": cfg.get("stat_overrides", {})})


@app.route("/api/analytics/vacuum", methods=["POST"])
def api_analytics_vacuum() -> Response:
    try:
        analytics.vacuum()
        return jsonify({"ok": True, "db_size_bytes": analytics.get_db_size()})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# ── Vault ─────────────────────────────────────────────────────────────────────

@app.route("/api/vault")
def api_vault() -> Response:
    cfg = load_config()
    base_path = request.args.get("path") or download_root(cfg)
    folders = _vault.build_folder_list(base_path, cfg)
    return jsonify({"folders": folders, "base_path": base_path})


@app.route("/api/vault/watch", methods=["GET"])
def api_vault_watch_get() -> Response:
    cfg = load_config()
    return jsonify({"watched_folders": cfg.get("watched_folders", [])})


@app.route("/api/vault/watch", methods=["POST"])
def api_vault_watch_post() -> Response:
    data = request.get_json(force=True) or {}
    folder = _text(data, "path").strip()
    if not folder:
        return jsonify({"error": "No path provided"}), 400
    p = Path(folder)
    if not p.exists():
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            return jsonify({"error": str(exc)}), 400
    def _add_watch(cfg: dict) -> None:
        watched = cfg.setdefault("watched_folders", [])
        if folder not in watched:
            watched.append(folder)
    cfg = update_config(_add_watch)
    archive_created = False
    if data.get("create_archive"):
        result = _vault.generate_archive(folder)
        archive_created = result.get("ok", False)
    return jsonify({"ok": True, "watched_folders": cfg.get("watched_folders", []),
                    "archive_created": archive_created})


@app.route("/api/vault/archive-generate", methods=["POST"])
def api_vault_archive_generate() -> Response:
    data = request.get_json(force=True) or {}
    folder = _text(data, "path").strip()
    if not folder or not os.path.isdir(folder):
        return jsonify({"error": "Invalid path"}), 400
    result = _vault.generate_archive(folder, prune=True)
    if not result["ok"]:
        return jsonify({"error": result.get("error")}), 500
    return jsonify(result)


@app.route("/api/vault/watch", methods=["DELETE"])
def api_vault_watch_delete() -> Response:
    data = request.get_json(force=True) or {}
    folder = _text(data, "path").strip()
    cfg = update_config(lambda c: c.__setitem__(
        "watched_folders", [w for w in c.get("watched_folders", []) if w != folder]))
    return jsonify({"ok": True, "watched_folders": cfg.get("watched_folders", [])})


@app.route("/api/vault/folder")
def api_vault_folder() -> Response:
    path = request.args.get("path", "")
    if not path or not Path(path).exists():
        return jsonify({"files": [], "path": path})
    files = _vault.list_folder_files(path)
    return jsonify({"files": files, "path": path, "folder_name": Path(path).name})


# A transparent 1x1 GIF: "being made, ask again" (components/thumb-img.jsx asks again when an
# image comes back this small)
_THUMB_PENDING_GIF = bytes.fromhex("47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b")


@app.route("/api/vault/thumb")
def api_vault_thumb() -> Response:
    """A thumbnail, at once (thumbs.serve): what needs ffmpeg is made in the background meanwhile
    (202 and a 1-pixel placeholder). Kept by the window for THUMB_CACHE_SECS, then checked with
    its ETag; a picture whose small copy is still being made is checked every time."""
    path = request.args.get("path", "")
    if not path:
        return Response("", 404)
    result = _thumbs.serve(path)
    if result is None:
        return Response("", 404)
    if result == _thumbs.PENDING:
        return Response(_THUMB_PENDING_GIF, status=202, mimetype="image/gif", headers={"Cache-Control": "no-store"})
    headers = {"ETag": result.etag,
               "Cache-Control": f"private, max-age={THUMB_CACHE_SECS}" if result.final else "private, no-cache"}
    if result.etag in request.headers.get("If-None-Match", ""):
        return Response(status=304, headers=headers)
    return Response(result.data, mimetype=result.mime, headers=headers)


@app.route("/api/playlist-items", methods=["POST"])
def api_playlist_items() -> Response:
    data = request.get_json(force=True) or {}
    url = _text(data, "url").strip()
    if not url:
        return jsonify({"error": "No URL"}), 400
    try:
        with downloader.analyses.run(data.get("analysis_id")) as stop:
            items = downloader.get_playlist_items(url, cookie_opts=request_settings(load_config()), stop=stop)
        return jsonify({"items": items})
    except downloader.AnalysisStoppedError:
        return _analysis_stopped()
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/vault/open-file", methods=["POST"])
def api_vault_open_file() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path")
    p = Path(path)
    if not path or not p.exists():
        return jsonify({"error": "File not found"}), 404
    # The default app runs what it's given: only a file MellowDLP shows, named in full (#130)
    if not p.is_absolute() or not p.is_file() or p.suffix.lower() not in OPENABLE_EXTS:
        return jsonify({"error": "Only media files, pictures and subtitles can be opened from MellowDLP"}), 400
    threading.Thread(target=desktop.open_file, args=(path,), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/vault/play-files", methods=["POST"])
def api_vault_play_files() -> Response:
    data = request.get_json(force=True) or {}
    paths = data.get("paths", [])
    if not paths or not isinstance(paths, list):
        return jsonify({"error": "No files provided"}), 400
    # The paths go on a player's command line: only media files named in full, so none can be
    # read as an option ("--script=…") or hand the player a script or a playlist of its own (#130)
    paths = [p for p in paths if isinstance(p, str) and os.path.isabs(p)
             and Path(p).suffix.lower() in MEDIA_EXTS]
    if not paths:
        return jsonify({"error": "Only media files can be played"}), 400
    try:
        result = _vault.launch_playlist(paths, desktop.open_file)
    except _vault.PlayerStartError as e:
        log.warning("Play files: %s", e)
        return jsonify({"error": str(e)}), 500
    if result == "no_files":
        return jsonify({"error": "None of these files exist any more"}), 400
    return jsonify({"status": "ok", "method": result})


@app.route("/api/vault/folder-previews")
def api_vault_folder_previews() -> Response:
    path = request.args.get("path", "")
    if not path or not Path(path).exists():
        return jsonify({"thumbs": []})
    return jsonify({"thumbs": _vault.get_folder_previews(path)})


@app.route("/api/vault/playlists", methods=["GET"])
def api_vault_playlists_get() -> Response:
    path = request.args.get("path", "")
    cfg = load_config()
    lib = _library_entry_for(path, cfg) if path else None
    return jsonify({
        "playlists": cfg.get("vault_playlists", {}).get(path, []),
        # What a sync of this folder will use unless told otherwise — the
        # sync dialog starts from it instead of always offering 1080p video
        "sync_format": _vault.shown_sync_format(path, lib, cfg) if path else {},
        # ADD PLAYLIST's SYNC MODE: the sync dialog opens on it (MIRROR shows
        # the mirror preview before anything is deleted)
        "sync_mode": "mirror" if _library.wants_mirror(lib) else "add",
    })


@app.route("/api/vault/playlists", methods=["POST"])
def api_vault_playlists_post() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    url_val = _text(data, "url").strip()
    if not path or not url_val:
        return jsonify({"error": "path and url required"}), 400
    fmt = data.get("sync_format") if isinstance(data.get("sync_format"), dict) else {}

    def _add_pl(cfg: dict) -> None:
        urls = cfg.setdefault("vault_playlists", {}).setdefault(path, [])
        if url_val not in urls:
            urls.append(url_val)
        _vault.remember_sync_format(cfg, path, fmt)
    cfg = update_config(_add_pl)
    return jsonify({"ok": True, "playlists": cfg["vault_playlists"][path]})


@app.route("/api/vault/playlists", methods=["DELETE"])
def api_vault_playlists_delete() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    url_val = _text(data, "url").strip()
    def _del_pl(cfg: dict) -> None:
        vp = cfg.setdefault("vault_playlists", {})
        if path in vp:
            vp[path] = [u for u in vp[path] if u != url_val]
            # Clear sync time when no playlists remain (avoids stale "Synced X ago")
            if not vp[path]:
                cfg.get("vault_sync_times", {}).pop(path, None)
    update_config(_del_pl)
    return jsonify({"ok": True})


@app.route("/api/vault/rename", methods=["POST"])
def api_vault_rename() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    name = _text(data, "name").strip()
    if not path:
        return jsonify({"error": "path required"}), 400
    def _rename(cfg: dict) -> None:
        vault_names = cfg.setdefault("vault_names", {})
        if name:
            vault_names[path] = name
        else:
            vault_names.pop(path, None)
    update_config(_rename)
    return jsonify({"ok": True})


@app.route("/api/vault/move", methods=["POST"])
def api_vault_move() -> Response:
    """Move a vault folder into another folder: {path, into}. Its playlists,
    sync settings, library entry and history follow (folder_move)."""
    data = request.get_json(force=True) or {}
    path, into = _text(data, "path").strip(), _text(data, "into").strip()
    if not path or not into:
        return jsonify({"error": "path and into required"}), 400
    try:
        with jobs.manager.moving(path):    # 409 (FolderBusyError) while a job uses it
            new_path = folder_move.move_folder(path, into)
    except folder_move.MoveError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"ok": True, "path": new_path})


@app.errorhandler(jobs.FolderBusyError)
def _folder_busy(exc: jobs.FolderBusyError) -> Response:
    """A job for a folder being moved, or a move of a folder a job uses (every route that queues)."""
    return jsonify({"error": str(exc)}), 409


@app.route("/api/vault/remove", methods=["POST"])
def api_vault_remove() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path:
        return jsonify({"error": "path required"}), 400
    def _remove(cfg: dict) -> None:
        # Remove from watched_folders if present
        cfg["watched_folders"] = [w for w in cfg.get("watched_folders", []) if w != path]
        # Add to vault_hidden so auto-discovered folders are suppressed
        hidden = cfg.setdefault("vault_hidden", [])
        if path not in hidden:
            hidden.append(path)
    update_config(_remove)
    return jsonify({"ok": True})


@app.route("/api/vault/file", methods=["DELETE"])
def api_vault_delete_file() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path")
    if not path:
        return jsonify({"error": "No path"}), 400
    p = Path(path)
    if not p.exists():
        return jsonify({"error": "File not found"}), 404
    if not p.is_file():
        return jsonify({"error": "Not a file"}), 400
    if p.suffix.lower() not in MEDIA_EXTS:
        return jsonify({"error": "Only media files can be deleted via this endpoint"}), 400
    try:
        _vault.delete_media_file(p)
    except OSError as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"ok": True})


@app.route("/api/vault/sync", methods=["POST"])
def api_vault_sync() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path:
        return jsonify({"error": "path required"}), 400
    # Sync time is stamped by the worker on successful completion, not here
    job = _enqueue_vault_sync(path, data, requested_urls=data.get("playlist_urls"))
    if job is None:
        return jsonify({"error": "No matching playlists linked to this folder"}), 400
    return jsonify({"ok": True, "queued": True, "job_id": job["id"],
                    "playlists_synced": len(job.get("multi_urls") or [])})


@app.route("/api/vault/sync-format", methods=["POST"])
def api_vault_sync_format() -> Response:
    """Save a folder's sync options without syncing. The sync dialog saves
    them as they change: SYNC NOW in the folder, SYNC ALL and auto-sync used
    whatever the folder had before unless the dialog's own SYNC NOW was used."""
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path or path not in load_config().get("vault_playlists", {}):
        return jsonify({"error": "Not a vault folder linked to a playlist"}), 400
    chosen = {k: data[k] for k in _vault.SYNC_FORMAT_KEYS if k in data}
    allowed = {"quality": tuple(downloader.QUALITY_MAP), "container": VIDEO_CONTAINERS,
               "audio_format": AUDIO_FORMATS, "audio_quality": tuple(downloader.AUDIO_QUALITY_MAP)}
    for key, value in chosen.items():
        if key in allowed and value not in allowed[key]:
            return jsonify({"error": f"{key} must be one of: {', '.join(allowed[key])}"}), 400
        if key not in allowed and not isinstance(value, bool):
            return jsonify({"error": f"{key} must be true or false"}), 400
    if not chosen:
        return jsonify({"error": "No sync options given"}), 400
    cfg = update_config(lambda c: _vault.remember_sync_format(c, path, chosen))
    return jsonify({"ok": True, "sync_format": cfg["vault_sync_formats"][path]})


@app.route("/api/vault/sync-all", methods=["POST"])
def api_vault_sync_all() -> Response:
    """Sync all folders that have linked playlists (or a specified subset)."""
    data = request.get_json(force=True) or {}
    # Optional: client sends list of specific paths to sync; omit for all
    only_paths = data.get("paths")  # None = all linked folders
    cfg = load_config()
    vp = cfg.get("vault_playlists", {})
    folders_to_sync = [
        path for path, urls in vp.items()
        if urls and (only_paths is None or path in only_paths)
    ]
    if not folders_to_sync:
        return jsonify({"error": "No linked folders to sync"}), 400
    queued, missing = _sync_folders(folders_to_sync)
    return jsonify({"ok": True, "queued": queued, "count": len(queued), "missing": missing})


@app.route("/api/vault/mirror-preview", methods=["POST"])
def api_vault_mirror_preview() -> Response:
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    cfg = load_config()
    vp = cfg.get("vault_playlists", {}).get(path, [])
    if not vp:
        return jsonify({"error": "No playlist linked"}), 400
    result = _vault.get_mirror_preview(path, vp, request_settings(cfg))
    return jsonify(result), 500 if result.get("error") else 200


@app.route("/api/vault/retag", methods=["POST"])
def api_vault_retag() -> Response:
    """Album, track numbers and artists for the audio files of a folder."""
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    # mutagen rewrites a file in place: one ffmpeg is still writing came out
    # damaged. Asked again after the playlist is read (auto-sync may start)
    busy = {"error": "A download into this folder is queued or running. Re-tag it once that is done."}
    if jobs.manager.uses_folder(path):
        return jsonify(busy), 409
    cfg = load_config()
    result = _vault.retag(path, cfg.get("vault_playlists", {}).get(path, []), request_settings(cfg),
                          in_use=lambda: jobs.manager.uses_folder(path))
    if result.get("in_use"):
        return jsonify(busy), 409
    if not result.get("error"):
        playlist_file.refresh(path)   # the track numbers are its order
    return jsonify(result), 500 if result.get("error") else 200


@app.route("/api/vault/playlist-file", methods=["POST"])
def api_vault_playlist_file() -> Response:
    """Save the folder as an .m3u8 any player opens (playlist_file.py)."""
    path = _text(request.get_json(force=True) or {}, "path").strip()
    if not path or not os.path.isabs(path) or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    try:
        return jsonify(playlist_file.save(Path(path)))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except OSError as exc:
        return jsonify({"error": f"The playlist couldn't be written: {exc}"}), 500


@app.route("/api/vault/lyrics", methods=["POST"])
def api_vault_lyrics() -> Response:
    """Synced lyrics for the folder's songs without any, a few seconds' worth a
    call: the page sends `next` back as `after` until it is null."""
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path or not os.path.isabs(path) or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    ydl_opts: dict = {}
    downloader._apply_network_opts(ydl_opts, request_settings(load_config()))
    try:
        result = lyrics.fetch_folder(Path(path), _text(data, "after"), ydl_opts, LYRICS_FOLDER_BUDGET_SECS)
    except OSError as exc:
        return jsonify({"error": f"The lyrics couldn't be saved: {exc}"}), 500
    return jsonify(result), 502 if result.get("error") else 200


@app.route("/api/vault/short-files", methods=["POST"])
def api_vault_short_files() -> Response:
    """The folder's files that are shorter than their site said, a few seconds' worth
    a call like the lyrics above. Reads only."""
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path or not os.path.isabs(path) or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    try:
        return jsonify(_short_files.check_folder(Path(path), _text(data, "after"), LENGTH_CHECK_BUDGET_SECS))
    except _short_files.CheckError as exc:
        return jsonify({"error": str(exc)}), 409


@app.route("/api/vault/mirror-confirm", methods=["POST"])
def api_vault_mirror_confirm() -> Response:
    data = request.get_json(force=True) or {}
    folder = _text(data, "path").strip()
    cfg = load_config()
    if not folder or folder not in cfg.get("vault_playlists", {}):
        return jsonify({"error": "path must be a vault folder with linked playlists"}), 400
    paths = _vault.mirror_may_delete(folder, [p for p in data.get("paths", []) if isinstance(p, str)])
    return jsonify(_vault.confirm_mirror_delete(paths))


@app.route("/api/vault/stream")
def api_vault_stream() -> Response:
    """Range-aware media streaming for the in-app preview player."""
    path = request.args.get("path", "")
    p = Path(path)
    if not path or not p.is_file() or p.suffix.lower() not in MEDIA_EXTS:
        return jsonify({"error": "Not a streamable media file"}), 404
    mime = MEDIA_MIME.get(p.suffix.lower(), "application/octet-stream")
    # conditional=True makes Flask honor Range requests (seek support). The name
    # goes in a header: a control character (Linux allows a newline in a file
    # name) made it a 500, so the player said the file couldn't be played
    name = "".join(" " if ord(c) < 32 or c == "\x7f" else c for c in p.name)
    return send_file(str(p), mimetype=mime, conditional=True, download_name=name)


@app.route("/api/vault/budget", methods=["POST"])
def api_vault_budget() -> Response:
    """Set or clear a per-folder storage budget (bytes; null clears)."""
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    if not path:
        return jsonify({"error": "path required"}), 400
    raw = data.get("budget_bytes")
    budget: int | None
    if raw in (None, "", 0):
        budget = None
    else:
        try:
            budget = max(0, int(raw)) or None
        except (TypeError, ValueError):
            return jsonify({"error": "budget_bytes must be a number or null"}), 400

    def _set_budget(cfg: dict) -> None:
        budgets = cfg.setdefault("vault_budgets", {})
        if budget is None:
            budgets.pop(path, None)
        else:
            budgets[path] = budget
    cfg = update_config(_set_budget)
    return jsonify({"ok": True, "budgets": cfg.get("vault_budgets", {})})


@app.route("/api/vault/cleanup-candidates")
def api_vault_cleanup_candidates() -> Response:
    """Files to free a folder's budget overage (oldest first); read-only."""
    path = request.args.get("path", "")
    if not path or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    budget = load_config().get("vault_budgets", {}).get(path)
    if not budget:
        return jsonify({"error": "No budget set for this folder"}), 400
    return jsonify(_vault.get_cleanup_candidates(path, int(budget)))


@app.route("/api/vault/duplicates")
def api_vault_duplicates() -> Response:
    """Cross-folder duplicate scan by yt-dlp [videoID] filename pattern."""
    cfg = load_config()
    folders = {f["path"] for f in _vault.build_folder_list(download_root(cfg), cfg, counts=False)}
    groups = _vault.find_duplicates(sorted(folders))
    return jsonify({
        "groups": groups,
        "total_wasted_bytes": sum(g["wasted_bytes"] for g in groups),
    })


@app.route("/api/vault/file-thumbs", methods=["POST"])
def api_vault_file_thumbs() -> Response:
    paths = (request.get_json(force=True) or {}).get("paths", [])
    return jsonify({"thumbs": _vault.resolve_file_thumbs(paths, analytics.get_conn)})


@app.route("/api/vault/retry-item", methods=["POST"])
def api_vault_retry_item() -> Response:
    """Download one item into a vault folder, in the format the folder syncs with.

    `again`: although the folder has it (a file short_files names), next to that file."""
    data = request.get_json(force=True) or {}
    path = _text(data, "path").strip()
    url = _text(data, "url").strip()
    if not path or not url:
        return jsonify({"error": "path and url required"}), 400
    cfg = load_config()
    lib = _library_entry_for(path, cfg)
    opts = _vault.build_sync_opts({}, lib, cfg, path)
    if data.get("again") is True:
        waiting = jobs.manager.fetching_again(url, path)    # a second click: one copy is enough
        if waiting:
            return jsonify({"ok": True, "job_id": waiting["id"]})
        opts.update(fetch_again=True, is_playlist=False)
    job = _enqueue_job(url, path, opts, lib["id"] if lib else None,
                       job_type="feed", label=f"Retry — {url}")
    return jsonify({"ok": True, "job_id": job["id"]})


@app.route("/api/vault/sync-report")
def api_vault_sync_report() -> Response:
    """What the last sync of a folder added, skipped and failed on."""
    path = request.args.get("path", "")
    if not path:
        return jsonify({"error": "path required"}), 400
    return jsonify({"report": analytics.get_sync_report(path)})


@app.route("/api/vault/folder-stats")
def api_vault_folder_stats() -> Response:
    path = request.args.get("path", "")
    if not path or not os.path.isdir(path):
        return jsonify({"error": "Invalid path"}), 400
    try:
        linked_playlists = load_config().get("vault_playlists", {}).get(path, [])
        return jsonify(_vault.get_folder_stats(path, linked_playlists))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# ── Backup / restore ──────────────────────────────────────────────────────────

@app.route("/api/backup")
def api_backup() -> Response:
    try:
        data = _backup.create_backup()
    except OSError as exc:
        return jsonify({"error": f"The backup couldn't be made: {exc}"}), 503
    return Response(
        data,
        mimetype="application/zip",
        headers={"Content-Disposition": f"attachment; filename={_backup.backup_filename()}"},
    )


@app.route("/api/backup/restore", methods=["POST"])
def api_backup_restore() -> Response:
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "No file uploaded (multipart field 'file')"}), 400
    result = _backup.restore_backup(upload.read())
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


# ── Wrapped ───────────────────────────────────────────────────────────────────

@app.route("/api/analytics/wrapped")
def api_analytics_wrapped() -> Response:
    year = _int_arg("year", time.localtime().tm_year, 2000, 2100)
    return jsonify(analytics.get_wrapped(year))


# ── Library ───────────────────────────────────────────────────────────────────

@app.route("/api/library", methods=["GET"])
def api_library_get() -> Response:
    return jsonify(analytics.get_library_entries())


_LIBRARY_TEXT_FIELDS = ("name", "url", "folder", "folder_name", "quality", "mode", "container",
                        "audio_format", "filename_template", "sync_mode")


@app.route("/api/library", methods=["POST"])
def api_library_post() -> Response:
    data = request.get_json(force=True) or {}
    if not _text(data, "url").strip():
        return jsonify({"error": "No playlist link"}), 400
    unfit = [k for k in _LIBRARY_TEXT_FIELDS if data.get(k) is not None and not isinstance(data[k], str)]
    if unfit:
        return jsonify({"error": f"Wrong type for {', '.join(unfit)}"}), 400
    if not _text(data, "folder").strip():
        # No folder picked: put it in its own subfolder of the download
        # folder. Left empty, the entry never showed up in the Vault and its
        # syncs landed loose in the download folder root.
        data["folder"] = download_root(load_config())
        data["use_subfolder"] = True
    entry_id = str(uuid.uuid4())
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    entry = _library.build_entry(data, entry_id, now)
    analytics.upsert_library_entry(entry)
    # Link all extra URLs to vault_playlists for the folder
    extra_urls = data.get("extra_urls") if isinstance(data.get("extra_urls"), list) else []
    all_urls = ([_text(data, "url")] if _text(data, "url") else []) + [u.strip() for u in extra_urls if isinstance(u, str) and u.strip()]
    folder_path = _library.folder_path_for_entry(entry)
    if all_urls and folder_path:
        def _link_urls(cfg: dict) -> None:
            vp = cfg.setdefault("vault_playlists", {})
            existing_urls = vp.setdefault(folder_path, [])
            for u in all_urls:
                if u and u not in existing_urls:
                    existing_urls.append(u)
        update_config(_link_urls)
    # folder_path: where downloads for this entry go (the client downloads
    # into exactly the folder the entry and its playlist links point at)
    return jsonify({**entry, "folder_path": folder_path}), 201


@app.route("/api/library/<entry_id>", methods=["DELETE"])
def api_library_delete(entry_id: str) -> Response:
    analytics.delete_library_entry(entry_id)
    return jsonify({"ok": True})


@app.route("/api/library/<entry_id>/sync", methods=["POST"])
def api_library_sync(entry_id: str) -> Response:
    """Sync a library entry's own URL into its folder: always add-only.

    A ``mode`` in the request (older pages send the entry's ``sync_mode``) is
    ignored: ``"mirror"`` is an ordinary add-only sync too. Deleting files is
    only done by the folder's sync dialog, through /api/vault/mirror-preview
    and /api/vault/mirror-confirm, after the user saw the list."""
    entry = analytics.get_library_entry(entry_id)
    if not entry:
        return jsonify({"error": "Not found"}), 404
    cfg = load_config()
    opts, output_dir = _library.build_sync_opts(entry, cfg)
    # last_synced is stamped by the worker when the sync completes
    job = _enqueue_job(entry["url"], output_dir, opts, entry_id,
                       job_type="sync", label=f"Library sync — {entry.get('name','')}")
    return jsonify({"status": "started", "library_id": entry_id, "job_id": job["id"]})


# ── API keys (signed-in windows manage them) ──────────────────────────────────

@app.route("/api/keys", methods=["GET"])
def api_keys_list() -> Response:
    return jsonify({"keys": api_keys.list_keys(), "scopes": api_keys.SCOPES})


@app.route("/api/keys", methods=["POST"])
def api_keys_create() -> Response:
    data = request.get_json(force=True) or {}
    try:
        text, key = api_keys.create(_text(data, "name"), data.get("scopes") or [])
    except api_keys.ApiKeyError as exc:
        return jsonify({"error": str(exc)}), 400
    log.info(f"API key {key['id']} made: {key['name']} {key['scopes']}")
    # The key itself is answered this once and never stored
    return jsonify({"key": text, **key})


@app.route("/api/keys/<key_id>", methods=["DELETE"])
def api_keys_revoke(key_id: str) -> Response:
    if not api_keys.revoke(key_id):
        return jsonify({"error": "No such key"}), 404
    log.info(f"API key {key_id} revoked")
    return jsonify({"ok": True})


# ── /api/v1: the API for other programs (an API key with a scope) ────────────
# Downloads go to the download folder with the Feed's defaults; nothing here
# takes a path, a file name template or a setting.

_V1_DOWNLOAD_FIELDS = ("url", "mode", "quality", "container", "audio_format", "audio_quality")


def _v1_choice(data: dict, key: str, allowed, default: str) -> str:
    value = str(data.get(key) or default)
    if value not in allowed:
        raise ValueError(f"{key} must be one of: {', '.join(allowed)}")
    return value


@app.route("/api/v1/status")
def api_v1_status() -> Response:
    try:
        import yt_dlp
        ytdlp_version = yt_dlp.version.__version__
    except Exception:
        ytdlp_version = "unknown"
    st = jobs.manager.status()
    return jsonify({"app_version": APP_VERSION, "ytdlp_version": ytdlp_version,
                    "queued": st["queued"], "active": st["active"]})


@app.route("/api/v1/downloads", methods=["POST"])
def api_v1_downloads() -> Response:
    """Queue a download: {url, mode?, quality?, container?, audio_format?, audio_quality?}."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object: {\"url\": \"https://…\"}"}), 400
    unknown = sorted(set(data) - set(_V1_DOWNLOAD_FIELDS))
    if unknown:
        return jsonify({"error": f"Unknown field(s) {', '.join(unknown)}; "
                                 f"this API takes {', '.join(_V1_DOWNLOAD_FIELDS)}"}), 400
    url = _text(data, "url").strip()
    parsed = urlparse(url)
    if (parsed.scheme not in ("http", "https") or not parsed.netloc or len(url) > API_URL_MAX_CHARS
            or any(c.isspace() for c in url)):
        return jsonify({"error": "url must be one http(s) link"}), 400
    cfg = load_config()
    try:
        chosen = {
            "url": url,
            "mode": _v1_choice(data, "mode", ("video", "audio"), cfg.get("default_mode", "video")),
            "quality": _v1_choice(data, "quality", tuple(downloader.QUALITY_MAP),
                                  cfg.get("default_quality", "best")),
            "container": _v1_choice(data, "container", VIDEO_CONTAINERS, cfg.get("default_container", "mp4")),
            "audio_format": _v1_choice(data, "audio_format", AUDIO_FORMATS,
                                       cfg.get("default_audio_format", "mp3")),
            "audio_quality": _v1_choice(data, "audio_quality", tuple(downloader.AUDIO_QUALITY_MAP),
                                        cfg.get("default_audio_quality", "best")),
        }
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    job = _enqueue_job(url, download_root(cfg), _download_opts(chosen, cfg), job_type="feed",
                       label=url)
    log.info(f"download queued through the API: {url}")
    return jsonify({"job_id": job["id"], "status": "queued"}), 201


@app.route("/api/v1/queue")
def api_v1_queue() -> Response:
    """The queue: what each job is and how it's doing, never where it saves."""
    st = jobs.manager.status()
    keep = ("id", "type", "label", "url", "status", "queue_position", "not_before", "counts")
    listed = [{k: j[k] for k in keep if k in j} for j in st["jobs"]]
    for j in listed:
        # A sync saved by MellowDLP <= 2.14 had its folder's path as url
        if urlparse(str(j.get("url") or "")).scheme not in ("http", "https"):
            j["url"] = None
    return jsonify({"jobs": listed, "queued": st["queued"], "active": st["active"]})


@app.route("/api/v1/events")
def api_v1_events() -> Response:
    """Download progress as server-sent events (_v1_event: no paths)."""
    def generate():
        q = _sse_subscribe(external=True)
        try:
            yield SSE_OPENED
            while True:
                try:
                    yield f"data: {json.dumps(q.get(timeout=SSE_PING_INTERVAL_SECS))}\n\n"
                except queue.Empty:
                    yield 'data: {"status":"ping"}\n\n'
        finally:
            _sse_unsubscribe(q)
    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── App init ──────────────────────────────────────────────────────────────────

def init_app() -> Flask:
    """The app, ready to serve. The database isn't opened here: its first use
    does it, migrations first (analytics.get_conn)."""
    return app
