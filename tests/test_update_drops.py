"""MellowDLP's own update and yt-dlp's when the connection goes away, like GET FFMPEG
(test_fetch_drops.py): a short drop is waited out, a long one is a clear error, the old one stays."""
import hashlib
import io
import json
import sys
import time
import zipfile

import pytest
from test_fetch_drops import CHUNK, BuildHandler, BuildSite

from mellow import app_update, fetch, ytdlp_update
from mellow.constants import APP_ASSET_NAMES

NEW_APP = b"new MellowDLP " * 40_000
OLD_APP = b"old MellowDLP"
APP_NAME = APP_ASSET_NAMES["linux-binary"].format(version="99.0.0")


def zipapp(version: str = "2099.01.01") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("yt_dlp/version.py", f"__version__ = '{version}'\n")
        zf.writestr("yt_dlp/filler", "x" * 400_000)
    return buf.getvalue()


class UpdateHandler(BuildHandler):
    """/release.json and the checksum lists; `at="release"`: gone when the release is asked for."""

    def do_GET(self):   # noqa: N802
        site = self.server
        if self.path.endswith("release.json"):
            site.asked.append("release")
            if site.gone(site.at == "release"):
                site.at = "sums"      # it has gone: a place BuildHandler knows
                return self._lose()
            body = json.dumps({"tag_name": "v99.0.0", "assets": [
                {"name": n, "size": size, "browser_download_url": site.url + n}
                for n, size in ((APP_NAME, len(site.build)), ("SHA256SUMS.txt", 0))]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None
        if "SUMS" in self.path:
            self.path = "/checksums.sha256"
        return super().do_GET()


class UpdateSite(BuildSite):
    def __init__(self, build: bytes, name: str, **kwargs):
        super().__init__(build, **kwargs)
        self.RequestHandlerClass = UpdateHandler
        self.sums = f"{hashlib.sha256(build).hexdigest()}  {name}\n".encode()


@pytest.fixture
def site():
    made = []

    def make(*args, **kwargs) -> UpdateSite:
        made.append(UpdateSite(*args, **kwargs))
        return made[-1]
    yield make
    for s in made:
        s.down = 0
        s.shutdown()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(fetch, "RETRY_WAIT_SECS", 0.1)
    monkeypatch.setattr(fetch, "DOWNLOAD_CHUNK_BYTES", CHUNK)


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The installed app's file; app.update(site) → the update's events."""
    folder = tmp_path / "bin"
    folder.mkdir()
    exe = folder / "MellowDLP"
    exe.write_bytes(OLD_APP)
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.setattr(app_update, "_target", lambda: exe)
    monkeypatch.setattr(app_update, "install_kind", lambda: ("linux-binary", None))
    monkeypatch.setattr(app_update, "_hand_over", lambda cmd, env: None)

    def update(s) -> list[dict]:
        monkeypatch.setenv("MELLOW_UPDATE_FEED", s.url + "release.json")
        events = []
        app_update.install(events.append)
        return events
    update.exe = exe
    return update


@pytest.mark.parametrize("at", ["release", "sums", 0.5])
def test_a_short_drop_does_not_fail_the_apps_update(site, app, at):
    events = app(site(NEW_APP, APP_NAME, down=0.3, at=at))
    assert events[-1]["stage"] == "restarting", events[-1]
    assert app.exe.read_bytes() == NEW_APP
    assert any(e.get("waiting") for e in events)       # the page says why its bar stands still
    assert not events[-1].get("waiting")


@pytest.mark.parametrize("at", ["release", "sums", 0.5])
def test_a_long_outage_keeps_the_old_app_and_the_next_try_works(site, app, at):
    s = site(NEW_APP, APP_NAME, down=3600, at=at)
    assert app(s)[-1] == {"status": "app_update", "stage": "error", "message": fetch.CONNECTION_LOST}
    assert [(p.name, p.read_bytes()) for p in app.exe.parent.iterdir()] == [("MellowDLP", OLD_APP)]
    s.down = 0
    assert app(s)[-1]["stage"] == "restarting" and app.exe.read_bytes() == NEW_APP


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_what_a_killed_update_left_goes_at_the_next_start(tmp_path, app, monkeypatch, platform):
    """Half of a 50-100 MB download stayed next to the app until the next update."""
    monkeypatch.setattr(app_update.tempfile, "gettempdir", lambda: str(tmp_path))
    setup = tmp_path / "MellowDLP-update"
    setup.mkdir()
    parts = [app.exe.with_name("MellowDLP.download")] + ([setup / "Setup.exe.download"] if platform == "win32" else [])
    others = [app.exe, app.exe.with_name("MellowDLP.new"), app.exe.with_name("My notes.download"), setup / "Setup.exe"]
    for file in parts + others:
        file.write_bytes(b"x")
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "executable", str(app.exe))
    app_update.tidy()       # run from source: nothing here is its own
    assert all(p.exists() for p in parts)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    app_update.tidy()
    assert [p.exists() for p in parts] == [False] * len(parts)
    assert all(p.exists() for p in others)


@pytest.fixture
def ytdlp(tmp_path, monkeypatch):
    """ytdlp(site) → the update's one event; an older download is there already."""
    monkeypatch.setattr(ytdlp_update, "OVERLAY_PATH", tmp_path / "ytdlp.zip")
    (tmp_path / "ytdlp.zip").write_bytes(zipapp("2098.01.01"))

    def update(s) -> dict:
        monkeypatch.setattr(ytdlp_update, "RELEASE_URL", s.url)
        events = []
        ytdlp_update.run_update(events.append)
        assert len(events) == 1
        return events[0]
    return update


@pytest.mark.parametrize("hang", [False, True])
@pytest.mark.parametrize("at", ["sums", 0.5])
def test_a_short_drop_does_not_fail_the_ytdlp_update(site, ytdlp, monkeypatch, at, hang):
    monkeypatch.setattr(ytdlp_update, "DOWNLOAD_READ_TIMEOUT_SECS", 0.4, raising=False)
    s = site(zipapp(), "yt-dlp", down=0.6 if hang else 0.3, at=at, hang=hang)
    event = ytdlp(s)
    assert (event["ok"], event.get("new_version")) == (True, "2099.01.01"), event
    assert ytdlp_update.overlay_version() == "2099.01.01"


@pytest.mark.parametrize("at", ["sums", 0.5])
def test_a_long_outage_keeps_the_ytdlp_there_was_and_the_next_try_works(site, ytdlp, at, tmp_path):
    s = site(zipapp(), "yt-dlp", down=3600, at=at)
    t = time.monotonic()
    assert ytdlp(s) == {"status": "ytdlp_updated", "ok": False, "message": fetch.CONNECTION_LOST}
    assert time.monotonic() - t < 5
    assert ytdlp_update.overlay_version() == "2098.01.01"
    assert [p.name for p in tmp_path.glob("ytdlp*")] == ["ytdlp.zip"]
    s.down = 0
    assert ytdlp(s)["ok"] is True
