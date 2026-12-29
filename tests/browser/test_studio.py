"""Theme Studio's own views (#78): the Config contents follow the section being read down to the
last one, an empty Feed and an empty Library show Studio's blank layout sheet (the owner's detailed
line art is only for the splash and the victory poster), and the GUIDE lands on Studio's parts."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.browser


def _studio(page):
    from mellow import config
    config.update_config(lambda c: c.update(ui_theme="studio"))
    page.set_viewport_size({"width": 1440, "height": 900})
    page.evaluate("localStorage.setItem('mellow-theme', 'studio')")
    page.reload()
    page.locator(".st-entry.on").wait_for()


def test_studio_contents_follow_to_the_last_section(page, downloads):
    """Danger zone is too short to reach the top of the window: scrolled to the end, it is the one lit."""
    expect = pytest.importorskip("playwright.sync_api").expect
    _studio(page)
    page.keyboard.press("6")
    on = page.locator(".st-toc.on")
    expect(on).to_contain_text("Storage")
    # Not one scrollTop = scrollHeight: the smooth scroll of the jump above can still be running
    # and the page still growing as its data arrives, so a single set could end short of the end
    # (the contents then stayed on "Interface" in CI). Go to the bottom until it is there.
    page.wait_for_function("""() => {
        const c = document.querySelector('.content.st-prefs');
        c.scrollTop = c.scrollHeight;
        return c.scrollTop + c.clientHeight >= c.scrollHeight - 4;
    }""")
    expect(on).to_contain_text("Danger zone")
    page.evaluate("() => { document.querySelector('.content.st-prefs').scrollTop = 0; }")
    expect(on).to_contain_text("Storage")


def test_studio_empty_states_are_blank_sheets(page, downloads):
    """Nothing analyzed, no folders: the blank sheet with its folio, no line art on a page."""
    expect = pytest.importorskip("playwright.sync_api").expect
    _studio(page)
    expect(page.locator(".st-feed .st-blank .st-void-fig")).to_have_text("00:00")
    expect(page.locator(".st-page .st-art")).to_have_count(0)
    page.keyboard.press("3")
    expect(page.locator(".st-blank .st-void-fig")).to_have_text("00")
    expect(page.get_by_text("The library is empty.")).to_be_visible()
    expect(page.locator(".st-page .st-art")).to_have_count(0)


def _tour_steps(tour):
    """The steps the GUIDE shows in Studio (gui/lib/tours.js tourSteps), read with node."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([node, "--input-type=module", "-e",
                          "import './tests/js/words.mjs'; import { tourSteps } from './gui/lib/tours.js';"
                          f"console.log(JSON.stringify(tourSteps({json.dumps(tour)}, 'studio')))"],
                         cwd=root, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


SETTLED = "() => { const c = document.querySelector('.tour-card'); return c && !c.classList.contains('moving'); }"
MEASURE = """(target) => {
  const spot = document.querySelector('.tour-spot');
  const el = target && document.querySelector('[data-tour="' + target + '"]');
  const r = el && el.getBoundingClientRect();
  return { title: document.querySelector('.tour-card .tour-title').textContent,
           missing: !!document.querySelector('.tour-card .tour-missing'),
           none: spot.classList.contains('none'),
           spot: ['left', 'top', 'width', 'height'].map(k => parseFloat(spot.style[k])),
           part: r && r.width > 4 && r.height > 4 ? [r.left, r.top, r.width, r.height] : null };
}"""


def _walk_guide(page, tour, absent):
    """G, then every step: a part on screen is framed by the spotlight; only the parts in `absent`
    (not drawn in this state) fall back to their "shows up when…" note."""
    expect = pytest.importorskip("playwright.sync_api").expect
    steps = _tour_steps(tour)
    page.keyboard.press("g")
    seen_absent = set()
    for i, step in enumerate(steps):
        if i:
            page.keyboard.press("ArrowRight")
        page.wait_for_function("t => document.querySelector('.tour-card .tour-title').textContent === t", arg=step["title"])
        page.wait_for_timeout(100)
        page.wait_for_function(SETTLED)
        page.wait_for_timeout(450)
        m = page.evaluate(MEASURE, step["target"])
        where = f"{tour} step {i + 1} ({step['title']})"
        if not step["target"]:
            assert m["none"], where
            continue
        if m["part"] is None:
            assert step["target"] in absent and step.get("missing") and m["missing"], where + ": not on screen"
            seen_absent.add(step["target"])
            continue
        assert not m["none"] and not m["missing"], where + ": on screen but not lit"
        sx, sy, sw, sh = m["spot"]
        px, py, pw, ph = m["part"]
        assert abs(sx + 6 - px) < 3 and abs(sy + 6 - py) < 3, (where, m)
        assert abs(sw - 12 - pw) < 3 and abs(sh - 12 - ph) < 3, (where, m)
    assert seen_absent == set(absent), (tour, seen_absent)
    page.keyboard.press("Escape")
    expect(page.locator(".tour-root")).to_have_count(0)


def test_studio_guide_lands_on_its_parts(page, downloads):
    """GUIDE (G) in Studio's Feed, Library and an open folder."""
    (downloads / "Lofi").mkdir()
    for i in range(6):
        (downloads / "Lofi" / f"track {i}.mp3").write_bytes(b"\0" * 2048)
    _studio(page)
    _walk_guide(page, "feed", {"feed-file-name", "feed-from-list", "feed-progress"})   # its blank sheet is feed-info
    page.keyboard.press("3")
    page.locator(".st-index-row", has_text="Lofi").wait_for()
    _walk_guide(page, "vault", {"vault-sync-all"})       # no folder is linked to a playlist
    page.locator(".st-index-row", has_text="Lofi").click()
    page.locator(".st-folder-name").wait_for()
    _walk_guide(page, "vault_folder", {"vault-sync", "vault-sync-options", "vault-report", "vault-lengths"})
