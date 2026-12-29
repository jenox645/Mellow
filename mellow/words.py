"""The few words the backend writes itself, in the app's language: a dialog's title,
and the page a used sign-in link shows. Everything else the server says is in English,
and whoever shows it translates it: the page (gui/lib/server-text.js) and the desktop
shell (src-tauri/src/words.rs) have the dictionaries (gui/i18n/<id>.json)."""
from __future__ import annotations

import locale
import os
import sys

from .config import load_config

_DEFAULT = "en"
# One block per language of constants.UI_LANGUAGES, each with every key (tests/test_i18n.py)
WORDS: dict[str, dict[str, str]] = {
    "en": {
        "choose_folder": "Choose a folder",
        "choose_file": "Choose a file",
        "text_files": "Text files",
        "all_files": "All files",
        "link_used": "This link has already been used or has expired",
        "link_used_text": "Open MellowDLP from its icon: it opens a new window for you.",
    },
    "fr": {
        "choose_folder": "Choisir un dossier",
        "choose_file": "Choisir un fichier",
        "text_files": "Fichiers texte",
        "all_files": "Tous les fichiers",
        "link_used": "Ce lien a déjà servi ou a expiré",
        "link_used_text": "Ouvrez MellowDLP par son icône : il ouvre une nouvelle fenêtre pour vous.",
    },
}


def say(key: str) -> str:
    """The text of `key` in the app's language."""
    return WORDS[language()][key]


def language() -> str:
    """Config's language, or ("auto") the first of the system's the app has, else English."""
    setting = load_config().get("ui_language")
    if setting in WORDS:
        return setting
    for tag in system_languages():
        base = tag.replace("-", "_").split("_")[0].split(".")[0].lower()
        if base in WORDS:
            return base
    return _DEFAULT


def system_languages() -> list[str]:
    """The system's languages, best first ("fr_FR.UTF-8", "en"); [] when it doesn't say."""
    if sys.platform == "win32":
        import ctypes
        # The display language, not the regional format (which LANG-less Python would read)
        name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage())
        return [name] if name else []
    # As gettext and GTK read them: LANGUAGE is a list, and counts only beside a real locale
    spoken = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    if spoken.split(".")[0] in ("", "C", "POSIX"):
        return []
    return [*filter(None, os.environ.get("LANGUAGE", "").split(":")), spoken]
