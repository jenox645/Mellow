"""The desktop app draws its own title bar above the page (a frameless window). Nothing of the app may
end up under it or below the window's edge: in 2.18.0 the page was taller than the window by the title
bar's height, so jumping to one of Config's sections slid the whole app up and Tactical's tabs lay
half under the title bar until a restart."""
import json

import pytest

from mellow import config

pytestmark = pytest.mark.browser
THEMES = ["classic", "classic-light", "tactical", "archive", "studio"]
BAR = 32            # index.html's --titlebar-h

# Where the app is, and each box around the page that isn't meant to scroll but could, or has
PLACE = """() => {
  const app = document.querySelector('.app').getBoundingClientRect(), wrong = [];
  for (let el = document.querySelector('.content.active') || document.querySelector('.content'); el; el = el.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(el).overflowY)) continue;
    const name = el.id || el.className || el.tagName;
    if (el.scrollTop) wrong.push(`${name} scrolled by ${el.scrollTop}`);
    if (/hidden/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight + 1)
      wrong.push(`${name} holds ${el.scrollHeight - el.clientHeight}px too much`);
  }
  return { top: app.top, bottom: innerHeight - app.bottom, wrong };
}"""


@pytest.fixture(params=THEMES)
def framed(request, page, downloads):
    """The app as the desktop shell shows it, in each theme"""
    config.update_config(lambda c: c.update(ui_theme=request.param, clipboard_watch=False))

    def system(route):
        answer = route.fetch()
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({**answer.json(), "window_frame": "custom"}))
    page.route("**/api/system", system)
    page.set_viewport_size({"width": 1280, "height": 760})
    page.evaluate("theme => localStorage.setItem('mellow-theme', theme)", request.param)
    page.reload()
    page.locator(".titlebar").wait_for()
    page.locator(".app").wait_for()
    page.wait_for_timeout(600)          # the entrance
    page.theme = request.param
    return page


def _in_place(page, when):
    page.wait_for_timeout(700)          # a smooth scroll
    assert page.evaluate(PLACE) == {"top": BAR, "bottom": 0, "wrong": []}, f"{page.theme}, {when}"


def test_every_page_stays_between_the_title_bar_and_the_edge(framed):
    for key in "123456":
        framed.keyboard.press(key)
        _in_place(framed, f"page {key}")


def test_jumping_to_a_section_moves_only_the_page(framed):
    framed.keyboard.press("6")
    framed.locator(".content").first.wait_for()
    jumps = framed.evaluate("""() => [...document.querySelectorAll('[data-section], .cfg-panel')].map((el, i) => {
        el.dataset.jump = i; return i; })""")
    assert jumps, "Config has no sections to jump to"
    for n in jumps:                     # what the themes' section lists and the GUIDE do
        framed.evaluate("n => document.querySelector(`[data-jump='${n}']`).scrollIntoView({ block: 'start' })", n)
    _in_place(framed, "after jumping through Config")
    if framed.theme == "tactical":
        for n in (6, 0):
            framed.locator(".tc-ix").nth(n).click()
        _in_place(framed, "after a click in the section list")


def test_the_guide_leaves_the_app_where_it_is(framed):
    framed.keyboard.press("g")
    framed.locator(".tour-card").wait_for()
    for _ in range(4):
        framed.keyboard.press("ArrowRight")
    _in_place(framed, "in the GUIDE")
