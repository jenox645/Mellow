# Compatibility

What MellowDLP has been checked on, how, and what still needs a real machine (#128). ✅ checked (the
test or PR that pins it) · ⚠️ works with a caveat · ❌ broken (issue) · — not checked yet.

## Files in a vault folder

| Case | Listing, card count | Picture | Player (stream) | Delete | How |
|---|---|---|---|---|---|
| Emoji, `#`, `%`, `+`, `;`, `,`, quotes, non-Latin (`Ünïcödé — дорога 日本`) | ✅ | ✅ sidecar served | ✅ | ✅ | `tests/test_odd_files.py` |
| Folder named `Musique d'été 日本 #1 100%` | ✅ | ✅ | ✅ | ✅ | `tests/test_odd_files.py` |
| Very long name (200 characters) | ✅ | — | ✅ | ✅ | `tests/test_odd_files.py` |
| A download with a very long id (a site with no ids: the link's 230-character slug), template `%(title)s [%(id)s]` | ✅ the id is cut too (was "File name too long") | — | — | — | `tests/browser/test_long_names.py`, `tests/test_downloader_units.py` |
| A deep folder: a path near Linux's 4095-byte limit (macOS: 1023), then a long title | ✅ the title is cut to the room left (was "File name too long") | — | ✅ | ✅ | `tests/browser/test_long_names.py` (real download, listing, delete), `tests/test_downloader_units.py` (macOS) |
| Windows: a folder near 259 characters | ✅ a download's title is cut to the room left; — a file another program put past 259 characters is not checked | — | — | — | `tests/test_downloader_units.py`; owner: step 7 below |
| A newline in the name (Linux, macOS) | ✅ | — | ✅ (was a 500) | ✅ | `tests/test_odd_files.py` |
| Zero-byte and broken files | ✅ counted, smallest = 0 B | ✅ the ▶ / ♫ placeholder | ✅ | ✅ | `tests/test_odd_files.py` |
| Hidden files (`.name.mp3`), yt-dlp parts (`.f399.mp4`) | ✅ left out | — | — | — | `tests/test_vault_scan.py` |
| Read-only file (Windows' read-only attribute) | ✅ | ✅ | ✅ | ✅ (was refused: WinError 5) | `tests/test_odd_files.py` (Windows' refusal simulated) |
| A file in use by another program (Windows) | ✅ | ✅ | ✅ | ⚠️ refused, says why | `tests/test_odd_files.py` |
| 20,000 files in 300 folders, 2,000 in one | ✅ | ✅ only what's on screen (#136) | ✅ | ✅ | `scripts/make_big_library.py`, #138 / #139 |

## Systems

| System | Status | How |
|---|---|---|
| Linux (Ubuntu 24.04, cloud) | ✅ app, dialogs (XDG portal, zenity), thumbnails | #121, #122, CI |
| Fedora 40+ (the Tauri rpm) | ⚠️ installs and starts in a container; GNOME naming and icon in #135 | `tauri.yml` dnf check, #135 |
| Windows 10 / 11 | ✅ CI tests and builds; — HiDPI, real paths | CI (`windows-latest`) |
| Debian, Arch, a KDE desktop, Wayland, HiDPI 125–200 % | — | owner: see below |
| An unplugged external drive (simulated: the folder removed) | ✅ its card stays, marked NOT FOUND (it vanished, its links still set); auto-sync and SYNC ALL leave it out until it's back (they made the folder again wherever its path led: another drive given its letter, an empty mount point, and downloaded its whole playlist into it) | `tests/test_unplugged_drive.py`, `tests/browser/test_unplugged_folder.py` |
| A network drive / NAS folder; a real unplugged drive | — | owner: see below |

The cloud sandbox can run Fedora, Debian and Arch images, but its proxy refuses their package mirrors
(`mirrors.fedoraproject.org`, `deb.debian.org`: 403). Nothing distro-specific, Fedora's `ffmpeg-free` included,
can be installed there, so those checks are on the list below.

## FFmpeg

Real downloads through the app (a local video: conversion to mp3 and opus, a clip, an mp3 clip), with each kind
of ffmpeg in place.

| ffmpeg | Status | How |
|---|---|---|
| The distribution's, on PATH (Ubuntu's 6.1) | ✅ | CI; real downloads |
| GET FFMPEG's (`~/.mellow_dlp_ffmpeg`) | ✅ installed and used, also when a broken one is on PATH | `tests/test_ffmpeg_install.py`; the real app's GET FFMPEG |
| One that is there but won't start (a library gone after an upgrade: `libavdevice.so.60`; a missing DLL on Windows) | ✅ passed over for the next one; with none, Config says `Won't start — <path>: <why>` and offers GET FFMPEG (was "Found", and every merge, conversion and clip then failed with "ffmpeg not found") | `tests/test_ffmpeg_wont_start.py`; the real app with a stand-in mounted over `/usr/bin/ffmpeg` |
| No ffprobe next to it (a folder set in Config holding only `ffmpeg`) | ⚠️ downloads, conversions and clips work; a clip cut short by a dropped connection isn't caught (that check needs ffprobe) | real downloads |
| The `ffmpeg_location` setting (config file only) naming one since removed | ✅ the next one is used | real downloads |
| No libx264 (Fedora's `ffmpeg-free`) | ✅ clips cut at keyframes, with a `clip_keyframes` warning | `tests/test_media_options.py` (#147) |
| No `-reconnect_on_network_error` (ffmpeg before 5) | ✅ only the options it lists | `tests/test_ffmpeg_watch.py` |
| Chocolatey's and Scoop's shims (Windows) | ✅ CANCEL and PAUSE reach the real ffmpeg | `tests/test_ffmpeg_shims.py` (#176) |
| None | ✅ single-file formats, a `ffmpeg_missing` warning, GET FFMPEG | `tests/test_reliability.py` |
| Fedora's `ffmpeg-free` and RPM Fusion's `ffmpeg` themselves | — | owner: see below |

## JavaScript runtimes (YouTube's player challenges)

The app started as a desktop launcher starts it: `PATH=/usr/bin:/bin`, a home folder holding the engine.

| Engine, installed with | Found | How |
|---|---|---|
| Node on PATH (distro, nodejs.org installer) | ✅ | yt-dlp's own lookup; `tests/test_js_runtime.py` |
| Node from **nvm** (`~/.nvm/versions/node/*/bin`, newest), **Volta**, **fnm** | ✅ (was not found: no engine at all) | `tests/test_js_runtime.py`; the real app's `/api/system` with a real Node 22 |
| **Deno** (`~/.deno/bin`), **Bun** (`~/.bun/bin`), `~/.local/bin` | ✅ (was not found) | `tests/test_js_runtime.py`; a real Bun 1.4 |
| Homebrew on macOS (`/opt/homebrew/bin`: not on a Finder-launched app's PATH), `/usr/local/bin`, snap | ✅ (was not found) | `tests/test_js_runtime.py` (the folder list) |
| nvm-windows (`%APPDATA%\nvm\v*`), `Program Files\nodejs` (installed while the app runs) | ✅ | the folder list; — not run on Windows |
| QuickJS (`qjs`) | ✅ on PATH or the shared folders | the folder list; — no QuickJS here |
| None | ✅ Config: GET NODE.JS | `tests/test_js_runtime.py` |
| Solving a real YouTube challenge with each engine | — | the sandbox can't reach YouTube: owner, see below |

## yt-dlp (the in-app update)

UPDATE downloads yt-dlp's release zipapp; the next start runs it when it is newer than the yt-dlp the app was
built with. Real zipapps from yt-dlp's releases, then a video, an MP3 and a clip downloaded through the app.

| Built with | Downloaded | Runs | How |
|---|---|---|---|
| 2026.8.19 (the oldest `requirements.txt` takes) | 2026.12.06 | ✅ the download; video, MP3 and clip work | real downloads |
| 2026.12.6 | 2026.08.19 (an old update, then a newer app) | ✅ the built-in one | real downloads; `tests/test_reliability.py` |
| A nightly (`pip install --pre yt-dlp`: `2026.9.27.232945.dev0`, running from source) | 2026.08.19 | ✅ the nightly (the older download replaced it: the nightly's version read as 0) | real downloads; `tests/test_reliability.py` |
| A download that won't import, or isn't a zip | — | ✅ the built-in one | `tests/test_reliability.py` |

## To try on a real machine

1. **Windows paths**: put a folder at `C:\Users\<you>\Musique\日本 été #1` (Explorer accepts it), set it as SAVE TO,
   download one video, open it from the Vault, delete it. Then mark a file read-only (Properties → Read-only) and
   delete it from the Vault: it should go.
2. **An unplugged drive**: link a vault folder on a USB drive (+ WATCH, then link a playlist) and sync it once. Close
   MellowDLP, unplug the drive, start it: the Vault should open, the folder card show 0 MEDIA and NOT FOUND, and
   SYNC ALL say `1 not found: is the drive plugged in?` without creating the folder anywhere. On Windows, plug in
   another USB drive that takes the same letter: still NOT FOUND, nothing written to it. Plug the first one back,
   REFRESH: its files are back, and SYNC ALL syncs it.
3. **A NAS folder** (`\\nas\music` or an SMB mount): add it with + WATCH, open it, play a file, sync into it.
4. **HiDPI**: Windows display scaling at 125 %, 150 % and 200 %: the window, the status bar and the dialogs
   should be sharp and nothing cut off.
5. **A JavaScript runtime from nvm (Fedora GNOME)**: install Node with nvm (`nvm install 22`), start MellowDLP from
   the GNOME menu (not a terminal): Config → JavaScript Runtime should name Node 22 at `~/.nvm/…`. Analyze a
   YouTube video: its 1080p formats should be offered.
6. **Fedora's ffmpeg** (`sudo dnf install ffmpeg-free`, then RPM Fusion's `ffmpeg` with `--allowerasing`): with each,
   Config → FFmpeg should say `Found — /usr/bin/ffmpeg`; download a video at 1080p (a merge), as MP3, and a clip
   (START 0:10, END 0:40). With `ffmpeg-free` the clip warns that it was cut at keyframes.
7. **A long path on Windows**: make `C:\Users\<you>\Music\` + a few folders until the path is about 200
   characters, set it as SAVE TO, download a video with a long title: it should be saved with the title cut.
   Then, in Explorer, put a file deeper so its whole path passes 260 characters, open the folder in the Vault
   and try to play and delete it: say what happens.
