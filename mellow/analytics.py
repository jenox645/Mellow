from __future__ import annotations

import contextlib
import copy
import csv
import functools
import io
import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from . import formats
from .constants import (
    DB_BUSY_WAIT_SECS,
    DUCKDB_STORAGE_VERSION,
    STATS_CACHE_SECS,
    SYNC_REPORTS_KEEP,
)

if TYPE_CHECKING:
    import duckdb

log = logging.getLogger(__name__)

DB_PATH = Path.home() / ".mellow_dlp.duckdb"

# One process-wide connection per DB file, handed out as cursors. DuckDB
# rejects opening the same file twice with different configs in one process
# (e.g. read_only vs read-write), which made Signal API queries fail while a
# download was recording. Cursors of a shared parent are safe across threads.
#
# The file is opened, and duckdb itself (a 41 MB library) imported, on the
# first use, not at start: the server listens without waiting for it. Every
# connection runs this version's migrations (_migrate) before anything gets a
# cursor of it, so no query ever sees an older schema.
_conns: dict[str, duckdb.DuckDBPyConnection] = {}
_conns_lock = threading.Lock()
# The cursors in use, and whose thread has each. A cursor keeps its database open after the shared
# connection is closed: a backup taken while the page read its stats missed the newest rows, and
# rows written after a restore went into the file it had replaced (exclusive_file_access waits)
_cursors_changed = threading.Condition(_conns_lock)
_cursors: dict[_Cursor, int] = {}
_closing = False


class _Cursor:
    """A cursor of the shared connection, counted while it is in use."""

    def __init__(self, con: duckdb.DuckDBPyConnection):
        self._con = con

    def __getattr__(self, name: str):
        return getattr(self._con, name)

    def __enter__(self) -> _Cursor:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self._con.close()
        with _cursors_changed:
            if _cursors.pop(self, None) is not None:
                _cursors_changed.notify_all()

# What get_stats reads (downloads, library, sync_log) changes only through the
# writers below, which bump this data generation when they're done; a stats
# answer computed at an older generation is never handed out again
_stats_lock = threading.Lock()
_generation = 0
_stats_cache: dict[tuple[str, int | None], tuple[int, float, dict]] = {}


def _data_changed() -> None:
    global _generation
    with _stats_lock:
        _generation += 1
        _stats_cache.clear()


def _writes(fn: Callable) -> Callable:
    """A function that changes rows get_stats reads: bump the generation once it's done
    (even when it failed halfway: some rows may have changed)."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        finally:
            _data_changed()
    return wrapper


def get_conn() -> _Cursor:
    key = str(DB_PATH)
    me = threading.get_ident()
    with _cursors_changed:
        # Not while the file is about to be closed, unless this thread's own open cursor is
        # what that waits for
        while _closing and me not in _cursors.values():
            _cursors_changed.wait()
        # Evict connections to other paths (tests repoint DB_PATH per run)
        for old_key in [k for k in _conns if k != key]:
            with contextlib.suppress(Exception):
                _conns.pop(old_key).close()
        if key not in _conns:
            con = _connect(key)
            try:
                _migrate(con)
            except BaseException:
                with contextlib.suppress(Exception):
                    con.close()
                raise
            _conns[key] = con
        cursor = _Cursor(_conns[key].cursor())
        _cursors[cursor] = me
        return cursor


def is_open() -> bool:
    """The database has been opened in this process (by its first use)."""
    with _conns_lock:
        return str(DB_PATH) in _conns


def _open(path: str, outside_files: bool = False) -> duckdb.DuckDBPyConnection:
    """One connection, in the storage format older MellowDLP versions read. It reaches no file but
    its own database, whatever a query asks for, unless `outside_files` (a restore's ATTACH)."""
    import duckdb
    # No extension is ever downloaded or loaded on demand: the ones MellowDLP uses (json, icu,
    # parquet) are built into the wheel, and a custom query naming another one's function or a
    # URL made DuckDB fetch it from the network and run it (#130)
    return duckdb.connect(path, config={"storage_compatibility_version": DUCKDB_STORAGE_VERSION,
                                        "autoinstall_known_extensions": False,
                                        "autoload_known_extensions": False,
                                        "enable_external_access": outside_files})


def _connect(path: str) -> duckdb.DuckDBPyConnection:
    """Open the database, surviving a write-ahead log DuckDB cannot replay.

    DuckDB 1.x failed to replay an ALTER TABLE on a table that has a DEFAULT
    now() column ("GetDefaultDatabase with no default database set"), and a
    WAL cut short by a crash or a full disk fails its checksum. Every later
    launch died on it. The database file itself is intact, so the WAL is
    moved aside (kept, not deleted) and the file is opened without it;
    init_db() then re-applies the migrations.
    """
    import duckdb
    try:
        return _open(path)
    except duckdb.Error as exc:
        wal = Path(path + ".wal")
        if "WAL" not in str(exc) or not wal.exists():
            raise
        aside = wal.with_name(f"{wal.name}.unreplayable-{time.strftime('%Y%m%d-%H%M%S')}")
        wal.replace(aside)
        log.warning(f"write-ahead log could not be replayed; moved to {aside.name}. "
                    f"Reason: {str(exc).splitlines()[0]}")
        return _open(path)


def _add_missing_columns(con: duckdb.DuckDBPyConnection, table: str,
                         columns: list[tuple[str, str]]) -> None:
    existing = {row[1] for row in con.execute(f"PRAGMA table_info('{table}')").fetchall()}
    for col, typ in columns:
        if col not in existing:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


def _close_all_locked() -> None:
    for key in list(_conns):
        with contextlib.suppress(Exception):
            _conns.pop(key).close()


def reset_connections() -> None:
    """Close all cached connections (the next query reopens the file)."""
    with _conns_lock:
        _close_all_locked()


@contextlib.contextmanager
def exclusive_file_access():
    """Hold the DB file closed for the duration of the block.

    DuckDB keeps the file locked on Windows while a connection is open, so
    backup/restore must read or replace it with every connection closed.
    Closing also checkpoints the WAL, so the file on disk is complete. Every
    query still running ends first (new ones wait until the block is over); one
    that takes longer than DB_BUSY_WAIT_SECS is stopped. TimeoutError when even
    that doesn't free the file.
    """
    global _closing
    me = threading.get_ident()

    def others() -> list[_Cursor]:
        return [c for c, owner in list(_cursors.items()) if owner != me]
    try:
        with _cursors_changed:
            _cursors_changed.wait_for(lambda: not _closing)
            _closing = True
            try:
                if not _cursors_changed.wait_for(lambda: not others(), DB_BUSY_WAIT_SECS):
                    for cursor in others():
                        cursor.interrupt()
                    if not _cursors_changed.wait_for(lambda: not others(), DB_BUSY_WAIT_SECS):
                        raise TimeoutError("The history database is busy. Try again in a moment.")
                _close_all_locked()
                yield Path(DB_PATH)
            finally:
                _closing = False
                _cursors_changed.notify_all()
    finally:
        _data_changed()   # a restore swaps the whole file


@_writes
def init_db() -> None:
    """Open the database now, with this version's tables and columns (any first
    use does the same: get_conn() migrates every connection it opens)."""
    get_conn().close()


def _migrate(parent: duckdb.DuckDBPyConnection) -> None:
    """This version's tables and columns, on a connection just opened (get_conn)."""
    import duckdb
    with parent.cursor() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY,
                url TEXT NOT NULL,
                title TEXT,
                uploader TEXT,
                platform TEXT,
                duration_seconds INTEGER,
                file_size_bytes BIGINT,
                format TEXT,
                quality TEXT,
                container TEXT,
                file_path TEXT,
                timestamp TIMESTAMP DEFAULT now(),
                status TEXT CHECK(status IN ('success','error','cancelled')),
                error_message TEXT,
                download_speed_avg_bps BIGINT,
                elapsed_seconds INTEGER
            )
        """)
        _add_missing_columns(con, "downloads", [
            ("download_speed_avg_bps", "BIGINT"),
            ("elapsed_seconds", "INTEGER"),
            ("thumbnail_url", "TEXT"),
            ("video_id", "TEXT"),     # the site's id of the item (re-tag matches files by it)
        ])

        con.execute("""
            CREATE TABLE IF NOT EXISTS library (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                folder TEXT,
                folder_name TEXT,
                use_subfolder BOOLEAN DEFAULT true,
                quality TEXT DEFAULT '1080p',
                mode TEXT DEFAULT 'VIDEO',
                embed_thumbnail BOOLEAN DEFAULT true,
                embed_chapters BOOLEAN DEFAULT true,
                embed_metadata BOOLEAN DEFAULT true,
                embed_subs BOOLEAN DEFAULT false,
                sub_langs TEXT DEFAULT 'en',
                sponsorblock BOOLEAN DEFAULT false,
                filename_template TEXT DEFAULT '',
                sync_mode TEXT DEFAULT 'add',
                last_synced TIMESTAMP,
                created_at TIMESTAMP DEFAULT now()
            )
        """)
        _add_missing_columns(con, "library", [
            ("container", "TEXT DEFAULT 'mp4'"),
            ("audio_format", "TEXT DEFAULT 'mp3'"),
            # One column per download toggle: a new toggle needs no edit here
            *((key, f"BOOLEAN DEFAULT {str(default).lower()}")
              for key, default in formats.TOGGLES.items()),
        ])

        con.execute("""
            CREATE TABLE IF NOT EXISTS sync_log (
                id INTEGER PRIMARY KEY,
                library_id TEXT,
                synced_at TIMESTAMP DEFAULT now(),
                new_items INTEGER,
                skipped INTEGER,
                errors INTEGER,
                duration_seconds INTEGER
            )
        """)
        _add_missing_columns(con, "sync_log", [("duration_seconds", "INTEGER")])
        # What each vault/library sync of a folder did, item by item
        con.execute("""
            CREATE TABLE IF NOT EXISTS sync_reports (
                id INTEGER PRIMARY KEY,
                folder TEXT NOT NULL,
                finished_at TIMESTAMP DEFAULT now(),
                status TEXT,
                duration_seconds INTEGER,
                details TEXT
            )
        """)
        con.execute("CREATE SEQUENCE IF NOT EXISTS downloads_seq START 1")
        con.execute("CREATE SEQUENCE IF NOT EXISTS sync_log_seq START 1")
        con.execute("CREATE SEQUENCE IF NOT EXISTS sync_reports_seq START 1")
        # Flush schema changes into the database file now: an ALTER TABLE left
        # in the WAL is exactly what DuckDB cannot replay (see _connect), and
        # a desktop app is often killed rather than closed.
        with contextlib.suppress(duckdb.Error):
            con.execute("CHECKPOINT")


@_writes
def record_download(meta: dict) -> None:
    with get_conn() as con:
        con.execute("""
            INSERT INTO downloads (
                id, url, title, uploader, platform, duration_seconds,
                file_size_bytes, format, quality, container, file_path,
                status, error_message, download_speed_avg_bps, elapsed_seconds,
                thumbnail_url, video_id
            ) VALUES (nextval('downloads_seq'),?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, [
            meta.get("url", ""),
            meta.get("title"),
            meta.get("uploader"),
            meta.get("platform"),
            meta.get("duration_seconds"),
            meta.get("file_size_bytes"),
            meta.get("format"),
            meta.get("quality"),
            meta.get("container"),
            meta.get("file_path"),
            meta.get("status", "success"),
            meta.get("error_message"),
            meta.get("download_speed_avg_bps"),
            meta.get("elapsed_seconds"),
            meta.get("thumbnail_url"),
            meta.get("video_id"),
        ])


_DAY = "strftime(timestamp,'%Y-%m-%d')"


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list, *keys: str) -> list[dict]:
    """A query's rows as dicts with these keys, in column order."""
    return [dict(zip(keys, r)) for r in con.execute(sql, params).fetchall()]


def _iso(ts: Any) -> str | None:
    return str(ts) if ts else None


def get_stats(time_range: str = "30d") -> dict[str, Any]:
    """Everything the Analytics page shows, for the last 7 or 30 days or "all".

    Kept until the data changes (_writes) or STATS_CACHE_SECS pass; each caller gets its own copy."""
    days = {"7d": 7, "30d": 30}.get(time_range)
    key = (str(DB_PATH), days)
    with _stats_lock:
        generation = _generation
        hit = _stats_cache.get(key)
    if hit and hit[0] == generation and time.monotonic() - hit[1] < STATS_CACHE_SECS:
        return copy.deepcopy(hit[2])
    started = time.monotonic()
    stats = _compute_stats(days)
    with _stats_lock:
        if _generation == generation:   # nothing was written while it was computed
            _stats_cache[key] = (generation, started, stats)
    return copy.deepcopy(stats)


def _compute_stats(days: int | None) -> dict[str, Any]:
    # `where` narrows a query to the range; it goes after a WHERE clause
    where = "AND timestamp >= ?" if days else ""
    params: list = [datetime.now() - timedelta(days=days)] if days else []
    with get_conn() as con:
        return {
            **_stats_totals(con, where, params),
            **_stats_breakdowns(con, where, params),
            **_stats_timelines(con, where, params),
            **_stats_recent(con, where, params),
        }


def _stats_totals(con: duckdb.DuckDBPyConnection, where: str, params: list) -> dict[str, Any]:
    """Counts, sizes, speeds and the success rate."""
    count, size, duration = con.execute(f"""
        SELECT COUNT(*), COALESCE(SUM(file_size_bytes),0), COALESCE(SUM(duration_seconds),0)
        FROM downloads WHERE status='success' {where}
    """, params).fetchone()
    avg_speed, peak_speed = con.execute(f"""
        SELECT AVG(download_speed_avg_bps), MAX(download_speed_avg_bps)
        FROM downloads WHERE status='success' AND download_speed_avg_bps IS NOT NULL {where}
    """, params).fetchone()
    statuses = dict(con.execute(f"""
        SELECT status, COUNT(*) FROM downloads WHERE status IS NOT NULL {where} GROUP BY status
    """, params).fetchall())
    return {
        "total_downloads": count,
        "total_size_bytes": size,
        "total_duration_seconds": int(duration or 0),
        "library_playlists": con.execute("SELECT COUNT(*) FROM library").fetchone()[0],
        "avg_speed_bps": avg_speed or 0,
        "peak_speed_bps": peak_speed or 0,
        "status_counts": statuses,
        "success_rate": _success_rate(statuses),
    }


def _success_rate(statuses: dict[str, int]) -> float | None:
    """Percent of downloads that worked. One the user cancelled didn't fail."""
    attempts = sum(n for status, n in statuses.items() if status != "cancelled")
    return round(statuses.get("success", 0) / attempts * 100, 1) if attempts else None


def _stats_breakdowns(con: duckdb.DuckDBPyConnection, where: str, params: list) -> dict[str, Any]:
    """Successful downloads split by platform, format, uploader and time of day."""
    def by(column: str, key: str, value: str = "COUNT(*)", value_key: str = "count",
           limit: str = "") -> list[dict]:
        return _rows(con, f"""
            SELECT {column}, {value} AS v FROM downloads
            WHERE status='success' AND {column} IS NOT NULL {where}
            GROUP BY {column} ORDER BY v DESC {limit}
        """, params, key, value_key)

    by_hour = dict(con.execute(f"""
        SELECT EXTRACT(hour FROM timestamp)::INTEGER, COUNT(*)
        FROM downloads WHERE status='success' {where} GROUP BY 1
    """, params).fetchall())
    by_dow_hour = {(d, h): n for d, h, n in con.execute(f"""
        SELECT EXTRACT(dow FROM timestamp)::INTEGER, EXTRACT(hour FROM timestamp)::INTEGER, COUNT(*)
        FROM downloads WHERE status='success' {where} GROUP BY 1, 2
    """, params).fetchall()}
    return {
        "by_platform": by("platform", "platform"),
        "by_format": by("format", "format"),
        "top_uploaders": by("uploader", "uploader", limit="LIMIT 10"),
        "storage_by_format": by("format", "format", "COALESCE(SUM(file_size_bytes),0)", "bytes"),
        "hourly_activity": [by_hour.get(h, 0) for h in range(24)],
        # 7 rows (Sun..Sat, DuckDB's dow) × 24 hours
        "dow_hourly": [[by_dow_hour.get((d, h), 0) for h in range(24)] for d in range(7)],
    }


def _stats_timelines(con: duckdb.DuckDBPyConnection, where: str, params: list) -> dict[str, Any]:
    """Day-by-day series for the charts."""
    def per_day(value: str, status: str = "success", extra: str = "") -> list[tuple]:
        return con.execute(f"""
            SELECT {_DAY} AS day, {value} FROM downloads
            WHERE status='{status}' {extra} {where} GROUP BY day ORDER BY day
        """, params).fetchall()

    growth = con.execute(f"""
        SELECT day, SUM(sz) OVER (ORDER BY day) FROM (
            SELECT {_DAY} AS day, COALESCE(SUM(file_size_bytes),0) AS sz
            FROM downloads WHERE status='success' {where} GROUP BY day
        ) ORDER BY day
    """, params).fetchall()
    return {
        "by_day_last_30": [{"day": d, "count": n} for d, n in per_day("COUNT(*)")],
        "failures_by_day": [{"day": d, "count": n} for d, n in per_day("COUNT(*)", status="error")],
        "storage_growth": [{"day": d, "bytes": int(b or 0)} for d, b in growth],
        "speed_by_day": [{"day": d, "avg_bps": int(v or 0)} for d, v in per_day(
            "AVG(download_speed_avg_bps)", extra="AND download_speed_avg_bps IS NOT NULL")],
    }


def _stats_recent(con: duckdb.DuckDBPyConnection, where: str, params: list) -> dict[str, Any]:
    """The latest downloads, errors (any time) and sync runs."""
    records = _rows(con, f"""
        SELECT id, title, url, platform, format, quality, file_size_bytes, timestamp, status
        FROM downloads WHERE status='success' {where} ORDER BY timestamp DESC LIMIT 10
    """, params, "id", "title", "url", "platform", "format", "quality", "file_size_bytes",
        "timestamp", "status")
    errors = _rows(con, """
        SELECT title, url, error_message, timestamp FROM downloads
        WHERE status='error' ORDER BY timestamp DESC LIMIT 10
    """, [], "title", "url", "error_message", "timestamp")
    syncs = _rows(con, """
        SELECT sl.synced_at, COALESCE(l.name, sl.library_id), sl.new_items, sl.skipped,
               sl.errors, sl.duration_seconds
        FROM sync_log sl LEFT JOIN library l ON l.id = sl.library_id
        ORDER BY sl.synced_at DESC LIMIT 10
    """, [], "synced_at", "name", "new_items", "skipped", "errors", "duration_seconds")
    for row in records + errors:
        row["timestamp"] = _iso(row["timestamp"])
    for row in syncs:
        row["synced_at"] = _iso(row["synced_at"])
    return {"recent_records": records, "recent_errors": errors, "sync_runs": syncs}


def get_wrapped(year: int) -> dict:
    """Year-in-review stats for the Wrapped card — one pass over downloads."""
    with get_conn() as con:
        r = con.execute("""
            SELECT COUNT(*),
                   COALESCE(SUM(file_size_bytes), 0),
                   COALESCE(SUM(duration_seconds), 0)
            FROM downloads
            WHERE status='success' AND EXTRACT(year FROM timestamp) = ?
        """, [year]).fetchone()
        total, size_bytes, duration = (r or (0, 0, 0))

        top_uploaders = con.execute("""
            SELECT uploader, COUNT(*) as cnt FROM downloads
            WHERE status='success' AND uploader IS NOT NULL
              AND EXTRACT(year FROM timestamp) = ?
            GROUP BY uploader ORDER BY cnt DESC LIMIT 5
        """, [year]).fetchall()

        by_month = con.execute("""
            SELECT EXTRACT(month FROM timestamp)::INTEGER as m, COUNT(*) as cnt
            FROM downloads WHERE status='success' AND EXTRACT(year FROM timestamp) = ?
            GROUP BY m ORDER BY m
        """, [year]).fetchall()

        busiest_day = con.execute("""
            SELECT strftime(timestamp, '%Y-%m-%d') as day, COUNT(*) as cnt
            FROM downloads WHERE status='success' AND EXTRACT(year FROM timestamp) = ?
            GROUP BY day ORDER BY cnt DESC LIMIT 1
        """, [year]).fetchone()

        statuses = con.execute("""
            SELECT status, COUNT(*) FROM downloads
            WHERE EXTRACT(year FROM timestamp) = ?
            GROUP BY status
        """, [year]).fetchall()

        fmt_split = con.execute("""
            SELECT COALESCE(format, 'video'), COUNT(*) FROM downloads
            WHERE status='success' AND EXTRACT(year FROM timestamp) = ?
            GROUP BY 1
        """, [year]).fetchall()

    month_map = {row[0]: row[1] for row in by_month}
    st_map = {row[0]: row[1] for row in statuses if row[0] is not None}
    return {
        "year": year,
        "total_downloads": total,
        "total_size_bytes": int(size_bytes),
        "total_duration_seconds": int(duration),
        "top_uploaders": [{"uploader": r[0], "count": r[1]} for r in top_uploaders],
        "monthly": [month_map.get(m, 0) for m in range(1, 13)],
        "busiest_day": {"day": busiest_day[0], "count": busiest_day[1]} if busiest_day else None,
        "success_rate": _success_rate(st_map),
        "format_split": {r[0]: r[1] for r in fmt_split},
    }


def get_history(
    limit: int = 50,
    offset: int = 0,
    type_filter: str | None = None,
    search: str | None = None,
) -> list[dict]:
    conditions: list[str] = []
    params: list[Any] = []
    if type_filter and type_filter != "all":
        conditions.append("format = ?")
        params.append(type_filter)
    if search:
        conditions.append("(title ILIKE ? OR url ILIKE ? OR uploader ILIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like])
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    with get_conn() as con:
        rows = con.execute(f"""
            SELECT id, url, title, uploader, platform,
                   duration_seconds, file_size_bytes, format,
                   quality, container, file_path, timestamp,
                   status, error_message
            FROM downloads {where}
            ORDER BY timestamp DESC LIMIT ? OFFSET ?
        """, params + [limit, offset]).fetchall()
    return [
        {
            "id": r[0], "url": r[1], "title": r[2], "uploader": r[3],
            "platform": r[4], "duration_seconds": r[5], "file_size_bytes": r[6],
            "format": r[7], "quality": r[8], "container": r[9],
            "file_path": r[10],
            "timestamp": str(r[11]) if r[11] else None,
            "status": r[12], "error_message": r[13],
        }
        for r in rows
    ]


@_writes
def delete_history(
    ids: list[int] | None = None,
    older_than_days: int | None = None,
    delete_all: bool = False,
) -> int:
    with get_conn() as con:
        if delete_all:
            result = con.execute("SELECT COUNT(*) FROM downloads").fetchone()
            count = result[0] if result else 0
            con.execute("DELETE FROM downloads")
            return count
        if older_than_days is not None:
            cutoff = datetime.now() - timedelta(days=int(older_than_days))
            result = con.execute(
                "SELECT COUNT(*) FROM downloads WHERE timestamp < ?", [cutoff]
            ).fetchone()
            count = result[0] if result else 0
            con.execute("DELETE FROM downloads WHERE timestamp < ?", [cutoff])
            return count
        if ids:
            placeholders = ",".join(["?" for _ in ids])
            result = con.execute(
                f"SELECT COUNT(*) FROM downloads WHERE id IN ({placeholders})", ids
            ).fetchone()
            count = result[0] if result else 0
            con.execute(f"DELETE FROM downloads WHERE id IN ({placeholders})", ids)
            return count
    return 0


def sources_of(file_path: str) -> list[tuple[str, str | None]]:
    """(source URL, item id) of every download the history records as `file_path`."""
    try:
        with get_conn() as con:
            return [(url or "", vid) for url, vid in con.execute(
                "SELECT url, video_id FROM downloads WHERE file_path = ?", [file_path]).fetchall()]
    except Exception:
        return []


def downloads_of_id(folder: Path, video_id: str) -> list[tuple[str, str]]:
    """(source URL, title) of the downloads in `folder` and below whose item had this id,
    their files still there or not."""
    prefix = str(folder).lower().replace("\\", "/").rstrip("/") + "/"
    try:
        with get_conn() as con:
            return [(url or "", title or "") for url, title in con.execute(
                "SELECT url, title FROM downloads WHERE status = 'success' AND video_id = ? "
                "AND starts_with(replace(lower(file_path), '\\', '/'), ?)", [video_id, prefix]).fetchall()]
    except Exception:
        return []


def is_recorded(file_path: str) -> bool:
    """Whether the history has a successful download saved as `file_path`."""
    with get_conn() as con:
        return con.execute("SELECT 1 FROM downloads WHERE file_path = ? AND status = 'success' LIMIT 1",
                           [file_path]).fetchone() is not None


def find_previous_download(urls: list[str], video_id: str | None = None) -> dict | None:
    """Latest successful download of the same video, or None.

    Matches any of the given URLs exactly; for a YouTube id also any history URL
    that contains it, since the same video arrives as watch?v=, youtu.be/ or a
    playlist entry URL. (Only YouTube's: a plain link's id is its last part, and
    ".../master-720p.mp4" is 11 characters too.)
    """
    urls = [u for u in urls if u]
    if not urls and not video_id:
        return None
    conditions = ["url = ?"] * len(urls)
    params: list[Any] = list(urls)
    if video_id and len(video_id) == 11 and any("youtu" in u for u in urls):
        conditions.append("url LIKE ?")
        params.append(f"%{video_id}%")
    if not conditions:
        return None
    with get_conn() as con:
        row = con.execute(f"""
            SELECT title, file_path, timestamp FROM downloads
            WHERE status = 'success' AND file_path IS NOT NULL
              AND ({' OR '.join(conditions)})
            ORDER BY timestamp DESC LIMIT 1
        """, params).fetchone()
    if not row:
        return None
    title, file_path, ts = row
    return {
        "title": title,
        "file_path": file_path,
        "timestamp": str(ts) if ts else None,
        "exists": bool(file_path) and Path(file_path).is_file(),
    }


@_writes
def delete_history_by_path(file_path: str) -> int:
    """Delete download rows whose file_path matches (used by vault file delete)."""
    if not file_path:
        return 0
    with get_conn() as con:
        result = con.execute(
            "SELECT COUNT(*) FROM downloads WHERE file_path = ?", [file_path]
        ).fetchone()
        count = result[0] if result else 0
        if count:
            con.execute("DELETE FROM downloads WHERE file_path = ?", [file_path])
    return count


# Leading "-- line" and "/* block */" comments, skipped when checking what
# kind of statement a query is
_LEADING_SQL_COMMENTS = re.compile(r"\A(?:\s+|--[^\n]*(?:\n|\Z)|/\*.*?\*/)*", re.DOTALL)


# What a custom query may read (#130): MellowDLP's own tables and the query's own CTEs. A single
# SELECT can otherwise read any file (read_text, read_blob, read_csv, FROM '<path>'), list
# folders (glob), the settings and databases (duckdb_settings(), duckdb_databases()) or run
# another query (query()). Table functions that only make rows are fine
QUERY_TABLES = ("downloads", "library", "sync_log", "sync_reports")
_QUERY_TABLE_FUNCTIONS = frozenset({"range", "generate_series", "unnest"})
_SHOW_LISTS = frozenset({'"tables"', "__show_tables_expanded"})   # SHOW TABLES, SHOW ALL TABLES
# Plain functions that see past the tables: one plans SQL handed to it as text (and its errors quoted
# the file that SQL named, line by line), the others read settings or write the log
_REFUSED_FUNCTIONS = frozenset({"json_serialize_plan", "current_setting", "getvariable", "write_log"})
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _fold(name) -> str:
    """A name as DuckDB compares it. str.lower() makes a "k" of the Kelvin sign too: a CTE
    named with one passed for the file DuckDB then opened."""
    return str(name or "").translate(_ASCII_LOWER)


def _outside_reference(con, sql: str) -> str | None:
    """What the query reads besides QUERY_TABLES and its CTEs, as a message; None when nothing.

    Walks DuckDB's own parse tree (json_serialize_sql): every table, table function and
    DESCRIBE/SUMMARIZE in it, subqueries included. A CTE counts only where it is in scope: the
    entries after it, its WITH's own query and, when it is recursive, the part after UNION.
    Not its own body: DuckDB reads `WITH "<file>" AS (SELECT * FROM "<file>")` from the file.
    And only by its bare name: `main.<name>` and SHOW <name> are never the CTE.
    """
    tree = json.loads(con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0])
    if tree.get("error"):
        return tree.get("error_message") or "This query can't be checked."
    found: list[str] = []

    def check(node: dict, scope: frozenset) -> None:
        kind = node.get("type")
        if kind in ("BASE_TABLE", "SHOW_REF"):
            name = node.get("table_name") or ""
            qualified = node.get("catalog_name") or node.get("schema_name") not in ("", "main", None)
            if kind == "SHOW_REF" and (not name or name in _SHOW_LISTS):
                return       # DESCRIBE <query> (its query is walked) or SHOW TABLES
            ctes = scope if kind == "BASE_TABLE" and not node.get("schema_name") else frozenset()
            if qualified or (_fold(name) not in QUERY_TABLES and _fold(name) not in ctes):
                found.append(name)
        elif kind == "TABLE_FUNCTION":
            fn = (node.get("function") or {}).get("function_name") or ""
            if _fold(fn) not in _QUERY_TABLE_FUNCTIONS:
                found.append(fn + "()")
        elif node.get("class") == "FUNCTION" and _fold(node.get("function_name")) in _REFUSED_FUNCTIONS:
            found.append(node["function_name"] + "()")

    def walk(node, scope: frozenset) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, scope)
            return
        if not isinstance(node, dict):
            return
        ctes = node.get("cte_map")
        if isinstance(ctes, dict) and ctes.get("map"):
            inner = set(scope)
            for entry in ctes["map"]:
                walk(entry.get("value"), frozenset(inner))
                inner.add(_fold(entry.get("key")))
            scope = frozenset(inner)
        check(node, scope)
        recursive = node.get("type") == "RECURSIVE_CTE_NODE"
        for key, value in node.items():
            if key != "cte_map":
                own = {_fold(node.get("cte_name"))} if recursive and key == "right" else set()
                walk(value, scope | own)

    walk(tree.get("statements"), frozenset())
    if not found:
        return None
    return (f"Only MellowDLP's own tables can be read here ({', '.join(QUERY_TABLES)}), "
            f"not {found[0]}.")


def run_query(sql: str) -> dict:
    stripped = sql.strip()
    body = _LEADING_SQL_COMMENTS.sub("", stripped, count=1)
    first_word = body.split(None, 1)[0].upper() if body else ""
    if first_word not in ("SELECT", "WITH"):
        return {"error": "Only SELECT statements (including WITH ... SELECT) are permitted.",
                "columns": [], "rows": [], "time_ms": 0}
    # Only the first word was checked: "SELECT 1; COMMIT; COPY … TO 'file'" ran
    # all three (COMMIT ended the rolled-back transaction, COPY wrote a file).
    # DuckDB's own parser says how many statements there are, and of what kind
    import duckdb
    try:
        statements = duckdb.extract_statements(stripped)
    except Exception as exc:
        return {"error": str(exc), "columns": [], "rows": [], "time_ms": 0}
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        return {"error": "One SELECT statement at a time (no ';' followed by another statement).",
                "columns": [], "rows": [], "time_ms": 0}
    t0 = time.monotonic()
    try:
        # Shared connection (a separate read_only connection conflicts with the
        # process-wide read-write one). Run inside a rolled-back transaction so
        # anything that slips past the SELECT/WITH check can't persist writes.
        with get_conn() as con:
            outside = _outside_reference(con, stripped)
            if outside:
                return {"error": outside, "columns": [], "rows": [], "time_ms": 0}
            con.begin()
            try:
                res = con.execute(stripped)
                columns = [d[0] for d in res.description] if res.description else []
                rows = res.fetchall()
            finally:
                with contextlib.suppress(Exception):
                    con.rollback()
        elapsed = round((time.monotonic() - t0) * 1000, 1)
        return {
            "columns": columns,
            "rows": [list(r) for r in rows],
            "time_ms": elapsed,
            "row_count": len(rows),
            "error": None,
        }
    except Exception as exc:
        return {"error": str(exc), "columns": [], "rows": [], "time_ms": 0}


def export_csv() -> str:
    with get_conn() as con:
        rows = con.execute("""
            SELECT id, url, title, uploader, platform, duration_seconds,
                   file_size_bytes, format, quality, container, file_path,
                   timestamp, status, error_message,
                   download_speed_avg_bps, elapsed_seconds
            FROM downloads ORDER BY timestamp DESC
        """).fetchall()
    cols = [
        "id","url","title","uploader","platform","duration_seconds",
        "file_size_bytes","format","quality","container","file_path",
        "timestamp","status","error_message","download_speed_avg_bps","elapsed_seconds",
    ]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def vacuum() -> None:
    with get_conn() as con:
        con.execute("VACUUM")


def get_db_size() -> int:
    try:
        return DB_PATH.stat().st_size
    except OSError:
        return 0


@_writes
def record_sync_log(
    library_id: str, new_items: int, skipped: int, errors: int, duration_seconds: int = 0
) -> None:
    with contextlib.suppress(Exception):
        with get_conn() as con:
            con.execute("""
                INSERT INTO sync_log (id, library_id, new_items, skipped, errors, duration_seconds)
                VALUES (nextval('sync_log_seq'),?,?,?,?,?)
            """, [library_id, new_items, skipped, errors, duration_seconds])


def record_sync_report(folder: str, status: str, report: dict, duration_seconds: int,
                       error: str | None = None) -> None:
    """Store what a sync of `folder` did; keeps the last SYNC_REPORTS_KEEP per folder.

    report: {"added": [titles], "failed": [{message, url, title, hint}],
             "filtered": [titles], "archived": count}
    """
    details = json.dumps({**report, "error": error})
    with get_conn() as con:
        con.execute(
            "INSERT INTO sync_reports (id, folder, status, duration_seconds, details) "
            "VALUES (nextval('sync_reports_seq'), ?, ?, ?, ?)",
            [folder, status, duration_seconds, details])
        con.execute("""
            DELETE FROM sync_reports WHERE folder = ? AND id NOT IN (
                SELECT id FROM sync_reports WHERE folder = ? ORDER BY id DESC LIMIT ?)
        """, [folder, folder, SYNC_REPORTS_KEEP])


def recent_sync_outcomes(folder: str) -> list[tuple[str, float]]:
    """(status, seconds since) of the folder's last syncs, newest first (below 0:
    one finished while the clock was ahead of what it says now)."""
    return recent_sync_outcomes_of([folder]).get(folder, [])


def recent_sync_outcomes_of(folders: list[str]) -> dict[str, list[tuple[str, float]]]:
    """recent_sync_outcomes() of many folders in one query (the vault's cards:
    one query per linked folder took 2 ms each, 400 ms for 200 folders)."""
    if not folders:
        return {}
    try:
        with get_conn() as con:
            # The age is worked out by DuckDB, which also stamped finished_at
            rows = con.execute(
                "SELECT folder, status, epoch(CAST(now() AS TIMESTAMP)) - epoch(finished_at) FROM sync_reports "
                "WHERE list_contains(?, folder) ORDER BY id DESC", [list(folders)]).fetchall()
    except Exception:
        return {}
    outcomes: dict[str, list[tuple[str, float]]] = {}
    for folder, status, age in rows:
        # Negative: stamped by a clock that was ahead then (scheduler.hold_off decides)
        outcomes.setdefault(folder, []).append((status, float(age or 0)))
    return outcomes


def get_sync_report(folder: str) -> dict | None:
    """The latest sync report for a folder, or None."""
    with get_conn() as con:
        row = con.execute(
            "SELECT finished_at, status, duration_seconds, details FROM sync_reports "
            "WHERE folder = ? ORDER BY id DESC LIMIT 1", [folder]).fetchone()
    if not row:
        return None
    finished_at, status, duration, details = row
    return {"finished_at": str(finished_at) if finished_at else None, "status": status,
            "duration_seconds": duration, **json.loads(details or "{}")}


# Library columns besides the toggles (formats.TOGGLES), in upsert order
_LIBRARY_COLUMNS = (
    "id", "name", "url", "folder", "folder_name", "use_subfolder", "quality", "mode",
    "sub_langs", "filename_template", "sync_mode", "last_synced", "created_at",
    "container", "audio_format",
)
_LIBRARY_DEFAULTS = {
    "use_subfolder": True, "quality": "1080p", "mode": "VIDEO", "sub_langs": "en",
    "filename_template": "", "sync_mode": "add", "container": "mp4", "audio_format": "mp3",
}


def get_library_entries() -> list[dict]:
    with get_conn() as con:
        cur = con.execute("SELECT * FROM library ORDER BY created_at DESC")
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
    entries = []
    for row in rows:
        entry = {k: row.get(k) for k in _LIBRARY_COLUMNS}
        entry["container"] = entry["container"] or "mp4"
        entry["audio_format"] = entry["audio_format"] or "mp3"
        for k in ("last_synced", "created_at"):
            entry[k] = str(entry[k]) if entry[k] else None
        entries.append({**entry, **formats.toggles(row)})
    return entries


def get_library_entry(entry_id: str) -> dict | None:
    return next((e for e in get_library_entries() if e["id"] == entry_id), None)


@_writes
def upsert_library_entry(entry: dict) -> None:
    columns = (*_LIBRARY_COLUMNS, *formats.TOGGLES)
    values = {**{k: entry.get(k, _LIBRARY_DEFAULTS.get(k)) for k in _LIBRARY_COLUMNS},
              **formats.toggles(entry)}
    updates = ", ".join(f"{c}=excluded.{c}" for c in columns if c not in ("id", "created_at"))
    with get_conn() as con:
        con.execute(
            f"INSERT INTO library ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))}) "
            f"ON CONFLICT (id) DO UPDATE SET {updates}",
            [values[c] for c in columns])


@_writes
def move_paths(mapper: Callable[[str], str | None]) -> int:
    """A folder moved (folder_move): rewrite the download history's file
    paths and the sync reports' folders that `mapper` maps to a new path.
    Returns how many rows changed."""
    changed = 0
    with get_conn() as con:
        for table, column in (("downloads", "file_path"), ("sync_reports", "folder")):
            rows = con.execute(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL").fetchall()
            updates = [(new, row_id) for row_id, old in rows if (new := mapper(old))]
            if updates:
                con.executemany(f"UPDATE {table} SET {column} = ? WHERE id = ?", updates)
            changed += len(updates)
    return changed


@_writes
def delete_library_entry(entry_id: str) -> None:
    with get_conn() as con:
        con.execute("DELETE FROM library WHERE id = ?", [entry_id])


@_writes
def update_library_last_synced(entry_id: str) -> None:
    with get_conn() as con:
        con.execute("UPDATE library SET last_synced = now() WHERE id = ?", [entry_id])
