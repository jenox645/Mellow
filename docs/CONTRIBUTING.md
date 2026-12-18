# Contributing to MellowDLP

Thanks for looking! Bug reports and ideas are welcome as [issues](https://github.com/jenox645/Mellow/issues/new/choose);
for a change, open a pull request (its template lists the checks to run). What you contribute is
under the project's [MIT license](../LICENSE).

- [Build from source](#build-from-source)
- [Development](#development)
- [Screenshots](#screenshots)
- [Releasing](#releasing)

## Build from source

Needs Python 3.12+ and Node.js 20+.

**Windows**: run `SETUP.bat` and pick:

1. Full installer: `dist\MellowDLP_Setup.exe`
2. App only: `dist\MellowDLP.exe` and a Desktop shortcut (it updates itself like the portable exe)
3. Frontend only: rebuilds `static\` in seconds, for UI work
4. Run tests

**Linux**:
```bash
git clone https://github.com/jenox645/Mellow
cd Mellow
bash setup.sh
./dist/MellowDLP
```

Or as a `.deb` (after `setup.sh`): `python3 packaging/build_linux_deb.py && sudo dpkg -i dist/mellowdlp_*.deb`. A `.deb` install is updated by installing the next `.deb`.

Both run `python build_setup.py`, which creates `.venv`, installs the pinned dependencies (`requirements.txt`, `requirements-build.txt`, `package-lock.json`), bundles the frontend with esbuild and packages the app with PyInstaller (plus Inno Setup for the Windows installer).

**Run without packaging** (`static/` is build output, so build the frontend once first):
```bash
python build_setup.py --frontend-only
python main.py               # in a window
python main.py --no-window   # just the server; open the printed sign-in link (once, within 10 min) in any browser
```
On Linux, `python3-tk` gives you the native BROWSE dialogs, and `xclip` the "copied a link?" suggestion.

**The Tauri app** (`src-tauri/`, a native window instead of Chrome's; see [TAURI_TRIAL.md](TAURI_TRIAL.md)):
also needs Rust (stable, [rustup.rs](https://rustup.rs)) and, on Linux, `libwebkit2gtk-4.1-dev build-essential
libssl-dev libayatana-appindicator3-dev librsvg2-dev`.
```bash
python build_setup.py --tauri    # dist/tauri/: the NSIS installer (Windows), AppImage + .deb + .rpm (Linux)
python build_setup.py --tauri --test-identity   # "MellowDLP Test": touches none of an installed MellowDLP's entries
cd src-tauri && cargo run        # the shell from source: it starts `python main.py --shell` itself
```

**A smaller Linux AppImage.** `bundleMediaFramework` copies every GStreamer plugin on the build machine
(~240) and every library they need: encoders, WebRTC, DVB… The AppImage only has to play what the Vault's
player shows, so build it from a folder with only the playback plugins (about 50; the list and why each is
there: `packaging/gstreamer_playback_plugins.py`):
```bash
python3 packaging/gstreamer_playback_plugins.py build/gst-plugins
GSTREAMER_PLUGINS_DIR=$PWD/build/gst-plugins python3 build_setup.py --tauri
```
Changed the list? Play every format in the Vault's player (⋯ → *Preview in App*) from the AppImage itself:
mp4 with H.264, AV1 and HEVC, webm (VP9/Opus), mkv and webm with embedded subtitles, ts, m4a, mp3, opus,
flac, ogg (Vorbis), wav. Move the system's plugin folder away while you do (`/usr/lib/x86_64-linux-gnu/gstreamer-1.0`)
so only the AppImage's can be used, and run with `GST_DEBUG="*:2,GST_PLUGIN_LOADING:4"`: the log names every
plugin loaded and where from, and a missing one shows as `… not found` / `No decoder available`. With a
PulseAudio server running (a null sink is enough), `pactl list sink-inputs` shows the sound really playing.

---

## Development

| Layer | Tech |
|---|---|
| Backend | Python 3.12+, Flask, yt-dlp (Python API), DuckDB |
| Frontend | React 18 (UMD) in ES modules, bundled by esbuild; fonts bundled, no CDN |
| Window | The native app: a [Tauri](https://tauri.app/) shell (`src-tauri/`, `build_setup.py --tauri`, see `docs/TAURI_*.md`). The classic build: [FlaskWebGUI](https://github.com/ClimenteA/flaskwebgui), a Chromium-based browser in app mode |
| Packaging | PyInstaller (`packaging/MellowDLP.spec`: one file and one folder), Inno Setup (`packaging/installer.iss`), appimagetool |

`main.py` starts the app, the backend is in `mellow/` (`server.py` is the routes only), the frontend source in `gui/`. [CLAUDE.md](../CLAUDE.md) is the detailed developer guide: architecture, events, and the rules the code keeps.

**Tests and lint**
```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests/ -m "not e2e and not slow and not browser"
ruff check .
npm ci
npm test            # frontend unit tests (node:test)
npm run lint        # ESLint
```

Tests never touch your real config, database or queue: every test runs in a temp folder.

- `python -m pytest tests/browser -m browser` clicks through the main flows (download, playlist, search, cancel, vault) in Chromium, downloading from a local test site. Needs the frontend built, ffmpeg, and `python -m playwright install chromium`.
- A test that needs a module from `requirements.txt` that your Python lacks (`mutagen`, `yt-dlp-ejs`) is skipped and says which (`@pytest.mark.needs_module`); install `requirements.txt` to run them.
- Windows: the tests read every file and every program's output as UTF-8 (`encoding="utf-8"`, and `PYTHONIOENCODING=utf-8` for the Pythons they start), so they pass on any system code page (cp932 included). A new test that reads text does the same.
- The `e2e` and `slow` markers download from real sites; run them by hand.
- `python scripts/canary.py` checks extraction against live sites; CI runs it weekly on the yt-dlp pre-release.

CI runs the Python, JavaScript and browser tests on every pull request; pull requests that touch packaging also build the Windows and Linux apps, smoke-test them, install GET FFMPEG for real, and update an old copy to the new build.

---

## A big library

Most testing happens with a handful of files. To see how MellowDLP copes with a big library, make one
(made-up: files of a few bytes with real extensions, nothing is downloaded) and time the routes the
pages ask for:

```bash
python scripts/make_big_library.py /tmp/big     # 20,000 files in 300 folders, 50,000 history rows, 2,000 sync reports
python scripts/route_bench.py /tmp/big          # server-side time of each route (first call, median of 5)
HOME=/tmp/big python main.py                    # the app on it (Windows: set USERPROFILE=C:\big)
```

`make_big_library.py <home>` treats `<home>` as a user's home: the download folder, the config and the
database go there, and it refuses a folder that already holds a library. `--files`, `--folders`,
`--big-folder`, `--history` and `--reports` change the sizes; the same arguments always make the same
library. `route_bench.py` runs the routes in its own process against that home (the stats cache emptied
before each `/api/stats`), and times a real start up to the first `/api/stats` answer.
`tests/test_big_library.py` pins what it found slow by the number of queries or calls.

---

## Screenshots

The README's pictures come from `scripts/screenshots.py`: it runs the app on made-up demo data
(invented titles and generated cover art; nothing is downloaded), plays a playlist download through
to Mellow's celebration, and saves `assets/screenshots/*.png`, `celebration.gif` and `social-preview.png`
(upload that one under the repository's Settings → Social preview).

```bash
python build_setup.py --frontend-only
python scripts/screenshots.py      # needs Pillow, ffmpeg and Playwright's Chromium
```

---

## Releasing

1. Raise `APP_VERSION` in `mellow/version.py` (and the fallback `AppVersion` in `packaging/installer.iss`).
2. Add a `## X.Y.Z` section at the top of [CHANGELOG.md](../CHANGELOG.md), as `- **Title**: what it does` lines. CI fails without it; the app shows it after updating, and the GitHub release starts with it.
3. Merge the pull request. GitHub Actions runs the full test suite on the merged commit (`.github/workflows/validate.yml`, the same one CI runs), and only when it passes builds the Windows installer, portable exe, Linux binary and AppImage, smoke-tests them, and publishes `vX.Y.Z` with `SHA256SUMS.txt` and a build provenance for each file. Installed copies offer the update within hours.

Pushing a tag `vX.Y.Z` does the same by hand, but only for a commit that is already on `main`, whose `APP_VERSION` matches the tag, and that has no release yet; a `-suffix` tag makes a pre-release. A manual run of the Release workflow never publishes. A version is published only if it is above every stable release, checked when the run starts and again right before publishing (a newer release may come out while a run is testing and building). The rules are in `scripts/release_gate.py`, with their tests in `tests/test_release_gate.py`.

If a release run fails:
- **Tests or a build failed** (nothing was published): fix it in a pull request that also raises the patch version; merging publishes that version.
- **A runner or network problem before the publish job**: use *Re-run failed jobs* on the same run. It tests, builds and publishes the same commit with every check.
- **The publish job failed**: first look at the repository's Releases (drafts included) and tags.
  - No release for the version: *Re-run failed jobs*. The publish step checks again that the tag is absent or on the tested commit, that no release has the tag and that no newer stable release appeared.
  - A draft release for the version: the re-run refuses until a maintainer has looked at the draft and deleted it.
  - A published release: it is out. Don't re-run; if it is incomplete or broken, publish a higher version.
- **A newer version was published while the run was going**: the run refuses to publish the older one. That is intended; nothing to recover.
- **A run was cancelled while it waited**: GitHub keeps one waiting run per queue, so a third publishing run cancels the one waiting. Re-run it; every check runs again.
- **The release is out but broken**: publish a higher version with the fix. Installed copies never move to a lower version, so don't delete or replace a published release or its tag.
