"""#129: the app around the pages in French: the sidebar, the top bar, the status bar (idle, with
everything that needs the user, downloading, paused, processing), the desktop app's title bar, the
start screen, the victory screen, the App's own windows (shortcuts, resume, What's new, updating)
and its toasts. Each state in English, then in French.

With MELLOW_SHOTS=<folder>, each state is saved there in each language (the PR's pictures; the
English ones compared with main's build for a pixel-identical app)."""
import json
import os
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
NOW = "2026-12-22T14:05:09"
SIZES = [(1280, 900), (1084, 741)]          # a usual window, and the desktop app's smallest
SYSTEM = {"app_version": "2.18.0", "ytdlp_version": "2026.12.12", "ffmpeg": True, "ffmpeg_path": "/usr/bin/ffmpeg",
          "js_runtime": {"name": "Node.js", "version": "22.1.0", "supported": True}, "window_frame": "custom",
          "disk_free_bytes": 120_000_000_000, "disk_low": False, "disk_low_bytes": 5_000_000_000}
BROKEN = {**SYSTEM, "ffmpeg": False, "ffmpeg_path": None, "ffmpeg_installable": True, "js_runtime": None}
JOB = {"job_id": "c1", "job_type": "feed", "job_label": "x"}
RESTORABLE = [{"id": f"r{n}", "type": "sync" if n == 1 else "feed", "label": f"A long talk, part {n}"} for n in range(10)]

# What each state must say, in English and in French
WORDS = {
    "idle": {"en": ["FEED", "QUEUE", "ANALYTICS", "SIGNAL API", "DATA LAKE", "SYS STATUS", "DL SPEED", "RECORDS",
                    "ALL SYSTEMS NOMINAL", "COMMAND", "IDLE", "DISK", "OUT"],
             "fr": ["FEED", "FILE", "ANALYSES", "API SIGNAL", "LAC DE DONNÉES", "ÉTAT DU SYSTÈME", "VITESSE", "TÉLÉCHARGÉS",
                    "TOUT EST EN ORDRE", "COMMANDE", "AU REPOS", "DISQUE", "DEST."]},
    "actions": {"en": ["FFMPEG MISSING — GET IT", "MELLOWDLP 9.9.9 — UPDATE", "YT-DLP 2026.12.20 — UPDATE", "NO JS RUNTIME"],
                "fr": ["FFMPEG ABSENT — INSTALLER", "MELLOWDLP 9.9.9 — INSTALLER", "YT-DLP 2026.12.20 — INSTALLER", "SANS MOTEUR JS"]},
    "live": {"en": ["RECEIVING", "ITEM", "+2 JOBS", "ETA"], "fr": ["RÉCEPTION", "N°", "+2 TÂCHES", "RESTE"]},
    "paused": {"en": ["PAUSED"], "fr": ["EN PAUSE"]},
    "processing": {"en": ["PROCESSING"], "fr": ["TRAITEMENT"]},
    "splash": {"en": ["WELCOME, ADMINISTRATOR"], "fr": ["BIENVENUE, ADMINISTRATEUR"]},
    "signed-out": {"en": ["NOT SIGNED IN", "Still not working?"], "fr": ["NON CONNECTÉ", "Toujours rien ?"]},
    "victory": {"en": ["PLAYLIST COMPLETE", "3 ITEMS DOWNLOADED", "click anywhere"],
                "fr": ["PLAYLIST TERMINÉE", "3 ÉLÉMENTS TÉLÉCHARGÉS", "cliquez n’importe où"]},
    "shortcuts": {"en": ["KEYBOARD SHORTCUTS", "Close dialogs"], "fr": ["RACCOURCIS CLAVIER", "Fermer les fenêtres"]},
    "resume": {"en": ["RESUME PENDING DOWNLOADS?", "10 download(s) hadn't finished", "+2 more", "RESUME ALL"],
               "fr": ["REPRENDRE LES TÉLÉCHARGEMENTS ?", "10 téléchargements n’étaient pas finis", "+2 autres", "TOUT REPRENDRE"]},
    "whats-new": {"en": ["WHAT'S NEW", "THIS VERSION", "NICE"], "fr": ["NOUVEAUTÉS", "CETTE VERSION", "PARFAIT"]},
    "updating": {"en": ["UPDATING TO v9.9.9", "DOWNLOADING"], "fr": ["MISE À JOUR VERS v9.9.9", "TÉLÉCHARGEMENT"]},
}
# The toast each event brings: (event, English, French)
TOASTS = [
    ({"status": "complete", "job_id": "t1", "title": "Song"}, ["Download Complete", "OPEN FILE"], ["Téléchargement terminé", "OUVRIR"]),
    ({"status": "complete", "job_id": "t2", "job_type": "sync", "job_label": "Sync — Lofi (1 playlist(s))", "title": "x",
      "sync_summary": {"new": 1, "already": 2, "failed": 1}},
     ["Sync Complete", "Lofi: 1 new · 2 already in the folder · 1 failed"],
     ["Synchro terminée", "Lofi : 1 nouveau · 2 déjà dans le dossier · 1 échec"]),
    ({"status": "complete", "job_id": "t3", "job_type": "sync", "job_label": "Library sync — Lofi", "title": "x",
      "sync_summary": {"new": 0, "already": 3, "failed": 0, "mirror_not_applied": True}},
     ["Sync: Up To Date", "up to date, nothing new (3 already in the folder)", "mirror runs from SYNC OPTIONS"],
     ["Synchro : à jour", "à jour, rien de nouveau (3 déjà dans le dossier)", "OPTIONS DE SYNCHRO"]),
    ({"status": "error", "job_id": "t4", "message": "Unable to extract the player"},
     ["often means yt-dlp is outdated", "UPDATE YT-DLP"], ["yt-dlp n’est plus à jour", "METTRE À JOUR YT-DLP"]),
    ({"status": "error", "job_id": "t5"}, ["Download failed"], ["Téléchargement échoué"]),
    ({"status": "cancelled", "job_id": "t6"}, ["Cancelled", "Download stopped"], ["Annulé", "Téléchargement arrêté"]),
    ({"status": "queue_done", "count": 4, "folders": []}, ["Queue Finished", "4 downloads done"], ["File terminée", "4 téléchargements finis"]),
    ({"status": "app_update", "stage": "error", "message": "x"}, ["Update Failed", "RELEASE PAGE"], ["Mise à jour échouée", "PAGE DE LA VERSION"]),
    ({"status": "ffmpeg_install", "stage": "done", "version": "9.0"}, ["FFmpeg Installed"], ["FFmpeg installé"]),
    ({"status": "ytdlp_updated", "ok": True, "restart_required": True}, ["Restart To Finish"], ["Redémarrez pour finir"]),
]
# Words cut by their own box, or drawn past the edge of the bar they're in (a title and a folder are
# cut on purpose, with the whole of it on hover)
CUT = """() => [...document.querySelectorAll('.sidebar *, .topbar *, .statusbar .sb-cell, .modal-title, .modal-footer *, .notif *, .titlebar *')]
  .filter(el => el.checkVisibility() && el.innerText && !el.matches('.sb-title, .sb-title *, .sb-out, .sb-out *'))
  .filter(el => { const r = el.getBoundingClientRect(), p = el.closest('.sidebar, .topbar, .statusbar, .modal-box, .notif, .titlebar').getBoundingClientRect();
    return r.right > p.right + 1 || r.left < p.left - 1 || el.scrollWidth > el.clientWidth + 1 && el.clientWidth && getComputedStyle(el).display !== 'inline'
      || r.height > 30 && el.matches('.nav-item, .sys-stat, .stext, .topbar > *') && r.height > 40; })
  .map(el => el.className + ': ' + el.innerText.slice(0, 50) + ' to ' + Math.round(el.getBoundingClientRect().right))"""

# How much of each of the status bar's actions can be seen: 1 whole, 0 not at all
SHOWN = """() => [...document.querySelectorAll('.sb-act')].map(el => { const r = el.getBoundingClientRect(), b = el.parentElement.getBoundingClientRect();
  const w = Math.min(r.right, b.right, innerWidth) - Math.max(r.left, b.left), h = Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top);
  return w <= 0 || h <= 0 ? 0 : +(w * h / (r.width * r.height)).toFixed(2); })"""


def _json(body, status=200):
    return lambda r: r.fulfill(status=status, content_type="application/json", body=json.dumps(body))


def _push(**event):
    from mellow import server
    server._push_progress(event)


@pytest.fixture(params=SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def size(request):
    return request.param


class Look:
    """Checks (and with MELLOW_SHOTS saves) one state of the app."""

    def __init__(self, page, lang, size):
        self.page, self.lang, self.size = page, lang, size
        page.set_viewport_size({"width": size[0], "height": size[1]})

    def open(self, system=SYSTEM, wait=True, **routes):
        """The page started again in this language, with this /api/system"""
        page = self.page
        page.unroute_all()
        page.route("**/api/system", _json(system))
        for path, body in {"whats-new": {"show": False}, "check-app-update": {}, "check-ytdlp-update": {}, **routes}.items():
            page.route(f"**/api/{path.replace('__', '/')}", _json(body))
        page.evaluate("lang => { localStorage.setItem('mellow-language', lang); localStorage.removeItem('mellow_ytdlp_check_ts'); }", self.lang)
        page.reload()
        if wait:
            page.locator(".nav-item").first.wait_for()

    def see(self, state, where="body", first=None):
        page = self.page
        for words in WORDS[state][self.lang][:first]:
            expect(page.locator(where)).to_contain_text(words)
        if self.lang == "fr":
            for english in WORDS[state]["en"]:
                if english not in WORDS[state]["fr"]:
                    expect(page.locator(where)).not_to_contain_text(re.compile(r"(?<!\w)" + re.escape(english) + r"(?!\w)"))
        page.wait_for_timeout(250)       # the entrance animations' layout
        assert page.evaluate(CUT) == [], f"{state} {self.lang}"
        if SHOTS:
            page.mouse.move(0, 0)
            page.screenshot(path=f"{SHOTS}/{state}-{self.size[0]}-{self.lang}.png", animations="disabled")


@pytest.fixture(params=["en", "fr"])
def look(request, page, downloads, size):
    from mellow import config
    config.update_config(lambda c: c.update(ui_language=request.param, clipboard_watch=False))
    page.clock.set_fixed_time(NOW)
    page.context.add_init_script("Math.random = () => 0.2")            # the same mascot at every start
    return Look(page, request.param, size)


def test_the_chrome(look):
    page = look.page
    look.open()
    look.see("idle")
    tips = [b.get_attribute("title") for b in page.locator(".titlebar-btn").all()]
    # A headless window is as big as its screen: maximized
    assert tips == (["Minimize", "Restore", "Close"] if look.lang == "en" else ["Réduire", "Restaurer", "Fermer"])
    disk, sys_marks = page.locator(".sb-disk"), page.locator(".sb-sys")
    expect(disk).to_have_attribute("title", re.compile("Free space on" if look.lang == "en" else "Espace libre sur"))
    expect(sys_marks).to_have_attribute("title", re.compile("JS runtime Node" if look.lang == "en" else "Moteur JS Node"))

    # All four at once: as many as fit, the most urgent first, and never at the folder's or the disk's expense
    look.open(system=BROKEN, **{
        "check-app-update": {"current": "2.18.0", "latest": "9.9.9", "update_available": True, "can_install": True},
        "check-ytdlp-update": {"installed": "2026.12.12", "latest": "2026.12.20", "update_available": True}})
    expect(page.locator(".statusbar .sb-update")).to_have_count(4)
    page.locator(".notif").click()                                     # whichever offer came last
    look.see("actions", ".statusbar")
    shown = page.evaluate(SHOWN)
    assert shown == sorted(shown, reverse=True) and shown.count(1) >= 2 and set(shown) <= {0, 1}, shown
    expect(page.locator(".stext")).to_have_text("FFMPEG MISSING" if look.lang == "en" else "FFMPEG ABSENT")

    look.open()
    for n in (2, 3):                                                   # two others in the background
        _push(status="downloading", pct=5, speed=1, eta=9, job_id=f"c{n}", job_type="feed", job_label="y")
    page.wait_for_timeout(200)
    _push(status="cancelled", job_id="c2", quiet=True)                 # the main panel is free for c1
    _push(status="starting", **JOB)
    _push(status="sync_plan", job_id="c1", job_type="sync", job_label="Sync — Lofi (1 playlist(s))", total=5, have=0, new=5,
          items=[{"idx": n, "id": str(n), "title": f"Song {n}"} for n in range(5)], have_items=[])
    _push(status="downloading", pct=5, speed=1, eta=9, job_id="c4", job_type="feed", job_label="z")
    _push(status="downloading", pct=42, speed=3_000_000, eta=75, current_item_title="Aruarian Dance", **JOB)
    look.see("live", ".statusbar")
    _push(status="paused")
    look.see("paused", ".statusbar")
    _push(status="resumed")
    _push(status="processing", **JOB)
    look.see("processing", ".statusbar")
    title = page.title()
    assert title == ("⚙ processing — MellowDLP" if look.lang == "en" else "⚙ traitement — MellowDLP")
    for n in (1, 3, 4):
        _push(status="cancelled", job_id=f"c{n}", quiet=True)


def test_a_download_leaves_room_for_the_most_urgent_action(look):
    """A long title and a long folder give way first: what needs the user is whole, and the folder still there."""
    page = look.page
    look.open(system=BROKEN, **{"check-app-update": {"current": "2.18.0", "latest": "9.9.9", "update_available": True, "can_install": True}})
    job = {"job_id": "u1", "job_type": "feed", "job_label": "x", "job_folder": "/home/somebody/Music/A folder with quite a long name/And another"}
    _push(status="starting", **job)
    _push(status="downloading", pct=42, speed=3_000_000, eta=75, current_item_title="A rather long title of a talk about everything " * 3, **job)
    expect(page.locator(".statusbar.live .sb-act")).to_have_count(3)
    page.wait_for_timeout(400)
    shown = page.evaluate(SHOWN)
    out = page.locator(".sb-out").bounding_box()
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/live-actions-{look.size[0]}-{look.lang}.png", animations="disabled")
    _push(status="cancelled", job_id="u1", quiet=True)
    assert shown[0] == 1 and set(shown) <= {0, 1}, shown
    assert out["width"] >= 90 and out["x"] + out["width"] <= look.size[0] + 1


def test_the_start_and_victory_screens(look):
    page = look.page
    look.open()
    page.unroute("**/api/system")
    page.route("**/api/system", _json({"error": "x", "download": "https://example.com/mellow"}, 401))
    page.reload()
    look.see("signed-out", ".loading-screen")
    page.unroute("**/api/system")
    page.route("**/api/system", lambda r: r.abort())                   # no answer: the splash stays up
    page.reload()
    expect(page.locator(".loading-title")).to_contain_text(WORDS["splash"][look.lang][0])
    expect(page.locator(".loading-screen")).to_contain_text("ATTEMPT" if look.lang == "en" else "ESSAI")

    look.open()
    job = {"job_id": "v1", "job_type": "sync", "job_label": "Sync — Lofi (1 playlist(s))"}
    _push(status="starting", **job)
    for n in range(3):
        _push(status="item_done", video_id=f"v{n}", title=f"Song {n}", **job)
    _push(status="complete", title="x", sync_summary={"new": 3, "already": 0, "failed": 0}, **job)
    look.see("victory", ".victory-overlay")


def test_the_apps_own_windows(look):
    page = look.page
    look.open(**{"queue__restorable": {"jobs": RESTORABLE}})
    look.see("resume", ".modal-box")
    look.open(**{"whats-new": {"show": True, "current": "2.18.0", "entries": [
        {"version": "2.18.0", "items": [{"title": "French", "text": "The app speaks French."}]}]}})
    look.see("whats-new", ".modal-box")
    look.open()
    page.keyboard.press("?")
    look.see("shortcuts", ".modal-box")
    page.keyboard.press("Escape")
    _push(status="app_update", stage="downloading", pct=42, version="9.9.9")
    look.see("updating", ".modal-box")


def test_the_toasts(look):
    page = look.page
    look.open()
    page.wait_for_timeout(300)
    toast = page.locator(".notif")
    for event, english, french in TOASTS:
        _push(**event, **({"file_path": "/m/Song.mp3"} if event.get("title") == "Song" else {}))
        for words in (english if look.lang == "en" else french):
            expect(toast).to_contain_text(words)
        assert page.evaluate(CUT) == [], words
        if page.locator(".victory-overlay").count():
            page.locator(".victory-overlay").click()


def test_a_language_picked_while_the_app_is_open_reaches_the_chrome_at_once(page, app_url, downloads):
    expect(page.locator(".nav-item").nth(1)).to_contain_text("QUEUE")
    page.locator(".nav-item", has_text="CONFIG").click()
    page.get_by_role("combobox", name=re.compile("Language|Langue")).select_option("fr")
    expect(page.locator(".nav-item").nth(1)).to_contain_text("FILE")
    expect(page.locator(".stext")).to_have_text(re.compile("TOUT EST EN ORDRE|FFMPEG ABSENT"))
    expect(page.locator(".sb-link")).to_contain_text("AU REPOS")
    expect(page.locator(".topbar-guide")).to_have_attribute("title", re.compile("À quoi sert"))
