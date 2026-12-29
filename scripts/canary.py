"""yt-dlp canary — do the app's extraction paths still work on the newest yt-dlp?

Run by .github/workflows/canary.yml against the yt-dlp pre-release, and
runnable locally:  python scripts/canary.py

A probe can fail for two very different reasons:
  * yt-dlp (or our wrapper) broke          -> that is what the canary is for
  * the site refused this machine          -> bot checks and login walls, which
    CI runners on datacenter IPs hit all the time; says nothing about the app
Only the first kind fails the run. The second is reported as a warning so a
blocked runner doesn't page anyone every Monday.

YouTube doesn't always say it refused: a video may just come without a usable
format. That counts as refused only when another YouTube probe of the same run
was asked to prove it isn't a bot; alone, it is what a real break looks like.
A probe that looks broken is tried once more before it fails the run.
"""
from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import sleep
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yt_dlp  # noqa: E402

from mellow import downloader  # noqa: E402

# Long-lived public videos. Every target must be fetchable anonymously —
# Vimeo was dropped because it now requires a login for any extraction.
VIDEO_URLS = [
    "https://www.youtube.com/watch?v=jNQXAC9IVRw",  # "Me at the zoo"
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://archive.org/details/BigBuckBunny_124",  # non-YouTube control
]
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLBCF2DAC6FFB574DE"

# The site turned this machine away; not an extraction bug.
ACCESS_DENIED_RE = re.compile(
    r"sign in to confirm|not a bot|logged.in|log in|login required|use --cookies"
    r"|http error 429|too many requests|rate.limit|http error 403",
    re.IGNORECASE,
)

# YouTube's bot check: what makes a formatless video of the same run a refusal too
BOT_CHECK_RE = re.compile(r"not a bot", re.IGNORECASE)
NO_FORMAT_RE = re.compile(r"requested format is not available|no video formats found", re.IGNORECASE)

# Before trying the probes that look broken once more
RETRY_WAIT_SECS = 20


def _probe_video(url: str) -> str:
    info = downloader.get_video_info(url)
    if not info.get("title"):
        raise RuntimeError("no title in info dict")
    return repr(info["title"])


def _probe_playlist(url: str) -> str:
    items = downloader.get_playlist_items(url)
    if not items:
        raise RuntimeError("0 items returned")
    return f"{len(items)} items"


@dataclass
class Probe:
    url: str
    run: Callable[[str], str]
    error: str = ""             # "" once it passed
    warnings: list[str] = field(default_factory=list)

    @property
    def youtube(self) -> bool:
        return "youtube.com/" in self.url


@contextmanager
def _warnings_kept(kept: list[str]) -> Iterator[None]:
    """Keep what yt-dlp warns about: the app's calls are quiet, and it is often the why."""
    def keep(_ydl, message, *_args, **_kwargs) -> None:
        line = " ".join(str(message).split())
        if line not in kept:
            kept.append(line)
    with patch.object(yt_dlp.YoutubeDL, "report_warning", keep):
        yield


def _try(probe: Probe) -> None:
    probe.error, probe.warnings = "", []
    try:
        with _warnings_kept(probe.warnings):
            result = probe.run(probe.url)
        print(f"OK       {probe.url} -> {result}")
    except Exception as exc:
        probe.error = " ".join(str(exc).split()) or type(exc).__name__
        print(f"FAILED   {probe.url}: {probe.error}")
        for line in probe.warnings:
            print(f"         yt-dlp warned: {line}")


def _blocked(probe: Probe, probes: list[Probe]) -> bool:
    """Whether a failed probe says the site refused this machine, not that yt-dlp broke."""
    if ACCESS_DENIED_RE.search(probe.error):
        return True
    return (probe.youtube and bool(NO_FORMAT_RE.search(probe.error))
            and any(p.youtube and BOT_CHECK_RE.search(p.error) for p in probes if p is not probe))


def _broken(probes: list[Probe]) -> list[Probe]:
    return [p for p in probes if p.error and not _blocked(p, probes)]


def main() -> int:
    probes = [Probe(url, _probe_video) for url in VIDEO_URLS] + [Probe(PLAYLIST_URL, _probe_playlist)]
    for probe in probes:
        _try(probe)
    if again := _broken(probes):
        print(f"\nTrying {len(again)} once more in {RETRY_WAIT_SECS} s:")
        sleep(RETRY_WAIT_SECS)
        for probe in again:
            _try(probe)

    # Judged at the end: the bot check may come after the video without formats
    broken = _broken(probes)
    blocked = [p for p in probes if p.error and p not in broken]
    print()
    for p in blocked:
        # GitHub Actions annotation; harmless noise when run locally
        print(f"::warning title=Canary probe blocked::{p.url} refused this runner ({p.error[:200]})")
    if all(p in blocked for p in probes if p.youtube):
        which = "Every probe" if len(blocked) == len(probes) else "Every YouTube probe"
        print(f"::warning title=Canary inconclusive::{which} was blocked, so this run proves nothing "
              "about YouTube either way. Run `python scripts/canary.py` from a home connection.")
    if broken:
        print("\nCANARY FAILURES (the newest yt-dlp may have broken extraction):")
        for p in broken:
            print(f"  {p.url}: {p.error}")
            print(f"::error title=Canary probe failed::{p.url}: {p.error[:200]}")
        return 1
    print(f"\n{len(probes) - len(blocked)}/{len(probes)} probes passed, {len(blocked)} blocked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
