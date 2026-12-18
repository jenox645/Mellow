"""packaging/gstreamer_playback_plugins.py: the plugin folder the Tauri AppImage is built from (#207).

The real check is playing each format in the AppImage (docs/CONTRIBUTING.md); these keep the
script's rules: required plugins or a clear failure, alternatives, real files, nothing else copied.
"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    'gstreamer_playback_plugins', ROOT / 'packaging' / 'gstreamer_playback_plugins.py')
gpp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gpp)


def _names(need):
    """Every plugin name a need's first alternative asks for."""
    return need.split('|')[0].split('+')


def _plugin_dir(tmp_path, names):
    src = tmp_path / 'system-plugins'
    src.mkdir()
    for name in names:
        (src / f'libgst{name}.so').write_bytes(b'\x7fELF' + name.encode())
    return src


def _every_first_alternative():
    return [n for need in gpp.REQUIRED for n in _names(need)]


def test_fills_the_folder_with_the_playback_plugins_only(tmp_path):
    src = _plugin_dir(tmp_path, _every_first_alternative() + ['x265', 'aasink', 'webrtc', 'chromaprint'])
    dest = tmp_path / 'out'
    copied = gpp.fill(dest, src)
    got = sorted(p.name for p in dest.iterdir())
    assert got == sorted(f'libgst{n}.so' for n in _every_first_alternative())
    assert sorted(p.name for p in copied) == got
    for unwanted in ('x265', 'aasink', 'webrtc', 'chromaprint'):
        assert not (dest / f'libgst{unwanted}.so').exists()


def test_the_formats_the_app_saves_have_their_demuxer_and_decoder():
    """What downloads are saved in (constants.AUDIO_FORMATS / VIDEO_CONTAINERS) and what YouTube's
    best video often is (AV1) must stay playable."""
    listed = {n for need in gpp.REQUIRED for alt in need.split('|') for n in alt.split('+')}
    for plugin in ('isomp4', 'matroska', 'ogg', 'wavparse', 'audioparsers',    # containers
                   'openh264', 'vpx', 'aom', 'de265', 'faad', 'mpg123', 'opus', 'vorbis', 'flac',
                   'pulseaudio', 'subenc'):
        assert plugin in listed, plugin


def test_an_older_gstreamer_takes_videoconvert_and_videoscale(tmp_path):
    """Ubuntu 22.04 (the release build, GStreamer 1.20) has no videoconvertscale."""
    names = [n for n in _every_first_alternative() if n != 'videoconvertscale'] + ['videoconvert', 'videoscale']
    dest = tmp_path / 'out'
    gpp.fill(dest, _plugin_dir(tmp_path, names))
    assert (dest / 'libgstvideoconvert.so').is_file()
    assert (dest / 'libgstvideoscale.so').is_file()
    assert not (dest / 'libgstvideoconvertscale.so').exists()


def test_av1_falls_back_to_aom_without_dav1d(tmp_path):
    names = [n for n in _every_first_alternative() if n != 'dav1d'] + ['aom']
    dest = tmp_path / 'out'
    gpp.fill(dest, _plugin_dir(tmp_path, names))
    assert (dest / 'libgstaom.so').is_file()


def test_a_missing_required_plugin_fails_and_names_it(tmp_path):
    names = [n for n in _every_first_alternative() if n != 'faad']
    dest = tmp_path / 'out'
    with pytest.raises(SystemExit) as stop:
        gpp.fill(dest, _plugin_dir(tmp_path, names))
    assert 'faad' in str(stop.value) and 'AAC' in str(stop.value)
    assert not dest.exists()   # nothing half-made for linuxdeploy to pick up


def test_optional_plugins_are_copied_when_there_and_reported_when_not(tmp_path, capsys):
    dest = tmp_path / 'out'
    gpp.fill(dest, _plugin_dir(tmp_path, _every_first_alternative() + ['va', 'theora']))
    assert (dest / 'libgstva.so').is_file() and (dest / 'libgsttheora.so').is_file()
    out = capsys.readouterr().out
    assert 'alsa' in out and 'optional' in out


def test_links_are_copied_as_real_files_and_the_folder_is_emptied_first(tmp_path):
    src = _plugin_dir(tmp_path, [n for n in _every_first_alternative() if n != 'faad'])
    real = tmp_path / 'elsewhere' / 'libgstfaad.so'
    real.parent.mkdir()
    real.write_bytes(b'\x7fELFfaad')
    (src / 'libgstfaad.so').symlink_to(real)
    dest = tmp_path / 'out'
    dest.mkdir()
    (dest / 'libgststale.so').write_bytes(b'old')
    gpp.fill(dest, src)
    assert not (dest / 'libgststale.so').exists()
    assert not (dest / 'libgstfaad.so').is_symlink()
    assert (dest / 'libgstfaad.so').read_bytes() == b'\x7fELFfaad'


def test_refuses_to_empty_the_system_plugin_folder(tmp_path):
    src = _plugin_dir(tmp_path, _every_first_alternative())
    with pytest.raises(SystemExit):
        gpp.fill(src, src)
    assert (src / 'libgstplayback.so').is_file()


def test_command_line(tmp_path):
    src = _plugin_dir(tmp_path, _every_first_alternative())
    gpp.main([str(tmp_path / 'cli-out'), '--from', str(src)])
    assert (tmp_path / 'cli-out' / 'libgstplayback.so').is_file()
