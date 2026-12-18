"""CLAUDE.md: "Every yt-dlp call (analyze, playlist items, mirror preview,
cookie test, downloads) goes through `_apply_cookie_opts` + `_apply_network_opts`".
A new place that builds a YoutubeDL and forgets them reaches a site without the
user's proxy, IPv4 setting, timeout or cookies (issue #142)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Builders of a YoutubeDL that need neither, and why
EXEMPT = {
    ("downloader.py", "_run_ydl"): "gets the opts download_video built (it applies both before)",
    ("downloader.py", "test_cookies"): "only loads the cookie jar: no request is made",
    ("downloader.py", "_preview"): "only formats a sample file name: no request is made",
}


def _builders() -> list[tuple[str, str, str]]:
    found = []
    for name in ("downloader.py", "vault.py"):
        source = (ROOT / "mellow" / name).read_text(encoding="utf-8")
        for fn in (n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef)):
            own = [c for c in ast.walk(fn) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "YoutubeDL"]
            nested = [c for inner in ast.walk(fn) if isinstance(inner, ast.FunctionDef) and inner is not fn
                      for c in ast.walk(inner) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "YoutubeDL"]
            if len(own) > len(nested):
                found.append((name, fn.name, ast.get_source_segment(source, fn) or ""))
    return found


def test_every_place_that_builds_yt_dlp_applies_the_cookie_and_network_options():
    builders = _builders()
    assert builders, "found no YoutubeDL builders: the check itself is broken"
    bad = [f"{mod}:{fn}" for mod, fn, body in builders
           if (mod, fn) not in EXEMPT and not ("_apply_cookie_opts" in body and "_apply_network_opts" in body)]
    assert not bad, f"these build a YoutubeDL without _apply_cookie_opts + _apply_network_opts: {bad}"


def test_the_exemptions_still_build_a_yt_dlp():
    built = {(mod, fn) for mod, fn, _ in _builders()}
    assert set(EXEMPT) <= built, f"exempt but no longer building one (remove them): {sorted(set(EXEMPT) - built)}"
