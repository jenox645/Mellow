import os
import sys
import threading
import traceback
from unittest.mock import MagicMock, patch

import pytest

# os._exit(0) inside the test process (a page watcher or an updater's hand-over
# that a test left running in a thread) ends pytest at once with status 0: the
# rest of the suite never runs and CI calls it green (#147: the Windows job did
# for weeks). Here it ends only the thread that called it, and fails the run.
# Other codes are left alone: pytest-timeout's thread method exits with 1.
_STRAY_EXITS: list[str] = []
_real_os_exit = os._exit


def _guarded_os_exit(code):
    if code != 0:
        _real_os_exit(code)
    _STRAY_EXITS.append(f"thread {threading.current_thread().name}:\n" + "".join(traceback.format_stack()))
    raise SystemExit(code)


os._exit = _guarded_os_exit


def pytest_runtest_setup(item):
    """@pytest.mark.needs_module("mutagen"): the test skips, saying why, on a Python that lacks
    the module, instead of failing on its import. They are all in requirements.txt, which the app
    needs; a developer's Python made by hand may not have them all (#133)."""
    for mark in item.iter_markers("needs_module"):
        for name in mark.args:
            pytest.importorskip(name, reason=f"{name} isn't installed in this Python "
                                             f"(pip install -r requirements.txt installs it)")


def pytest_sessionfinish(session, exitstatus):
    if _STRAY_EXITS:
        sys.stderr.write("\nos._exit(0) was called during the tests (it would have ended pytest "
                         "as passed):\n" + "\n".join(_STRAY_EXITS))
        session.exitstatus = pytest.ExitCode.TESTS_FAILED

# The tests read what they run as UTF-8 (ffprobe, git and the app write it; encoding="utf-8" on every
# text read, #133): a Python they start prints in the system's code page when piped (cp932 on a
# Japanese Windows), so it is told to print UTF-8 too
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# Stub tkinter before server.py is imported (headless test environment)
if 'tkinter' not in sys.modules:
    sys.modules['tkinter'] = MagicMock()
    sys.modules['tkinter.filedialog'] = MagicMock()

# Stub flaskwebgui if not installed
try:
    import flaskwebgui  # noqa: F401 — availability probe
except ImportError:
    sys.modules['flaskwebgui'] = MagicMock()

# The auto-sync thread would read the config and enqueue real syncs during a
# long test session; tests drive scheduler.tick() directly instead.
from mellow import scheduler  # noqa: E402

scheduler.start = lambda *args, **kwargs: None

# What the backend writes itself follows the system's language ("auto"): the tests read it in English
from mellow import words  # noqa: E402

_system_languages = words.system_languages
words.system_languages = lambda: []


@pytest.fixture
def real_system_languages():
    return _system_languages


class RecordingKeeper:
    """Stands in for power.keeper: a test run must never block the computer's sleep."""

    def __init__(self):
        self.calls = []

    def set(self, want):
        self.calls.append(bool(want))

    @property
    def want(self):
        return bool(self.calls and self.calls[-1])


def _no_sync_plan(request):
    """A sync job reads its playlists before it starts (jobs._sync_plan). Unit
    tests mock the downloader with made-up playlist URLs, so that read is off
    there; browser tests drive the real app against locally served playlists."""
    from mellow import jobs
    if request.node.get_closest_marker('browser'):
        return jobs._sync_plan
    return lambda job: None


@pytest.fixture(autouse=True)
def isolated_user_files(tmp_path, request):
    """Point every per-user file at a temp dir for every test.

    Without this a test run reads and writes the developer's real
    ~/.mellow_dlp.json, ~/.mellow_dlp.duckdb and ~/.mellow_dlp_queue.json.
    """
    from mellow import analytics, downloader, ffmpeg_locate, jobs, outcomes, session

    cfg_path = tmp_path / 'config.json'
    # find_ffmpeg() caches its answer and extends PATH; neither may leak from
    # a test that fakes an ffmpeg into the tests that follow.
    with patch('mellow.config.CONFIG_PATH', cfg_path), \
            patch('mellow.backup.CONFIG_PATH', cfg_path), \
            patch('mellow.analytics.DB_PATH', tmp_path / 'analytics.duckdb'), \
            patch('mellow.jobs.QUEUE_STATE_PATH', tmp_path / 'queue.json'), \
            patch('mellow.ytdlp_update.OVERLAY_PATH', tmp_path / 'ytdlp.zip'), \
            patch('mellow.ffmpeg_locate.MANAGED_DIR', tmp_path / 'ffmpeg'), \
            patch('mellow.datadir.data_dir', lambda: tmp_path / 'data'), \
            patch('mellow.datadir.cache_dir', lambda: tmp_path / 'cache'), \
            patch('mellow.power.keeper', RecordingKeeper()), \
            patch.object(outcomes, 'recent', outcomes.Outcomes()), \
            patch('mellow.jobs._sync_plan', _no_sync_plan(request)), \
            patch.dict('os.environ', {}), \
            patch.multiple(ffmpeg_locate, _cached=ffmpeg_locate._cached,
                           _last_miss=ffmpeg_locate._last_miss, _unusable=ffmpeg_locate._unusable):
        analytics.init_db()
        downloader.resume()
        scheduler._last_attempt.clear()
        yield tmp_path
        # Let the shared worker pool finish before the paths are restored, so
        # no job outlives its test and lands in the real files.
        jobs.manager.cancel_active()
        jobs.manager.wait_idle(timeout=10)
        downloader.resume()
        analytics.reset_connections()
        session.end_sessions()


@pytest.fixture
def app(isolated_user_files):
    from mellow import server
    server.app.config['TESTING'] = True
    return server.app


@pytest.fixture
def client(app):
    """A signed-in window, as the app's own page is (session.py)."""
    from mellow import session
    sid, token = session.new_session()
    c = app.test_client()
    # The client's cookies are per host name; some tests ask for 127.0.0.1 or [::1]
    for host in ('localhost', '127.0.0.1', '::1'):
        c.set_cookie(session.COOKIE, sid, domain=host)
    c.environ_base['HTTP_' + session.HEADER.upper().replace('-', '_')] = token
    return c


@pytest.fixture
def anon_client(app):
    """Anyone else on this machine: no session."""
    return app.test_client()


@pytest.fixture
def tmp_dir(tmp_path):
    d = tmp_path / 'media'
    d.mkdir()
    return str(d)


@pytest.fixture
def mock_ytdlp():
    with patch('yt_dlp.YoutubeDL') as mock:
        yield mock


@pytest.fixture
def sample_config(tmp_dir):
    return {
        "output_dir": tmp_dir,
        "sleep_interval": 0,
        "concurrent_fragments": 4,
        "retries": 3,
        "cookies_browser": "none",
    }
