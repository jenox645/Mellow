# Compatibility

What MellowDLP has been checked on, how, and what still needs a real machine (#128). ✅ checked (the
test or PR that pins it) · ⚠️ works with a caveat · ❌ broken (issue) · — not checked yet.

## Files in a vault folder

| Case | Listing, card count | Picture | Player (stream) | Delete | How |
|---|---|---|---|---|---|
| Emoji, `#`, `%`, `+`, `;`, `,`, quotes, non-Latin (`Ünïcödé — дорога 日本`) | ✅ | ✅ sidecar served | ✅ | ✅ | `tests/test_odd_files.py` |
| Folder named `Musique d'été 日本 #1 100%` | ✅ | ✅ | ✅ | ✅ | `tests/test_odd_files.py` |
| Very long name (200 characters) | ✅ | — | ✅ | ✅ | `tests/test_odd_files.py` |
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
