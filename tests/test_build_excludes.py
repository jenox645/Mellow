"""packaging/MellowDLP.spec leaves modules out of the build (#207): nothing the app runs may import them.

A fresh interpreter refuses every excluded module, as the built app would, then imports what the app
does (main, every mellow module, yt-dlp with all its extractors and postprocessors) and has a
signed-in window call routes that start downloads' machinery, DuckDB and the page.
"""
import ast
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "packaging" / "MellowDLP.spec"


def _excludes() -> list[str]:
    """The literal list given to Analysis(excludes=…), without the conditional Tk part."""
    tree = ast.parse(SPEC.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "excludes":
            value = node.value.left if isinstance(node.value, ast.BinOp) else node.value
            return [ast.literal_eval(e) for e in value.elts]
    raise AssertionError("no excludes= in the spec")


_RUN_REFUSING = r"""
import importlib, importlib.abc, json, pkgutil, sys
EXCLUDED = set(json.loads(sys.argv[1]))
asked = []

class Refuse(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in EXCLUDED:
            asked.append(name)
            raise ModuleNotFoundError(f"No module named {name!r} (left out of the build)")
        return None

sys.meta_path.insert(0, Refuse())
import main  # noqa: F401
import mellow
for mod in pkgutil.iter_modules(mellow.__path__):
    importlib.import_module("mellow." + mod.name)
import yt_dlp
from yt_dlp.extractor import gen_extractor_classes
from yt_dlp import postprocessor
classes = list(gen_extractor_classes())
for name in dir(postprocessor):
    getattr(postprocessor, name)
with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
    ydl.add_default_info_extractors()

# Over a socket, as the window calls it (Flask's test client would import click.testing, and pdb).
# Not "/": the unit tests run without a built static/
import threading, urllib.request
from werkzeug.serving import make_server
from mellow import server, session
app = server.init_app()
httpd = make_server("127.0.0.1", 0, app, threaded=True)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
sid, token = session.new_session()
headers = {session.HEADER: token, "Cookie": f"{session.COOKIE}={sid}"}

def status(path):
    req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}{path}", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code

codes = {path: status(path) for path in ("/api/system", "/api/stats", "/api/config", "/api/queue/status",
                                         "/api/vault", "/api/whats-new?all=1")}
httpd.shutdown()
print(json.dumps({"asked": asked, "extractors": len(classes), "codes": codes}))
"""


def test_the_spec_leaves_out_what_only_tools_use():
    excluded = _excludes()
    for name in ("setuptools", "pkg_resources", "packaging", "pdb", "pydoc", "pydoc_data", "readline", "curses"):
        assert name in excluded
    for needed in ("multiprocessing", "sqlite3", "tarfile", "asyncio", "email", "xml", "unicodedata"):
        assert needed not in excluded   # flaskwebgui, yt-dlp's cookies, GET FFMPEG, websockets, …


def test_nothing_the_app_runs_imports_an_excluded_module(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
           "XDG_DATA_HOME": str(tmp_path / "data"), "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "LOCALAPPDATA": str(tmp_path / "AppData" / "Local")}
    result = subprocess.run([sys.executable, "-c", _RUN_REFUSING, json.dumps(_excludes())],
                            cwd=ROOT, env=env, capture_output=True, text=True, timeout=240)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report["asked"] == []
    assert report["extractors"] > 1000
    assert all(code < 400 for code in report["codes"].values()), report["codes"]
