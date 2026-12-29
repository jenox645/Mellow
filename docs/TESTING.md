# Bullying the app: the end-to-end report (#147)

The owner found the clip trimmer, the chapter picker and CANCEL broken in real use, and no test had caught it. This is what was then driven like a user, what broke, what's fixed and what's left. How to run the suites is in [CONTRIBUTING.md](CONTRIBUTING.md).

## Where it ran
- Linux (Ubuntu 24.04 container), Python 3.12, Chromium (Playwright), the distribution's ffmpeg 6.1.1.
- Real yt-dlp and ffmpeg in every test below. The media comes from `media_site` (`tests/browser/conftest.py`): clips made by ffmpeg at the start of the run, served fast, slowly, or with dropped connections.
- **Not reached from here:**
  - **Windows itself:** CI's `test (windows-latest)` runs the unit suite only.
  - **Fedora's `ffmpeg-free` and RPM Fusion's ffmpeg:** their package hosts are refused.
  - **Live YouTube:** refused by the sandbox's proxy.

  `scripts/canary.py` covers live sites weekly in CI.

## What broke, and where it's fixed

### Clips, chapters and CANCEL
**#149:**
- CANCEL didn't reach the ffmpeg that cuts a clip or chapters, merges or converts. It now does: 25.5 s → 0.09 s, and the half-written file is removed.
- A clip showed a KB count and then froze. It now shows its time, "0:12 / 0:30".
- CANCEL on a job that hadn't sent progress yet stopped every running job.
- A cancelled queued or LATER job sent no terminal event.
- A cancelled single download left `.part` files behind. This was found by 50 quick cancels.

**#150:**
- The Feed promised 1080P for a 720p video.
- A clip was re-encoded with whatever encoder there was: webm's VP9 took 31 s per 5 s of 1080p, and Fedora's `ffmpeg-free` gave MPEG-4 Part 2. Only libx264 re-encodes at the cuts now.
- Audio clips were encoded twice.

**#151:** `nan`, `-5`, `1:-5`, `1e9` and full-width digits passed as clip times. A clip starting after the video's end saved an empty 262-byte file as "complete".

### Analyze (#154)
- An analysis still running when the link was edited landed afterwards. The Feed then showed video A while DOWNLOAD sent link B, with A's file name and chapters.
- ENTER did nothing until the old analysis ended, and nothing could stop a slow one. The "still analyzing" hint now has STOP.

### Garbage in (#155)
**Fuzzing:** every route got bodies that aren't objects, and every field it reads got null, numbers, booleans, 5,000 characters, `../../etc/passwd`, NUL, lists and objects. About 330 requests crashed into Flask's HTML 500 page, which the UI showed as "INTERNAL SERVER ERROR". Every `/api/` failure is now JSON `{error}`, and unexpected ones are logged with their traceback.

**Saved settings:** a setting saved as the wrong type, such as `vault_playlists` as a list, broke the Vault and Stats on every load until the file was fixed by hand. It now loads as the default, and `/api/config` refuses wrong types.

**`DELETE /api/history`** deleted everything for `"all": "no"` and for 0 or negative days.

### Faults mid-download (#156)
- **Folder deleted or drive unplugged** while the file was written: "Unable to rename file: [Errno 2]", unexplained.
- **Read-only drive:** "[Errno 30] Read-only file system", unexplained. Examples are a locked SD card, or a Windows drive Linux mounted read-only after Fast Startup.
- **More dropped connections than retries:** unexplained, with a raw `\r` in the message.

All three are now explained, with a title and a hint. A full drive already was. One dropped connection is retried to a whole file.

### A connection gone for a few seconds, on a video in pieces
Many sites send a video in pieces (HLS, DASH). With the connection away for 6 seconds, a 40-second video ended as "complete" with a 6 or 14 s file, or as "[Errno 2] No such file or directory". yt-dlp leaves out a piece it didn't get, and its retries were over within milliseconds. In a sync, the short file also counted as done for good.

Each retry now waits first (2, 4, 8… seconds, 30 at most; CANCEL ends the wait), and a piece that never comes fails the download, explained. RETRY goes on from the pieces already there.

Files saved short before that stay in their folder, and its archive has them as done. The Vault's CHECK LENGTHS (`mellow/short_files.py`) compares each file with the length the history has and names the short ones; FETCH AGAIN saves a whole copy next to them. Whole files, clips, SponsorBlock cuts and unknown lengths aren't named. One limit: MellowDLP up to 2.17.0 noted the whole video's length for a clip, so an old clip can be named when it is the folder's only file of a video its archive has.

### A connection gone between two items of a playlist
The waiting above only helped a file being downloaded. With the connection away for 6 seconds while a sync asked for its next item, 8 of 12 episodes failed in under two seconds, and the sync counted as done until the next day. A run now waits while it reads its links too (`downloader._wait_out_drops`). If the playlist's own link doesn't answer after that, the run and its job stop as failed, so auto-sync tries again after an hour. One address that is dead doesn't stop the other items, and is waited for once.

### The connection gone during GET FFMPEG
Any drop, however short, ended GET FFMPEG at once and threw away what it had; at the checksum list the message was Python's own ("Remote end closed connection without response"), and nothing could stop the 65-200 MB download. `fetch.py` now waits a lost connection out (3 retries, about 14 seconds) and goes on from the byte it had, for MellowDLP's own updates too. The status bar and Config say NO CONNECTION meanwhile, and Config's FFmpeg row has a CANCEL. A longer outage ends with a clear error whose GET FFMPEG button starts again from the beginning. The download is only unpacked once its checksum fits, and what a killed install left goes at the next start (`ffmpeg_install.tidy`).

### The connection gone during an update
yt-dlp's update failed at any drop, with Python's words for it ("IncompleteRead(1601964 bytes read…"), and could say nothing for two minutes on a silent line. MellowDLP's own waited since GET FFMPEG's fix, except at its first request, and its window stood still without a word. Both now wait like GET FFMPEG (`fetch.py`), and the update window says NO CONNECTION. After a longer outage or a kill the old version is still the one that starts, and the next try works. The half-downloaded update a kill left next to the app goes at the next start (`app_update.tidy`).

### Killed mid-conversion (#158)
The real app was killed (SIGKILL, as a power cut) right after queueing, mid-download and mid-conversion of an mp3, then restarted and resumed. Killed mid-conversion, it ended with three files:
- a cut-short `long.mp3`: ffmpeg wrote the final name from its start
- the real file saved as `long [long].mp3`: the same-title guard took the job's own leftovers for another video's
- the leftover `long.mp4`

Now the conversion writes `.temp.` and renames it when ffmpeg ends, and a resumed job knows the files it made before the app stopped. The result is one whole `long.mp3`.

### PAUSE and dropped connections during a clip (#166, #167, #168)
- **PAUSE didn't stop a clip being cut** (#166). PAUSE only blocked in yt-dlp's progress hook, which ffmpeg never calls: paused at 4.5 s of a 30 s clip, ffmpeg went on to 14.8 s under a page that said PAUSED. The processes yt-dlp waits for are now suspended while paused (SIGSTOP / `NtSuspendProcess`) and killed on CANCEL as before.
- **A dropped connection ended a clip there, as "complete"** (#167). ffmpeg took the early end of its input for the end of the video and exited 0: a 2.7 s file for a 0:05–0:35 clip. This is also what a long PAUSE can cause, since the server may close a suspended ffmpeg's connection. FFmpegFD's ffmpeg now gets `-reconnect` before each web input and goes on from where it got to.
- **When every reconnect fails,** after 120 s of retries, ffmpeg still exits 0 with the short clip (#168). Each clip or chapter file is now checked against the length asked (ffprobe). A short one is an error that says so (`clip_short`), and the short file is removed. It is checked only when the site says how long the video is.

### Restore, API, MOVE, RETRY, RE-TAG (#159–#164)
- **#159:** a damaged backup database was swapped in, and **the app then couldn't start**. On 120 randomly damaged copies, 6 broke the app before and 0 now.
- **#160:** `/api/v1/queue` gave a key with only `queue:read` the local path of a folder synced from several playlists.
- **#161:** a sync queued into a folder during a cross-drive MOVE lost its files when the original was deleted. That's now refused (409).
- **#162:** a 1,000-item playlist from the real Feed. No bug: 68 s, no long task in the page, heap at most 40 MB.
- **#163:** RETRY on a failed sync of several playlists queued a "download" of the folder's local path. It now re-runs the sync.
- **#164:** RE-TAG during a sync of the same folder damaged the mp3 ffmpeg was writing (3 of 3 runs). It's now refused while the folder downloads.
- **#165** (#128): Node, Deno or Bun installed with nvm, Volta, fnm, their own installers or Homebrew wasn't found when the app was started from a desktop launcher.

### Killed mid-merge, and at random points (#170, #158)
- **Mid-merge** (#170): the app's ffmpeg is a wrapper that cuts the first merge's `.temp.mp4` in half and waits to be killed, so the kill lands there every time. Resumed: one whole video (both streams, 2 s), no `.temp.`, no stream parts, one history row. No bug.
- **Ten kills at random moments** while two playlists download (history rows, the queue file and DuckDB's WAL being written). Every start opened the app and its history. On `main` it fails 3 of 3: an item killed between its file and its history row is saved again as `Test Mix (1) [playlist-1].mp3`, and the first copy is left unrecorded. With #158 it passes 3 of 3, so the test went into #158.

### The 2-hour soak (#171, #169)
**The setup** (#171): the real app as its own process, its page open in Chromium. Each round downloads a video, an mp3, a playlist through the API, every third round a playlist through the Feed, two at once, and a slow download paused, resumed and cancelled. The page switches through all six pages twice a round.

**2 h 0 min: 1,063 rounds, 6,733 jobs.**
- Every job ended in exactly one terminal event.
- No page error, no `.part`, no ffmpeg outliving its round.
- **Flat:** threads (26), open files (9), JS heap (5.2 → 5.3 MB), event listeners (330).
- **DOM nodes** stop at 709 from round ~350: the completed list is capped.

**A leak found** (#169): every playlist or sync stayed in memory for as long as the app ran.
- yt-dlp caches each stream it prints to in an unbounded `functools.cache`, and with a `logger` that stream is the logger. Through it, the job stayed alive too.
- Fixed, the app grows 35 KB a round instead of 50 KB (about 5 KB a job). What's left is the download history DuckDB keeps cached.

### Switching themes and pages mid-download
`tests/browser/test_switch_stress.py`: about 50 page switches and 8 theme switches (Tactical, Archive, Classic) during a playlist download. It lost and doubled nothing: one victory, 3 done, 0 pending, no console error, in 10 of 10 runs. Nothing to fix; the test stays.

### MellowDLP updating itself (Linux binary, from a local feed)
- **A new version that doesn't start** (it needs a newer C library than the system has, say) left no working MellowDLP: the old file was already replaced, and nothing said so. The old one now stays next to it until the new one has started; otherwise it is put back, starts again and says which version didn't.
- Held up: a download cut off halfway or damaged (the app stays as it was, nothing is left behind, the next try works), a second click while one runs (409), a download started during the update (offered again after the restart).
- Not fixed: two clicks at the very same moment both get through the check. Only one update runs, but the page says "Update failed" while it goes on.
- Not tried: the Windows portable exe, whose helper is another one (PowerShell) and keeps no old version.

## The tests that stay
Each marker below is described in `pyproject.toml`.

| File | Marker | What |
|---|---|---|
| `tests/browser/test_cancel.py` (#149) | `browser` | CANCEL a clip, chapters, a merge, a conversion; 5 clips at once; 50 quick cancels |
| `tests/browser/test_analyze.py` (#154) | `browser` | late answers for an edited link, STOP (Classic and Tactical) |
| `tests/test_garbage_in.py` (#155) | — | every route fuzzed; wrong-typed settings; history deletes |
| `tests/browser/test_faults.py` (#156) | `browser` | folder deleted, dropped connections, read-only and full drives (the last two need root to mount, and skip otherwise) |
| `tests/browser/test_network_drop.py` | `browser` | the connection away for seconds, or for good, or one piece gone, on a video in pieces; CANCEL during the wait |
| `tests/test_update_drops.py`, `tests/browser/test_update_drops_ui.py` | unit, `browser` | MellowDLP's and yt-dlp's own updates with the connection away at each request; what a killed one leaves |
| `tests/test_fetch_drops.py`, `tests/browser/test_get_ffmpeg.py` | unit, `browser` | GET FFMPEG with the connection away for seconds or for good, closed or silent; a newer build published meanwhile; a full disk; CANCEL; a killed install |
| `tests/browser/test_drop_between_items.py` | `browser` | the connection away between two items of a sync, for seconds or for good; one dead address; CANCEL during the wait |
| `tests/browser/test_short_files_ui.py` | `browser` | a 14 s file recorded as done for a 40 s video: named, fetched again next to it, in every theme |
| `tests/browser/test_switch_stress.py` | `browser` | theme and page switching during a download |
| `tests/browser/test_crash_recovery.py` | `browser` | the app SIGKILLed mid-sync, mid-download, mid-conversion of an mp3 (#158) and mid-merge (#170), restarted and resumed |
| `tests/browser/test_crash_random.py` (#158) | `slow` | ten SIGKILLs at random moments (`MELLOW_CRASH_SEED` picks other moments) |
| `tests/browser/test_pause.py` (#166–#168) | `browser` | PAUSE and CANCEL-while-paused during a clip and chapters; a dropped connection mid-clip; a clip that comes out short |
| `tests/browser/test_leaks.py` (#169) | `browser` | a finished playlist leaves no logger (and job) alive |
| `tests/browser/test_big_playlist.py` (#162) | `slow` | a 1,000-item playlist from the Feed |
| `tests/test_app_update_stress.py` | | the app's own update: cut off, damaged, clicked twice, a new version that doesn't start |
| `tests/browser/test_soak.py` | `slow` | the 2-hour soak (`MELLOW_SOAK_SECS`, `MELLOW_SOAK_LOG`) |

## Left to do
- **Cancel during analyze:** the page lets go (#154), but the server's yt-dlp extraction runs on to its end.
- **ffmpeg builds other than the distribution's:** GET FFMPEG's static build, an LGPL build without libx264 (close to Fedora's `ffmpeg-free`) and RPM Fusion's. Downloading and running them was refused here, so this needs the owner's machine or CI.
- **Security:** `POST /api/vault/open-file` opens any path with its default app, executables included, and `DELETE /api/vault/file` deletes any media file by path. Both are for the security audit (#130) to decide.
- **GET FFMPEG and the app update from a local feed** under stress: their double-clicks are refused (409), and nothing more has been tried. The yt-dlp update has: a second one used to break every site not used yet until the restart (`tests/test_ytdlp_update_running.py`).
