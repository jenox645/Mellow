"""A paused download says so everywhere: the Queue's counters, badges and buttons, the Feed, the
status bar, in Classic and Tactical, in English and French, also in a window opened after PAUSE and
when another paused download is cancelled. The job list said ACTIVE next to a panel saying PAUSED."""
import re

import pytest

from mellow import config, downloader, jobs

pytestmark = pytest.mark.browser
WAIT = 6000
WORDS = {"en": ("PAUSED", re.compile(r"\b(ACTIVE|RUNNING|RECEIVING|DOWNLOADING|IDLE|STANDBY)\b")),
         "fr": ("EN PAUSE", re.compile(r"\b(EN COURS|RÉCEPTION|AU REPOS|EN VEILLE)\b"))}
MOVING = re.compile(r"[1-9][\d.,\u202f\xa0 ]*[KMk]?[Bo]/s", re.I)


@pytest.fixture
def two_paused(page, client, downloads, media_site):
    """start(theme, language): two downloads running, then PAUSE; the page is on the Queue."""
    page.set_default_timeout(WAIT)

    def start(theme, lang="en"):
        config.update_config(lambda c: c.update(ui_theme=theme, ui_language=lang, download_workers=2))
        page.reload()
        ids = [client.post("/api/download", json={"url": f"{media_site}/crawl/long.mp4", "output_dir": str(downloads / d)})
               .get_json()["job_id"] for d in ("a", "b")]
        _open(page, "queue")
        _moves(page)
        assert client.post("/api/download/pause", json={}).get_json()["status"] == "paused"
        return ids
    yield start
    client.post("/api/cancel", json={})
    jobs.manager.wait_idle(20)


def _moves(page):
    """A speed is shown."""
    page.wait_for_function("p => new RegExp(p, 'i').test(document.body.innerText)", arg=MOVING.pattern)


def _open(page, name):
    page.locator(".nav-item").nth({"feed": 0, "queue": 1}[name]).click()
    page.locator("[data-tour='queue-stats']" if name == "queue" else "[data-tour='feed-progress']").wait_for()


def _stats(page):
    """The Queue's counters in order: active, queued, paused, failed."""
    text = page.locator("[data-tour='queue-stats']").inner_text()
    return [int(n) for n in re.findall(r"^\s*(\d+)\s*$", text, re.M)][:4]


def _paused(page, count, lang="en"):
    """The Queue and the status bar say paused, and nothing on them says something else."""
    word, contradicts = WORDS[lang]
    page.wait_for_function(f"document.querySelector('.statusbar').innerText.toUpperCase().includes({word!r})")
    counters = _stats(page)
    assert (counters[0], counters[2]) == (0, count), counters
    for part in ("[data-tour='queue-active']", "[data-tour='queue-jobs']", ".statusbar"):
        for shown in page.locator(part).all():
            text = shown.inner_text().upper()
            assert not contradicts.search(text), text
            assert not MOVING.search(shown.inner_text()), text
    assert word in page.locator("[data-tour='queue-active']").inner_text().upper()
    assert _resume(page).is_visible()


def _resume(page):
    return page.locator("[data-tour='queue-active'] button", has_text="▶").first


# The status bar shows the download folder, named after the test: no name here says "paused"
@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize("theme", ["classic", "tactical"])
def test_every_place_agrees(page, two_paused, theme, lang):
    two_paused(theme, lang)
    _paused(page, 2, lang)
    if theme == "classic":
        badges = page.locator("[data-tour='queue-jobs'] .q-st-badge").all_inner_texts()   # (earlier tests' jobs too)
        assert [b.upper() for b in badges].count(WORDS[lang][0]) == 2
    _open(page, "feed")
    feed = page.locator("[data-tour='feed-progress']").inner_text()
    assert WORDS[lang][0] in feed.upper() and not MOVING.search(feed), feed
    assert not WORDS[lang][1].search(feed.upper()), feed


@pytest.mark.parametrize("theme", ["classic", "tactical"])
def test_a_window_opened_since_shows_it_and_can_go_on(page, two_paused, theme):
    two_paused(theme)
    _paused(page, 2)
    page.reload()
    _open(page, "queue")
    _paused(page, 2)
    _resume(page).click()
    _moves(page)
    assert not downloader.is_paused()
    assert _stats(page)[0] == 2 and _stats(page)[2] == 0


@pytest.mark.parametrize("theme", ["classic", "tactical"])
def test_cancelling_one_leaves_the_other_as_it_was(page, client, two_paused, theme):
    first, _ = two_paused(theme)
    _paused(page, 2)
    client.delete(f"/api/queue/{first}")
    jobs_left = "document.querySelector('[data-tour=queue-stats]').innerText.match(/^\\s*0?1\\s*$/m)"
    page.wait_for_function(jobs_left)
    assert downloader.is_paused()
    _paused(page, 1)
