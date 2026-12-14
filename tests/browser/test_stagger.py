"""The page-entry staggers keep their delays with sibling-index() (#144, tests/test_css_positional.py).

Each container gets nine children with the theme's real stylesheet; every child's computed
animation-delay must be what the old :nth-child() rules gave. The fallback (`@supports not`) is
those very rules, so an engine without sibling-index() gets them unchanged.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.browser

THEMES = Path(__file__).resolve().parents[2] / "gui" / "themes"
STEP_UP_TO = {  # (theme, container class, ms per block, last block that waits longer, blocks after it)
    ("tactical", "content active"): (30, 6, "keep"),
    ("studio", "st-page"): (25, 5, "keep"),
    ("archive", "ar-feed-col"): (30, 5, "keep"),
    ("archive", "ar-report-page"): (30, 5, "keep"),
    ("archive", "ar-form"): (30, 5, "keep"),
    ("archive", "ar-queue"): (30, 4, "none"),   # blocks 2-4 only
    ("archive", "ar-talk"): (30, 3, "none"),    # blocks 2-3 only
}


def _expected(step, last, after):
    out = []
    for k in range(1, 10):
        ms = (min(k, last) - 1) * step if (k <= last or after == "keep") else 0
        out.append(f"{ms / 1000:g}s")
    return out


@pytest.mark.parametrize("theme,container", list(STEP_UP_TO), ids=[f"{t}-{c.split()[0]}" for t, c in STEP_UP_TO])
def test_a_stagger_keeps_its_delays(browser, theme, container):
    css = (THEMES / f"{theme}.css").read_text(encoding="utf-8")
    page = browser.new_page()
    try:
        page.set_content(f'<html data-theme="{theme}"><head><style>{css}</style></head><body>'
                         f'<div class="{container}">{"<div></div>" * 9}</div></body></html>')
        assert page.evaluate("CSS.supports('animation-delay: calc(sibling-index() * 1ms)')"), \
            "this Chromium has no sibling-index(): the test checks nothing new"
        delays = page.evaluate("[...document.body.firstElementChild.children].map(e => getComputedStyle(e).animationDelay)")
    finally:
        page.close()
    assert delays == _expected(*STEP_UP_TO[(theme, container)])
