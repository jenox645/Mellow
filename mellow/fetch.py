"""Downloading files the app installs (its own updates, yt-dlp's, ffmpeg).

Each download streams to disk with progress and comes back with its SHA-256,
to be compared with the checksum list its publisher puts next to it. A lost
connection is waited out (_wait_or_give_up) and the download goes on from
where it was.
"""
from __future__ import annotations

import hashlib
import queue
import ssl
import threading
import time
from functools import partial
from http.client import HTTPException
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .constants import (
    DOWNLOAD_CHUNK_BYTES,
    DOWNLOAD_READ_TIMEOUT_SECS,
    FETCH_CANCEL_POLL_SECS,
    FETCH_RETRIES,
    RETRY_WAIT_MAX_SECS,
    RETRY_WAIT_SECS,
)
from .version import APP_VERSION

HEADERS = {"User-Agent": f"MellowDLP/{APP_VERSION}"}
CONNECTION_LOST = "The connection was lost and didn't come back. Try again when you're online."


class DownloadError(Exception):
    """A download that can't be used; the message is shown to the user."""


class CancelledError(Exception):
    """The caller's `cancel` event was set."""


def _connection_failed(exc: Exception) -> bool:
    """Whether asking again later can help: no connection, or a server busy for a moment."""
    if isinstance(exc, HTTPError):
        return exc.code == 429 or exc.code >= 500
    return isinstance(exc, (OSError, HTTPException)) and not isinstance(
        getattr(exc, "reason", exc), ssl.SSLCertVerificationError)


def _wait_or_give_up(n: int, failure: Exception, cancel: threading.Event | None) -> None:
    """Wait before retry `n` (from 0), twice as long each time; after the last, raise."""
    if n >= FETCH_RETRIES:
        if isinstance(failure, (DownloadError, HTTPError)):
            raise failure
        raise DownloadError(CONNECTION_LOST) from failure
    secs = min(RETRY_WAIT_SECS * 2 ** n, RETRY_WAIT_MAX_SECS)
    if cancel is None:
        time.sleep(secs)
    elif cancel.wait(secs):
        raise CancelledError


def _or_cancelled(cancel: threading.Event | None, call: Callable[[], Any]) -> Any:
    """call(), unless `cancel` comes first: on a dead line it can hang until its timeout.
    It is then left to end by itself (it only reads), and nobody waits for it."""
    if cancel is None:
        return call()
    answer: queue.SimpleQueue = queue.SimpleQueue()

    def run() -> None:
        try:
            answer.put((call(), None))
        except Exception as exc:
            answer.put((None, exc))

    threading.Thread(target=run, daemon=True).start()
    while not cancel.is_set():
        try:
            value, exc = answer.get(timeout=FETCH_CANCEL_POLL_SECS)
        except queue.Empty:
            continue
        if exc is not None:
            raise exc
        return value
    raise CancelledError


def patiently(ask: Callable[[], Any], cancel: threading.Event | None = None,
              on_wait: Callable[[], None] = lambda: None) -> Any:
    """ask(), again after each wait while the connection is away (`on_wait` is told)."""
    n = 0
    while True:
        try:
            return _or_cancelled(cancel, ask)
        except Exception as exc:
            if not _connection_failed(exc):
                raise
            failure = exc
        on_wait()
        _wait_or_give_up(n, failure, cancel)
        n += 1


def read(url: str, timeout: float, cancel: threading.Event | None = None,
         on_wait: Callable[[], None] = lambda: None) -> bytes:
    """A small file, whole."""
    def ask() -> bytes:
        with urlopen(Request(url, headers=HEADERS), timeout=timeout) as resp:
            return resp.read()

    return patiently(ask, cancel, on_wait)


def text(url: str, timeout: float, cancel: threading.Event | None = None,
         on_wait: Callable[[], None] = lambda: None) -> str:
    return read(url, timeout, cancel, on_wait).decode("utf-8", "replace")


def checksum_for(sums: str, name: str) -> str | None:
    """The SHA-256 a `sha256sum`-style list gives for `name`."""
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    return None


def _open(url: str, start: int) -> Any:
    headers = {**HEADERS, "Range": f"bytes={start}-"} if start else HEADERS
    return urlopen(Request(url, headers=headers), timeout=DOWNLOAD_READ_TIMEOUT_SECS)


def download(url: str, dest: Path, size: int, on_pct: Callable[[int], None],
             cancel: threading.Event | None = None, on_wait: Callable[[], None] = lambda: None) -> str:
    """Stream `url` to `dest`; returns its sha256. Reports whole percents.

    `size` (0 when unknown) is checked: a connection that drops early must
    not leave a short file that only the checksum would catch. After a drop
    (`on_wait` is told) it goes on from there, or from the beginning when the
    server can't, or has another file by now. Raises CancelledError once `cancel` is set.
    """
    sha = hashlib.sha256()
    done = furthest = total = n = 0
    last_pct, tag = -1, None
    with open(dest, "wb") as out:
        while True:
            resp = None
            try:
                resp = _or_cancelled(cancel, partial(_open, url, done))
                if done and resp.status == 206 and (
                        resp.headers.get("ETag") != tag
                        or resp.headers.get("Content-Range") != f"bytes {done}-{total - 1}/{total}"):
                    # Another file by now (GitHub doesn't heed If-Range): its rest is no use
                    resp.close()
                    done, resp = 0, _or_cancelled(cancel, partial(_open, url, 0))
                if resp.status != 206:
                    done, sha = 0, hashlib.sha256()
                    out.seek(0)
                    out.truncate()
                    total = size or int(resp.headers.get("Content-Length") or 0)
                    tag = resp.headers.get("ETag")
                while chunk := _or_cancelled(cancel, partial(resp.read, DOWNLOAD_CHUNK_BYTES)):
                    try:
                        out.write(chunk)
                    except OSError as exc:
                        raise DownloadError(f"The download couldn't be saved: {exc.strerror or exc}") from exc
                    sha.update(chunk)
                    done += len(chunk)
                    pct = min(100, done * 100 // total) if total else 0
                    if pct > last_pct:
                        last_pct = pct
                        on_pct(pct)
                resp.close()
                if not total or done == total:
                    return sha.hexdigest()
                failure: Exception = DownloadError(
                    f"The download stopped early ({done:,} of {total:,} bytes)")
            except Exception as exc:
                if not _connection_failed(exc):
                    raise
                failure = exc
                if resp is not None:
                    resp.close()
            if done > furthest:     # the retries are for one drop, not for the whole download
                furthest, n = done, 0
            on_wait()
            _wait_or_give_up(n, failure, cancel)
            n += 1
