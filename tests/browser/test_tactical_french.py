"""Tactical in French, at the smallest window and a usual one: its words are longer than the English
ones its instruments were drawn for, and none may be cut or run out of its box."""
import os
from datetime import datetime

import pytest
from playwright.sync_api import expect

from mellow import analytics, config

pytestmark = pytest.mark.browser

# Texts cut by their own box, or drawn past the edge of the block they're in. Names (a title, a folder, a
# path, a link) are cut on purpose, with the whole of it in their title
CUT = """() => {
  const names = '[title], input, textarea, .nm, .t, .name, .job, pre, option';
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const text = walker.currentNode.nodeValue.trim(), el = walker.currentNode.parentElement;
    if (!/[A-Za-z]{2}/.test(text) || el.closest(names) || el.closest('svg, script, style') || !el.checkVisibility()) continue;
    const range = document.createRange(); range.selectNodeContents(walker.currentNode);
    const r = range.getBoundingClientRect();
    if (!r.width) continue;
    for (let box = el; box && box !== document.body; box = box.parentElement) {
      const s = getComputedStyle(box), b = box.getBoundingClientRect();
      const clips = s.overflowX !== 'visible' || box.matches('button, .tx-block, .lb, td, th');
      if (clips && s.overflowX !== 'auto' && s.overflowX !== 'scroll' && (r.right > b.right + 1.5 || r.left < b.left - 1.5)) {
        out.push(text.slice(0, 60) + ' in ' + box.className + ' by ' + Math.round(Math.max(r.right - b.right, b.left - r.left))); break;
      }
    }
  }
  return out;
}"""


def _fill(downloads):
    for name, files in {"Lofi": 4, "Rock": 2}.items():
        (downloads / name).mkdir()
        for n in range(files):
            (downloads / name / f"Song {n}.mp3").write_bytes(b"\0" * 300_000 * (n + 1))
    for n in range(12):
        analytics.record_download({"url": f"https://example.com/{n}", "title": f"Song {n}", "uploader": "Somebody",
                                   "platform": "youtube", "format": "mp3", "file_size_bytes": 4_000_000,
                                   "duration_seconds": 200, "status": "error" if n == 3 else "success"})


@pytest.mark.parametrize("size", [(1440, 900), (1100, 780)])
def test_no_french_word_is_cut(page, downloads, size):
    _fill(downloads)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    config.update_config(lambda c: c.update(ui_theme="tactical", ui_language="fr"))
    page.evaluate("() => { localStorage.setItem('mellow-theme', 'tactical'); localStorage.setItem('mellow-language', 'fr'); }")
    page.reload()
    page.locator(".tac-tabs").wait_for(timeout=15_000)
    cut = {}

    def look(name):
        page.wait_for_timeout(900)      # the entrance animations
        found = page.evaluate(CUT)
        if found:
            cut[name] = found
        if os.environ.get("FRENCH_SHOTS"):
            page.screenshot(path=f"{os.environ['FRENCH_SHOTS']}/{name}-{size[0]}.png", full_page=False)
    for key, name in enumerate(("feed", "queue", "vault", "analytics", "signal", "config"), 1):
        page.keyboard.press(str(key))
        look(name)
        if name == "vault":
            page.get_by_text("Lofi", exact=True).first.click()
            look("folder")
        if name == "analytics":
            page.locator("[data-tour=analytics-wrapped]").click()
            look("wrapped")
            page.keyboard.press("Escape")
    assert not cut, "\n".join(f"{k}: {v}" for k, v in cut.items())


def test_numbers_dates_and_job_names_are_in_french(page, downloads):
    from mellow import server
    _fill(downloads)
    config.update_config(lambda c: c.update(ui_theme="tactical", ui_language="fr"))
    page.evaluate("() => { localStorage.setItem('mellow-theme', 'tactical'); localStorage.setItem('mellow-language', 'fr'); }")
    page.reload()
    page.locator(".tac-tabs").wait_for(timeout=15_000)
    server._push_progress({"status": "starting", "job_id": "t1", "job_type": "feed", "job_label": "x"})
    server._push_progress({"status": "downloading", "job_id": "t1", "job_type": "feed", "job_label": "x", "pct": 42.4, "speed": 3e6, "eta": 75})
    expect(page.locator(".tf-pct")).to_have_text("42\u00a0%")
    expect(page.locator(".tf-steps")).to_have_text("LIREMÉTADLFUSIONINDEXBASE")
    expect(page.locator(".tx-ruler-stop").last).to_have_text("MAX")
    page.keyboard.press("4")
    expect(page.locator(".ta-rate-val")).to_have_text("91,7\u00a0%")
    expect(page.locator(".ta-tempo")).to_contain_text(datetime.now().strftime("%d/%m"))
    server._push_progress({"status": "cancelled", "job_id": "t1", "quiet": True})
