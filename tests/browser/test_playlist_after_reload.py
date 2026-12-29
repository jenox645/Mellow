"""A window reloaded in the middle of a playlist from the Feed lists what it still has to download, and ✕
skips it there; also when the app itself was killed and the download resumed. A sync's list came back, a
playlist's didn't: the Queue looked shorter than the job was."""
import json
import re
import sys

import pytest
from playwright.sync_api import expect
from test_crash_recovery import _call, _kill, _media, _start, _wait, real_data_dir
from test_paused_everywhere import _open

from mellow import config, jobs, session
from mellow.version import APP_VERSION

pytestmark = pytest.mark.browser
THEMES = pytest.mark.parametrize("theme", ["classic", "tactical"])


def _titles(rows):
    """Which of the set's items the pending list shows, by their number."""
    return [int(re.search(r"\((\d)\)", t)[1]) for t in rows.locator(".pl-queue-title").all_inner_texts()]


def _until(page, says, want, secs=10):
    for _ in range(secs * 10):
        if (said := says()) == want:
            return
        page.wait_for_timeout(100)
    assert said == want


URL_BOX, DOWNLOAD = ".url-input, .tf-url", ".info-actions .btn-primary, .tf-go"


def _analyze(page, url, count):
    page.locator(URL_BOX).fill(url)
    page.locator(URL_BOX).press("Enter")
    expect(page.locator(".pl-queue-item")).to_have_count(count, timeout=30_000)


def _download(page, url):
    _analyze(page, url, 5)
    page.locator(DOWNLOAD).first.click()
    page.get_by_role("button", name=re.compile("just download", re.I)).click()


@THEMES
def test_a_reload_in_the_middle_of_a_playlist(page, client, media_site, downloads, theme):
    page.set_default_timeout(8000)
    config.update_config(lambda c: c.update(ui_theme=theme))
    page.reload()
    page.locator(".nav-item").first.wait_for()
    _download(page, f"{media_site}/sets/middle")
    rows = page.locator("[data-tour='queue-playlist'] .pl-queue-item")
    try:
        _wait("the first saved and the third coming in",
              lambda: _media(downloads) and any(p.suffix == ".part" for p in downloads.iterdir()), 30)
        page.reload()
        _open(page, "queue")
        _until(page, lambda: _titles(rows), [3, 4, 5])      # not the finished one, not the dead one
        rows.last.locator(".pl-queue-remove").click()
        _until(page, lambda: _titles(rows), [3, 4])
        page.reload()
        _open(page, "queue")
        _until(page, lambda: _titles(rows), [3, 4])         # nor the one skipped
        assert jobs.manager.wait_idle(60)
        expect(rows).to_have_count(0)
    finally:
        client.post("/api/cancel", json={})
        jobs.manager.wait_idle(20)
    assert len(_media(downloads)) == 3


def test_another_analysis_doesnt_take_the_running_ones_items(page, client, media_site, downloads):
    """The Feed keeps its analysis over a reload; the list shown is then the running playlist's."""
    page.set_default_timeout(8000)
    _download(page, f"{media_site}/sets/middle")
    try:
        _wait("the first saved", lambda: _media(downloads), 30)
        _analyze(page, f"{media_site}/playlist", 3)
        page.reload()
        page.locator(".pl-queue-item").first.wait_for()
        assert _titles(page.locator(".pl-queue-item"))[-1] == 5         # the running one's
        expect(page.locator(".info-card")).to_contain_text(re.compile(r"PLAYLIST · 3(?=1080P)", re.I))
    finally:
        client.post("/api/cancel", json={})
        jobs.manager.wait_idle(20)


@pytest.mark.skipif(sys.platform == "win32", reason="kills the app's process group (POSIX)")
def test_a_playlist_resumed_after_a_restart(browser, media_site, tmp_path):
    from smoke_binary import app_env
    home = tmp_path / "home"
    folder = home / "Downloads"
    folder.mkdir(parents=True)
    (home / ".mellow_dlp.json").write_text(json.dumps({
        "output_dir": str(folder), "last_seen_version": APP_VERSION, "update_check_on_launch": False,
        "auto_sync_enabled": False, "keep_awake": False}), encoding="utf-8")
    env = app_env(str(home))
    url = f"{media_site}/sets/middle"
    proc, base, headers = _start(env)
    try:
        items = _call(base, headers, "/api/info", {"url": url})["items"]
        _call(base, headers, "/api/download", {"url": url, "is_playlist": True, "items": items})
        _wait("the first saved and the third coming in",
              lambda: _media(folder) and any(p.suffix == ".part" for p in folder.iterdir()), 30)
    finally:
        _kill(proc)

    proc, base, headers = _start(env, stale_port=int(base.rsplit(":", 1)[1]))
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        info = session.read_instance(real_data_dir(env) / session.INSTANCE_FILE_NAME)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.goto(f"{base}/launch?t={session.launch_token(info['secret'], info['port'])}")
        page.locator(".loading-screen, .nav-item").first.wait_for()
        page.evaluate("document.querySelector('.loading-screen')?.click()")
        page.get_by_role("button", name="RESUME ALL").click()
        _open(page, "queue")
        rows = page.locator("[data-tour='queue-playlist'] .pl-queue-item")
        _until(page, lambda: _titles(rows), [3, 4, 5])
        page.reload()
        _open(page, "queue")
        _until(page, lambda: _titles(rows), [3, 4, 5])
    finally:
        context.close()
        _kill(proc)
