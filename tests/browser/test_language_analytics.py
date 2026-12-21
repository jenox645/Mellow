"""#129 part 5: the Analytics page in French. Classic's Data Lake drawn from made-up answers
(page.route): the KPI cards, every chart, Sync Health, Recent Downloads and the History Browser,
then the same page with nothing recorded yet, and ✦ WRAPPED (a year, a quiet year, one that
failed to load), first in English, then in French after Config's picker.

With MELLOW_SHOTS=<folder>, each state is saved there in each language (the PR's pictures; the
English ones compared with main's build for a pixel-identical page)."""
import json
import os
import re
import time
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
TALL = {"width": 1280, "height": 3000}
MB = 1024 ** 2
# The history's dates are fixed; the charts' days end today (the page fills in the days before)
STAMP = "2026-03-14T12:00:00"


def _day(days_ago):
    return time.strftime("%Y-%m-%d", time.localtime(time.time() - days_ago * 86400))


def _ago(hours):
    # On the hour (the Sync Health table shows the seconds): the same picture all through this hour
    return time.strftime("%Y-%m-%dT%H:00:00", time.localtime(time.time() - hours * 3600))


RECORDS = [
    {"id": 1, "title": "Rainy Day Songs — Drizzle", "url": "https://www.youtube.com/watch?v=d1", "platform": "YouTube",
     "format": "audio", "quality": "best", "file_size_bytes": 4 * MB, "timestamp": STAMP, "status": "success",
     "file_path": "/home/you/Music/Drizzle.mp3"},
    {"id": 2, "title": "A Talk About Rivers", "url": "https://vimeo.com/2", "platform": "Vimeo", "format": "video",
     "quality": "1080", "file_size_bytes": 88 * MB, "timestamp": STAMP, "status": "success",
     "file_path": "/home/you/Videos/Rivers.mp4"},
    {"id": 3, "title": "Private video", "url": "https://www.youtube.com/watch?v=x3", "platform": "YouTube",
     "format": "video", "file_size_bytes": None, "timestamp": STAMP, "status": "error",
     "error_message": "ERROR: [youtube] x3: Private video"},
    {"id": 4, "title": "Half a Podcast", "url": "https://example.com/p4", "platform": "Generic", "format": "audio",
     "file_size_bytes": None, "timestamp": STAMP, "status": "cancelled"},
]


def _filled():
    hourly = [0] * 24
    hourly[9], hourly[21], hourly[22] = 3, 7, 4
    dow = [[(d * 7 + h) % 5 if h in (9, 21, 22) else 0 for h in range(24)] for d in range(7)]
    return {
        "total_downloads": 1234, "total_size_bytes": 52 * 1024 * MB, "avg_speed_bps": 3_400_000,
        "success_rate": 93.5, "total_duration_seconds": 512 * 3600, "status_counts": {"success": 1180, "error": 54},
        "by_platform": [{"platform": "YouTube", "count": 1100}, {"platform": "Vimeo", "count": 90},
                        {"platform": "SoundCloud", "count": 44}],
        "storage_by_format": [{"format": "mp4", "bytes": 40 * 1024 * MB}, {"format": "mp3", "bytes": 9 * 1024 * MB},
                              {"format": "m4a", "bytes": 3 * 1024 * MB}],
        "by_day_last_30": [{"day": _day(d), "count": c} for d, c in ((20, 4), (9, 12), (3, 6), (0, 2))],
        "failures_by_day": [{"day": _day(d), "count": c} for d, c in ((9, 2), (3, 1))],
        "storage_growth": [{"day": _day(d), "bytes": b * 1024 * MB} for d, b in ((20, 40), (9, 48), (0, 52))],
        "speed_by_day": [{"day": _day(d), "avg_bps": s} for d, s in ((20, 2_000_000), (9, 4_100_000), (0, 3_400_000))],
        "hourly_activity": hourly, "dow_hourly": dow,
        "sync_runs": [{"synced_at": _ago(2), "name": "Rainy Day Songs", "new_items": 3, "errors": 1,
                       "duration_seconds": 95},
                      {"synced_at": _ago(26), "name": "Talks", "new_items": 0, "errors": 0, "duration_seconds": 12}],
        "recent_records": RECORDS,
    }


def _empty():
    return {"total_downloads": 0, "total_size_bytes": 0, "avg_speed_bps": 0, "success_rate": None,
            "total_duration_seconds": 0, "status_counts": {}, "by_platform": [], "storage_by_format": [],
            "by_day_last_30": [], "failures_by_day": [], "storage_growth": [], "speed_by_day": [],
            "hourly_activity": [0] * 24, "dow_hourly": [], "sync_runs": [], "recent_records": []}


WRAPPED = {"total_downloads": 412, "total_duration_seconds": 190 * 3600, "total_size_bytes": 18 * 1024 * MB,
           "success_rate": 96, "top_uploaders": [{"uploader": "Nobody Real", "count": 80},
                                                 {"uploader": "The Made-Up Band", "count": 41}],
           "monthly": [10, 20, 35, 50, 30, 25, 40, 60, 45, 30, 37, 30],
           "busiest_day": {"day": "2026-08-02", "count": 19}}


def _answers(page, state):
    """The Data Lake's answers, made up (state["empty"] picks an empty one); the rest is the real app."""
    def stats(route):
        body = route.fetch().json()
        body.update(_empty() if state["empty"] else _filled())
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    def history(route):
        if route.request.method != "GET":
            route.continue_()
            return
        rows = [] if state["empty"] else RECORDS
        route.fulfill(status=200, content_type="application/json", body=json.dumps(rows))

    def wrapped(route):
        year = int(parse_qs(urlparse(route.request.url).query)["year"][0])
        mine = time.localtime().tm_year
        if year == mine:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(WRAPPED))
        elif year == mine - 1:
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"total_downloads": 0}))
        else:
            route.fulfill(status=500, content_type="application/json", body=json.dumps({"error": "made up"}))

    page.route(re.compile(r"/api/stats(\?|$)"), stats)
    page.route(re.compile(r"/api/history(\?|$)"), history)
    page.route(re.compile(r"/api/analytics/wrapped"), wrapped)
    page.route(re.compile(r"/api/analytics/overrides"),
               lambda r: r.fulfill(status=200, content_type="application/json", body="{}"))


def _shoot(page, name, lang, modal=False):
    if SHOTS:
        page.mouse.move(0, 0)
        target = page.locator(".modal-box") if modal else page.locator(".content.active")
        target.screenshot(path=f"{SHOTS}/analytics-{name}-{lang}.png", animations="disabled")


def _open(page):
    page.locator(".nav-item").nth(3).click()                     # ANALYTICS
    expect(page.locator(".data-table").last.locator("tbody tr")).to_have_count(len(RECORDS))
    expect(page.locator(".data-table").first.locator("tbody tr")).to_have_count(2)      # Sync Health
    page.wait_for_timeout(300)                                    # the canvases draw after the answer


def _walk(page, state, lang, w):
    content = page.locator(".content.active")
    state["empty"] = False
    _open(page)
    for text in w["page"]:
        expect(content).to_contain_text(text)
    expect(page.locator(".hm-cell").nth(21)).to_have_attribute("title", w["hour"])
    expect(page.locator(".stat-value.editable").first).to_have_attribute("title", w["edit"])
    expect(page.locator(".inp-sm")).to_have_attribute("placeholder", w["search"])
    _shoot(page, "page", lang)

    page.locator("[data-tour=analytics-range] .range-tab").first.click()        # 7D
    expect(content).to_contain_text(w["last7"])
    page.locator("[data-tour=analytics-range] .range-tab").nth(1).click()

    page.locator("[data-tour=analytics-wrapped]").click()
    modal = page.locator(".modal-box")
    for text in w["wrapped"]:
        expect(modal).to_contain_text(text)
    expect(modal.locator("[title]").first).to_have_attribute("title", w["month"])
    _shoot(page, "wrapped", lang, modal=True)
    modal.locator(".modal-footer .btn-secondary").first.click()                   # the year before: quiet
    expect(modal).to_contain_text(w["quiet"])
    _shoot(page, "wrapped-quiet", lang, modal=True)
    modal.locator(".modal-footer .btn-secondary").first.click()                   # two years before: failed
    expect(modal).to_contain_text(w["failed"])
    _shoot(page, "wrapped-failed", lang, modal=True)
    modal.locator(".modal-footer .btn-primary").click()
    expect(page.locator(".modal-box")).to_have_count(0)

    state["empty"] = True
    page.locator(".nav-item").first.click()
    page.locator(".nav-item").nth(3).click()
    expect(page.locator(".data-table").last.locator("tbody tr")).to_have_count(0)
    for text in w["empty"]:
        expect(content).to_contain_text(text)
    page.wait_for_timeout(300)
    _shoot(page, "empty", lang)


ENGLISH = {
    "page": ["DATA LAKE", "ALL TIME", "✦ WRAPPED", "EXPORT CSV", "TOTAL DOWNLOADS", "all time", "STORAGE USED",
             "distinct sources", "bytes/sec", "SUCCESS RATE", "of all attempts (cancels left out)", "CONTENT DURATION",
             "512h", "FAILURES", "errored downloads", "LAST SYNC", "2h ago", "2 logged runs", "Download Trend",
             "DOWNLOADS PER DAY — LAST 30D", "Storage by Format", "DISK USAGE BREAKDOWN", "Platform Breakdown",
             "Activity Heatmap", "DOWNLOADS BY HOUR OF DAY", "Storage Growth", "Speed Trend", "Failures Over Time",
             "Week × Hour Heatmap", "SUN", "SAT", "Sync Health", "LAST 10 LIBRARY / VAULT SYNC RUNS", "DURATION",
             "Recent Downloads", "LAST 10 RECORDS FROM DUCKDB", "PLATFORM", "SUCCESS", "ERROR", "CANCELLED",
             "History Browser", "FULL DOWNLOAD HISTORY — SEARCH · REDOWNLOAD · OPEN", "ALL TYPES", "‹ PREV", "NEXT ›",
             "ACTIONS", "↻ DL", "▶ OPEN"],
    "hour": "21:00 — 7 downloads", "edit": "Click to edit", "search": "Search title / url / uploader...",
    "last7": "DOWNLOADS PER DAY — LAST 7D",
    "wrapped": ["✦ MELLOW WRAPPED", "DOWNLOADS", "HOURS OF MEDIA", "190h", "STORAGE", "SUCCESS RATE", "TOP CHANNELS",
                "MONTH BY MONTH", "Busiest day:", "with 19 downloads", "CLOSE"],
    "month": "10 downloads",
    "quiet": "A QUIET YEAR", "failed": "TRY AGAIN IN A MOMENT",
    "empty": ["NEVER", "0 logged runs", "NO FAILURES IN RANGE", "NO SYNC RUNS LOGGED YET — RUN A VAULT OR LIBRARY SYNC",
              "NO RECORDS YET — START DOWNLOADING TO POPULATE THE DATA LAKE", "NO MATCHING RECORDS"],
}
FRENCH = {
    "page": ["LAC DE DONNÉES", "TOUT", "✦ WRAPPED", "EXPORTER EN CSV", "TÉLÉCHARGEMENTS", "depuis le début",
             "ESPACE UTILISÉ", "sources différentes", "octets/s", "TAUX DE RÉUSSITE", "des essais (annulations à part)",
             "DURÉE DES MÉDIAS", "512 h", "ÉCHECS", "téléchargements en erreur", "DERNIÈRE SYNCHRO", "il y a 2 h",
             "2 synchros enregistrées", "Rythme des téléchargements", "PAR JOUR — 30 DERNIERS JOURS", "Espace par format",
             "RÉPARTITION DE L'ESPACE DISQUE", "Par plateforme", "Heures d'activité", "TÉLÉCHARGEMENTS PAR HEURE",
             "Croissance du stockage", "Évolution de la vitesse", "Échecs dans le temps", "Semaine × heure", "DIM", "SAM",
             "Santé des synchros", "LES 10 DERNIÈRES SYNCHROS", "DURÉE", "Derniers téléchargements",
             "LES 10 DERNIERS ENREGISTREMENTS DE DUCKDB", "PLATEFORME", "RÉUSSI", "ERREUR", "ANNULÉ",
             "Tout l'historique", "RECHERCHER · RETÉLÉCHARGER · OUVRIR", "TOUS LES TYPES", "‹ PRÉC.", "SUIV. ›",
             "ACTIONS", "↻ DL", "▶ OUVRIR"],
    "hour": "21:00 — 7 téléchargements", "edit": "Cliquer pour modifier", "search": "Titre, lien ou chaîne…",
    "last7": "PAR JOUR — 7 DERNIERS JOURS",
    "wrapped": ["✦ MELLOW WRAPPED", "TÉLÉCHARGEMENTS", "HEURES DE MÉDIAS", "190 h", "ESPACE", "TAUX DE RÉUSSITE",
                "CHAÎNES EN TÊTE", "MOIS PAR MOIS", "Jour record :", "avec 19 téléchargements", "FERMER"],
    "month": "10 téléchargements",
    "quiet": "UNE ANNÉE CALME", "failed": "RÉESSAYEZ DANS UN INSTANT",
    "empty": ["JAMAIS", "0 synchro enregistrée", "AUCUN ÉCHEC SUR LA PÉRIODE", "AUCUNE SYNCHRO ENREGISTRÉE",
              "RIEN D'ENREGISTRÉ POUR L'INSTANT", "AUCUN ENREGISTREMENT NE CORRESPOND"],
}


def test_the_analytics_page_reads_in_french(page, app_url, downloads):
    state = {"empty": False}
    page.set_viewport_size(TALL)
    _answers(page, state)
    page.reload()
    page.locator(".nav-item").first.wait_for()

    _walk(page, state, "en", ENGLISH)

    page.locator(".nav-item", has_text="CONFIG").click()
    picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
    picker.scroll_into_view_if_needed()
    picker.select_option("fr")
    expect(page.get_by_text("Langue", exact=True)).to_be_visible()
    _walk(page, state, "fr", FRENCH)
    content = page.locator(".content.active")
    for english in ("HISTORY", "STORAGE", "NO RECORDS", "LOGGED", "NEVER", "PER DAY"):
        expect(content).not_to_contain_text(english)
