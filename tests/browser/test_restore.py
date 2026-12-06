"""Config → RESTORE with a damaged backup, in the real page (#147).

A backup whose database was cut short passed the header check: it was swapped in, the restore
crashed, and the app couldn't start again. Now the page says what's wrong and nothing changes."""
from __future__ import annotations

import io
import re
import zipfile

import pytest

from mellow import analytics, backup

pytestmark = pytest.mark.browser


def _backup_zip(db: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(backup.DB_MEMBER, db)
    return buf.getvalue()


def _restore(page, data: bytes, tmp_path, name: str) -> str:
    upload = tmp_path / name
    upload.write_bytes(data)
    page.locator('input[type="file"][accept=".zip"]').set_input_files(str(upload))
    toast = page.locator(".notif", has_text=re.compile("Restore Failed|Backup Restored"))
    toast.last.wait_for(timeout=15_000)
    return toast.last.inner_text()


def test_a_damaged_backup_is_refused_with_a_reason_and_a_good_one_restores(page, tmp_path):
    analytics.record_download({"url": "https://youtu.be/kept", "title": "kept", "status": "success"})
    with analytics.exclusive_file_access() as path:
        good = path.read_bytes()
    page.locator(".nav-item", has_text=re.compile("config", re.I)).first.click()

    text = _restore(page, _backup_zip(good[: len(good) // 2]), tmp_path, "cut.zip")

    assert "Restore Failed" in text
    assert "damaged or cut short" in text and "Nothing was replaced" in text
    assert [h["title"] for h in analytics.get_history()] == ["kept"]

    analytics.record_download({"url": "https://youtu.be/later", "title": "later", "status": "success"})
    page.locator(".notif").last.wait_for(state="detached", timeout=15_000)
    text = _restore(page, _backup_zip(good), tmp_path, "good.zip")

    assert "Backup Restored" in text
    assert [h["title"] for h in analytics.get_history()] == ["kept"]
