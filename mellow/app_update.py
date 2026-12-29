"""Is there a newer MellowDLP — and install it.

check() compares APP_VERSION with the latest GitHub release. It also says
whether this copy can replace itself (`install_kind`):

- "windows-installer": a copy installed by the Windows installer (Inno
  Setup's uninstaller sits next to the exe). The release's setup runs
  silently over it; Inno keeps the folder and the shortcuts.
- "windows-portable": any other exe (e.g. SETUP.bat's "App only" build in
  dist/). The release's portable exe is put next to it and swapped in
  once this process has exited.
- "appimage": the AppImage file ($APPIMAGE) is replaced by the new one.
- "linux-binary": the frozen binary itself is replaced.
- "tauri": the Tauri app (src-tauri/), from its Windows installer or its
  AppImage. Shell and backend are one bundle and update as one: the shell
  does it with tauri-plugin-updater (the release's latest.json, each bundle's
  minisign signature), asked over its pipe ({"type": "install_update"}), and
  reports back {"cmd": "app_update", "stage", …}, which becomes the same
  `app_update` events. Installed from a .deb or .rpm, the package manager
  updates it.

Anything else (running from source, a package under /usr, macOS) gets the
release page, and `install_note` says why.

install() downloads the release asset for this kind, checks it against the
release's SHA256SUMS.txt, puts it in place, and hands over to a detached
helper that waits for this process to exit, runs the installer if there is
one, and starts MellowDLP again. Progress goes out as `app_update` events.
Unfinished downloads are saved by the queue and offered again on restart.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import analytics, child_env, fetch, shell
from .constants import (
    APP_ASSET_NAMES,
    APP_ASSET_SUMS,
    APP_DOWNLOADS_PREFIX,
    APP_RELEASES_API,
    APP_RELEASES_PAGE,
    APP_UPDATE_EXIT_DELAY_SECS,
    TAURI_ASSET_NAMES,
    TAURI_UPDATE_BUNDLES,
    TAURI_UPDATE_MANIFEST,
    UPDATE_CHECK_TIMEOUT_SECS,
)
from .version import APP_VERSION
from .ytdlp_update import parse_version

log = logging.getLogger(__name__)

# Inno Setup's log of the silent install, for a bug report
INSTALLER_LOG_PATH = Path.home() / ".mellow_dlp_update.log"
# Set by the Tauri shell (src-tauri/src/backend.rs) for the backend it starts
TAURI_SHELL_ENV = "MELLOW_SHELL"
# Set by the update helper for the old version it put back: the version that wouldn't start
UPDATE_FAILED_ENV = "MELLOW_UPDATE_FAILED"
_HEADERS = {"User-Agent": f"MellowDLP/{APP_VERSION}"}

_installing = threading.Lock()
# The shell is installing an update ("tauri"): set from the hand-over until it reports an error
_shell_installing = threading.Event()


class UpdateError(Exception):
    """An update that can't go ahead; the message is shown to the user."""


# ── What this copy is ────────────────────────────────────────────────────────

def install_kind() -> tuple[str | None, str | None]:
    """(kind, None) when this copy can update itself, else (None, why not)."""
    if not getattr(sys, "frozen", False):
        return None, "Running from source: pull the new version and rebuild."
    if os.environ.get(TAURI_SHELL_ENV) == "tauri":
        # The Tauri app (src-tauri/) carries this backend inside its bundle, next to
        # its shell: never this exe alone (a shell of one version around a backend of
        # another). The shell updates the whole bundle
        if sys.platform == "win32":
            return "tauri", None
        if sys.platform.startswith("linux") and os.environ.get("APPIMAGE"):
            return _replaceable(_target(), "tauri")
        if sys.platform.startswith("linux"):
            return None, "Installed from a .deb or .rpm: your package manager updates it, or download the new version."
        return None, "Updating itself isn't available on this system: download the new version."
    exe = Path(sys.executable)
    if sys.platform == "win32":
        if any(exe.parent.glob("unins*.exe")):
            return "windows-installer", None
        if not (os.access(exe, os.W_OK) and os.access(exe.parent, os.W_OK)):
            return None, f"{exe} can't be replaced by this user: download the new version."
        return "windows-portable", None
    if sys.platform.startswith("linux"):
        appimage = os.environ.get("APPIMAGE")
        target = Path(appimage) if appimage else exe
        return _replaceable(target, "appimage" if appimage else "linux-binary")
    return None, "Updating itself isn't available on this system: download the new version."


def _replaceable(target: Path, kind: str) -> tuple[str | None, str | None]:
    if os.access(target, os.W_OK) and os.access(target.parent, os.W_OK):
        return kind, None
    return None, f"{target} can't be replaced by this user: update it the way it was installed."


def _target() -> Path:
    """The file an AppImage or Linux binary update replaces."""
    return Path(os.environ.get("APPIMAGE") or sys.executable)


def _before_update(target: Path) -> Path:
    """Where the replaced version stays until the new one has started."""
    return target.with_name(target.name + ".before-update")


def _keep(target: Path) -> Path:
    """Keep `target` under a second name (no copy where the drive can link)."""
    kept = _before_update(target)
    kept.unlink(missing_ok=True)
    try:
        os.link(target, kept)
    except OSError:
        shutil.copy2(target, kept)
    return kept


def started() -> None:
    """This copy came up (main.py): the version it replaced isn't needed any more."""
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        try:
            _before_update(_target()).unlink(missing_ok=True)
        except OSError as exc:
            log.warning(f"the version before the update couldn't be removed: {exc}")


# ── The release ──────────────────────────────────────────────────────────────

def _sources() -> tuple[str, str]:
    """(release JSON URL, prefix every download must start with).

    MELLOW_UPDATE_FEED points the updater at another release JSON (GitHub's
    shape) and its folder; scripts/update_e2e.py uses it to update a test
    build from a locally served one.
    """
    feed = os.environ.get("MELLOW_UPDATE_FEED")
    if feed:
        return feed, feed.rsplit("/", 1)[0] + "/"
    return APP_RELEASES_API, APP_DOWNLOADS_PREFIX


def _latest_release() -> dict:
    api, _ = _sources()
    if api != APP_RELEASES_API:
        with urlopen(Request(api, headers=_HEADERS), timeout=UPDATE_CHECK_TIMEOUT_SECS) as resp:
            return json.loads(resp.read().decode())
    req = Request(APP_RELEASES_API, headers={**_HEADERS, "Accept": "application/vnd.github+json"})
    try:
        with urlopen(req, timeout=UPDATE_CHECK_TIMEOUT_SECS) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as exc:
        # The API allows 60 anonymous calls an hour per IP: an office or a
        # carrier-grade NAT runs out. The release page itself isn't limited.
        if exc.code not in (403, 429):
            raise
        log.info(f"GitHub API answered {exc.code}; reading the release page instead")
        return _latest_release_from_page()


def _latest_release_from_page() -> dict:
    """The latest release from where /releases/latest redirects (…/tag/vX.Y.Z).

    The asset URLs follow from the tag; their sizes come with the download,
    and the checksum check is the same.
    """
    with urlopen(Request(APP_RELEASES_PAGE, headers=_HEADERS), timeout=UPDATE_CHECK_TIMEOUT_SECS) as resp:
        final_url = resp.geturl()
    m = re.search(r"/releases/tag/([^/?#]+)$", final_url)
    if not m:
        raise HTTPError(final_url, 404, "No release", {}, None)
    tag = m.group(1)
    names = [n.format(version=tag.lstrip("vV")) for n in [*APP_ASSET_NAMES.values(), *TAURI_ASSET_NAMES.values()]]
    names += [APP_ASSET_SUMS, TAURI_UPDATE_MANIFEST]
    return {"tag_name": tag, "html_url": final_url, "body": "",
            "assets": [{"name": n, "size": 0, "browser_download_url": f"{APP_DOWNLOADS_PREFIX}{tag}/{n}"}
                       for n in names]}


def _version_of(release: dict) -> str:
    return str(release.get("tag_name") or "").lstrip("vV")


def _asset(release: dict, name: str) -> dict | None:
    """The named asset, only if it is downloaded from this app's own releases."""
    _, prefix = _sources()
    for a in release.get("assets") or []:
        url = str(a.get("browser_download_url") or "")
        if a.get("name") == name and url.startswith(prefix):
            return {"name": name, "url": url, "size": int(a.get("size") or 0)}
    return None


def _release_assets(release: dict, kind: str) -> tuple[dict | None, dict | None]:
    """(this kind's download, what checks it): SHA256SUMS.txt, or for "tauri" the updater's
    manifest (its bundle's own signature is checked by the shell)."""
    if kind == "tauri":
        platform = "windows-x86_64" if sys.platform == "win32" else "linux-x86_64"
        name = TAURI_ASSET_NAMES[TAURI_UPDATE_BUNDLES[platform]].format(version=_version_of(release))
        return _asset(release, name), _asset(release, TAURI_UPDATE_MANIFEST)
    name = APP_ASSET_NAMES[kind].format(version=_version_of(release))
    return _asset(release, name), _asset(release, APP_ASSET_SUMS)


def check() -> dict:
    """{"current", "latest", "update_available", "url", "notes", "can_install",
    "install_kind", "install_note", "download_size"}, or an "error"."""
    kind, note = install_kind()
    base = {"current": APP_VERSION, "latest": None, "update_available": False,
            "can_install": False, "install_kind": kind, "install_note": note}
    try:
        release = _latest_release()
    except HTTPError as exc:
        if exc.code == 404:  # nothing published yet
            return {**base, "message": "No releases published yet."}
        return {**base, "error": f"GitHub answered HTTP {exc.code}"}
    except Exception as exc:
        return {**base, "error": str(exc)}
    latest = _version_of(release)
    newer = bool(latest) and parse_version(latest) > parse_version(APP_VERSION)
    result = {
        **base,
        "latest": latest or None,
        "update_available": newer,
        "url": release.get("html_url"),
        "notes": (release.get("body") or "")[:2000],
    }
    if newer and latest == os.environ.get(UPDATE_FAILED_ENV):
        result["install_note"] = (f"MellowDLP {latest} was downloaded but didn't start on this system, "
                                  f"so {APP_VERSION} was put back.")
    elif newer and kind:
        asset, sums = _release_assets(release, kind)
        if asset and sums:
            result.update(can_install=True, download_size=asset["size"] or None)
        else:
            result["install_note"] = "This release has no download for this system."
    log.info(f"app update check: current={APP_VERSION} latest={latest} update={newer} "
             f"kind={kind} can_install={result['can_install']}")
    return result


# ── Download and verify ──────────────────────────────────────────────────────

def _expected_sha256(sums_url: str, name: str, on_wait: Callable[[], None] = lambda: None) -> str:
    expected = fetch.checksum_for(fetch.text(sums_url, UPDATE_CHECK_TIMEOUT_SECS, on_wait=on_wait), name)
    if not expected:
        raise UpdateError(f"{APP_ASSET_SUMS} lists no checksum for {name}")
    return expected


# ── Hand-over ────────────────────────────────────────────────────────────────

def _relaunch_env() -> dict:
    """The environment for the helper and the new MellowDLP.

    A one-file build exports its own unpack folder and library path to its
    children; the new copy must unpack itself afresh (that folder goes away
    with this process), so PyInstaller is told to start clean.
    """
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    child_env.restore(env)
    env["MELLOW_PID"] = str(os.getpid())
    env.pop(UPDATE_FAILED_ENV, None)
    return env


_WINDOWS_HELPER = (
    "$p = Get-Process -Id $env:MELLOW_PID -ErrorAction SilentlyContinue; if ($p) { $p.WaitForExit() }; "
    "Start-Process -FilePath $env:MELLOW_SETUP -ArgumentList $env:MELLOW_SETUP_ARGS -Wait; "
    "Remove-Item -LiteralPath $env:MELLOW_SETUP -ErrorAction SilentlyContinue; "
    "if ($env:MELLOW_ARGS) { Start-Process -FilePath $env:MELLOW_EXE -ArgumentList $env:MELLOW_ARGS } "
    "else { Start-Process -FilePath $env:MELLOW_EXE }"
)
# A one-file exe stays locked until its bootloader has exited too: retry the copy
_PORTABLE_HELPER = (
    "$p = Get-Process -Id $env:MELLOW_PID -ErrorAction SilentlyContinue; if ($p) { $p.WaitForExit() }; "
    "for ($i = 0; $i -lt 60; $i++) { try { "
    "Copy-Item -LiteralPath $env:MELLOW_NEW -Destination $env:MELLOW_EXE -Force -ErrorAction Stop; "
    "Remove-Item -LiteralPath $env:MELLOW_NEW -ErrorAction SilentlyContinue; break "
    "} catch { Start-Sleep -Milliseconds 250 } }; "
    "if ($env:MELLOW_ARGS) { Start-Process -FilePath $env:MELLOW_EXE -ArgumentList $env:MELLOW_ARGS } "
    "else { Start-Process -FilePath $env:MELLOW_EXE }"
)
# A new version that ends with an error before it came up (started() removes the old one then)
# can't run here: the old one goes back, and is told which version it was
_POSIX_HELPER = (
    'while kill -0 "$MELLOW_PID" 2>/dev/null; do sleep 0.2; done; "$@" && exit; '
    '[ -e "$MELLOW_BEFORE" ] && mv -f "$MELLOW_BEFORE" "$1" && '
    f'{UPDATE_FAILED_ENV}="$MELLOW_NEW_VERSION" exec "$@"'
)


def helper_command(kind: str, staged: Path, version: str = "") -> tuple[list[str], dict]:
    """The detached command that finishes the update once this process exits."""
    env = _relaunch_env()
    args = sys.argv[1:]
    if kind == "windows-installer":
        # Paths travel in the environment: nothing to quote inside the script
        setup_args = f'/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /LOG="{INSTALLER_LOG_PATH}"'
        env.update(MELLOW_SETUP=str(staged), MELLOW_SETUP_ARGS=setup_args,
                   MELLOW_EXE=sys.executable, MELLOW_ARGS=subprocess.list2cmdline(args))
        return ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                "-Command", _WINDOWS_HELPER], env
    if kind == "windows-portable":
        env.update(MELLOW_NEW=str(staged), MELLOW_EXE=sys.executable,
                   MELLOW_ARGS=subprocess.list2cmdline(args))
        return ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                "-Command", _PORTABLE_HELPER], env
    env.update(MELLOW_BEFORE=str(_before_update(_target())), MELLOW_NEW_VERSION=version)
    return ["/bin/sh", "-c", _POSIX_HELPER, "mellow-relaunch", str(_target()), *args], env


def _close_window() -> None:
    """Close the app window FlaskWebGUI opened (a browser in app mode)."""
    browser = getattr(sys.modules.get("flaskwebgui"), "FLASKWEBGUI_BROWSER_PROCESS", None)
    if browser is not None:
        try:
            browser.terminate()
        except Exception as exc:
            log.warning(f"couldn't close the window: {exc}")


def _hand_over(cmd: list[str], env: dict) -> None:
    """Start the helper, then leave: it waits for this process to exit."""
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        subprocess.Popen(cmd, env=env, creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(cmd, env=env, start_new_session=True, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(APP_UPDATE_EXIT_DELAY_SECS)
    analytics.reset_connections()   # closing checkpoints the DB
    log.info("exiting for the update")
    _close_window()
    logging.shutdown()
    os._exit(0)


# ── Install ──────────────────────────────────────────────────────────────────

def installing() -> bool:
    return _installing.locked() or _shell_installing.is_set()


def shell_progress(message: dict, push: Callable[[dict], None]) -> None:
    """The shell's {"cmd": "app_update", "stage", "pct" | "message"}: the page's `app_update` event."""
    stage = message.get("stage")
    if stage not in ("downloading", "installing", "restarting", "error"):
        return
    event = {"status": "app_update", "stage": stage}
    if stage == "downloading":
        event["pct"] = max(0, min(100, int(message.get("pct") or 0)))
    if message.get("version"):
        event["version"] = str(message["version"])
    if stage == "error":
        _shell_installing.clear()
        event["message"] = str(message.get("message") or "Update failed.")[:500]
        log.warning(f"app update (desktop shell) failed: {event['message']}")
    else:
        log.info(f"app update (desktop shell): {stage} {event.get('pct', '')}")
    push(event)


def _shell_install(version: str, push: Callable[[dict], None]) -> None:
    """Hand the update to the Tauri shell, which downloads, verifies, installs and restarts."""
    push({"status": "app_update", "stage": "downloading", "pct": 0, "version": version})
    _shell_installing.set()
    if not shell.send("install_update", version=version):
        _shell_installing.clear()
        raise UpdateError("The desktop app isn't listening: restart MellowDLP and try again.")
    log.info(f"app update: {APP_VERSION} → {version} handed to the desktop shell")


def _setup_folder() -> Path:
    """Where the Windows installer is downloaded to."""
    return Path(tempfile.gettempdir()) / "MellowDLP-update"


def tidy() -> None:
    """At the start (main.py): remove the download an update was killed in."""
    if not getattr(sys, "frozen", False):
        return
    final = Path(sys.executable) if sys.platform == "win32" else _target()
    left = [final.with_name(final.name + ".download")]
    if sys.platform == "win32":
        left += _setup_folder().glob("*.download")
    for part in left:
        try:
            part.unlink(missing_ok=True)
        except OSError as exc:
            log.warning(f"an unfinished update couldn't be removed: {exc}")


def install(push: Callable[[dict], None]) -> None:
    """Download, verify and install the latest release, then restart.

    Reports `app_update` events: downloading (pct; `waiting` while the
    connection is away) → installing → restarting, or error. Returns only when the update didn't happen.
    """
    if not _installing.acquire(blocking=False):
        push({"status": "app_update", "stage": "error", "message": "An update is already running."})
        return
    at = {"status": "app_update", "stage": "downloading", "pct": 0, "version": ""}

    def waiting() -> None:
        push({**at, "waiting": True})

    def progress(pct: int) -> None:
        at["pct"] = pct
        push(dict(at))

    staged: Path | None = None
    kept: Path | None = None        # the version being replaced, until the new one starts
    try:
        kind, note = install_kind()
        if not kind:
            raise UpdateError(note)
        release = fetch.patiently(_latest_release, on_wait=waiting)
        at["version"] = version = _version_of(release)
        if not (version and parse_version(version) > parse_version(APP_VERSION)):
            raise UpdateError(f"MellowDLP {APP_VERSION} is already the latest version.")
        asset, sums = _release_assets(release, kind)
        if not (asset and sums):
            raise UpdateError("This release has no download for this system.")
        if kind == "tauri":
            _shell_install(version, push)
            return
        progress(0)
        expected = _expected_sha256(sums["url"], asset["name"], waiting)
        if kind == "windows-installer":
            folder = _setup_folder()
            folder.mkdir(exist_ok=True)
            final = folder / asset["name"]
        elif kind == "windows-portable":
            final = Path(sys.executable)   # a running exe can't be replaced: the helper swaps it
        else:
            final = _target()   # same folder: the swap is a rename
        staged = final.with_name(final.name + ".download")
        log.info(f"app update: downloading {asset['url']} ({asset['size']:,} bytes)")
        if fetch.download(asset["url"], staged, asset["size"], progress, on_wait=waiting) != expected:
            raise UpdateError("The download doesn't match its published checksum.")

        push({"status": "app_update", "stage": "installing", "version": version})
        if kind == "windows-installer":
            staged = staged.replace(final)
        elif kind == "windows-portable":
            final = staged = staged.replace(final.with_name(final.name + ".new"))
        else:
            staged.chmod(0o755)
            kept = _keep(final)
            os.replace(staged, final)   # the running copy keeps its open file
            staged = None
        cmd, env = helper_command(kind, final, version)
        push({"status": "app_update", "stage": "restarting", "version": version})
        log.info(f"app update: {APP_VERSION} → {version} ({kind}), restarting")
        _hand_over(cmd, env)
    except Exception as exc:
        message = str(exc) if isinstance(exc, (UpdateError, fetch.DownloadError)) else f"Update failed: {exc}"
        log.warning(f"app update failed: {exc}")
        if staged is not None:
            staged.unlink(missing_ok=True)
        if kept is not None:
            os.replace(kept, _target())
            kept.unlink(missing_ok=True)    # renaming one link of a file onto its other keeps both
        push({"status": "app_update", "stage": "error", "message": message})
    finally:
        _installing.release()
