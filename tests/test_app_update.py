"""Checking GitHub for a newer MellowDLP, and installing it."""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

from mellow import app_update
from mellow.constants import (
    APP_ASSET_NAMES,
    APP_ASSET_SUMS,
    APP_DOWNLOADS_PREFIX,
    TAURI_ASSET_NAMES,
    TAURI_UPDATE_BUNDLES,
    TAURI_UPDATE_MANIFEST,
)
from mellow.version import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
NEW = '99.0.0'
PAYLOAD = b'new MellowDLP build ' * 50_000   # ~1 MB: several chunks


def _release(tag, url='https://github.com/jenox645/Mellow/releases/tag/x', assets=()):
    return io.BytesIO(json.dumps({'tag_name': tag, 'html_url': url, 'body': 'notes',
                                  'assets': list(assets)}).encode())


def _asset_entry(name, size, prefix=APP_DOWNLOADS_PREFIX):
    return {'name': name, 'size': size, 'browser_download_url': f'{prefix}v{NEW}/{name}'}


class _Resp(io.BytesIO):
    status = 200

    def __init__(self, data, url=''):
        super().__init__(data)
        self.headers = {'Content-Length': str(len(data))}
        self.url = url

    def geturl(self):
        return self.url


def _github(kind, payload=PAYLOAD, sums_hash=None, prefix=APP_DOWNLOADS_PREFIX, api_limited=False):
    """A fake GitHub serving release NEW with the asset for `kind` (its API
    answering 403 when `api_limited`, like an anonymous caller over its quota)."""
    name = APP_ASSET_NAMES[kind].format(version=NEW)
    sums = f'{sums_hash or hashlib.sha256(payload).hexdigest()}  {name}\nabc  other-file\n'
    assets = [_asset_entry(name, len(payload), prefix), _asset_entry(APP_ASSET_SUMS, len(sums), prefix)]

    def urlopen(req, timeout=None):
        url = req.full_url
        if 'api.github.com' in url:
            if api_limited:
                raise HTTPError(url, 403, 'rate limit exceeded', {}, None)
            return _Resp(_release('v' + NEW, assets=assets).getvalue())
        if url.endswith('/releases/latest'):
            return _Resp(b'<html>', url=f'https://github.com/jenox645/Mellow/releases/tag/v{NEW}')
        if url.endswith(APP_ASSET_SUMS):
            return _Resp(sums.encode())
        if url.endswith(name):
            return _Resp(payload)
        raise AssertionError(f'unexpected request {url}')
    return urlopen


# ── Check ─────────────────────────────────────────────────────────────────────

def test_newer_release_is_reported(client):
    with patch('mellow.app_update.urlopen', return_value=_release('v99.0.0')):
        data = client.get('/api/check-app-update').get_json()
    assert data['update_available'] is True and data['latest'] == '99.0.0'
    assert data['current'] == APP_VERSION and data['url'].startswith('https://github.com/')


def test_same_version_is_up_to_date():
    with patch('mellow.app_update.urlopen', return_value=_release('v' + APP_VERSION)):
        assert app_update.check()['update_available'] is False


def test_no_release_published_yet_is_not_an_error():
    err = HTTPError(app_update.APP_RELEASES_API, 404, 'Not Found', {}, None)
    with patch('mellow.app_update.urlopen', side_effect=err):
        data = app_update.check()
    assert 'error' not in data and data['update_available'] is False and data['message']


def test_offline_is_reported_as_an_error():
    with patch('mellow.app_update.urlopen', side_effect=OSError('network down')):
        data = app_update.check()
    assert data['error'] == 'network down' and data['update_available'] is False


def test_open_release_opens_only_the_release_page(client):
    with patch('mellow.desktop.open_url') as open_url:
        assert client.post('/api/open-release', json={'url': 'https://evil.example'}).status_code == 200
        for _ in range(50):
            if open_url.called:
                break
            time.sleep(0.02)
    open_url.assert_called_once_with('https://github.com/jenox645/Mellow/releases/latest')


@pytest.mark.parametrize('kind', list(APP_ASSET_NAMES))
def test_check_offers_the_install_when_the_release_has_this_systems_file(kind):
    with patch('mellow.app_update.install_kind', return_value=(kind, None)), \
            patch('mellow.app_update.urlopen', side_effect=_github(kind)):
        data = app_update.check()
    assert data['can_install'] is True and data['install_kind'] == kind
    assert data['download_size'] == len(PAYLOAD)


def test_a_rate_limited_api_falls_back_to_the_release_page(tmp_path, monkeypatch):
    fake = _github('linux-binary', api_limited=True)
    with patch('mellow.app_update.install_kind', return_value=('linux-binary', None)), \
            patch('mellow.app_update.urlopen', side_effect=fake):
        data = app_update.check()
    assert data['latest'] == NEW and data['can_install'] is True
    assert data['download_size'] is None        # the page doesn't say; the download does
    target = tmp_path / 'app' / 'MellowDLP'
    target.parent.mkdir()
    target.write_bytes(b'old build')
    monkeypatch.delenv('APPIMAGE', raising=False)
    events, handed = _install('linux-binary', target, fake, monkeypatch)
    assert target.read_bytes() == PAYLOAD and handed
    pcts = [e['pct'] for e in events if e['stage'] == 'downloading']
    assert pcts[-1] == 100


def test_check_ignores_files_hosted_anywhere_else():
    fake = _github('appimage', prefix='https://evil.example/releases/download/')
    with patch('mellow.app_update.install_kind', return_value=('appimage', None)), \
            patch('mellow.app_update.urlopen', side_effect=fake):
        data = app_update.check()
    assert data['update_available'] is True and data['can_install'] is False
    assert 'no download' in data['install_note']


def test_from_source_the_release_page_is_the_way():
    with patch('mellow.app_update.urlopen', side_effect=_github('linux-binary')):
        data = app_update.check()
    assert data['update_available'] is True and data['can_install'] is False
    assert 'source' in data['install_note']


def test_release_workflow_publishes_the_names_the_app_looks_for():
    workflow = (ROOT / '.github' / 'workflows' / 'release.yml').read_text(encoding='utf-8')
    published = set(re.findall(r'"release/(MellowDLP-\$VERSION-[^"]+)"', workflow))
    every = {**APP_ASSET_NAMES, **TAURI_ASSET_NAMES}
    # The Tauri app's update: the installer's and the AppImage's signatures, and the manifest
    signatures = {TAURI_ASSET_NAMES[b] + '.sig' for b in TAURI_UPDATE_BUNDLES.values()}
    assert published == {name.format(version='$VERSION') for name in [*every.values(), *signatures]}
    assert APP_ASSET_SUMS in workflow
    assert 'scripts/updater_manifest.py release "$VERSION"' in workflow


def test_the_updater_key_reaches_only_the_run_that_publishes():
    # Pull requests build unsigned (and pass); the key is passed only when the run publishes
    workflow = (ROOT / '.github' / 'workflows' / 'release.yml').read_text(encoding='utf-8')
    uses = re.findall(r'.*secrets\.TAURI_SIGNING_PRIVATE_KEY.*', workflow)
    assert len(uses) == 4      # the key and its password, on each of the two Tauri builds
    assert all("needs.version.outputs.publish == 'true' &&" in line for line in uses)


def test_the_updater_manifest(tmp_path):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import updater_manifest
    for bundle in TAURI_UPDATE_BUNDLES.values():
        name = TAURI_ASSET_NAMES[bundle].format(version=NEW)
        (tmp_path / name).write_bytes(b'bundle')
        (tmp_path / (name + '.sig')).write_text(f'sig-of-{bundle} ', encoding='utf-8')
    data = updater_manifest.manifest(tmp_path, NEW, 'https://example.com/v99/', notes='notes')
    assert data['version'] == NEW and data['notes'] == 'notes'
    assert data['platforms']['windows-x86_64'] == {
        'signature': 'sig-of-windows-app-setup',
        'url': f'https://example.com/v99/MellowDLP-{NEW}-windows-app-setup.exe'}
    assert data['platforms']['linux-x86_64']['url'].endswith(f'MellowDLP-{NEW}-app-x86_64.AppImage')
    # An unsigned build never makes a manifest
    (tmp_path / (TAURI_ASSET_NAMES['app-appimage'].format(version=NEW) + '.sig')).unlink()
    with pytest.raises(SystemExit, match='was the build signed'):
        updater_manifest.manifest(tmp_path, NEW, 'https://example.com/v99/', notes='notes')


def test_the_tauri_bundles_never_take_a_name_installed_copies_update_from():
    # An installed copy looks its update up by name: an NSIS installer under the Inno
    # installer's name would open a wizard and install a second copy (docs/TAURI_SWITCH.md)
    assert not set(TAURI_ASSET_NAMES.values()) & set(APP_ASSET_NAMES.values())
    assert not set(TAURI_ASSET_NAMES) & set(APP_ASSET_NAMES)


def test_release_notes_list_every_download():
    guide = (ROOT / '.github' / 'release-download.md').read_text(encoding='utf-8')
    linked = set(re.findall(r'/releases/download/\{tag\}/([^)]+)\)', guide))
    assert linked == {*APP_ASSET_NAMES.values(), *TAURI_ASSET_NAMES.values()}
    assert '.github/release-download.md' in (ROOT / '.github' / 'workflows' / 'release.yml').read_text(encoding='utf-8')


# ── What this copy is ─────────────────────────────────────────────────────────

def _frozen(monkeypatch, exe, platform):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(exe))
    monkeypatch.setattr(sys, 'platform', platform)


def test_install_kind(tmp_path, monkeypatch):
    assert app_update.install_kind()[0] is None   # pytest runs from source
    exe = tmp_path / 'MellowDLP.exe'
    exe.write_bytes(b'x')
    _frozen(monkeypatch, exe, 'win32')
    assert app_update.install_kind() == ('windows-portable', None)    # e.g. SETUP.bat's dist\MellowDLP.exe
    with patch('mellow.app_update.os.access', return_value=False):
        kind, note = app_update.install_kind()
    assert kind is None and "can't be replaced" in note
    (tmp_path / 'unins000.exe').write_bytes(b'x')
    assert app_update.install_kind() == ('windows-installer', None)

    binary = tmp_path / 'MellowDLP'
    binary.write_bytes(b'x')
    _frozen(monkeypatch, binary, 'linux')
    monkeypatch.delenv('APPIMAGE', raising=False)
    assert app_update.install_kind() == ('linux-binary', None)
    monkeypatch.setenv('APPIMAGE', str(tmp_path / 'MellowDLP.AppImage'))
    (tmp_path / 'MellowDLP.AppImage').write_bytes(b'x')
    assert app_update.install_kind() == ('appimage', None)
    with patch('mellow.app_update.os.access', return_value=False):
        kind, note = app_update.install_kind()
    assert kind is None and "can't be replaced" in note

    _frozen(monkeypatch, binary, 'darwin')
    assert app_update.install_kind()[0] is None


def _tauri_release(platform_bundle, manifest=True):
    """A fake GitHub serving release NEW with the Tauri bundles (and the updater's latest.json)."""
    names = [TAURI_ASSET_NAMES[platform_bundle].format(version=NEW)] + ([TAURI_UPDATE_MANIFEST] if manifest else [])
    assets = [_asset_entry(n, 1234) for n in names]
    return lambda req, timeout=None: _Resp(_release('v' + NEW, assets=assets).getvalue())


def test_the_tauri_app_updates_as_one_bundle_through_its_shell(tmp_path, monkeypatch):
    # The Tauri app's backend sits in its bundle's resources, a writable folder with no Inno
    # uninstaller next to it: never "windows-portable" (the backend exe alone swapped for the
    # FlaskWebGUI app's portable exe). The shell updates shell + backend together
    exe = tmp_path / 'backend' / 'mellowdlp-backend.exe'
    exe.parent.mkdir()
    exe.write_bytes(b'x')
    monkeypatch.setenv('MELLOW_SHELL', 'tauri')
    monkeypatch.delenv('APPIMAGE', raising=False)
    _frozen(monkeypatch, exe, 'win32')
    assert app_update.install_kind() == ('tauri', None)
    with patch('mellow.app_update.urlopen', side_effect=_tauri_release('windows-app-setup')):
        data = app_update.check()
    assert data['update_available'] and data['can_install'] and data['install_kind'] == 'tauri'
    assert data['download_size'] == 1234
    # A release without the updater's manifest (2.16.0 and older): the release page
    with patch('mellow.app_update.urlopen', side_effect=_tauri_release('windows-app-setup', manifest=False)):
        data = app_update.check()
    assert data['update_available'] and not data['can_install'] and 'no download' in data['install_note']
    # Linux: the AppImage updates itself; a .deb / .rpm install is the package manager's
    _frozen(monkeypatch, exe, 'linux')
    kind, note = app_update.install_kind()
    assert kind is None and 'package manager' in note
    (tmp_path / 'MellowDLP.AppImage').write_bytes(b'x')
    monkeypatch.setenv('APPIMAGE', str(tmp_path / 'MellowDLP.AppImage'))
    assert app_update.install_kind() == ('tauri', None)
    with patch('mellow.app_update.urlopen', side_effect=_tauri_release('app-appimage')):
        assert app_update.check()['can_install']
    _frozen(monkeypatch, exe, 'darwin')
    assert app_update.install_kind()[0] is None
    # Run from source (tauri dev), it's what it was: a checkout
    monkeypatch.setattr(sys, 'frozen', False)
    assert 'source' in app_update.install_kind()[1]


def test_the_tauri_update_is_the_shells_and_its_progress_reaches_the_page(tmp_path, monkeypatch):
    from mellow import shell
    exe = tmp_path / 'mellowdlp-backend.exe'
    exe.write_bytes(b'x')
    monkeypatch.setenv('MELLOW_SHELL', 'tauri')
    _frozen(monkeypatch, exe, 'win32')
    events, sent = [], []
    monkeypatch.setattr(shell, 'send', lambda kind, **data: sent.append((kind, data)) or True)
    with patch('mellow.app_update.urlopen', side_effect=_tauri_release('windows-app-setup')):
        app_update.install(events.append)
    # Nothing downloaded here: the shell does it (its signature check, its installer, its restart)
    assert sent == [('install_update', {'version': NEW})]
    assert events == [{'status': 'app_update', 'stage': 'downloading', 'pct': 0, 'version': NEW}]
    assert app_update.installing()
    # The shell's reports become the page's app_update events
    app_update.shell_progress({'cmd': 'app_update', 'stage': 'downloading', 'pct': 140}, events.append)
    app_update.shell_progress({'cmd': 'app_update', 'stage': 'nonsense'}, events.append)
    app_update.shell_progress({'cmd': 'app_update', 'stage': 'error', 'message': 'bad signature'}, events.append)
    assert events[1:] == [{'status': 'app_update', 'stage': 'downloading', 'pct': 100},
                          {'status': 'app_update', 'stage': 'error', 'message': 'bad signature'}]
    assert not app_update.installing()
    # No shell listening: an error, not a hang
    monkeypatch.setattr(shell, 'send', lambda kind, **data: False)
    events.clear()
    with patch('mellow.app_update.urlopen', side_effect=_tauri_release('windows-app-setup')):
        app_update.install(events.append)
    assert events[-1]['stage'] == 'error' and 'restart MellowDLP' in events[-1]['message']
    assert not app_update.installing()


# ── Install ───────────────────────────────────────────────────────────────────

def _install(kind, target, fake, monkeypatch):
    events, handed = [], []
    monkeypatch.setattr(sys, 'executable', str(target))
    with patch('mellow.app_update.install_kind', return_value=(kind, None)), \
            patch('mellow.app_update.urlopen', side_effect=fake), \
            patch('mellow.fetch.urlopen', side_effect=fake), \
            patch('mellow.app_update._hand_over', side_effect=lambda cmd, env: handed.append((cmd, env))):
        app_update.install(events.append)
    return events, handed


def test_install_replaces_the_binary_and_restarts_it(tmp_path, monkeypatch):
    tmp_path = tmp_path / 'app'     # the test's own folder also holds its database
    tmp_path.mkdir()
    target = tmp_path / 'MellowDLP'
    target.write_bytes(b'old build')
    monkeypatch.delenv('APPIMAGE', raising=False)
    monkeypatch.setattr(sys, 'argv', ['MellowDLP', '--no-window'])
    events, handed = _install('linux-binary', target, _github('linux-binary'), monkeypatch)

    assert target.read_bytes() == PAYLOAD and os.access(target, os.X_OK)
    # The old build stays until the new one has started (tests/test_app_update_stress.py)
    assert sorted(p.name for p in tmp_path.iterdir()) == ['MellowDLP', 'MellowDLP.before-update']
    stages = [e['stage'] for e in events]
    assert stages[0] == 'downloading' and stages[-2:] == ['installing', 'restarting']
    pcts = [e['pct'] for e in events if e['stage'] == 'downloading']
    assert pcts[0] == 0 and pcts[-1] == 100 and pcts == sorted(set(pcts))
    assert all(e['version'] == NEW for e in events)
    [(cmd, env)] = handed
    assert cmd[:2] == ['/bin/sh', '-c'] and cmd[-2:] == [str(target), '--no-window']
    assert env['PYINSTALLER_RESET_ENVIRONMENT'] == '1' and env['MELLOW_PID'] == str(os.getpid())


def test_install_replaces_the_appimage_not_the_binary_inside_it(tmp_path, monkeypatch):
    appimage = tmp_path / 'MellowDLP-2.0.0-x86_64.AppImage'
    appimage.write_bytes(b'old appimage')
    monkeypatch.setenv('APPIMAGE', str(appimage))
    inner = tmp_path / 'mount' / 'MellowDLP'
    inner.parent.mkdir()
    inner.write_bytes(b'inner')
    _, handed = _install('appimage', inner, _github('appimage'), monkeypatch)
    assert appimage.read_bytes() == PAYLOAD and inner.read_bytes() == b'inner'
    assert str(appimage) in handed[0][0]


def test_a_download_that_fails_its_checksum_changes_nothing(tmp_path, monkeypatch):
    tmp_path = tmp_path / 'app'
    tmp_path.mkdir()
    target = tmp_path / 'MellowDLP'
    target.write_bytes(b'old build')
    monkeypatch.delenv('APPIMAGE', raising=False)
    events, handed = _install('linux-binary', target, _github('linux-binary', sums_hash='0' * 64), monkeypatch)
    assert target.read_bytes() == b'old build' and not handed
    assert [p.name for p in tmp_path.iterdir()] == ['MellowDLP']
    assert events[-1]['stage'] == 'error' and 'checksum' in events[-1]['message']


def test_windows_runs_the_installer_after_exiting(tmp_path, monkeypatch):
    exe = tmp_path / 'MellowDLP.exe'
    exe.write_bytes(b'old')
    monkeypatch.setattr(sys, 'argv', ['MellowDLP.exe'])
    monkeypatch.setattr(app_update.tempfile, 'gettempdir', lambda: str(tmp_path / 'temp'))
    (tmp_path / 'temp').mkdir()
    _, handed = _install('windows-installer', exe, _github('windows-installer'), monkeypatch)
    [(cmd, env)] = handed
    setup = Path(env['MELLOW_SETUP'])
    assert setup.read_bytes() == PAYLOAD and setup.name == f'MellowDLP-{NEW}-windows-setup.exe'
    assert exe.read_bytes() == b'old'       # the installer replaces it, once this process is gone
    assert cmd[0] == 'powershell' and '$env:MELLOW_SETUP' in cmd[-1]
    assert '/VERYSILENT' in env['MELLOW_SETUP_ARGS'] and env['MELLOW_EXE'] == str(exe)
    assert env['MELLOW_ARGS'] == ''


def test_a_portable_exe_is_swapped_by_the_helper_after_exiting(tmp_path, monkeypatch):
    app = tmp_path / 'dist'
    app.mkdir()
    exe = app / 'MellowDLP.exe'
    exe.write_bytes(b'old')
    monkeypatch.setattr(sys, 'argv', ['MellowDLP.exe', '--no-window'])
    events, handed = _install('windows-portable', exe, _github('windows-portable'), monkeypatch)
    assert events[-1]['stage'] == 'restarting', events[-1]
    [(cmd, env)] = handed
    staged = app / 'MellowDLP.exe.new'
    assert env['MELLOW_NEW'] == str(staged) and staged.read_bytes() == PAYLOAD
    assert exe.read_bytes() == b'old'       # a running exe can't be replaced: the helper does it
    assert sorted(p.name for p in app.iterdir()) == ['MellowDLP.exe', 'MellowDLP.exe.new']
    assert cmd[0] == 'powershell' and 'Copy-Item -LiteralPath $env:MELLOW_NEW' in cmd[-1]
    assert env['MELLOW_EXE'] == str(exe) and env['MELLOW_ARGS'] == '--no-window'
    assert env['PYINSTALLER_RESET_ENVIRONMENT'] == '1'


def test_a_failed_portable_download_leaves_nothing_next_to_the_exe(tmp_path, monkeypatch):
    app = tmp_path / 'dist'
    app.mkdir()
    exe = app / 'MellowDLP.exe'
    exe.write_bytes(b'old')
    events, handed = _install('windows-portable', exe, _github('windows-portable', sums_hash='0' * 64), monkeypatch)
    assert events[-1]['stage'] == 'error' and not handed
    assert [p.name for p in app.iterdir()] == ['MellowDLP.exe']


def test_a_feed_replaces_github_for_testing(monkeypatch):
    feed = 'http://127.0.0.1:9999/release.json'
    files = {
        'release.json': json.dumps({'tag_name': 'v' + NEW, 'assets': [
            {'name': f'MellowDLP-{NEW}-windows-portable.exe', 'size': 3,
             'browser_download_url': f'http://127.0.0.1:9999/MellowDLP-{NEW}-windows-portable.exe'},
            {'name': APP_ASSET_SUMS, 'size': 3,
             'browser_download_url': 'https://elsewhere.example/SHA256SUMS.txt'},   # not from the feed
        ]}).encode(),
    }
    monkeypatch.setenv('MELLOW_UPDATE_FEED', feed)
    seen = []

    def urlopen(req, timeout=None):
        seen.append(req.full_url)
        return _Resp(files[req.full_url.rsplit('/', 1)[1]])
    with patch('mellow.app_update.install_kind', return_value=('windows-portable', None)), \
            patch('mellow.app_update.urlopen', side_effect=urlopen):
        data = app_update.check()
    assert seen == [feed]                       # GitHub isn't asked
    assert data['latest'] == NEW and data['update_available'] is True
    assert data['can_install'] is False         # a file from outside the feed is refused


def test_nothing_to_install_when_already_latest(monkeypatch):
    events = []
    with patch('mellow.app_update.install_kind', return_value=('linux-binary', None)), \
            patch('mellow.app_update.urlopen', return_value=_release('v' + APP_VERSION)):
        app_update.install(events.append)
    assert events == [{'status': 'app_update', 'stage': 'error',
                       'message': f'MellowDLP {APP_VERSION} is already the latest version.'}]


def test_from_source_install_explains_why_not():
    events = []
    app_update.install(events.append)
    assert events[-1]['stage'] == 'error' and 'source' in events[-1]['message']


@pytest.mark.skipif(sys.platform == 'win32', reason='the POSIX helper')
def test_posix_helper_waits_for_the_app_to_exit_then_starts_it(tmp_path):
    app = subprocess.Popen(['sleep', '1'])
    started = tmp_path / 'started'
    helper = subprocess.Popen(['/bin/sh', '-c', app_update._POSIX_HELPER, 'mellow-relaunch',
                               'touch', str(started)], env={**os.environ, 'MELLOW_PID': str(app.pid)})
    time.sleep(0.5)
    assert not started.exists()             # still waiting for the app
    app.wait()
    helper.wait(timeout=5)
    assert started.exists()


# ── API ───────────────────────────────────────────────────────────────────────

def test_install_endpoint_asks_first_when_downloads_are_running(client):
    with patch('mellow.app_update.install') as install, \
            patch('mellow.jobs.manager.status', return_value={'active': 2}):
        busy = client.post('/api/app-update/install', json={})
        assert busy.status_code == 409 and busy.get_json()['running'] == 2
        assert client.post('/api/app-update/install', json={'force': True}).status_code == 200
        for _ in range(50):
            if install.called:
                break
            time.sleep(0.02)
    install.assert_called_once()


def test_the_tauri_app_is_offered_updates_when_the_api_is_rate_limited(tmp_path, monkeypatch):
    """The release page's list of files lacked the Tauri bundles: no update was offered."""
    def page_only(req, timeout=None):
        if 'api.github.com' in getattr(req, 'full_url', req):
            raise HTTPError('u', 403, 'rate limit exceeded', {}, None)
        return _Resp(b'', f'https://github.com/jenox645/Mellow/releases/tag/v{NEW}')
    monkeypatch.setattr(app_update, 'install_kind', lambda: ('tauri', None))
    with patch('mellow.app_update.urlopen', side_effect=page_only):
        data = app_update.check()
    assert data['update_available'] and data['can_install']


def test_an_appimage_its_user_cant_replace_gets_the_release_page(tmp_path, monkeypatch):
    # The shell only found out once the backend had been stopped for it
    (tmp_path / 'MellowDLP.AppImage').write_bytes(b'x')
    monkeypatch.setenv('MELLOW_SHELL', 'tauri')
    monkeypatch.setenv('APPIMAGE', str(tmp_path / 'MellowDLP.AppImage'))
    _frozen(monkeypatch, tmp_path / 'mellowdlp-backend', 'linux')
    monkeypatch.setattr(app_update.os, 'access', lambda path, mode: path != tmp_path)
    kind, note = app_update.install_kind()
    assert kind is None and "can't be replaced" in note
