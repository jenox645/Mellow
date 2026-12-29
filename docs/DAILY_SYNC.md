# How daily sync works

A vault folder linked to playlists can sync by itself: Config → **Auto-Sync Vault Folders** on, and
the folder's interval left on **Daily** (the default) or set in its sync options. This page says when that sync runs,
and what you see when real life gets in its way. The code is `mellow/scheduler.py`; the tests that
walk through every case below are `tests/test_daily_sync_life.py` (a fake clock) and
`tests/browser/test_daily_sync_real.py` (real downloads from a local site).

## When it runs

- **Daily is a time of day**, not "24 hours after the last sync": Config's **Daily Sync Time** (03:00
  unless you change it). A folder is due once that day's time has passed and it hasn't synced since.
- **Once a day.** A folder you synced by hand in the few hours before its time (6 hours) skips that
  day's run; one synced after it waits for tomorrow's.
- **MellowDLP has to be running** (the desktop app keeps running in the tray when its window is
  closed, and Config's **Start with …** setting starts it there when you log in). It never wakes a sleeping computer
  to sync. While anything is queued it keeps the computer from falling asleep on its own (Config →
  **Keep the Computer Awake**).
- **6h** and **weekly** folders are intervals from their last sync.

## What happens when…

| Situation | What MellowDLP does | What you see |
|---|---|---|
| **The computer was asleep or off at the sync time** | Syncs once, within two minutes of the wake (a minute to notice it, a minute for the network to come back), or five minutes after MellowDLP starts. Not twice: the next sync is tomorrow at the usual time. | The usual sync toast (`Sync Complete` / `Sync: Up To Date`); in the tray, "N new items in *folder*: synced in the background". |
| **MellowDLP closed or crashed during a sync** | The sync is saved with the queue. Started in the background (the tray app at login), it carries on by itself; with a window, MellowDLP asks whether to resume. If auto-sync queues the folder again first, your RESUME doesn't add a second sync. Files already finished are kept and not downloaded again; a half-downloaded file continues where it stopped. | The resume prompt, or the tray's "Downloads resumed". |
| **The network drops in the middle of a sync** | A short drop is waited out, during a download and between two (Config's 3 retries: about 14 seconds in all). If the playlist itself can't be reached after that, the sync stops there: what was saved stays, and it is tried again after an hour like "no network" below. An item that alone can't be reached is listed as failed and the rest goes on; it comes with the next sync. | Nothing for a short drop. A longer one: an error toast, **Network problem**, and **⚠ LAST SYNC FAILED · RETRY IN 1h** on the folder card. Failed items: the toast ends with "· 2 failed"; the folder's **sync report** lists each with a hint and a RETRY button. |
| **A file an older MellowDLP saved with a part missing** (a connection lost for seconds, up to 2.17.0) | The folder's archive has it as done, so no sync fetches it again. MellowDLP never replaces it by itself. | Open the folder, **⧗ CHECK LENGTHS**: it names the files shorter than their site said, and FETCH AGAIN saves a whole copy next to each. Delete the short one yourself. |
| **No network at all at the sync time** | Nothing is downloaded; the sync failed and is tried again after an hour, then 2, 4, 8… hours (never more than a day apart) until it works. | An error toast, **Network problem**; the folder card: **⚠ LAST SYNC FAILED · RETRY IN 1h**. |
| **The drive fills up** | The sync stops at the first file that can't be written: no other item of that playlist, and no other playlist of the folder, is started. What was saved before stays. It counts as failed and is tried again like a network failure (after an hour, then longer); SYNC NOW once you've made room. Nothing is downloaded twice. | An error toast: **The download drive is full** — free up some space, or choose another folder in Config → Storage. The card: **⚠ LAST SYNC FAILED · RETRY IN …**; the sync report says what was added before it stopped. |
| **The clock changes for daylight saving** | The sync time is local time: still once a day, on the day the clocks change too (a time that doesn't exist that day, like 02:30 when spring skips from 02:00 to 03:00, runs once an hour later; one that happens twice, in autumn, runs once). | Nothing special. |
| **You travel across time zones** | The sync follows the computer's clock: at 03:00 where you are now. Each sync is remembered as a moment (with its UTC offset), so flying west or east never skips a day; crossing the date line backwards can give you a day twice, and it syncs on both. | Nothing special. |
| **The clock was wrong, then corrected** | A sync made while the clock said 2031 doesn't make the folder wait until 2031: a last sync further ahead than any time zone explains counts as never synced, and the folder syncs at once. A retry delay worked out with the wrong time is not held either. | One sync soon after the clock is right. |
| **A playlist goes private or is deleted** | That playlist is reported; the folder's other playlists still sync. It is tried again at the next daily sync. A folder whose only playlist is gone fails and backs off (see "no network"). | The toast: "… · 1 of 2 links could not be downloaded"; the sync report names the playlist and why. |
| **Two folders are due at the same minute** | Both are queued at once and run one after the other (or side by side with more download slots in Config). | A toast for each. |
| **You turn auto-sync off while a sync waits in the queue** | The waiting auto-sync is taken out of the queue (also when you set that one folder to *off*). A sync already running finishes (CANCEL stops it); a sync you started yourself stays. A folder that was waiting to retry after a failure isn't retried. | The sync disappears from the Queue; the card keeps **⚠ LAST SYNC FAILED** without a retry time. |
| **The folder's drive is unplugged** | The folder waits: auto-sync and SYNC ALL leave it out until the drive is back, so nothing is downloaded into an empty mount point. | The card: **NOT FOUND**. |
| **The drive is unplugged (or the folder moved) while its sync runs or waits in the queue** | The sync stops there and isn't counted as done; the folder isn't made again, so nothing goes to the system drive. The next sync carries on from what is on the drive. | **The download folder disappeared**, in the Queue and the folder's sync report. |
| **You cancel an auto-sync** | It waits for its next turn (tomorrow), not an hour. | `Cancelled`. |

## Where to look

- **The folder's sync report** (open the folder in the Vault): what the last sync added, skipped and
  couldn't get: which item, why, and a RETRY. (A podcast's episode has no RETRY: its name and id are only in the
  feed, so the next sync gets it.)
- **The folder card**: when it last synced, and `⚠ LAST N SYNCS FAILED · RETRY IN …` while syncs fail.
- **The log** (`~/.mellow_dlp.log`): every auto-sync queued, every wait (a drive unplugged, a wake,
  a full drive) with the reason.
