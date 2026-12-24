"""UPDATE while yt-dlp already runs from an earlier download: what is running goes on until the restart.

yt-dlp loads a site's code when that site is first used. The update replaced the very zip it runs from, and
Python reads a zip by the places it noted at the start: until the restart every site not used yet failed with
"bad local file header", and YouTube's solver scripts too."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A fresh interpreter for each start of the app (sys.modules can't be reset here)
START = """
import hashlib, json, sys
from pathlib import Path
from mellow import ytdlp_update as y
y.OVERLAY_PATH = Path(sys.argv[1])
y.bundled_version = lambda: '2026.01.01'
print(json.dumps(y.activate_overlay()))
import yt_dlp
def update(release):
    data, events = Path(release).read_bytes(), []
    sums = f'{hashlib.sha256(data).hexdigest()}  yt-dlp\\n'.encode()
    y._fetch = lambda url: sums if url.endswith('SUMS') else data
    y.run_update(events.append)
    return [events[0]['ok'], events[0].get('restart_required', False), y.overlay_version()]
"""


def _release(path, version, *, loads=True):
    """A stand-in for yt-dlp's zipapp; each version's files lie at other places in it."""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("yt_dlp/__init__.py", ("from . import version\n" if loads else "raise ImportError('needs Python 3.99')\n")
                    + "# what this release changed\n" * int(version.replace(".", "")[-2:]))
        zf.writestr("yt_dlp/version.py", f"__version__ = '{version}'\n")
        zf.writestr("yt_dlp/extractor/__init__.py", "")
        for site in ("one", "two"):
            zf.writestr(f"yt_dlp/extractor/{site}.py", f"OF = '{version}'\n")
        zf.writestr("yt_dlp_ejs/__init__.py", f"OF = '{version}'\n")
    return path


def _start(tmp_path, code):
    out = subprocess.run([sys.executable, "-c", START + code, str(tmp_path / "overlay.zip"), str(tmp_path)],
                         cwd=ROOT, capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-600:]
    return [json.loads(line) for line in out.stdout.splitlines()]


def test_sites_first_used_after_an_update_still_work(tmp_path):
    for version in ("2099.02.02", "2099.03.03", "2099.04.04"):
        _release(tmp_path / version, version)
    assert _start(tmp_path, "print(json.dumps(update(sys.argv[2] + '/2099.02.02')))") == [None, [True, True, "2099.02.02"]]
    # Updated twice without a restart: the last one waits, the running one is left alone both times
    assert _start(tmp_path, """
print(json.dumps(update(sys.argv[2] + '/2099.03.03')))
import yt_dlp.extractor.one
print(json.dumps(update(sys.argv[2] + '/2099.04.04')))
import yt_dlp.extractor.two, yt_dlp_ejs
print(json.dumps([yt_dlp.extractor.one.OF, yt_dlp.extractor.two.OF, yt_dlp_ejs.OF]))
""") == ["2099.02.02", [True, True, "2099.03.03"], [True, True, "2099.04.04"], ["2099.02.02"] * 3]
    assert _start(tmp_path, "") == ["2099.04.04"]


def test_an_update_that_wont_load_leaves_the_earlier_one(tmp_path):
    """It needs a newer Python, say: the app went back to the yt-dlp it was built with, months older."""
    _release(tmp_path / "good", "2099.02.02")
    _release(tmp_path / "bad", "2099.03.03", loads=False)
    _start(tmp_path, "update(sys.argv[2] + '/good')")
    _start(tmp_path, "update(sys.argv[2] + '/bad')")
    assert _start(tmp_path, "import yt_dlp.extractor.one\nprint(json.dumps(yt_dlp.extractor.one.OF))") == ["2099.02.02"] * 2
