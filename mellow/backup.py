"""Backup & restore — zip the config JSON + DuckDB database, and import it back.

The archive contains at most two well-known members (BACKUP_MEMBERS); restore
refuses anything else, so a crafted zip can't write arbitrary paths.
"""
from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import time
import zipfile
from pathlib import Path

from . import analytics
from .config import CONFIG_PATH, write_atomic
from .constants import PRE_RESTORE_KEEP

log = logging.getLogger(__name__)

CONFIG_MEMBER = "mellow_dlp.json"
DB_MEMBER = "mellow_dlp.duckdb"
BACKUP_MEMBERS = (CONFIG_MEMBER, DB_MEMBER)
MAX_RESTORE_BYTES = 512 * 1024 * 1024  # refuse absurdly large uploads
# A DuckDB database file says so at bytes 8-11 (its storage header)
DUCKDB_MAGIC = b"DUCK"
DUCKDB_MAGIC_AT = 8


def backup_filename() -> str:
    return f"mellowdlp_backup_{time.strftime('%Y%m%d_%H%M%S')}.zip"


def create_backup() -> bytes:
    """Zip the current config + analytics DB into an in-memory archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if CONFIG_PATH.exists():
            zf.write(CONFIG_PATH, CONFIG_MEMBER)
        # The live connection locks the file on Windows and may still hold
        # recent rows in the WAL; read it with everything closed.
        with analytics.exclusive_file_access() as db_path:
            if db_path.exists():
                zf.write(db_path, DB_MEMBER)
    return buf.getvalue()


def restore_backup(data: bytes) -> dict:
    """Restore config and/or DB from an uploaded backup zip.

    Both members are checked before anything is replaced (the config is a
    JSON object, the database a DuckDB file that reads whole: it is restored as
    a fresh copy of its data, see _rebuild_database). Each replaced file is kept as a
    dated .pre-restore copy (the last PRE_RESTORE_KEEP: a second restore kept
    overwriting the only one), the new file is swapped in whole, and the
    restored database gets this version's columns (a backup from an older
    version lacked them until the next start).
    """
    if len(data) > MAX_RESTORE_BYTES:
        return {"ok": False, "error": "Backup file too large"}
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return {"ok": False, "error": "Not a valid backup zip"}

    members = [n for n in zf.namelist() if n in BACKUP_MEMBERS]
    if not members:
        return {"ok": False, "error": f"Zip contains none of {', '.join(BACKUP_MEMBERS)}"}
    # A small upload can unpack to gigabytes; the size it declares bounds what zipfile reads
    if any(zf.getinfo(name).file_size > MAX_RESTORE_BYTES for name in members):
        return {"ok": False, "error": "Backup file too large once unpacked. Nothing was replaced."}

    try:
        contents = {name: zf.read(name) for name in members}
    except (zipfile.BadZipFile, OSError, EOFError, RuntimeError) as exc:   # bad CRC, cut short, encrypted
        return {"ok": False, "error": f"Not a valid backup zip ({exc})"}
    problem = _check_members(contents)
    if not problem and DB_MEMBER in contents:
        contents[DB_MEMBER], problem = _rebuild_database(contents[DB_MEMBER])
    if problem:
        return {"ok": False, "error": problem}

    restored: list[str] = []
    try:
        if CONFIG_MEMBER in contents:
            _replace_file(CONFIG_PATH, contents[CONFIG_MEMBER])
            restored.append(CONFIG_MEMBER)
        if DB_MEMBER in contents:
            # Swap the file with every connection closed (it is locked on
            # Windows otherwise); the next query reopens the restored DB.
            with analytics.exclusive_file_access() as db_path:
                _replace_file(db_path, contents[DB_MEMBER])
                # A WAL left by the old database must not be replayed onto the new one
                Path(str(db_path) + ".wal").unlink(missing_ok=True)
            restored.append(DB_MEMBER)
            analytics.init_db()   # this version's tables and columns
    except OSError as exc:
        return {"ok": False, "error": f"Could not write restored files: {exc}", "restored": restored}
    return {"ok": True, "restored": restored}


def _check_members(contents: dict[str, bytes]) -> str | None:
    """Why the backup can't be restored, or None. Nothing is replaced until both pass."""
    if CONFIG_MEMBER in contents:
        try:
            if not isinstance(json.loads(contents[CONFIG_MEMBER]), dict):
                raise ValueError("not an object")
        except ValueError:
            return f"{CONFIG_MEMBER} in the backup isn't a MellowDLP config (not a JSON object)"
    if DB_MEMBER in contents:
        db = contents[DB_MEMBER]
        if db[DUCKDB_MAGIC_AT:DUCKDB_MAGIC_AT + len(DUCKDB_MAGIC)] != DUCKDB_MAGIC:
            return f"{DB_MEMBER} in the backup isn't a DuckDB database"
    return None


def _rebuild_database(db: bytes) -> tuple[bytes | None, str | None]:
    """The backup's database copied into a new file: (its bytes, None), or (None, why not).

    The header only says "DuckDB": a copy cut short or damaged past it was swapped in, init_db()
    then failed, and every later start of the app died on that file. Reading every row isn't
    enough either: a damaged primary-key index reads fine and breaks the first download after
    the restore. So the data is copied, row by row, into a fresh file whose indexes are built
    anew (and written in the storage format this app's databases use); a copy that can't be
    read whole is refused. A DuckDB file without the history table is some other program's."""
    import duckdb  # on first use: the server starts without it (tests/test_lean_backend.py)
    src = Path(f"{analytics.DB_PATH}.restore-src-{os.getpid()}")
    new = Path(f"{analytics.DB_PATH}.restore-new-{os.getpid()}")
    try:
        _remove_with_wal(new)
        src.write_bytes(db)
        con = analytics._open(str(new), outside_files=True)   # to ATTACH the copy
        try:
            con.execute(f"ATTACH '{_sql_text(src)}' AS backup_src (READ_ONLY)")
            tables = {r[0] for r in con.execute(
                "SELECT table_name FROM duckdb_tables() WHERE database_name = 'backup_src'").fetchall()}
            if "downloads" not in tables:
                return None, (f"{DB_MEMBER} in this backup isn't a MellowDLP database (no download history "
                              f"in it). Nothing was replaced.")
            target = con.execute("SELECT current_database()").fetchone()[0]
            con.execute(f'COPY FROM DATABASE backup_src TO "{target}"')
            con.execute("DETACH backup_src")
            con.execute("CHECKPOINT")
        finally:
            con.close()
        return new.read_bytes(), None
    except duckdb.Error as exc:
        log.warning(f"restore refused, the backup's database can't be read whole: {exc}")
        return None, "The history database in this backup is damaged or cut short. Nothing was replaced."
    except OSError as exc:
        return None, f"Couldn't read {DB_MEMBER} from the backup: {exc}"
    finally:
        _remove_with_wal(src)
        _remove_with_wal(new)


def _sql_text(path: Path) -> str:
    return str(path).replace("'", "''")


def _remove_with_wal(path: Path) -> None:
    for leftover in (path, Path(f"{path}.wal")):
        with contextlib.suppress(OSError):
            leftover.unlink(missing_ok=True)


# What follows `<name>` in a copy's name: the time of the restore, and a counter for a second one in the same second
_PRE_RESTORE_NAME = re.compile(r"\.pre-restore-(\d{8}-\d{6})(?:-(\d+))?")


def _stamp() -> str:
    """The restore's time in a copy's name (local time, to the second)."""
    return time.strftime("%Y%m%d-%H%M%S")


def _replace_file(target: Path, data: bytes) -> None:
    """Keep the current file as a dated .pre-restore copy, then swap the new one in whole."""
    if target.exists():
        stamp = _stamp()
        # Another restore within this second: the next counter after the highest one there, never a
        # number pruning freed (that copy would then look like the oldest of the second)
        taken = [order[1] for p in target.parent.glob(f"{target.name}.pre-restore-{stamp}*")
                 if (order := _copy_order(p, target)) is not None and order[0] == stamp]
        n = max(taken, default=0) + 1
        suffix = stamp if n == 1 else f"{stamp}-{n}"
        write_atomic(target.with_name(f"{target.name}.pre-restore-{suffix}"), target.read_bytes())
        _prune_pre_restore(target)
    write_atomic(target, data)


def _copy_order(copy: Path, target: Path) -> tuple[str, int] | None:
    """Where a .pre-restore copy of `target` falls in time, from its name: (stamp, n), the stamp
    `_replace_file` wrote and its counter (1 for none; `-10` after `-9`). None for a name it didn't write.

    Names, not file times: copies made within one tick of the clock (several restores in a second,
    Windows' coarse file times) have equal mtimes, and the newest could be the one pruned."""
    m = _PRE_RESTORE_NAME.fullmatch(copy.name[len(target.name):])
    return (m.group(1), int(m.group(2) or 1)) if m else None


def _prune_pre_restore(target: Path) -> None:
    """Keep the last PRE_RESTORE_KEEP copies of `target`. Files whose name `_replace_file` didn't
    write (the old single `.pre-restore`, a stray temp file) are left alone."""
    dated = [(order, p) for p in target.parent.glob(target.name + ".pre-restore-*")
             if (order := _copy_order(p, target)) is not None]
    copies = [p for _, p in sorted(dated, reverse=True)]
    for old in copies[PRE_RESTORE_KEEP:]:
        try:
            old.unlink()
        except OSError as exc:
            log.warning(f"couldn't remove {old}: {exc}")
