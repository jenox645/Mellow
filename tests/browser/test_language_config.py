"""#129 part 6: the Config page in French. Classic's Config with every row's state that has words of its
own, from made-up answers (page.route): browser cookies on, FFmpeg missing (GET FFMPEG), a JavaScript
runtime too old, a newer MellowDLP and yt-dlp found by CHECK, the desktop app's tray rows, an API key
(made for real) and its one-time card, and PURGE HISTORY's question, first in English, then in French
after Config's picker.

With MELLOW_SHOTS=<folder>, each state is saved there in each language (the PR's pictures; the
English ones compared with the build before the change for a pixel-identical page)."""
import json
import os
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
TALL = {"width": 1280, "height": 3200}
MB = 1024 ** 2
SYSTEM = {"ffmpeg": False, "ffmpeg_path": None, "ffmpeg_installable": True, "ffmpeg_unusable": None,
          "js_runtime": {"name": "Node.js", "version": "18.19.0", "supported": False, "path": "/usr/bin/node"},
          "shell": "tauri", "app_version": "2.18.0", "db_size_bytes": 3 * MB, "log_path": "/home/you/.mellow_dlp.log"}
APP_UPDATE = {"update_available": True, "latest": "9.9.9", "can_install": True, "download_size": 50 * MB}
YTDLP = {"update_available": True, "latest": "2026.12.01", "installed": "2026.11.01"}


def _json(body):
    return lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


def _answers(page):
    def system(route):
        body = route.fetch().json()
        body.update(SYSTEM)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route(re.compile(r"/api/system$"), system)
    page.route(re.compile(r"/api/check-app-update"), _json(APP_UPDATE))
    page.route(re.compile(r"/api/check-ytdlp-update"), _json(YTDLP))
    page.route(re.compile(r"/api/filename-preview"), _json({"ok": True, "example": "Rivers [abc123].mp4"}))


def _shoot(page, name, lang, modal=False):
    if SHOTS:
        # No toast from before (the English walk's REVOKE), and the page from its top
        page.locator(".notif").evaluate_all("els => els.forEach(e => e.click())")
        expect(page.locator(".notif")).to_have_count(0)
        page.evaluate("() => document.querySelectorAll('*').forEach(e => { if (e.scrollTop) e.scrollTop = 0; })")
        page.mouse.move(0, 0)
        target = page.locator(".modal-box") if modal else page.locator(".content.active")
        target.screenshot(path=f"{SHOTS}/config-{name}-{lang}.png", animations="disabled")


def _walk(page, lang, w):
    page.locator(".nav-item", has_text=re.compile("CONFIG")).click()
    content = page.locator(".content.active")
    rows = page.locator("[data-tour=config-versions], [data-tour=config-ytdlp]")
    rows.locator(".btn-secondary", has_text=w["check"]).first.click()
    rows.locator(".btn-secondary", has_text=w["check"]).last.click()
    expect(content).to_contain_text(w["ytdlp"])
    for text in w["page"]:
        expect(content).to_contain_text(text)
    for attr, value in w["attrs"]:
        expect(content.locator(f"[{attr}=\"{value}\"]").first).to_be_attached()
    # The port in the API address is this run's: the same address in every picture
    page.evaluate("""() => document.querySelectorAll('[data-tour=config-api] .sl-sub').forEach(s => {
        s.textContent = s.textContent.replace(location.origin, 'http://127.0.0.1:5000'); })""")
    _shoot(page, "page", lang)

    page.locator("[data-tour=config-api] input.inp-sm").last.fill(w["keyName"])
    page.locator("[data-tour=config-api] .btn-secondary", has_text=w["make"]).click()
    modal = page.locator(".modal-box")
    for text in w["key"]:
        expect(modal).to_contain_text(text)
    page.evaluate("""() => {
        document.querySelector('[data-testid=new-api-key]').textContent = 'mlw_made-up-key-for-the-picture';
        const pre = document.querySelector('.modal-box pre');
        pre.textContent = pre.textContent.replace(location.origin, 'http://127.0.0.1:5000')
            .replace(/mlw_[\\w-]+/, 'mlw_made-up-key-for-the-picture'); }""")
    _shoot(page, "key", lang, modal=True)
    modal.locator(".modal-footer .btn-primary").click()
    expect(content).to_contain_text(w["lastUsed"])
    page.locator("[data-tour=config-api] .btn-danger").first.click()             # REVOKE: the next walk starts clean

    page.locator("[data-tour=config-danger] .btn-danger").click()
    for text in w["purge"]:
        expect(modal).to_contain_text(text)
    _shoot(page, "purge", lang, modal=True)
    modal.locator(".modal-footer .btn-secondary").click()
    expect(page.locator(".modal-box")).to_have_count(0)


ENGLISH = {
    "check": "CHECK", "ytdlp": "Update available: 2026.12.01 (running 2026.11.01)",
    "page": ["SYSTEM CONFIG", "RESET DEFAULTS", "SAVE CONFIG →", "FILE OUTPUT", "Download Path", "BROWSE",
             "~/.mellow_dlp.duckdb", "→ Rivers [abc123].mp4", "mellow_archive.txt", "OPEN FOLDER", "DOWNLOAD DEFAULTS",
             "Default Audio Bitrate", "Skip Live Streams", "AUTHENTICATION", "close browser before use if locked",
             "● ACTIVE", "Browser cookies (firefox)", "TEST", "NETWORK SETTINGS", "Concurrent Fragments", "Force IPv4",
             "APP BEHAVIOR", '"Later" Downloads Start At', "Every 6 hours", "DATABASE", "DuckDB (analytical)",
             "OPEN LOG", "VACUUM DB", "⬇ BACKUP", "⬆ RESTORE", "Missing — needed to merge, convert and trim",
             "GET FFMPEG", "v2.18.0 — v9.9.9 is available", "WHAT'S NEW", "UPDATE TO v9.9.9",
             "Node.js 18.19.0 is too old for yt-dlp (Node.js 22 or newer works)", "GET NODE.JS", "UPDATE",
             "APPEARANCE", "● CURRENT", "DARK", "LIGHT", "Language", "UI PREFERENCES",
             "Sync Completion Animation", "IN THE BACKGROUND", "Run in the Background", "Download the Copied Link",
             "Daily Sync Time", "Notify from the Tray", "API ACCESS", "Programs on this computer reach MellowDLP at",
             "Fixed Port", "New Key", "MAKE KEY", "DANGER ZONE", "PURGE HISTORY"],
    "attrs": [("placeholder", "Leave empty for auto-detect"), ("placeholder", "What will use it")],
    "keyName": "Home server", "make": "MAKE KEY",
    "key": ["API KEY — HOME SERVER", "Copy it now", "For example:", "DONE"],
    "lastUsed": "last used never",
    "purge": ["PURGE DOWNLOAD HISTORY", "This permanently deletes every download record", "This cannot be undone.",
              "CANCEL"],
}
FRENCH = {
    "check": "VÉRIFIER", "ytdlp": "Mise à jour disponible : 2026.12.01 (vous avez 2026.11.01)",
    "page": ["CONFIGURATION", "RÉGLAGES PAR DÉFAUT", "ENREGISTRER →", "FICHIERS", "Dossier de téléchargement",
             "PARCOURIR", "~/.mellow_dlp.duckdb", "→ Rivers [abc123].mp4", "OUVRIR LE DOSSIER",
             "TÉLÉCHARGEMENT PAR DÉFAUT", "Débit audio par défaut", "Sauter les directs", "CONNEXION",
             "fermez le navigateur avant", "● ACTIF", "Cookies du navigateur (firefox)", "TESTER", "RÉGLAGES RÉSEAU",
             "Fragments en parallèle", "Forcer IPv4", "CONDUITE DE L'APPLI", "« Plus tard »", "Toutes les 6 heures",
             "BASE DE DONNÉES", "DuckDB (analytique)", "OUVRIR LE JOURNAL", "COMPACTER", "⬇ SAUVEGARDER",
             "⬆ RESTAURER", "Absent — il sert à assembler, convertir et couper", "INSTALLER FFMPEG",
             "v2.18.0 — la v9.9.9 est disponible", "NOUVEAUTÉS", "INSTALLER v9.9.9",
             "Node.js 18.19.0 est trop ancien pour yt-dlp", "INSTALLER NODE.JS", "METTRE À JOUR", "APPARENCE",
             "● ACTUEL", "SOMBRE", "CLAIR", "Langue", "PRÉFÉRENCES D'AFFICHAGE", "Animation de fin de synchro",
             "EN ARRIÈRE-PLAN", "Tourner en arrière-plan", "Télécharger le lien copié", "Heure de la synchro du jour",
             "Notifier depuis la zone de notification", "ACCÈS API", "Les programmes de cet ordinateur joignent MellowDLP",
             "Port fixe", "Nouvelle clé", "CRÉER LA CLÉ", "ZONE DANGEREUSE", "VIDER L'HISTORIQUE"],
    "attrs": [("placeholder", "Vide : détection automatique"), ("placeholder", "Pour quel programme")],
    "keyName": "Serveur maison", "make": "CRÉER LA CLÉ",
    "key": ["CLÉ API — SERVEUR MAISON", "Copiez-la maintenant", "Par exemple :", "TERMINÉ"],
    "lastUsed": "dernier usage : jamais",
    "purge": ["VIDER L'HISTORIQUE DES TÉLÉCHARGEMENTS", "Cela efface pour de bon", "Impossible de revenir en arrière.",
              "ANNULER"],
}


def test_the_config_page_reads_in_french(page, app_url, downloads):
    from mellow import config
    config.update_config(lambda c: c.update(cookies_browser="firefox"))
    page.set_viewport_size(TALL)
    _answers(page)
    page.reload()
    page.locator(".nav-item").first.wait_for()

    _walk(page, "en", ENGLISH)

    picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
    picker.scroll_into_view_if_needed()
    picker.select_option("fr")
    expect(page.get_by_text("Langue", exact=True)).to_be_visible()
    page.locator(".nav-item").first.click()                       # away and back: a fresh Config page
    _walk(page, "fr", FRENCH)
    content = page.locator(".content.active")
    for english in ("BROWSE", "Download Path", "AUTHENTICATION", "NETWORK SETTINGS", "IN THE BACKGROUND", "DANGER ZONE",
                    "Up to date", "MAKE KEY"):
        expect(content).not_to_contain_text(english)


@pytest.mark.parametrize("theme", ["tactical", "archive", "studio"])
def test_a_themes_section_index_follows_the_language(browser, app_url, downloads, theme):
    """English picked on a French system: the index once kept the language the app had loaded in."""
    from mellow import config, session
    config.update_config(lambda c: c.update(ui_theme=theme, ui_language="en"))
    context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="fr-FR")
    try:
        page = context.new_page()
        page.goto(f"{app_url}/launch?t={session.launch_token()}")
        page.wait_for_function("id => document.documentElement.dataset.theme === id", arg=theme)
        page.keyboard.press("6")
        index = page.locator(".content.active nav ol")
        # Any case: Studio writes its titles in lower case
        english = [re.compile(w, re.I) for w in ("storage", "authentication", "api access", "danger zone")]
        french = [re.compile(w, re.I) for w in ("stockage", "connexion", "accès api", "zone dangereuse")]
        for word in english:
            expect(index).to_contain_text(word)
        picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
        for language, words in (("fr", french), ("en", english)):
            picker.select_option(language)
            for word in words:
                expect(index).to_contain_text(word)
    finally:
        context.close()


@pytest.mark.parametrize("language", ["en", "fr"])
def test_an_update_on_offer_fits_the_smallest_window(page, language):
    """MellowDLP's own row then has four buttons: they ran off the page (61 px in English, 96 in French)."""
    from mellow import config
    config.update_config(lambda c: c.update(ui_language=language))
    page.evaluate("l => localStorage.setItem('mellow-language', l)", language)
    page.set_viewport_size({"width": 1084, "height": 741})
    _answers(page)
    page.reload()
    page.locator(".nav-item").last.click()
    rows = page.locator("[data-tour=config-versions]")
    rows.locator(".btn-secondary").last.click()
    expect(page.locator(".content.active")).to_contain_text("9.9.9")
    out = page.evaluate("""() => [...document.querySelectorAll('.content.active .settings-ctrl > *')].filter(e => e.offsetParent).filter(e => {
        const panel = e.closest('.cfg-panel').getBoundingClientRect(), r = e.getBoundingClientRect();
        return r.right > panel.right || r.left < panel.left; }).map(e => e.closest('.settings-row').textContent)""")
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/narrow-{language}.png")
    assert out == []
    assert page.evaluate("() => { const c = document.querySelector('.content.active'); return c.scrollWidth <= c.clientWidth; }")
