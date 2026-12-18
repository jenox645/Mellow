"""
gstreamer_playback_plugins.py — the GStreamer plugins the Tauri AppImage needs to play media.

Tauri's AppImage (`bundleMediaFramework: true`) runs linuxdeploy's GStreamer plugin, which copies
every plugin in GSTREAMER_PLUGINS_DIR (default: the build machine's whole plugin folder, ~240
plugins) and every library they need: encoders, WebRTC, DVB, x265, aom, libavcodec through
chromaprint… WebKitGTK only plays what the Vault's player shows (`<video>` / `<audio>`). This fills a
folder with the plugins that does, so the AppImage carries those and their libraries only:

    python3 packaging/gstreamer_playback_plugins.py build/gst-plugins
    GSTREAMER_PLUGINS_DIR=$PWD/build/gst-plugins python3 build_setup.py --tauri

What it must play is what the Vault lists (constants.MEDIA_EXTS) as far as the full set did: the
formats downloads are saved in — mp4 / mkv / webm with H.264, VP9, AV1 or HEVC, m4a (AAC), mp3, opus,
flac, wav, ogg — and avi, mov, ts, flv, aiff. WMA/WMV need gst-libav, which the AppImage never had.
How it was checked (each format played in the Vault's player from the AppImage): docs/CONTRIBUTING.md.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

# Each key is one need: "a|b" takes the first alternative found, "a+b" needs both. GStreamer 1.22
# merged videoconvert and videoscale into videoconvertscale; Ubuntu 22.04 (the release build, 1.20)
# has the two. AV1 is dav1d where the distribution packages it, else aom (Ubuntu 22.04 and 24.04).
REQUIRED = {
    # The pipeline WebKitGTK builds for <video> / <audio>: what it loaded to play every format below
    # (GST_DEBUG GST_PLUGIN_LOADING:4, with a PulseAudio server running)
    "coreelements": "queue, queue2, tee, identity, fakesink, concat, downloadbuffer",
    "playback": "playbin, decodebin, uridecodebin",
    "typefindfunctions": "finding a file's type",
    "app": "appsink, which WebKit draws the video from",
    "opengl": "glupload, glcolorconvert: WebKit's GL video sink",
    "videoconvertscale|videoconvert+videoscale": "videoconvert, videoscale",
    "videofilter": "videobalance",
    "deinterlace": "deinterlace",
    "debugutilsbad": "fakevideosink",
    "audioconvert": "audioconvert",
    "audioresample": "audioresample",
    "audiofx": "scaletempo: playback speed without a pitch change",
    "volume": "the player's volume",
    "autodetect": "autoaudiosink",
    "pulseaudio": "pulsesink: sound through PulseAudio / PipeWire",
    "subenc": "webvttenc: a video's embedded subtitles (WebKit warns and drops them without it)",
    # containers and parsers
    "isomp4": "mp4, m4a, m4b, mov, 3gp (qtdemux)",
    "matroska": "mkv, webm, mka",
    "ogg": "ogg, opus",
    "avi": "avi",
    "flv": "flv",
    "mpegtsdemux": "ts, m2ts",
    "aiff": "aiff",
    "wavparse": "wav",
    "id3demux": "mp3 tags (ID3)",
    "audioparsers": "aacparse, mpegaudioparse, flacparse: mp3, aac, flac",
    "videoparsersbad": "h264parse, h265parse, vp9parse, av1parse",
    # decoders
    "openh264": "H.264",
    "de265": "HEVC (H.265)",
    "vpx": "VP8, VP9",
    "dav1d|aom": "AV1, which YouTube's best video often is",
    "faad": "AAC",
    "mpg123": "mp3",
    "opus": "Opus",
    "vorbis": "Vorbis",
    "flac": "FLAC",
}

# Not loaded for the formats above, small, with little or nothing of their own beyond GStreamer's
# libraries: what another file or system can still ask of the pipeline. Missing ones are only reported.
OPTIONAL = {
    "alsa": "sound through ALSA when there is no PulseAudio / PipeWire",
    "va": "hardware decoding through VA-API (Intel, AMD), with the system's driver",
    "nvcodec": "hardware decoding on NVIDIA, with the system's driver",
    "codecalpha": "VP8 / VP9 with transparency",
    "theora": "Theora (ogg video)",
    "opusparse": "Opus parser",
    "apetag": "APE tags",
    "icydemux": "ICY streams",
    "videorate": "videorate",
    "audiorate": "audiorate",
    "interleave": "interleave, deinterleave",
    "audiomixer": "audiomixer",
    "subparse": "text subtitles",
    "rawparse": "raw audio and video parsers",
    "pbtypes": "plugins-base types",
}


def default_plugins_dir() -> Path:
    """The build machine's plugin folder, as GStreamer was configured (pkg-config), else Debian's."""
    try:
        out = subprocess.run(["pkg-config", "--variable=pluginsdir", "gstreamer-1.0"],
                             capture_output=True, text=True, check=True).stdout.strip()
        if out:
            return Path(out)
    except (OSError, subprocess.CalledProcessError):
        pass
    arch = subprocess.run(["uname", "-m"], capture_output=True, text=True).stdout.strip() or "x86_64"
    return Path(f"/usr/lib/{arch}-linux-gnu/gstreamer-1.0")


def plugin_file(src: Path, name: str) -> Path:
    return src / f"libgst{name}.so"


def resolve(src: Path, need: str) -> list[Path] | None:
    """The files for one need: the first alternative whose plugins are all there, else None."""
    for alternative in need.split("|"):
        files = [plugin_file(src, name) for name in alternative.split("+")]
        if all(f.is_file() for f in files):
            return files
    return None


def pick(src: Path) -> tuple[list[Path], list[str], list[str]]:
    """(the plugin files to copy, required needs not found, optional plugins not found)."""
    files: list[Path] = []
    missing_required, missing_optional = [], []
    for need in REQUIRED:
        found = resolve(src, need)
        if found is None:
            missing_required.append(need)
        else:
            files += found
    for need in OPTIONAL:
        found = resolve(src, need)
        if found is None:
            missing_optional.append(need)
        else:
            files += found
    return files, missing_required, missing_optional


def fill(dest: Path, src: Path) -> list[Path]:
    """Empty `dest` and copy the playback plugins into it; exits when a required one is missing."""
    files, missing_required, missing_optional = pick(src)
    if missing_required:
        sys.exit(f"ERROR: {src} lacks plugins the player needs: "
                 + ", ".join(f"{n} ({REQUIRED[n]})" for n in missing_required))
    if dest.resolve() == src.resolve():
        sys.exit("ERROR: the destination is the plugin folder itself")
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    copied = []
    for f in files:
        # Real files, not links: linuxdeploy's plugin copies the folder's entries as they are
        target = dest / f.name
        shutil.copy2(f.resolve(), target)
        copied.append(target)
    total = sum(f.stat().st_size for f in copied)
    print(f"  {len(copied)} plugins from {src} → {dest} ({total / 1e6:.1f} MB)")
    if missing_optional:
        print("  not on this machine (optional): " + ", ".join(missing_optional))
    return copied


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip(),
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dest", type=Path, help="the folder to fill (emptied first)")
    parser.add_argument("--from", dest="src", type=Path, default=None,
                        help="the plugin folder to take them from (default: the system's)")
    args = parser.parse_args(argv)
    fill(args.dest, args.src or default_plugins_dir())


if __name__ == "__main__":
    main()
