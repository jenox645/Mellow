"""No rule tests :nth-child() on every element of the window (#144).

A positional pseudo-class with nothing else in its compound (`.page > :nth-child(3)`) is checked
against every element, whatever the theme: all the theme stylesheets are loaded at once, and the
browser reads a selector from its right end. Every list in the window was then marked as positional,
and one row leaving a long list (a sync's pending items, one per finished item) restyled every row
after it with its whole subtree: in Tactical, 5.4 s of a 1,000-item sync's 60 s went to style.
A stagger takes its delay from sibling-index() instead; the :nth-child() rules stay only as the
fallback inside `@supports not (... sibling-index() ...)`, for engines without it (WebKitGTK).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

GUI = Path(__file__).resolve().parents[1] / "gui"
SHEETS = [GUI / "index.html", *sorted((GUI / "themes").glob("*.css"))]
# A positional pseudo-class that is the whole compound: after a combinator, a comma or the start
BARE_POSITIONAL = re.compile(r"(?:^|[\s>+~,(])\*?:nth-(?:last-)?(?:child|of-type)\(")


def _without_fallbacks(css: str) -> str:
    """The CSS without comments and without `@supports not (...sibling-index()...) { ... }` blocks."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i = [], 0
    for m in re.finditer(r"@supports\s+not\s*\([^{]*sibling-index\(\)[^{]*\{", css):
        if m.start() < i:
            continue
        out.append(css[i:m.start()])
        depth, j = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[j], 0)
            j += 1
        i = j
    out.append(css[i:])
    return "".join(out)


def _selectors(css: str) -> list[str]:
    return [s.strip() for prelude in re.findall(r"([^{}]+)\{", css) if not prelude.strip().startswith("@")
            for s in prelude.split(",")]


@pytest.mark.parametrize("sheet", SHEETS, ids=[p.name for p in SHEETS])
def test_no_bare_positional_pseudo_class(sheet):
    css = sheet.read_text(encoding="utf-8")
    if sheet.suffix == ".html":
        css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", css, flags=re.S))
    bare = [s for s in _selectors(_without_fallbacks(css)) if BARE_POSITIONAL.search(s)]
    assert not bare, f"give these a class or use sibling-index(): {bare}"


def test_the_check_sees_one():
    assert _selectors(_without_fallbacks(".a > :nth-child(2){x:1}"))
    assert BARE_POSITIONAL.search(".a > :nth-child(2)") and BARE_POSITIONAL.search(".a>*:nth-of-type(odd)")
    assert not BARE_POSITIONAL.search(".a > li:nth-child(2)") and not BARE_POSITIONAL.search(".b:nth-child(2)")
    kept = "@supports not (animation-delay: calc(sibling-index() * 1ms)){\n  .a > :nth-child(2){x:1}\n}\n.b{y:2}"
    assert _without_fallbacks(kept).strip() == ".b{y:2}"
