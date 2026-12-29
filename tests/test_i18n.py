"""#129: the UI's languages (config ui_language): the backend's list agrees with the
frontend's (gui/lib/i18n.js LANGUAGES, one gui/i18n/<id>.json each) and /api/config
takes only those. The dictionaries themselves: tests/js/i18n.test.mjs."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from mellow import words
from mellow.config import load_config, update_config
from mellow.constants import UI_LANGUAGES

ROOT = Path(__file__).resolve().parents[1]


def test_the_backend_and_the_frontend_list_the_same_languages():
    source = (ROOT / "gui" / "lib" / "i18n.js").read_text(encoding="utf-8")
    block = source[source.index("export const LANGUAGES"):source.index("];", source.index("export const LANGUAGES"))]
    ids = re.findall(r"id: '([a-z-]+)'", block)
    assert ["auto", *ids] == list(UI_LANGUAGES)
    for lang in ids:
        assert (ROOT / "gui" / "i18n" / f"{lang}.json").is_file(), lang
    registered = (ROOT / "gui" / "i18n" / "index.js").read_text(encoding="utf-8")
    assert sorted(re.findall(r"addLanguage\('([a-z-]+)'", registered)) == sorted(ids)


def test_a_fresh_install_follows_the_system_language():
    assert load_config()["ui_language"] == "auto"


def test_config_takes_a_known_language_and_refuses_others(client):
    assert client.post("/api/config", json={"ui_language": "fr"}).status_code == 200
    assert load_config()["ui_language"] == "fr"
    answer = client.post("/api/config", json={"ui_language": "klingon"})
    assert answer.status_code == 400 and "ui_language" in answer.get_json()["error"]
    assert load_config()["ui_language"] == "fr"


# ── What the server says (gui/lib/server-text.js puts it in the app's language) ──

def _english() -> dict:
    return json.loads((ROOT / "gui" / "i18n" / "en.json").read_text(encoding="utf-8"))


def _template(node: ast.AST) -> str | None:
    """A text as the code writes it, each value a "{}"."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def _server_code() -> list[ast.AST]:
    return [node for path in sorted((ROOT / "mellow").glob("*.py"))
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))]


def _shown() -> set[str]:
    return {re.sub(r"\{\w+\}", "{}", text) for text in _english()["server"].values()}


def test_every_translated_server_text_is_one_the_code_still_builds():
    """A text reworded in the code and not in en.json would quietly come up in English again."""
    built = {_template(node) for node in _server_code()}
    assert not sorted(_shown() - built)


def test_the_errors_the_page_translates_are_the_ones_errors_py_explains():
    from mellow import errors
    assert _english()["errors"] == {code: {"title": title, "hint": hint} for _, code, title, hint, _ in errors._RULES}


def test_a_text_raised_for_the_user_has_its_translation():
    """These exceptions' texts are shown as they are: a new one needs its entry in gui/i18n (server.*)."""
    for_the_user = {"UpdateError", "InstallError", "MoveError", "FolderBusyError", "ApiKeyError", "DownloadError"}
    missing = []
    for node in _server_code():
        if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args):
            continue
        name = getattr(node.exc.func, "id", getattr(node.exc.func, "attr", ""))
        text = _template(node.exc.args[0])
        if name in for_the_user and text and text not in _shown():
            missing.append(text)
    assert not missing


# ── What shows with no page open: the desktop shell's words, and the few the backend writes ──

def _keys(node: object, prefix: str = "") -> set[str]:
    """Every text's key; a plural counts as one."""
    if not isinstance(node, dict) or set(node) <= {"one", "other"}:
        return {prefix}
    return set().union(*(_keys(value, f"{prefix}.{name}" if prefix else name) for name, value in node.items()))


def _rust() -> str:
    """The shell's code without its tests."""
    return "\n".join(path.read_text(encoding="utf-8").split("#[cfg(test)]\nmod tests")[0]
                     for path in sorted((ROOT / "src-tauri" / "src").glob("*.rs")))


def test_the_shell_and_the_dictionaries_name_the_same_texts():
    """A key the shell misspells would show as it is; one nobody uses is a text nobody sees."""
    keys, rust = _keys(_english()), _rust()
    said = set(re.findall(r'"((?:shell|chrome|units|errors)\.[\w.]+)"', rust))
    assert said and not sorted(said - keys)
    notes = {key.split(".")[2] for key in keys if key.startswith("shell.notes.")}
    from_the_shell = set(re.findall(r'notify\(&?\w+, "(\w+)"', rust)) | {"alreadyOpen", "alreadyOpenLink"}
    backend = [ast.parse(path.read_text(encoding="utf-8")) for path in (ROOT / "main.py", *(ROOT / "mellow").glob("*.py"))]
    calls = [node.args[0] for tree in backend for node in ast.walk(tree)
             if isinstance(node, ast.Call) and node.args and getattr(node.func, "attr", getattr(node.func, "id", "")) == "notify"]
    from_the_backend = {choice.value for arg in calls                      # "a" if auto else "b": both
                        for choice in ([arg.body, arg.orelse] if isinstance(arg, ast.IfExp) else [arg])}
    assert from_the_shell | from_the_backend == notes
    others = {key for key in keys if key.startswith("shell.") and not key.startswith("shell.notes.")}
    assert not sorted(others - said)


def test_the_shell_writes_no_english_of_its_own():
    """A notification's or a dialog's text goes through words.rs."""
    shown = re.findall(r'(?:add_filter|MenuItem::with_id|set_text|set_tooltip|system::notify)\([^;]*?"([A-Z][^"]*)"', _rust())
    assert not shown


def test_the_backends_own_words_are_in_every_language():
    assert set(words.WORDS) == set(UI_LANGUAGES) - {"auto"}
    for lang, texts in words.WORDS.items():
        assert set(texts) == set(words.WORDS["en"]) and all(texts.values()), lang
        assert "'" not in "".join(texts.values()), lang


@pytest.mark.parametrize("setting, system, language", [
    ("auto", ["fr_FR.UTF-8", "en_US"], "fr"), ("auto", ["de_DE", "fr-CA"], "fr"), ("auto", ["de_DE"], "en"),
    ("auto", [], "en"), ("en", ["fr_FR"], "en"), ("fr", [], "fr"), ("klingon", ["fr"], "fr"),
])
def test_the_backends_language(monkeypatch, setting, system, language):
    monkeypatch.setattr(words, "system_languages", lambda: system)
    update_config(lambda c: c.update(ui_language=setting))
    assert words.language() == language


@pytest.mark.skipif("sys.platform == 'win32'")
@pytest.mark.parametrize("env, languages", [
    ({"LANG": "fr_FR.UTF-8"}, ["fr_FR.UTF-8"]),
    ({"LANG": "en_US.UTF-8", "LANGUAGE": "fr:en"}, ["fr", "en", "en_US.UTF-8"]),
    ({"LANG": "en_US.UTF-8", "LC_ALL": "fr_CA.UTF-8"}, ["fr_CA.UTF-8"]),
    ({"LANG": "C.UTF-8", "LANGUAGE": "fr"}, []),
    ({}, []),
])
def test_the_systems_languages(monkeypatch, real_system_languages, env, languages):
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert real_system_languages() == languages


def test_a_used_sign_in_link_says_so_in_the_apps_language(anon_client):
    page = anon_client.get("/launch?t=used").get_data(as_text=True)
    assert "This link has already been used or has expired" in page and '<html lang="en">' in page
    update_config(lambda c: c.update(ui_language="fr"))
    page = anon_client.get("/launch?t=used").get_data(as_text=True)
    assert "Ce lien a déjà servi ou a expiré" in page and '<html lang="fr">' in page and "Open" not in page


def test_the_desktops_dialogs_are_in_the_apps_language():
    from mellow import desktop
    update_config(lambda c: c.update(ui_language="fr"))
    argv = desktop.tool_argv("zenity", "file", "", ".txt", None)
    assert argv[2] == "--title=Choisir un fichier"
    assert argv[-2:] == ["--file-filter=Fichiers texte | *.txt", "--file-filter=Tous les fichiers | *"]
    assert desktop.tool_argv("kdialog", "folder", "/m", "", None)[-1] == "Choisir un dossier"
