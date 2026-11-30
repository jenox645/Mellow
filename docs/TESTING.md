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

### Killed mid-conversion (#158)
The real app was killed (SIGKILL, as a power cut) right after queueing, mid-download and mid-conversion of an mp3, then restarted and resumed. Killed mid-conversion, it ended with three files:
- a cut-short `long.mp3`: ffmpeg wrote the final name from its start
- the real file saved as `long [long].mp3`: the same-title guard took the job's own leftovers for another video's
- the leftover `long.mp4`

Now the conversion writes `.temp.` and renames it when ffmpeg ends, and a resumed job knows the files it made before the app stopped. The result is one whole `long.mp3`.

### Switching themes and pages mid-download
`tests/browser/test_switch_stress.py`: about 50 page switches and 8 theme switches (Tactical, Archive, Classic) during a playlist download. It lost and doubled nothing: one victory, 3 done, 0 pending, no console error, in 10 of 10 runs. Nothing to fix; the test stays.

## The tests that stay
Each marker below is described in `pyproject.toml`.

| File | Marker | What |
|---|---|---|
| `tests/browser/test_cancel.py` (#149) | `browser` | CANCEL a clip, chapters, a merge, a conversion; 5 clips at once; 50 quick cancels |
| `tests/browser/test_analyze.py` (#154) | `browser` | late answers for an edited link, STOP (Classic and Tactical) |
| `tests/test_garbage_in.py` (#155) | — | every route fuzzed; wrong-typed settings; history deletes |
| `tests/browser/test_faults.py` (#156) | `browser` | folder deleted, dropped connections, read-only and full drives (the last two need root to mount, and skip otherwise) |
| `tests/browser/test_switch_stress.py` | `browser` | theme and page switching during a download |
| `tests/browser/test_crash_recovery.py` | `browser` | the app SIGKILLed mid-sync, and mid-download and mid-conversion of an mp3 (#158), restarted and resumed |

## Left to do
- **PAUSE during an ffmpeg cut:** it builds on #149's ffmpeg handling, so it waits for #149 to be merged.
- **Cancel during analyze:** the page lets go (#154), but the server's yt-dlp extraction runs on to its end.
- **SIGKILL at more points:** mid-sync, mid-download and mid-conversion are covered. Still to try: mid-merge (video), while the queue file is written, and while the history database is written.
- **The 1,000-item playlist and the 2-hour soak.**
- **A removable drive unplugged during a sync:** yt-dlp makes a missing folder at each item, so the next items could land on the system drive (#131).
- **Security:** `POST /api/vault/open-file` opens any path with its default app, executables included. It's for the security audit (#130) to decide.
- **The rest of the flows:** vault move, retag, mirror; backup and restore; API keys and `/api/v1`; the yt-dlp update; GET FFMPEG; the app update from a local feed. Each has its own tests already. None has been bullied yet.
