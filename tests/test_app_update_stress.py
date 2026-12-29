"""MellowDLP updating itself when things go wrong: from a real (local) server, and with the real helper
that starts the new copy once this one has exited. Linux binary and AppImage (they swap one file)."""
import hashlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mellow import app_update, constants

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the POSIX swap and helper")
NEW = "99.0.0"
STARTS = b"#!/bin/sh\necho new > \"$0.started\"\n"
WONT_START = b"#!/bin/sh\nexit 1\n"        # "version `GLIBC_2.99' not found", say
OLD = b"#!/bin/sh\necho \"old, after $MELLOW_UPDATE_FAILED\" > \"$0.started\"\n"


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """The installed copy, a script that says it was started."""
    exe = tmp_path / "bin" / "MellowDLP"
    exe.parent.mkdir()
    exe.write_bytes(OLD)
    exe.chmod(0o755)
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "argv", ["MellowDLP"])
    monkeypatch.setattr(app_update, "install_kind", lambda: ("linux-binary", None))
    return exe


@pytest.fixture
def feed(monkeypatch):
    """Serves `feed["build"]` as release 99.0.0; `feed["sent"]` is what really goes out."""
    feed = {"build": STARTS, "sent": lambda build: build, "hold": None, "asked": threading.Event()}
    name = constants.APP_ASSET_NAMES["linux-binary"].format(version=NEW)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            base, build = f"http://{self.headers['Host']}/", feed["build"]
            if self.path == "/release.json":
                body = json.dumps({"tag_name": f"v{NEW}", "assets": [
                    {"name": n, "size": len(build) if n == name else 0, "browser_download_url": base + n}
                    for n in (name, constants.APP_ASSET_SUMS)]}).encode()
            elif self.path.endswith(constants.APP_ASSET_SUMS):
                body = f"{hashlib.sha256(build).hexdigest()}  {name}\n".encode()
            else:
                feed["asked"].set()
                if feed["hold"]:
                    feed["hold"].wait(10)
                body = feed["sent"](build)
            self.send_response(200)
            self.send_header("Content-Length", str(len(build) if self.path.endswith(name) else len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("MELLOW_UPDATE_FEED", f"http://127.0.0.1:{server.server_port}/release.json")
    yield feed
    server.shutdown()


def _update(monkeypatch, hand_over=None):
    """Install, then run the helper for real, as if this process had exited."""
    events, handed = [], []
    monkeypatch.setattr(app_update, "_hand_over", hand_over or (lambda cmd, env: handed.append((cmd, env))))
    app_update.install(events.append)
    for cmd, env in handed:
        gone = subprocess.Popen(["true"])
        gone.wait()
        subprocess.run(cmd, env={**env, "MELLOW_PID": str(gone.pid)}, timeout=20, stderr=subprocess.DEVNULL)
    return events


def _files(installed):
    return sorted(p.name for p in installed.parent.iterdir())


@pytest.mark.parametrize("sent, says", [
    (lambda build: build[: len(build) // 2], "stopped early"),              # the connection drops
    (lambda build: build[:-1] + b"\0", "doesn't match its published checksum"),       # damaged on its way
])
def test_a_cut_or_damaged_download_leaves_the_app_as_it_was(installed, feed, monkeypatch, sent, says):
    feed["sent"] = sent
    end = _update(monkeypatch)[-1]
    assert end["stage"] == "error" and says in end["message"]
    assert installed.read_bytes() == OLD and _files(installed) == ["MellowDLP"]
    feed["sent"] = lambda build: build      # and the next try works
    assert _update(monkeypatch)[-1]["stage"] == "restarting"
    assert installed.read_bytes() == STARTS


def test_a_second_click_while_one_runs_is_refused(installed, feed, monkeypatch, client):
    feed["hold"] = threading.Event()
    first = threading.Thread(target=_update, args=(monkeypatch,))
    first.start()
    assert feed["asked"].wait(10)
    again = client.post("/api/app-update/install", json={})
    assert again.status_code == 409 and "already running" in again.get_json()["error"]
    feed["hold"].set()
    first.join(20)
    assert installed.read_bytes() == STARTS


def test_a_version_that_wont_start_gives_the_old_one_back(installed, feed, monkeypatch):
    """The old file was replaced by then: a new version this system can't run (a newer C library than it
    has) left no working MellowDLP at all, and no window to say so."""
    feed["build"] = WONT_START
    _update(monkeypatch)
    assert installed.read_bytes() == OLD and os.access(installed, os.X_OK)
    assert (installed.parent / "MellowDLP.started").read_text().strip() == f"old, after {NEW}"
    assert _files(installed) == ["MellowDLP", "MellowDLP.started"]
    # That copy says so, and offers the release page rather than the same update again
    monkeypatch.setenv("MELLOW_UPDATE_FAILED", NEW)
    offer = app_update.check()
    assert offer["update_available"] and not offer["can_install"]
    assert NEW in offer["install_note"] and "didn't start" in offer["install_note"]


def test_a_version_that_starts_drops_the_old_one(installed, feed, monkeypatch):
    _update(monkeypatch)
    assert (installed.parent / "MellowDLP.started").read_text() == "new\n" and installed.read_bytes() == STARTS
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")       # on a Mac too: only Linux files are swapped like this
    app_update.started()        # main.py, once it serves
    assert _files(installed) == ["MellowDLP", "MellowDLP.started"]


def test_a_restart_that_cant_begin_changes_nothing(installed, feed, monkeypatch):
    def no_shell(cmd, env):
        raise OSError("Cannot allocate memory")
    end = _update(monkeypatch, hand_over=no_shell)[-1]
    assert end["stage"] == "error" and "Cannot allocate memory" in end["message"]
    assert installed.read_bytes() == OLD and _files(installed) == ["MellowDLP"]
