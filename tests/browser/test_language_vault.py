"""#129 part 4: the Vault in French. Every state of Classic's Vault is drawn from made-up answers
(page.route): the folder cards (a synced folder whose last syncs failed, a watched folder over its
budget, an unplugged one), each card's menu and every dialog it opens (stats and budget, link, sync,
the mirror diff, rename, move, duplicates, watch folder, add playlist, a drop), an open folder (its
sync report, cards and list, RANDOMIZE, SELECT, a file's menu, delete, RE-TAG), and the Feed's
"save to the Vault?" step, first in English, then in French after Config's picker.

With MELLOW_SHOTS=<folder>, each state is saved there in each language (the PR's pictures; the
English ones compared with main's build for a pixel-identical page)."""
import json
import os
import re
import time
from urllib.parse import urlparse

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
TALL = {"width": 1280, "height": 1400}
ROOT = "/home/you/Videos/MellowDLP"
RAINY = ROOT + "/Rainy Day Songs"
TALKS = ROOT + "/Talks"
GB = 1024 ** 3
THUMB = ("data:image/svg+xml," + "%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='9'%3E"
         "%3Crect width='16' height='9' fill='%23556'/%3E%3C/svg%3E")
# Fixed dates (the cards' and the list's dates are the same at every run)
CREATED = time.mktime((2026, 3, 14, 12, 0, 0, 0, 0, -1))


def _ago(days):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - days * 86400 - 600))


FOLDERS = [
    {"name": "Rainy Day Songs", "path": RAINY, "item_count": 4, "size_bytes": int(0.4 * GB), "playlist_count": 2,
     "library_id": 1, "library_name": "Rainy Day Songs", "last_synced": _ago(2), "sync_failures": 2,
     "sync_retry_in": 5400},
    {"name": "Talks", "path": TALKS, "item_count": 1, "size_bytes": 6 * GB, "playlist_count": 0, "watched": True},
    {"name": "Old Drive Rips", "path": "/media/usb/Old Drive Rips", "item_count": 0, "size_bytes": 0,
     "playlist_count": 1, "missing": True},
]
LIBRARY = [{"id": 1, "name": "Rainy Day Songs", "last_synced": _ago(2), "sync_mode": "add"}]
FILES = [{"name": name, "path": RAINY + "/" + name, "size_bytes": size, "modified": CREATED, "created": CREATED,
          "ext": name.rsplit(".", 1)[1]}
         for name, size in (("Drizzle.mp3", 4_200_000), ("Puddles.mp3", 5_100_000), ("Thunder Live.mp4", 88_000_000),
                            ("Umbrella.mp3", 3_900_000))]
REPORT = {"status": "complete", "finished_at": _ago(2), "archived": 38, "added": ["Drizzle", "Puddles"],
          "filtered": ["Thunder (live stream)"],
          "failed": [{"title": "Private video", "hint": "Only its owner can watch it.",
                      "message": "ERROR: [youtube] xyz: Private video", "url": "https://www.youtube.com/watch?v=xyz"}]}
STATS = {"path": TALKS, "media_count": 1, "audio_count": 0, "video_count": 1, "total_size_bytes": 6 * GB,
         "avg_size_bytes": 6 * GB, "linked_playlists": 0, "formats": {"mp4": 1},
         "largest_file": {"name": "Rivers.mp4", "size": 6 * GB}, "smallest_file": {"name": "Rivers.mp4", "size": 6 * GB},
         "newest_file": {"name": "Rivers.mp4", "ts": time.time() - 3 * 86400},
         "oldest_file": {"name": "Rivers.mp4", "ts": time.time() - 3 * 86400}}
CLEANUP = {"over_bytes": 1 * GB, "candidates": [{"path": TALKS + "/Rivers.mp4", "name": "Rivers.mp4", "size": 6 * GB,
                                                 "mtime": CREATED}]}
PLAYLISTS = ["https://www.youtube.com/playlist?list=PLrainy", "https://www.youtube.com/playlist?list=PLstorms"]
MIRROR = {"to_delete": [{"path": RAINY + "/Umbrella.mp3", "name": "Umbrella.mp3", "size": 3_900_000}],
          "to_add_count": 3, "unchanged_count": 38, "fetch_errors": []}
DUPES = {"total_wasted_bytes": 5_100_000, "groups": [{"video_id": "abc123", "wasted_bytes": 5_100_000, "copies": [
    {"path": RAINY + "/Puddles.mp3", "name": "Puddles.mp3", "size": 5_100_000, "folder": "Rainy Day Songs"},
    {"path": TALKS + "/Puddles.mp3", "name": "Puddles.mp3", "size": 5_100_000, "folder": "Talks"}]}]}
PLAYLIST_INFO = {"title": "Made-Up Mixtape", "is_playlist": True, "platform": "YouTube", "uploader": "Nobody Real",
                 "playlist_count": 2, "thumbnail": THUMB,
                 "items": [{"idx": i, "title": f"Song number {i}", "url": f"https://www.youtube.com/watch?v=s{i}",
                            "id": f"s{i}", "duration": 180, "uploader": "Nobody Real", "thumbnail": THUMB} for i in (1, 2)]}


def _answers(page):
    """The Vault's answers, made up; everything else goes to the real app."""
    bodies = {
        "/api/vault": {"folders": FOLDERS}, "/api/library": LIBRARY, "/api/vault/folder": {"files": FILES},
        "/api/vault/file-thumbs": {"thumbs": {f["path"]: THUMB for f in FILES}},
        "/api/vault/folder-previews": {"thumbs": []}, "/api/vault/sync-report": {"report": REPORT},
        "/api/vault/folder-stats": STATS, "/api/vault/cleanup-candidates": CLEANUP,
        "/api/vault/playlists": {"playlists": PLAYLISTS, "sync_mode": "add",
                                 "sync_format": {"sync_audio": True, "audio_format": "mp3"}},
        "/api/vault/mirror-preview": MIRROR, "/api/vault/duplicates": DUPES,
        "/api/browse-folder": {"path": "/home/you/Music"}, "/api/info": PLAYLIST_INFO,
    }

    def handle(route):
        path = urlparse(route.request.url).path
        if path in bodies:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(bodies[path]))
        elif path == "/api/vault/stream":
            route.fulfill(status=404, body="")
        else:
            route.continue_()
    page.route(re.compile(r"/api/(vault|library|browse-folder|info)"), handle)


def _shoot(page, name, lang, modal=False):
    if SHOTS:
        page.mouse.move(0, 0)
        target = page.locator(".modal-box") if modal else page.locator(".content.active")
        target.screenshot(path=f"{SHOTS}/vault-{name}-{lang}.png", animations="disabled")


def _close_modal(page):
    page.locator(".modal-close").click()
    expect(page.locator(".modal-box")).to_have_count(0)


def _card_menu(page, card, item):
    page.locator(".vfc-menu-btn").nth(card).click()
    page.locator(".vfc-menu-item", has_text=item).click()


def _walk(page, lang, w):
    page.locator(".nav-item").nth(2).click()                       # VAULT
    content = page.locator(".content.active")
    expect(page.locator(".vault-folder-card")).to_have_count(3)
    expect(page.locator(".vtitle")).to_have_text(w["title"])
    expect(content).to_contain_text(w["failures"])
    expect(content).to_contain_text(w["overBudget"])
    expect(content).to_contain_text(w["missing"])
    _shoot(page, "root", lang)

    page.locator(".vfc-menu-btn").first.click()
    expect(page.locator(".vfc-menu-popup")).to_contain_text(w["menuArchive"])
    _shoot(page, "root-menu", lang)
    page.locator(".vfc-menu-btn").first.click()

    # Stats & budget of the folder over its budget, with what to delete
    _card_menu(page, 1, w["menuStats"])
    page.get_by_role("button", name=w["candidates"]).click()
    expect(page.locator(".modal-box")).to_contain_text("Rivers.mp4")
    expect(page.locator(".modal-box")).to_contain_text(w["toFree"])
    _shoot(page, "stats", lang, modal=True)
    _close_modal(page)

    _card_menu(page, 0, w["menuLink"])
    expect(page.locator(".modal-box")).to_contain_text("PLstorms")
    _shoot(page, "link", lang, modal=True)
    _close_modal(page)

    _card_menu(page, 0, w["menuSync"])
    expect(page.locator(".modal-box")).to_contain_text(w["autoOff"])
    _shoot(page, "sync", lang, modal=True)
    page.locator(".modal-box .pill", has_text=w["mirror"]).click()
    page.get_by_role("button", name=w["previewMirror"]).click()
    expect(page.locator(".modal-box")).to_contain_text(w["toDelete"])
    _shoot(page, "mirror", lang, modal=True)
    _close_modal(page)

    _card_menu(page, 0, w["menuRename"])
    expect(page.locator(".modal-box .form-input")).to_have_value("Rainy Day Songs")
    _shoot(page, "rename", lang, modal=True)
    _close_modal(page)

    _card_menu(page, 0, w["menuMove"])
    expect(page.locator(".modal-box")).to_contain_text("/home/you/Music")
    _shoot(page, "move", lang, modal=True)
    _close_modal(page)

    page.locator("[data-tour=vault-dupes]").click()
    expect(page.locator(".modal-box")).to_contain_text("[abc123]")
    _shoot(page, "dupes", lang, modal=True)
    _close_modal(page)

    page.locator("[data-tour=vault-watch]").click()
    expect(page.locator(".modal-box")).to_contain_text("mellow_archive.txt")
    _shoot(page, "watch", lang, modal=True)
    _close_modal(page)

    page.locator("[data-tour=vault-add]").click()
    expect(page.locator(".modal-box")).to_contain_text(w["mirrorHint"])
    _shoot(page, "add", lang, modal=True)
    _close_modal(page)

    # A file dropped on the page
    page.evaluate("""() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], 'song.mp3'));
        document.querySelector('.content.active').dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true})); }""")
    expect(page.locator(".modal-box")).to_contain_text("song.mp3")
    _shoot(page, "drop", lang, modal=True)
    _close_modal(page)

    # An open folder: its sync report, its files
    page.locator(".vault-folder-card", has_text="Rainy Day Songs").click()
    expect(page.locator(".lib-card")).to_have_count(4)
    page.locator("[data-tour=vault-report] span", has_text=w["details"]).click()
    expect(page.locator("[data-tour=vault-report]")).to_contain_text("Thunder (live stream)")
    page.wait_for_timeout(400)          # the buttons' transitions (PLAY ALL's cut corner drew mid-way)
    _shoot(page, "folder", lang)
    page.locator("[data-tour=vault-view] .pill").first.click()                 # ☰ LIST
    expect(page.locator(".lib-row")).to_have_count(4)
    _shoot(page, "folder-list", lang)
    page.locator("[data-tour=vault-view] .pill").nth(2).click()                # MD

    page.locator(".rand-step-val").fill("4")                                   # every file: the same at each run
    page.locator(".randomizer-bar .btn", has_text=w["pick"]).click()
    expect(page.locator(".randomizer-bar")).to_contain_text(w["picked"])
    _shoot(page, "folder-random", lang)
    page.locator(".randomizer-bar .btn", has_text="✕").click()

    page.locator("[data-tour=vault-select]").click()
    page.locator(".lib-card").nth(0).click()
    page.locator(".lib-card").nth(1).click()
    expect(page.locator(".vault-sel-count")).to_have_text(w["selected"])
    _shoot(page, "folder-select", lang)
    page.get_by_role("button", name=w["deleteTwo"]).click()
    expect(page.locator(".modal-box")).to_contain_text(w["undone"])
    _shoot(page, "delete-many", lang, modal=True)
    _close_modal(page)
    page.locator("[data-tour=vault-select]").click()

    page.locator(".lib-menu").first.click()
    expect(page.locator(".ctx-menu")).to_contain_text(w["player"])
    _shoot(page, "file-menu", lang)
    page.locator(".ctx-item", has_text=w["delete"]).click()
    expect(page.locator(".modal-box")).to_contain_text("Drizzle.mp3")
    _shoot(page, "delete", lang, modal=True)
    _close_modal(page)

    page.locator(".lib-menu").first.click()
    page.locator(".ctx-item").first.click()
    expect(page.locator(".modal-title")).to_have_text(w["preview"])
    _close_modal(page)

    page.locator("[data-tour=vault-retag]").click()
    expect(page.locator(".modal-box")).to_contain_text(w["retagGo"])
    _shoot(page, "retag", lang, modal=True)
    _close_modal(page)
    page.locator(".vbc-root").click()
    expect(page.locator(".vault-folder-card")).to_have_count(3)

    # The Feed's "save this playlist to the Vault?" step
    page.locator(".nav-item").first.click()
    page.locator(".url-input").fill("")                       # the first walk's analysis is kept in the session
    page.locator(".url-input").fill("https://www.youtube.com/playlist?list=PLmadeup")
    page.locator(".url-row .btn-primary").click()
    expect(page.locator(".pending-list")).to_be_visible()
    page.get_by_role("button", name=w["download"], exact=True).click()
    expect(page.locator(".modal-box")).to_contain_text(w["justDownload"])
    _shoot(page, "feed-prompt", lang, modal=True)
    page.get_by_role("button", name=w["createNew"]).click()
    expect(page.locator(".modal-box")).to_contain_text(w["optional"])
    _shoot(page, "feed-prompt-new", lang, modal=True)
    _close_modal(page)


ENGLISH = {
    "title": "VAULT BROWSER", "failures": "⚠ LAST 2 SYNCS FAILED · RETRY IN 2 H", "overBudget": "OVER BUDGET",
    "missing": "⚠ NOT FOUND", "menuArchive": "Generate Archive File", "menuStats": "Stats & Budget",
    "candidates": "VIEW CLEANUP CANDIDATES", "toFree": "Oldest files to free 1.0 GB", "menuLink": "Link Playlist",
    "menuSync": "Sync", "autoOff": "Auto-sync is OFF globally", "mirror": "MIRROR", "previewMirror": "PREVIEW MIRROR",
    "toDelete": "− 1 item(s) will be deleted", "menuRename": "Rename", "menuMove": "Move to…",
    "mirrorHint": "MIRROR runs from the folder's SYNC OPTIONS", "details": "DETAILS", "pick": "PICK",
    "picked": "4 selected", "selected": "2 SELECTED", "deleteTwo": "DELETE (2)", "undone": "This cannot be undone.",
    "player": "Open in Player", "delete": "Delete", "preview": "PREVIEW — DRIZZLE.MP3", "retagGo": "♪ RE-TAG 3 FILES",
    "download": "DOWNLOAD", "justDownload": "JUST DOWNLOAD", "createNew": "CREATE NEW VAULT ENTRY",
    "optional": "SAVE FOLDER (OPTIONAL)",
}
FRENCH = {
    "title": "DOSSIERS DU VAULT", "failures": "⚠ LES 2 DERNIÈRES SYNCHROS ONT ÉCHOUÉ · NOUVEL ESSAI DANS 2 H",
    "overBudget": "BUDGET DÉPASSÉ", "missing": "⚠ INTROUVABLE", "menuArchive": "Créer le fichier d’archive",
    "menuStats": "Stats et budget", "candidates": "VOIR QUOI SUPPRIMER", "toFree": "pour libérer 1,0 Go",
    "menuLink": "Lier une playlist", "menuSync": "Synchroniser", "autoOff": "La synchro auto est coupée",
    "mirror": "MIROIR", "previewMirror": "APERÇU DU MIROIR", "toDelete": "− 1 élément sera supprimé",
    "menuRename": "Renommer", "menuMove": "Déplacer vers…", "mirrorHint": "MIROIR se lance depuis les OPTIONS DE SYNCHRO",
    "details": "DÉTAILS", "pick": "TIRER", "picked": "4 choisis", "selected": "2 CHOISIS", "deleteTwo": "SUPPRIMER (2)",
    "undone": "Impossible de revenir en arrière.", "player": "Ouvrir dans le lecteur", "delete": "Supprimer",
    "preview": "APERÇU — DRIZZLE.MP3", "retagGo": "♪ RETAGUER 3 FICHIERS", "download": "TÉLÉCHARGER",
    "justDownload": "JUSTE TÉLÉCHARGER", "createNew": "CRÉER UNE ENTRÉE DANS LE VAULT", "optional": "DOSSIER (FACULTATIF)",
}


def test_every_state_of_the_vault_reads_in_french(page, app_url, downloads):
    from mellow import config
    config.update_config(lambda c: c.update(output_dir=ROOT, vault_budgets={TALKS: 5 * GB}, auto_sync_enabled=False))
    page.set_viewport_size(TALL)
    _answers(page)
    page.reload()
    page.locator(".nav-item").first.wait_for()

    _walk(page, "en", ENGLISH)

    page.locator(".nav-item", has_text="CONFIG").click()
    picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
    picker.scroll_into_view_if_needed()
    picker.select_option("fr")
    expect(page.get_by_text("Langue", exact=True)).to_be_visible()
    _walk(page, "fr", FRENCH)
    page.locator(".nav-item").nth(2).click()
    content = page.locator(".content.active")
    expect(page.locator(".vault-folder-card")).to_have_count(3)
    for english in ("MEDIA ·", "SYNCED", "WATCHED", "FIND DUPES", "ADD PLAYLIST"):
        expect(content).not_to_contain_text(english)
