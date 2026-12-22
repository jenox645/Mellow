"""#129: the GUIDE in French, on every page and in an open folder: each step's card says the French of
its dictionary, stays inside the smallest window and cuts nothing, and a part on screen is still lit.

With MELLOW_SHOTS=<folder>, each tour's first card is saved there in each language."""
import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
ROOT = Path(__file__).resolve().parents[2]
WORDS = {lang: json.loads((ROOT / "gui" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))["guide"] for lang in ("en", "fr")}
PAGES = ["feed", "queue", "vault", "analytics", "signal", "config"]
# The card: inside the window, and none of its texts wider than their box
CARD = """() => { const c = document.querySelector('.tour-card'), r = c.getBoundingClientRect();
  return { inside: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight,
    cut: [...c.querySelectorAll('.tour-title, .tour-tag, .tour-text, .tour-tip, .tour-missing, .tour-concept, .tour-ex-badge, .tour-foot .btn')]
      .filter(el => el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== 'inline'
        || el.getBoundingClientRect().right > r.right || el.matches('.btn') && el.clientHeight > 34).map(el => el.className + ': ' + el.textContent.slice(0, 60)) }; }"""


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_every_step_reads_in_the_language_and_fits(page, downloads, lang):
    from mellow import config
    (downloads / "Lofi").mkdir()
    (downloads / "Lofi" / "Song.mp3").write_bytes(b"\0" * 300_000)
    config.update_config(lambda c: c.update(ui_language=lang))
    page.evaluate("lang => localStorage.setItem('mellow-language', lang)", lang)
    page.set_viewport_size({"width": 1084, "height": 741})
    page.reload()
    page.locator(".nav-item").first.wait_for()
    words, wrong = WORDS[lang], []
    card = page.locator(".tour-card")
    for tour in [*PAGES[:3], "vault_folder", *PAGES[3:]]:
        if tour == "vault_folder":
            page.get_by_text("Lofi", exact=True).first.click()
        else:
            page.keyboard.press(str(PAGES.index(tour) + 1))
        page.wait_for_timeout(200)
        page.keyboard.press("g")
        expect(card.locator(".tour-tag")).to_have_text(words["tag"].replace("{name}", words["names"][tour]))
        steps = list(words["steps"][tour].values())
        for i, step in enumerate(steps):
            if i:
                page.keyboard.press("ArrowRight")
            expect(card.locator(".tour-title")).to_have_text(step["title"])
            expect(card.locator(".tour-text")).to_have_text(step["text"])
            if "tip" in step:
                expect(card.locator(".tour-tip")).to_have_text(words["tip"] + step["tip"])
            page.wait_for_function("() => !document.querySelector('.tour-card').classList.contains('moving')")
            page.wait_for_timeout(60)
            if SHOTS and i == 0:
                page.wait_for_timeout(700)
                card.screenshot(path=f"{SHOTS}/guide-{tour}-{lang}.png", animations="disabled")
            # The card is put in its place once its new size is known, a frame or more later: what
            # counts is where it comes to rest
            for _ in range(40):
                state = page.evaluate(CARD)
                if state["inside"] and not state["cut"]:
                    break
                page.wait_for_timeout(50)
            else:
                wrong.append((tour, step["title"], state))
        expect(card.locator(".btn-primary")).to_have_text(words["done"])
        page.keyboard.press("Escape")
        expect(card).to_have_count(0)
    assert not wrong, "\n".join(map(str, wrong))
