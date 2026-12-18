"""#129: the UI's languages (config ui_language): the backend's list agrees with the
frontend's (gui/lib/i18n.js LANGUAGES, one gui/i18n/<id>.json each) and /api/config
takes only those. The dictionaries themselves: tests/js/i18n.test.mjs."""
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
