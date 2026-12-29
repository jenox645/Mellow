"""A window that is reloaded (or opened again from the tray) shows what finished and what failed, and a
running sync's list, like the window that was there: they were the page's own, so a reload said
FAILED 0 above a job that said FAILED. And what is retried leaves FAILED."""
import re
import time

import pytest
from test_paused_everywhere import _open, _stats

from mellow import config, jobs

pytestmark = pytest.mark.browser
THEMES = pytest.mark.parametrize("theme", ["classic", "tactical"])


def _tab(page, name):
    page.locator("[data-tour='queue-playlist'] .q-tab, [data-tour='queue-playlist'] button", has_text=re.compile(name, re.I)).first.click()


def _until(page, says, want, secs=6):
    deadline = time.monotonic() + secs
    while (said := says()) != want and time.monotonic() < deadline:
        page.wait_for_timeout(150)
    assert said == want


def _start(page, client, theme):
    page.set_default_timeout(6000)
    config.update_config(lambda c: c.update(ui_theme=theme))
    page.reload()
    _open(page, "queue")


@THEMES
def test_a_reload_keeps_what_finished_and_failed(page, client, downloads, media_site, theme):
    _start(page, client, theme)
    before_us = {j["id"] for j in jobs.manager.status()["jobs"]}     # the list has earlier tests' jobs too
    for name in ("clip", "none"):
        client.post("/api/download", json={"url": f"{media_site}/{name}.mp4", "output_dir": str(downloads)})
    assert jobs.manager.wait_idle(20)
    _until(page, lambda: _stats(page), [0, 0, 0, 1])

    def lists():
        out = []
        for tab in ("completed", "failed"):
            _tab(page, tab)
            text = page.locator("[data-tour='queue-playlist']").inner_text()
            out.append((bool(re.search(r"^clip$", text, re.M | re.I)), len(re.findall(r"\bRETRY\b", text))))
        return out
    before = [(True, 0), (False, 1)]     # each in its own tab
    _until(page, lists, before)
    page.reload()
    _open(page, "queue")
    _until(page, lambda: _stats(page), [0, 0, 0, 1])
    _until(page, lists, before)

    # RETRY: the failed one runs again, and is listed once, as what it is now
    def ours():
        return [(j["id"], j["status"]) for j in jobs.manager.status()["jobs"] if j["id"] not in before_us]
    [failed] = [i for i, status in ours() if status == "failed"]
    page.locator("[data-tour='queue-playlist'] button", has_text=re.compile("retry", re.I)).first.click()
    _until(page, lambda: [s for i, s in ours() if i != failed], ["complete", "failed"])
    assert failed not in dict(ours())
    _until(page, lambda: _stats(page), [0, 0, 0, 1])      # it failed again: once, not twice

    client.post("/api/queue/outcomes/clear", json={"which": "failed"})
    page.reload()
    _open(page, "queue")
    page.wait_for_timeout(800)
    assert _stats(page)[3] == 0


@THEMES
def test_a_reload_keeps_the_list_of_a_running_sync(page, client, downloads, media_site, theme):
    _start(page, client, theme)
    folder = downloads / "Slow Mix"
    folder.mkdir()
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [f"{media_site}/playlist-slow"]}))
    client.post("/api/vault/sync", json={"path": str(folder), "sync_audio": False, "container": "mp4"})

    try:
        page.wait_for_function("/slow mix/i.test(document.querySelector('.content').innerText)")
        _until(page, lambda: page.evaluate("!!document.body.innerText.match(/PENDING/i)"), True)
        page.wait_for_timeout(500)
        before = page.locator(".content").first.inner_text()
        page.reload()
        _open(page, "queue")
        pending = re.compile(r"(\d+) PENDING|PENDING (\d+)", re.I)
        assert pending.search(before), before
        _until(page, lambda: bool((m := pending.search(page.locator(".content").first.inner_text())) and int(m[1] or m[2])), True)
        assert re.search("slow mix", page.locator("[data-tour='queue-playlist']").inner_text(), re.I)
    finally:
        client.post("/api/cancel", json={})
        jobs.manager.wait_idle(20)
