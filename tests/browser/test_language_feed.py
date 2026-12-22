"""#129 part 2: the Feed in French. Every state of Classic's Feed is drawn from made-up answers
(page.route: an analyzed video with chapters, a playlist, YouTube search results, a running
download over a held progress stream), first in English, then in French after Config's picker.

With MELLOW_SHOTS=<folder>, each state is saved there in each language (the PR's pictures; the
English ones compared with main's build for a pixel-identical page)."""
import json
import os
import re
import time

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
# A 16×9 grey picture: thumbnails without a request leaving the machine
THUMB = ("data:image/svg+xml," + "%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='9'%3E"
         "%3Crect width='16' height='9' fill='%23556'/%3E%3C/svg%3E")
JOB = "feedjob1"
# The pictures: the whole Feed without scrolling, and a download folder named the same at each run
TALL = {"width": 1280, "height": 1800}
SHOWN_FOLDER = "/home/you/Videos/MellowDLP"


def _json(body):
    return lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


def _video(url):
    return {
        "title": "A Made-Up Talk About Rivers", "file_name": "A Made-Up Talk About Rivers", "is_playlist": False,
        "platform": "YouTube", "uploader": "Nobody Real", "duration": 1830, "thumbnail": THUMB,
        "webpage_url": url, "id": "abc",
        "chapters": [{"index": 1, "title": "Intro", "start": 0, "end": 95},
                     {"index": 2, "title": "The delta", "start": 95, "end": 900},
                     {"index": 3, "title": "Questions", "start": 900, "end": 1830}],
        "previous_download": {"file_path": "/nowhere/A Made-Up Talk About Rivers.mp4", "exists": True,
                              "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 3 * 86400))},
        "size_estimates": {"video": {"best": 900_000_000, "4k": 900_000_000, "1080p": 420_000_000,
                                     "720p": 210_000_000, "480p": 90_000_000, "360p": 50_000_000},
                           "audio": 30_000_000, "heights": {"best": 720, "4k": 720, "1080p": 720, "720p": 720}},
    }


PLAYLIST = {
    "title": "Made-Up Mixtape", "is_playlist": True, "platform": "YouTube", "uploader": "Nobody Real",
    "playlist_count": 3, "thumbnail": THUMB,
    "items": [{"idx": i, "title": f"Song number {i}", "url": f"https://www.youtube.com/watch?v=s{i}", "id": f"s{i}",
               "duration": 180 + i, "uploader": "Nobody Real", "thumbnail": THUMB} for i in (1, 2, 3)],
}

SEARCH = {"query": "rivers", "items": [
    {"idx": i, "title": f"Rivers, part {i}", "url": f"https://www.youtube.com/watch?v=r{i}", "id": f"r{i}",
     "uploader": "Nobody Real", "view_count": 1200 * i, "duration": 300 + i, "thumbnail": THUMB} for i in (1, 2, 3)]}


def _progress_stream(page):
    """A download that runs for good: the stream sends its messages, then waits a day to reconnect."""
    common = {"job_id": JOB, "job_type": "feed", "job_label": "A Made-Up Talk About Rivers", "job_folder": "/nowhere"}
    events = [dict(common, status="starting"),
              dict(common, status="downloading", pct=42.5, speed=2_400_000, eta=75, downloaded=178_500_000,
                   total=420_000_000, current_item_title="A Made-Up Talk About Rivers", filename="talk.mp4")]
    body = "retry: 86400000\n\n" + "".join(f"data: {json.dumps(e)}\n\n" for e in events)
    page.route("**/api/progress", lambda r: r.fulfill(status=200, content_type="text/event-stream", body=body))
    page.route("**/api/queue/status", _json({"jobs": [
        {"id": JOB, "type": "feed", "label": common["job_label"], "status": "active", "url": "https://youtu.be/abc"}]}))


def _shoot(page, name, lang):
    if SHOTS:
        page.mouse.move(0, 0)
        page.locator(".content.active").screenshot(path=f"{SHOTS}/feed-{name}-{lang}.png", animations="disabled")


def _feed(page):
    page.locator(".nav-item").first.click()
    page.locator(".url-input").wait_for()


def _walk(page, lang, words):
    """Every state of the Feed, each checked by a few of its words and saved."""
    url_box = page.locator(".url-input")
    _feed(page)
    url_box.fill("")
    expect(page.locator(".vtitle")).to_have_text(words["title"])
    _shoot(page, "empty", lang)

    # OPTIONS, the presets and ADVANCED OPTIONS open
    page.get_by_role("button", name=words["options"]).click()
    page.locator("[data-tour=feed-advanced-toggle]").click()
    expect(page.locator("[data-tour=feed-advanced-body]")).to_contain_text(words["clipStart"])
    page.wait_for_timeout(400)          # the panels' opening transition
    _shoot(page, "options", lang)
    page.locator(".opts-tab").nth(1).click()           # AUDIO ONLY
    expect(page.locator(".opts-toggles")).to_contain_text(words["normalize"])
    _shoot(page, "options-audio", lang)
    page.locator(".opts-tab").nth(0).click()
    page.get_by_role("button", name=words["options"]).click()

    # A video opened from a playlist: its chapters, the file name, already downloaded
    url_box.fill("https://www.youtube.com/watch?v=abc&list=PLmadeup")
    page.locator(".url-row .btn-primary").click()
    expect(page.locator(".info-card")).to_contain_text(words["already"])
    page.wait_for_timeout(400)
    _shoot(page, "video", lang)
    page.get_by_role("button", name=words["options"]).click()
    page.locator(".opts-adv-toggle", has_text=words["chapters"]).click()
    page.locator(".opts-toggle-item", has_text="The delta").click()
    expect(page.locator(".opts-adv-toggle", has_text=words["chapters"])).to_contain_text(words["chosen"])
    page.wait_for_timeout(400)
    _shoot(page, "video-chapters", lang)
    page.get_by_role("button", name=words["options"]).click()

    # A playlist: its items to tick
    url_box.fill("https://www.youtube.com/playlist?list=PLmadeup")
    page.locator(".url-row .btn-primary").click()
    expect(page.locator(".pending-list")).to_contain_text(words["selected"])
    _shoot(page, "playlist", lang)

    # Words: YouTube search results, one ticked
    url_box.fill("rivers")
    page.locator(".url-row .btn-primary").click()
    page.locator(".search-check").first.click()
    expect(page.locator(".panel", has_text='"rivers"')).to_contain_text(words["ticked"])
    _shoot(page, "search", lang)


ENGLISH = {"title": "FEED COMMAND", "options": "OPTIONS", "clipStart": "CLIP START (HH:MM:SS)",
           "normalize": "Normalize Volume", "already": "✓ ALREADY DOWNLOADED 3D AGO", "chapters": "CHAPTERS · 3", "chosen": "1 CHOSEN",
           "selected": "3 OF 3 SELECTED", "ticked": "1 TICKED"}
FRENCH = {"title": "CENTRE DE COMMANDE", "options": "OPTIONS", "clipStart": "DÉBUT DU CLIP (HH:MM:SS)",
          "normalize": "Volume égalisé", "already": "✓ DÉJÀ TÉLÉCHARGÉ IL Y A 3 J", "chapters": "CHAPITRES · 3", "chosen": "1 CHOISI",
          "selected": "3 SUR 3 CHOISIS", "ticked": "1 COCHÉ"}


def test_every_state_of_the_feed_reads_in_french(page, app_url, downloads):
    from mellow import config
    config.update_config(lambda c: c.update(
        output_dir=SHOWN_FOLDER, download_presets=[{"name": "Podcast", "mode": "audio", "audio_format": "mp3"}],
        recent_output_dirs=[SHOWN_FOLDER + "/Talks"]))
    page.set_viewport_size(TALL)
    page.reload()
    page.locator(".nav-item").first.wait_for()

    def info(route):
        url = route.request.post_data_json["url"]
        _json(PLAYLIST if "playlist" in url else _video(url))(route)
    page.route("**/api/info", info)
    page.route("**/api/search", _json(SEARCH))

    _walk(page, "en", ENGLISH)

    page.locator(".nav-item", has_text="CONFIG").click()
    picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
    picker.scroll_into_view_if_needed()
    picker.select_option("fr")
    expect(page.get_by_text("Langue", exact=True)).to_be_visible()
    _walk(page, "fr", FRENCH)
    # Nothing English left in the Feed's own words (names, numbers and the video's titles aside)
    expect(page.locator(".content.active")).not_to_contain_text("SELECTED")
    expect(page.locator(".content.active")).not_to_contain_text("RESULTS")


def test_a_running_download_reads_in_french(page, app_url, downloads):
    from mellow import config
    config.update_config(lambda c: c.update(output_dir=SHOWN_FOLDER))
    page.set_viewport_size(TALL)
    _progress_stream(page)
    page.route("**/api/info", lambda r: _json(_video(r.request.post_data_json["url"]))(r))
    for lang, words in (("en", ("NOW PROCESSING", "⏸ PAUSE", "CANCEL", "DETAILS")),
                        ("fr", ("EN COURS", "⏸ PAUSE", "ANNULER", "DÉTAILS"))):
        config.update_config(lambda c, lang=lang: c.update(ui_language=lang))
        page.reload()
        _feed(page)
        if not page.locator(".info-card.open").count():      # the analysis is kept in the session
            page.locator(".url-input").fill("https://www.youtube.com/watch?v=abc")
            page.locator(".url-row .btn-primary").click()
        panel = page.locator("[data-tour=feed-progress]")
        for word in words:
            expect(panel).to_contain_text(word)
        expect(panel.locator(".prog-pct")).to_have_text("42.5%" if lang == "en" else "42,5 %")
        page.wait_for_timeout(600)          # the panel's opening transition
        _shoot(page, "downloading", lang)
