"""A sound saved as .weba: finished in the Queue and the Vault alike, in Classic and Tactical, in
English and French, also after a reload. The Queue said FAILED while the file was in the Vault."""
import re
import subprocess
import time

import pytest
from conftest import _serve
from flask import Flask, send_from_directory
from test_paused_everywhere import _open, _stats

from mellow import config, jobs

pytestmark = pytest.mark.browser
FAILED = {"en": "FAILED", "fr": "ÉCHEC"}
DONE = {"en": "COMPLETE", "fr": "TERMINÉ"}


def _said(page, lang):
    """The Queue's counters, and the word on the download's row."""
    text = page.locator(".content").first.inner_text().upper()
    row = re.search(r"OCEAN\.WEBA.*?(" + FAILED[lang] + "|" + DONE[lang] + ")", text, re.S)
    return _stats(page), row and row.group(1)


@pytest.mark.parametrize("theme, lang", [("classic", "en"), ("classic", "fr"), ("tactical", "en"), ("tactical", "fr")])
def test_a_weba_is_finished_everywhere(page, client, downloads, tmp_path, theme, lang):
    page.set_default_timeout(6000)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=2", "-c:a", "libopus", "-f", "webm",
                    str(tmp_path / "ocean.weba")], check=True)
    site = Flask("weba")
    site.add_url_rule("/<name>", "file", lambda name: send_from_directory(tmp_path, name, mimetype="audio/webm"))
    url, stop = _serve(site)
    try:
        config.update_config(lambda c: c.update(ui_theme=theme, ui_language=lang))
        page.reload()
        _open(page, "queue")
        job = client.post("/api/download", json={"url": f"{url}/ocean.weba", "output_dir": str(downloads / "Sea")}).get_json()["job_id"]
        jobs.manager.wait_idle(20)
        assert (downloads / "Sea" / "ocean.weba").is_file()
        for _ in ("as it ends", "reloaded"):
            deadline = time.monotonic() + 6   # the page reads the job list every 4 s
            while (said := _said(page, lang)) != ([0, 0, 0, 0], DONE[lang]) and time.monotonic() < deadline:
                page.wait_for_timeout(200)
            assert said == ([0, 0, 0, 0], DONE[lang])
            page.reload()
            _open(page, "queue")
        assert next(j for j in jobs.manager.status()["jobs"] if j["id"] == job)["status"] == "complete"
        page.locator(".nav-item").nth(2).click()
        page.get_by_text("SEA", exact=False).first.wait_for()
        assert client.get("/api/stats").get_json()["total_downloads"] == 1
    finally:
        stop()
