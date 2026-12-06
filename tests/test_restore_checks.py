"""Restoring a backup must never leave the app with a database it can't open (#147, garbage in).

The DuckDB member was only checked for its 4-byte header. A copy cut short (a download stopped
early, a full USB stick) or damaged past the header was swapped in, init_db() then failed, the
restore answered an HTML 500, and every later start of the app died on the same file."""
from __future__ import annotations

import io
import zipfile

import duckdb
import pytest

from mellow import analytics, backup, server


def _zip(members: dict[str, bytes], compression: int = zipfile.ZIP_STORED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _current_db_bytes() -> bytes:
    with analytics.exclusive_file_access() as path:
        return path.read_bytes()


def _restore(client, members: dict[str, bytes]):
    return client.post("/api/backup/restore",
                       data={"file": (io.BytesIO(_zip(members)), "backup.zip")},
                       content_type="multipart/form-data")


@pytest.fixture
def history(client):
    analytics.record_download({"url": "https://youtu.be/kept", "title": "kept", "status": "success"})
    return ["kept"]


def _titles() -> list[str]:
    return [h["title"] for h in analytics.get_history()]


def _damaged_copies(good: bytes) -> dict[str, bytes]:
    return {
        "cut in half": good[: len(good) // 2],
        "cut after the header": good[:4096],
        "header then zeros": good[:12] + b"\0" * (len(good) - 12),
        "header then noise": good[:12] + bytes((i * 131 + 7) % 256 for i in range(len(good) - 12)),
    }


@pytest.mark.parametrize("damage", ["cut in half", "cut after the header", "header then zeros",
                                    "header then noise"])
def test_a_damaged_database_is_refused_and_nothing_is_replaced(client, history, damage):
    bad = _damaged_copies(_current_db_bytes())[damage]
    assert bad[8:12] == b"DUCK"   # it passes the old header check

    r = _restore(client, {backup.DB_MEMBER: bad, backup.CONFIG_MEMBER: b'{"retries": 9}'})

    assert r.status_code == 400, r.get_data(as_text=True)
    assert "database" in r.get_json()["error"]
    assert _titles() == history                       # the history is still there
    assert server.load_config()["retries"] != 9       # and the config wasn't half-restored
    analytics.reset_connections()
    server.init_app()                                 # the next start still works
    assert _titles() == history


def test_a_duckdb_file_that_isnt_mellowdlps_is_refused(client, history, tmp_path):
    other = tmp_path / "other.duckdb"
    con = duckdb.connect(str(other))
    con.execute("CREATE TABLE notes (body TEXT)")
    con.close()

    r = _restore(client, {backup.DB_MEMBER: other.read_bytes()})

    assert r.status_code == 400
    assert "MellowDLP" in r.get_json()["error"]
    assert _titles() == history


def test_no_check_file_is_left_beside_the_database(client, history):
    _restore(client, {backup.DB_MEMBER: _damaged_copies(_current_db_bytes())["cut in half"]})
    _restore(client, {backup.DB_MEMBER: _current_db_bytes()})

    leftovers = [p.name for p in analytics.DB_PATH.parent.iterdir()
                 if p.name.startswith(analytics.DB_PATH.name) and ".restore-" in p.name]
    assert leftovers == []


def test_a_good_backup_still_restores(client, history):
    saved = _current_db_bytes()
    analytics.record_download({"url": "https://youtu.be/new", "title": "added later", "status": "success"})

    r = _restore(client, {backup.DB_MEMBER: saved})

    assert r.status_code == 200, r.get_json()
    assert _titles() == history


def test_a_member_that_unpacks_to_more_than_the_limit_is_refused_before_it_is_read(client, history,
                                                                                    monkeypatch):
    monkeypatch.setattr(backup, "MAX_RESTORE_BYTES", 1024 * 1024)
    bomb = _zip({backup.DB_MEMBER: b"\0" * (4 * 1024 * 1024)}, zipfile.ZIP_DEFLATED)
    assert len(bomb) < backup.MAX_RESTORE_BYTES        # small upload, big inside

    def read_refused(*_a, **_k):
        raise AssertionError("read a member bigger than the limit")
    monkeypatch.setattr(zipfile.ZipFile, "read", read_refused)

    r = client.post("/api/backup/restore", data={"file": (io.BytesIO(bomb), "b.zip")},
                    content_type="multipart/form-data")

    assert r.status_code == 400
    assert "too large" in r.get_json()["error"]
    assert _titles() == history


BLOCK = 256 * 1024            # DuckDB's block size; the file starts with 3 header blocks of 4 KiB
HEADER = 3 * 4096


def _many_rows_db() -> bytes:
    """A history big enough to fill several blocks (rows, their primary-key index, metadata)."""
    con = analytics.get_conn()
    con.execute("""INSERT INTO downloads (id, url, title, status, file_path)
                   SELECT nextval('downloads_seq'), 'https://youtu.be/' || i, 'Title ' || i,
                          'success', '/music/' || i || '.mp3' FROM range(20000) r(i)""")
    con.close()
    analytics.record_sync_report("/music", "complete", {"added": ["Title 1"], "archived": 2}, 3)
    return _current_db_bytes()


def _app_works() -> None:
    """What the app does with its database: start, read, write, start again."""
    analytics.reset_connections()
    server.init_app()
    analytics.get_history()
    analytics.get_stats()
    analytics.record_download({"url": "https://youtu.be/after", "title": "after", "status": "success"})
    analytics.record_sync_report("/music", "complete", {"added": [], "archived": 1}, 1)
    analytics.reset_connections()
    server.init_app()
    assert "after" in _titles()


def test_damage_anywhere_is_refused_or_harmless(client):
    """Each block of a backup's database damaged in turn: the restore refuses it and the
    history is untouched, or takes it and the app works on it, never a third way (a copy whose
    primary-key index was damaged read whole, then broke the first download after it)."""
    good = _many_rows_db()
    blocks = (len(good) - HEADER) // BLOCK
    assert blocks >= 3
    for b in range(blocks):
        for at in (64, BLOCK // 2):
            pos = HEADER + b * BLOCK + at
            bad = good[:pos] + bytes(x ^ 0xFF for x in good[pos:pos + 64]) + good[pos + 64:]
            before = len(_titles())
            r = _restore(client, {backup.DB_MEMBER: bad})
            if r.status_code == 400:
                assert len(_titles()) == before, f"block {b}: refused, yet the history changed"
            else:
                assert r.status_code == 200, f"block {b}: {r.get_data(as_text=True)[:300]}"
                _app_works()
            # back to the good database for the next round
            assert _restore(client, {backup.DB_MEMBER: good}).status_code == 200


def test_a_zip_damaged_inside_is_refused_not_a_crash(client, history):
    """A member whose bytes no longer match its CRC (a bad download of the backup) crashed the
    restore into an HTML 500."""
    payload = b'{"retries": 9, "padding": "' + b"x" * 4000 + b'"}'
    data = bytearray(_zip({backup.CONFIG_MEMBER: payload}))
    at = data.index(b"xxxx")
    data[at:at + 4] = b"yyyy"

    r = client.post("/api/backup/restore", data={"file": (io.BytesIO(bytes(data)), "b.zip")},
                    content_type="multipart/form-data")

    assert r.status_code == 400
    assert r.is_json and "Not a valid backup zip" in r.get_json()["error"]
    assert server.load_config()["retries"] != 9
