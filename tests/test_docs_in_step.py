"""CLAUDE.md is the map the worker sessions and new contributors read; these
keep its most fragile claims true (issue #141): every event the backend sends
to the page is described there, and the files, constants and names it cites
exist."""
import ast
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

# Calls that hand an event dict to the page (or to the code that does)
PUSHERS = {"_push", "push", "_push_progress", "progress_cb", "_cb", "put_nowait"}
# Sent as a bare string, not a dict
BARE_EVENTS = {"ping"}


def _pushed_statuses() -> dict[str, str]:
    """status value -> where it is sent, for every {"status": "<x>"} dict that a
    pusher call receives or that is assigned to a name (an event built in steps)
    in the backend. HTTP answers (jsonify), job records and return values aren't events."""
    found: dict[str, str] = {}
    for path in sorted((ROOT / "mellow").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values):
                if not (isinstance(key, ast.Constant) and key.value == "status"
                        and isinstance(value, ast.Constant) and isinstance(value.value, str)):
                    continue
                parent = parents.get(node)
                if isinstance(parent, ast.Call):
                    func = parent.func
                    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                    if name in PUSHERS:
                        found.setdefault(value.value, f"{path.name}:{node.lineno}")
                elif isinstance(parent, ast.Assign) and path.name == "downloader.py":
                    found.setdefault(value.value, f"{path.name}:{node.lineno}")
    return found


def test_every_event_the_backend_sends_is_in_claude_md():
    missing = {status: where for status, where in {**_pushed_statuses(), **dict.fromkeys(BARE_EVENTS, "server.py")}.items()
               if f"`{status}`" not in DOC}
    assert not missing, f"events sent to the page but not described in CLAUDE.md's SSE list: {missing}"


def test_every_event_claude_md_lists_is_sent_somewhere():
    section = DOC.split("## SSE Event Types")[1].split("## Known Architectural")[0]
    listed = set(re.findall(r"^- `([a-z_]+)`", section, re.M))
    sent = set(_pushed_statuses()) | BARE_EVENTS
    assert not listed - sent, f"described in CLAUDE.md but never sent: {sorted(listed - sent)}"


def test_the_paths_claude_md_cites_exist():
    paths = set(re.findall(r"`((?:mellow|gui|tests|scripts|packaging|docs|assets|src-tauri)/[\w./-]+\.\w+)`", DOC))
    missing = sorted(p for p in paths if not (ROOT / p).exists())
    assert not missing, f"CLAUDE.md names files that aren't there: {missing}"


def test_the_constants_and_functions_claude_md_names_exist():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    sources = "".join((ROOT / f).read_text(encoding="utf-8", errors="ignore") for f in tracked
                      if f.endswith((".py", ".js", ".jsx", ".rs", ".json", ".spec", ".iss")) and (ROOT / f).is_file()
                      and not f.startswith(("package-lock", "node_modules")))
    names = set(re.findall(r"`([A-Z][A-Z0-9_]{3,})`", DOC))
    names |= set(re.findall(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)(?:\(\))?`", DOC))
    missing = sorted(n for n in names if n not in sources)
    assert not missing, f"CLAUDE.md names things the code doesn't have: {missing}"


def test_claude_md_names_every_backend_module():
    missing = sorted(p.name for p in (ROOT / "mellow").glob("*.py") if p.name != "__init__.py" and p.name not in DOC)
    assert not missing, f"backend modules CLAUDE.md doesn't mention: {missing}"


# ── docs/CONFIG.md: every setting, by its name and with its default ──────────

CONFIG_DOC = (ROOT / "docs" / "CONFIG.md").read_text(encoding="utf-8")


def _texts(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    return [text for value in (node.values() if isinstance(node, dict) else node) for text in _texts(value)]


def _config_names() -> set[str]:
    """What Config shows, in English."""
    return set(_texts(json.loads((ROOT / "gui" / "i18n" / "en.json").read_text(encoding="utf-8"))["config"]))


def _config_rows() -> list[list[str]]:
    """The tables' rows as cells, without their headings."""
    return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in CONFIG_DOC.splitlines()
            if line.startswith("| `")]


def test_config_md_lists_every_setting_with_its_default():
    from mellow import config
    rows = {row[0].strip("`"): row[1:] for row in _config_rows()}
    assert set(rows) == set(config._DEFAULTS) | set(config._KEPT_TYPES)
    names = _config_names()
    for key, default in config._DEFAULTS.items():
        cells = rows[key]
        if len(cells) == 3:                       # on the Config page: under the name it has there
            assert cells[0] in names, f"{key}: Config shows no {cells[0]!r}"
        shown = "~/Downloads/MellowDLP" if key == "output_dir" else json.dumps(default)
        assert cells[-2] == f"`{shown}`", key


def test_config_md_says_which_settings_the_config_page_has():
    source = (ROOT / "gui" / "pages" / "config-logic.js").read_text(encoding="utf-8")
    saved = source[source.index("const CONFIG_PAGE_KEYS"):]
    on_the_page = set(re.findall(r"'(\w+)'", saved[:saved.index("];")])) | {"ui_theme", "ui_language"}   # saved at once
    assert {row[0].strip("`") for row in _config_rows() if len(row) == 4} == on_the_page


def test_the_readme_sends_readers_to_names_config_has():
    names = sorted((name.lower() for name in _config_names() | {"FFmpeg"}), key=len, reverse=True)
    text = (ROOT / "README.md").read_text(encoding="utf-8").replace("**", "")
    steps = re.findall(r"Config → (.{1,60})", text)
    assert len(steps) >= 10
    assert not [step for step in steps if not any(step.lower().startswith(name) for name in names)]
