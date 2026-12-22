"""#129: the UI's languages (config ui_language): the backend's list agrees with the
frontend's (gui/lib/i18n.js LANGUAGES, one gui/i18n/<id>.json each) and /api/config
takes only those. The dictionaries themselves: tests/js/i18n.test.mjs."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from mellow.config import load_config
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
