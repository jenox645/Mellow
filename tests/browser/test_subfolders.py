"""An open vault folder shows what its card counts: the files of its subfolders too, each with the subfolder's name."""
import os

import pytest
from playwright.sync_api import expect

from mellow import config

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")


@pytest.mark.parametrize("theme", ["classic", "tactical"])
def test_an_open_folder_shows_its_subfolders_files(page, downloads, theme):
    for name in ("Own song.mp3", "Nujabes/Aruarian Dance.mp3", "Nujabes/Modal Soul/Feather.flac",
                 "Someone with a really very long name/And an album whose name is long as well/A song.mp3"):
        path = downloads / "Mix" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\0" * 200_000)
    config.update_config(lambda c: c.update(ui_theme=theme, clipboard_watch=False))
    page.evaluate("theme => localStorage.setItem('mellow-theme', theme)", theme)
    page.reload()
    page.locator(".nav-item, .tac-tabs").first.wait_for(timeout=15_000)
    page.keyboard.press("3")
    page.get_by_text("Mix", exact=True).first.click()
    files = page.locator("[data-select-key]")
    for scale in ("SM", "MD", "LIST"):
        page.locator("[data-tour=vault-view]").get_by_text(scale, exact=False).first.click()
        expect(files).to_have_count(4)
        marks = page.locator(".vault-files .subfolder-mark")
        expect(marks).to_have_count(3)                                   # none on the folder's own
        expect(marks.nth(0)).to_have_text("Nujabes")
        expect(marks.nth(1)).to_have_text("Nujabes/Modal Soul")
        assert marks.nth(2).get_attribute("title").endswith("whose name is long as well")
        page.wait_for_timeout(700)
        for n in range(3):      # nothing runs out of its card or row
            card, mark = files.nth(n + 1).bounding_box(), marks.nth(n).bounding_box()
            assert card["x"] <= mark["x"] and mark["x"] + mark["width"] <= card["x"] + card["width"] + 1, (scale, n)
        if SHOTS:
            page.screenshot(path=f"{SHOTS}/sub-{theme}-{scale}.png", animations="disabled")
    # The search finds a subfolder by its name
    page.locator(".lib-search input, input[placeholder*='SEARCH IN'], .tv-tools input, input[placeholder*='in this folder']").first.fill("modal soul")
    expect(files).to_have_count(1)


@pytest.mark.parametrize("theme", ["classic", "tactical"])
@pytest.mark.parametrize("scale", ["list", "md"])
def test_a_big_library_in_subfolders_opens_without_freezing_the_window(page, downloads, theme, scale):
    for artist in range(20):
        for album in range(5):
            folder = downloads / "Music" / f"Artist {artist:02}" / f"Album {album}"
            folder.mkdir(parents=True)
            for n in range(20):
                (folder / f"{n:02} - song {artist}.mp3").write_bytes(b"x")
    config.update_config(lambda c: c.update(ui_theme=theme, clipboard_watch=False))
    page.evaluate("([t, s]) => { localStorage.setItem('mellow-theme', t); localStorage.setItem('vault_scale', s); }", [theme, scale])
    page.reload()
    page.locator(".nav-item, .tac-tabs").first.wait_for(timeout=15_000)
    page.keyboard.press("3")
    page.get_by_text("Music", exact=True).first.wait_for()
    page.wait_for_timeout(800)
    page.evaluate("""() => { window.tasks = [];
        new PerformanceObserver(l => l.getEntries().forEach(e => tasks.push(Math.round(e.duration)))).observe({entryTypes: ['longtask']}); }""")
    page.get_by_text("Music", exact=True).first.click()
    page.wait_for_function("document.querySelectorAll('[data-select-key]').length === 2000", timeout=30_000)
    assert max(page.evaluate("tasks") or [0]) < 600         # drawn at once, Tactical took over a second here, 7 s for 5,000
    if theme == "tactical" and scale == "list":
        assert page.locator(".tv-row .n").evaluate_all("els => els.every((e, i) => Number(e.textContent) === i + 1)")
