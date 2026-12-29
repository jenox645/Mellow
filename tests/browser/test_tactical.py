"""Theme Tactical's window at a big and a small size (#91): the chosen tab's bar spans the tab,
an open Vault folder scrolled to its end shows its last row above the status bar, and the
rail holds no mascot squeezed into a box. The Vault is Tactical's own view (gui/themes/tactical/vault.jsx):
a folder is a bay in the index, its files are .tv-card covers."""
import pytest
from conftest import signed_in

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("size", [(1920, 1080), (1100, 780)])
def test_tactical_tab_bar_last_row_and_rail(page, downloads, size):
    from mellow import config
    folder = downloads / "Lofi"
    folder.mkdir()
    for i in range(60):
        (folder / f"track {i:02d}.mp3").write_bytes(b"\0" * 1024)
    config.update_config(lambda c: c.update(ui_theme="tactical"))
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("localStorage.setItem('mellow-theme', 'tactical')")
    page.reload()
    page.locator(".tac-tab.on").wait_for()
    page.keyboard.press("3")
    page.locator(".tv-bay", has_text="Lofi").click()
    page.locator(".tv-card").first.wait_for()
    page.wait_for_timeout(800)      # the page's entrance
    m = page.evaluate("""() => {
      const tab = document.querySelector('.tac-tab.on');
      const bar = getComputedStyle(tab, '::before');
      const c = document.querySelector('.content.active');
      c.scrollTop = c.scrollHeight;
      const cards = document.querySelectorAll('.tv-card');
      return { tabW: tab.offsetWidth, barLeft: parseFloat(bar.left), barW: parseFloat(bar.width),
               scrolls: c.scrollHeight > c.clientHeight,
               lastBottom: cards[cards.length - 1].getBoundingClientRect().bottom,
               barTop: document.querySelector('.statusbar').getBoundingClientRect().top,
               portraits: document.querySelectorAll('.tac-rail .mascot-wrap, .tac-rail img').length };
    }""")
    assert m["barLeft"] == 0 and abs(m["barW"] - m["tabW"]) < 1, m
    assert m["scrolls"], m           # the test means something: the folder is taller than the window
    assert m["lastBottom"] <= m["barTop"], m
    assert m["portraits"] == 0, m


def _tactical(page):
    from mellow import config
    config.update_config(lambda c: c.update(ui_theme="tactical"))
    page.evaluate("localStorage.setItem('mellow-theme', 'tactical')")
    page.reload()
    page.locator(".tac-tab.on").wait_for()


def test_tactical_intake_sends_what_its_loadout_shows(page, downloads):
    """The Feed's own view: the command line analyzes, the quality ruler, container and lamp switches
    are what DOWNLOAD sends, and the transfer column stands by until a job runs."""
    import json
    import re
    _tactical(page)
    sent = []
    page.route("**/api/info", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"title": "A Made-Up Video", "is_playlist": False, "platform": "YouTube", "uploader": "Someone",
         "duration": 95, "webpage_url": "https://www.youtube.com/watch?v=abc", "file_name": "A Made-Up Video"})))
    page.route("**/api/download", lambda r: (sent.append(r.request.post_data_json), r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"status": "queued", "job_id": "j1"})))[1])
    expect = pytest.importorskip("playwright.sync_api").expect
    expect(page.locator(".tf-xfer")).to_contain_text("STANDBY")
    page.locator(".tf-url").fill("https://www.youtube.com/watch?v=abc")
    page.get_by_role("button", name=re.compile("Analyze", re.I)).click()
    expect(page.locator(".tf-dossier")).to_contain_text("YouTube")
    page.get_by_role("radio", name="720p").click()
    expect(page.get_by_role("radio", name="720p")).to_have_attribute("aria-checked", "true")
    page.get_by_role("radio", name="mkv").click()
    sponsor = page.get_by_role("switch", name="SponsorBlock")
    was = sponsor.get_attribute("aria-checked") == "true"
    sponsor.click()
    expect(sponsor).to_have_attribute("aria-checked", "false" if was else "true")
    page.locator(".tf-go").click()
    for _ in range(50):
        if sent:
            break
        page.wait_for_timeout(100)
    assert sent, "DOWNLOAD sent nothing"
    body = sent[0]
    assert body["url"] == "https://www.youtube.com/watch?v=abc"
    assert (body["mode"], body["quality"], body["container"]) == ("video", "720p", "mkv")
    assert bool(body["sponsorblock"]) is (not was)


def test_tactical_quality_stop_is_clickable_well_beyond_its_label(page, downloads):
    """A stop's button is its whole share of the ruler: a click near it picks it."""
    expect = pytest.importorskip("playwright.sync_api").expect
    _tactical(page)
    stop = page.get_by_role("radio", name="480p")
    box = stop.bounding_box()
    assert box["width"] > 80 and box["height"] > 40, box
    stop.click(position={"x": 4, "y": 4})          # its far corner, away from the label
    expect(stop).to_have_attribute("aria-checked", "true")


def test_tactical_intake_shows_a_running_sync_where_the_target_would_be(page, downloads, media_site, app_url):
    """Nothing analyzed and a vault sync runs: the empty target slot shows it (name, item, tally),
    and goes back to empty when it ends."""
    from mellow import config, jobs
    expect = pytest.importorskip("playwright.sync_api").expect
    folder = downloads / "Slow Mix"
    folder.mkdir()
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [f"{media_site}/playlist-slow"]}))
    _tactical(page)
    expect(page.locator(".tf-empty")).to_be_visible()
    res = page.request.post(app_url + "/api/vault/sync", headers=signed_in(),
                            data={"path": str(folder), "sync_audio": False, "container": "mp4"})
    assert res.ok, res.text()
    active = page.locator(".tf-active")
    expect(active.locator(".tf-active-name")).to_have_text("Slow Mix", timeout=60_000)
    expect(active).to_contain_text("IN PLAYLIST")
    expect(active).to_contain_text("RECEIVING", timeout=60_000)
    expect(page.locator(".tf-empty")).to_have_count(0)
    assert jobs.manager.wait_idle(120)
    expect(page.locator(".tf-empty")).to_be_visible(timeout=30_000)


def test_tactical_storage_index_opens_a_bay_and_goes_back(page, downloads):
    """The Vault's own view: a bay opens its record, ☰ LIST is a ruled table, ◂ INDEX goes back."""
    expect = pytest.importorskip("playwright.sync_api").expect
    for name in ("Alpha", "Beta"):
        (downloads / name).mkdir()
        for i in range(3):
            (downloads / name / f"{name} {i}.mp3").write_bytes(b"\0" * 2048)
    _tactical(page)
    page.keyboard.press("3")
    expect(page.locator(".tv-bay")).to_have_count(2)
    expect(page.locator(".tv-overview")).to_contain_text("Alpha")
    page.locator(".tv-bay", has_text="Beta").click()
    expect(page.locator(".tv-fname h2")).to_have_text("Beta")
    expect(page.locator(".tv-bay.on")).to_contain_text("Beta")
    page.get_by_role("radio", name="☰ LIST").click()
    expect(page.locator(".tv-row")).to_have_count(3)
    page.locator(".tv-bay", has_text="Alpha").click()          # the index stays: another bay at once
    expect(page.locator(".tv-fname h2")).to_have_text("Alpha")
    page.get_by_role("button", name="◂ INDEX").click()
    expect(page.locator(".tv-overview")).to_be_visible()


def _tour_steps(tour, theme):
    """The steps the GUIDE shows (gui/lib/tours.js tourSteps), read with node."""
    import json
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([node, "--input-type=module", "-e",
                          "import './tests/js/words.mjs'; import { tourSteps } from './gui/lib/tours.js';"
                          f"console.log(JSON.stringify(tourSteps({json.dumps(tour)}, 'tactical')))"],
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
    """Press G, step through the whole tour at a reading pace and check every step: its words are
    Tactical's, a part on screen is lit (the spotlight frames it), and only the parts in `absent`
    (not on screen in this state) fall back to their "shows up when…" note."""
    steps = _tour_steps(tour, "tactical")
    page.keyboard.press("g")
    seen_absent = set()
    for i, step in enumerate(steps):
        if i:
            page.keyboard.press("ArrowRight")
        # The card shows the step at once, then opens and scrolls to its part ("moving" until it's there)
        page.wait_for_function("t => document.querySelector('.tour-card .tour-title').textContent === t", arg=step["title"])
        page.wait_for_timeout(100)
        page.wait_for_function(SETTLED)
        page.wait_for_timeout(450)       # the spotlight follows the part while the page settles
        m = page.evaluate(MEASURE, step["target"])
        where = f"{tour} step {i + 1} ({step['title']})"
        assert m["title"] == step["title"], where
        if not step["target"]:
            assert m["none"], where
            continue
        if m["part"] is None:
            assert step["target"] in absent and step.get("missing") and m["missing"], where + ": not on screen"
            seen_absent.add(step["target"])
            continue
        assert step["target"] not in absent, where + ": expected it absent in this state"
        assert not m["none"] and not m["missing"], where + ": on screen but not lit"
        pad = 6
        sx, sy, sw, sh = m["spot"]
        px, py, pw, ph = m["part"]
        assert abs(sx + pad - px) < 3 and abs(sy + pad - py) < 3, (where, m)
        assert abs(sw - 2 * pad - pw) < 3 and abs(sh - 2 * pad - ph) < 3, (where, m)
    assert seen_absent == set(absent), (tour, seen_absent)
    page.keyboard.press("Escape")
    expect = pytest.importorskip("playwright.sync_api").expect
    expect(page.locator(".tour-root")).to_have_count(0)


def test_tactical_guide_lights_its_own_parts(page, downloads):
    """GUIDE (G) in Tactical's own Feed, Vault index and an open bay: every step lands on Tactical's part,
    says it in Tactical's words, and its reveal still opens EXTENDED (closed again at the end)."""
    expect = pytest.importorskip("playwright.sync_api").expect
    (downloads / "Lofi").mkdir()
    for i in range(6):
        (downloads / "Lofi" / f"track {i}.mp3").write_bytes(b"\0" * 2048)
    _tactical(page)
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(page.locator(".tf-drawer.open")).to_have_count(0)
    _walk_guide(page, "feed", {"feed-info", "feed-file-name", "feed-from-list"})
    expect(page.locator(".tf-drawer.open")).to_have_count(0)     # EXTENDED, opened by its step, closed again
    page.keyboard.press("3")
    page.locator(".tv-bay", has_text="Lofi").wait_for()
    _walk_guide(page, "vault", set())
    page.locator(".tv-bay", has_text="Lofi").click()
    page.locator(".tv-fname").wait_for()
    _walk_guide(page, "vault_folder", {"vault-sync", "vault-sync-options", "vault-report", "vault-lengths"})


def test_tactical_guide_walks_its_other_pages(page, downloads):
    """GUIDE (G) on Tactical's own TRANSFER BOARD, INTEL, COMMS and SYSTEMS: every step lights Tactical's
    part. Only the queue's manifest (jobs waiting) and sync plan (a sync reading its playlists) come and go
    with the queue: those two may fall back to their note, everything else must be on screen."""
    _tactical(page)
    page.set_viewport_size({"width": 1440, "height": 900})
    for key, tour, optional in (("2", "queue", ("queue-jobs", "sync-plan")), ("4", "analytics", ()),
                                ("5", "signal", ()), ("6", "config", ())):
        page.keyboard.press(key)
        page.locator(f"[data-tour='{_tour_steps(tour, 'tactical')[0]['target']}']").first.wait_for()
        page.wait_for_timeout(400)
        absent = {t for t in optional if page.locator(f"[data-tour='{t}']").count() == 0}
        _walk_guide(page, tour, absent)


def test_tactical_index_dialogs_work_beside_an_open_bay(page, downloads, isolated_user_files):
    """The index stays beside an open bay, so its DUPES and + WATCH must still open their dialogs."""
    import json
    expect = pytest.importorskip("playwright.sync_api").expect
    (downloads / "Lofi").mkdir()
    (downloads / "Lofi" / "a.mp3").write_bytes(b"\0" * 2048)
    elsewhere = isolated_user_files / "Elsewhere"
    elsewhere.mkdir()
    (elsewhere / "old.mp3").write_bytes(b"\0" * 2048)
    page.route("**/api/browse-folder", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"path": str(elsewhere)})))
    _tactical(page)
    page.keyboard.press("3")
    page.locator(".tv-bay", has_text="Lofi").click()
    page.locator(".tv-fname").wait_for()
    page.locator(".tv-index").get_by_role("button", name="Dupes").click()
    expect(page.locator(".modal-box")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(page.locator(".modal-box")).to_have_count(0)
    page.locator(".tv-index").get_by_role("button", name="+ Watch").click()
    prompt = page.locator(".modal-box", has_text="ARCHIVE FILE")
    expect(prompt).to_be_visible()
    prompt.get_by_role("button", name="NO ARCHIVE").click()
    expect(page.locator(".tv-bay", has_text="Elsewhere")).to_be_visible()
    expect(page.locator(".tv-fname h2")).to_have_text("Lofi")              # the open bay stays open
    expect(page.locator(".modal-box")).to_have_count(0)


def test_a_new_window_opens_on_the_saved_themes_start_screen(browser, app_url, downloads):
    """The desktop app's window has nothing in its storage (each run serves on a new port, a new origin)
    and draws no start screen of its own: /launch remembers the saved theme, so the page's first paint is
    already Tactical and its loading screen is Tactical's, never Classic's first."""
    from mellow import config, session
    expect = pytest.importorskip("playwright.sync_api").expect
    config.update_config(lambda c: c.update(ui_theme="tactical"))
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.add_init_script("""
        document.addEventListener('DOMContentLoaded', () => {
          if (location.pathname !== '/') return;
          window.__firstTheme = document.documentElement.dataset.theme;
          window.__classicSplash = false;
          new MutationObserver(() => { if (document.querySelector('.loading-screen')) window.__classicSplash = true; })
            .observe(document.documentElement, { childList: true, subtree: true });
        });""")
    page = context.new_page()
    try:
        page.goto(f"{app_url}/launch?t={session.launch_token()}")
        page.locator(".tsp").wait_for()
        assert page.evaluate("window.__firstTheme") == "tactical"
        page.locator(".tac-tab.on").wait_for(timeout=15000)
        assert page.evaluate("window.__classicSplash") is False
        expect(page.locator("html")).to_have_attribute("data-theme", "tactical")
    finally:
        context.close()


def test_tactical_start_screen_reads_the_real_boot_then_opens(page, downloads):
    """The start screen (gui/themes/tactical/splash.jsx) on Playwright's clock: its log is the server's
    own answer (this version, ffmpeg, yt-dlp, the database), every row ticks in, the bar fills one segment
    at a time (half way through it is neither full nor ready), the console ends on LAUNCH READY and holds
    it until the 3 s floor, then the app opens by itself: no click, nothing held. The App renders while the
    splash is up (its config, stats and event stream arrive, a key is pressed); none of that starts the
    floor again (useSplash used to, which kept every splash up past its floor)."""
    import re

    from mellow import config
    from mellow.version import APP_VERSION
    expect = pytest.importorskip("playwright.sync_api").expect
    config.update_config(lambda c: c.update(ui_theme="tactical"))
    page.evaluate("localStorage.setItem('mellow-theme', 'tactical')")
    t0 = 1_800_000_000_000
    page.clock.install(time=t0)
    page.clock.pause_at(t0 + 5000)
    page.reload()
    page.locator(".tsp").wait_for()
    page.clock.run_for(1)                        # the first server check
    expect(page.locator(".tsp-sub")).to_contain_text(f"v{APP_VERSION}")
    page.clock.run_for(1500)                     # half way: rows ticking, the bar filling
    expect(page.locator(".tsp.ready")).to_have_count(0)
    assert page.locator(".tsp-seg i.on").count() < 24   # never full before the sequence is
    page.clock.run_for(1200)                     # 2.7 s: every answer in, every row ticked, the bar full
    rows = page.locator(".tsp-log li")
    expect(rows).to_have_count(6)
    expect(page.locator(".tsp-log li.wait")).to_have_count(0)
    expect(rows.nth(1)).to_contain_text(f"v{APP_VERSION} ONLINE")
    expect(rows.nth(2)).to_contain_text(re.compile(r"FOUND|MISSING"))
    expect(rows.nth(3)).to_contain_text(re.compile(r"\d"))
    expect(rows.nth(5)).to_contain_text("OPEN")
    expect(page.locator(".tsp-seg i.on")).to_have_count(24)
    expect(page.locator(".tsp.ready .tsp-count b")).to_have_text("06")
    page.keyboard.press("?")                     # the App's shortcut help, on and off: two App renders
    page.keyboard.press("?")
    # React commits from a MessageChannel task (not on the fake clock): let it run before the clock moves
    page.evaluate("new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = r; c.port2.postMessage(0); })")
    expect(page.locator(".tsp")).to_have_count(1)   # LAUNCH READY holds until the floor
    page.clock.run_for(400)                      # past its 3 s floor, counted from the start
    page.locator(".tac-tab.on").wait_for(timeout=10000)
    expect(page.locator(".tsp")).to_have_count(0)
