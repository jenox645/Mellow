# Changelog

What changed in each MellowDLP release, newest first. The app shows these
notes after it updates (and under Config → WHAT'S NEW), and each GitHub
release starts with its section.

Each release is a `## X.Y.Z` heading followed by `- **Title**: what it does`
lines. A pull request that raises `APP_VERSION` adds its section here: CI
fails without one.

## 2.18.0
- **MellowDLP in French**: the whole app, both looks, the guide, the tray, notifications and dialogs. It follows your system's language; Config → APPEARANCE picks another.
- **Synced lyrics and playlist files**: ≡ LYRICS saves `.lrc` lyrics next to your songs, SAVE AS PLAYLIST turns a Vault folder into an `.m3u8` for any player, and Config picks which SponsorBlock parts are cut.
- **A lost connection no longer spoils a download**: a drop of a few seconds is waited out by downloads, syncs, GET FFMPEG and yt-dlp's update. CHECK LENGTHS in a Vault folder finds videos an earlier drop left short.
- **Daily sync that really runs every day**: it copes with sleep, restarts, outages, a full disk and clock changes, and stops when its drive is unplugged instead of filling another disk.
- **Failed items have a name and a RETRY**: a playlist or sync says which item failed and why, on every site, and RETRY gets that one with the same options.
- **A reopened window remembers**: what finished, what failed and a running sync's list are still there after a reload or when the window comes back, and a paused download says so everywhere.
- **The right videos, every time**: the items you ticked are the ones downloaded even if the playlist changed meanwhile, links that end alike are different videos, and a podcast gets all its episodes.
- **No download touches another's file**: two videos with the same title both stay, and deleting a song leaves the video of the same name its subtitles and picture.
- **Subfolders count**: an open Vault folder shows its subfolders' files, and syncs, mirrors and lyrics know them.
- **More kinds of files**: .weba, .m4r, .mpg, .ogv and others are saved, tagged and listed in the Vault, and a folder of OGG, M4B or AIFF files no longer syncs as MP3.
- **Faster exact clips**: they are cut about 2.5 times faster, and a long sync or a hidden window asks less of your computer.
- **Linux**: Mellow's own title bar, a working FFmpeg is no longer reported as missing, and an update that can't start gives you the version before it back.
- **Closing MellowDLP keeps your player open**: a video you are watching goes on. Updating yt-dlp no longer breaks downloads until the restart either.

## 2.17.0
- **Downloads finish sooner**: DOWNLOAD starts from what ANALYZE already read instead of reading the link a second time, and a video gets its picture, sound, subtitles, title and chapters in one pass instead of being written to disk again for each step.
- **Big syncs stay smooth**: progress now reaches the window a few times a second and is drawn in batches, so a sync of a thousand videos no longer keeps the app half busy, and it uses less processor.
- **A running sync takes the centre of Tactical**: with nothing analyzed, the Feed shows what is being synced, the current item and its thumbnail, a progress bar and the count of new, already there and failed. Each quality and bitrate stop is also much easier to click.
- **An FFmpeg that won't start is no longer counted as installed**: Config says why, offers GET FFMPEG, and a working copy elsewhere on the computer is used instead.
- **An unplugged drive's folder stays on the Vault**: its card says NOT FOUND, and auto-sync and SYNC ALL wait for the drive instead of downloading into wherever its path now leads.
- **Long names and deep folders no longer fail a download**: a very long title or id is cut to what the system can save.

## 2.16.1
- **The native app updates itself**: MellowDLP's native app (Windows installer and AppImage) now checks for a new version, downloads it, verifies it was signed by MellowDLP and installs it by itself, then restarts. Install this version by hand once (`MellowDLP-2.16.1-windows-app-setup.exe` or the AppImage); every later one arrives from inside the app. Copies installed as a `.deb` or `.rpm` are updated through the package manager and still point to the release page.

## 2.16.0
- **MellowDLP is now a native app (Tauri)**: a real window of its own instead of a browser window, installable on Windows (`MellowDLP-2.16.0-windows-app-setup.exe`) and Linux (AppImage, `.deb` and `.rpm` for Fedora). It lives in the tray, keeps downloading and syncing every day with the window closed, uses the desktop's own file and folder dialogs, takes dropped links and files, has a shortcut that downloads the link on your clipboard, opens `mellowdlp://` links, and uses far less memory than a browser window. The normal installer and portable builds are still published, and update themselves as before; the native app is updated by hand for now.
- **Your theme's own start screen**: the app's window shows a plain background while it starts, then the theme's own start screen plays once (in Tactical, a calm three-second boot sequence: the console powers on, Mellow's operator file prints in slowly, the gauge and ring draw themselves, and the start-up checks tick through before the app opens).
- **Mellow's face on everything**: the tray, the title bar and the taskbar use Mellow's sheep badge.
## 2.15.1
- **A new start screen for Tactical**: the console powers on, Mellow's operator file prints in, and its lines tick through the real start-up (backend, ffmpeg, yt-dlp, JavaScript runtime, library). Every theme's start screen now ends after its minimum time instead of restarting when the app redraws.
- **Thumbnails show up faster**: the Vault keeps small cached copies of covers and frames, and ffmpeg makes the missing ones in the background (what's on screen first) instead of making the page wait.
- **Clips and chapters tell the truth**: a clip that comes out shorter than asked (a connection dropped while ffmpeg was cutting) is an error, not a "complete"; nonsense start and end times are refused, and a clip that starts after the video's end is an error.
- **STOP on a slow analysis** also stops the work behind it: yt-dlp kept reading the link after the page gave up.
- **Less memory over time**: each playlist or sync no longer stays in memory for as long as the app runs.
- **Safer folder moves**: nothing can be queued into a Vault folder while it is being moved (files were lost).
- **A killed app finishes cleanly**: kill MellowDLP during a conversion or merge and the resumed download ends as one whole file.
- **JavaScript runtimes from version managers**: Node, Deno or Bun installed with nvm, Volta, fnm, their own installers or Homebrew are found when MellowDLP starts from the desktop, so YouTube works.

## 2.15.0
- **A new look to pick: Tactical, and Classic Light**: Config → APPEARANCE has new looks. Classic stays the default, and its card has a DARK / LIGHT switch (LIGHT is Classic Light). Tactical is a dark operator console of its own, not a recolour: its own Feed ("Intake"), Vault ("Storage"), Queue, Analytics, Signal API and Config pages, a telemetry strip along the bottom and its own finish screen.
- **A calmer bottom bar**: when nothing downloads, the status bar is one quiet line: the link, a few system marks, free disk space and the folder downloads go to (click it to open it). While downloading it becomes a live strip with item n of N, the percentage, the speed as a moving trace, the time left and a progress line along the bottom edge. The folder shown follows where each download really goes, and updates at once when you pick another in Config.
- **CANCEL really stops, even a clip**: CANCEL and PAUSE now stop ffmpeg while it cuts a clip or chapters, merges or converts, also when ffmpeg comes from Chocolatey or Scoop on Windows (it kept running there). A clip shows live progress instead of freezing.
- **Clips tell the truth**: a clip is only re-encoded at its cuts when that's possible, and the Feed says the quality a video really gets.
- **A faster start, and big folders**: yt-dlp loads in the background (about 0.4 s sooner), the Vault opens a folder of thousands of files in a fraction of the time (a 2,000-file folder: 253 ms down to 12 ms on Windows) and draws long lists a step at a time, so the window never freezes. The stats page keeps its numbers until something changes.
- **Better on Linux**: file and folder pickers are your desktop's own (GNOME's or KDE's) instead of a tiny window, and audio files show the cover art inside them (FLAC, Opus, MP3, M4A…), kept in a cache even when the folder is read-only.
- **Vault**: a folder saved as MIRROR opens its sync options on MIRROR (other syncs say they only added files); RE-TAG waits for a sync of its folder instead of damaging the song being written; folders with odd file names and read-only files behave; a media player that fails to start is reported instead of a false "Playing".
- **Sturdier**: a damaged backup database is refused (the app couldn't start with it); RETRY on a failed sync re-runs the sync; a late answer for an edited link is dropped and STOP works on a slow analysis; a vanished folder, a read-only drive or a dropped connection in the middle of a download is explained; nonsense sent to the app gets an error instead of breaking a page; a download whose end the window missed no longer stays on "downloading".
- **A smoother finish screen**: the celebration after a playlist runs at the full frame rate.

## 2.14.2
- **Name the file before you download it**: after ANALYZE, the video's title on its card is the file name. Click it and type to change it; Esc or ↺ puts the original back. The GUIDE shows where.
- **A stopped sync keeps what it finished**: cancel a playlist sync halfway (or have the computer shut down) and the songs it already saved stay in your history and stats. The next sync downloads only what's missing, nothing twice.
- **Safer backup restore**: a damaged or wrong backup file is refused before anything is replaced. Each restore keeps a dated copy of what it replaced (the last three), and a backup from an older version works straight away.
- **The saved queue survives a crash**: the list of unfinished downloads offered at the next start is written whole or not at all, so a crash or a full disk can't lose it.
- **One yt-dlp update at a time**: clicking UPDATE twice no longer starts two updates that fight over the same file.
- **Signal's custom SQL runs one query**: a query is a single SELECT, and anything after a `;` is refused instead of run.
- **Only MellowDLP's own page can change it**: a web page from another program on your computer (another port) is turned away.
- **A newer database engine**: the stats database now uses DuckDB 2.0. It writes the same file format as before, so going back to an older MellowDLP still works.

## 2.14.1
- **Small text you can read**: the little notes under each setting, the file details in the Vault and other small labels were still tiny. They're bigger everywhere, and the explanations and file details are bold.
- **Start a selection anywhere around your files**: in an open folder, dragging from the empty space next to the toolbar (RANDOMIZE, PLAY ALL, SELECT) or below the last file now draws a selection rectangle too, not only dragging over the files themselves.

## 2.14.0
- **YouTube works with Node.js**: YouTube hides its video links behind a small puzzle that needs a JavaScript runtime to solve. yt-dlp only looked for Deno, so with Node.js (or Bun, or QuickJS) installed it had none, and YouTube offered fewer formats or none at all. MellowDLP now uses whichever one is installed. Config → JavaScript Runtime says which one it found; without one, GET NODE.JS opens its download page.
- **A list view in the Vault**: ☰ LIST, next to SM / MD / LG in an open folder, shows one line per file (name, type, size, date), so a big folder fits on a screen. SM cards are smaller too.
- **Select files like in a file explorer**: drag a rectangle over files, Ctrl+click to add one, Shift+click for a range, Ctrl+A for all, Esc to let go. ▶ PLAY plays them together; DELETE (or the Delete key) removes them, and now always asks first.
- **▶ PLAY ALL**: plays every file shown in a folder, in the order shown (search and sort apply), even a folder of hundreds of songs.
- **RANDOMIZE takes a number**: type how many files to pick instead of clicking + up to it.
- **Sync options stay with the folder**: format and options picked in a folder's SYNC OPTIONS were lost if you closed the dialog without syncing, and the next sync used the ones the playlist was first downloaded with. They're now saved as you pick them, for SYNC NOW, SYNC ALL and auto-sync alike.
- **Easier to read**: the small grey-blue labels and notes were too faint on the dark background. They're brighter now, in the same colours.
- **GitHub in the app**: Config → MellowDLP Version has a GITHUB button that opens the project page.

## 2.13.0
- **Only your MellowDLP window can use MellowDLP**: the app now signs in the window it opens, and anything else on your computer that talks to it (another program, a web page in your browser) is turned away. You don't have to do anything: opening MellowDLP signs you in. Starting it a second time brings up the running copy, as before.
- **API keys for your scripts**: a program that added downloads through MellowDLP needs a key now. Make one in Config → API ACCESS, tick only what it may do (add downloads, read the queue, follow progress) and revoke it any time. A fixed port in the same panel lets your script always find the app. The new `/api/v1` and how to move an old script over are in docs/API.md.
- **The speed limit holds**: Rate Limit in Config was applied to each connection, so a video downloaded in several pieces at once, or two downloads side by side, used several times the limit you set. It is now one limit for all downloads together.
- **Two videos with the same title keep both**: a second video called like one already in the folder (an "Intro", a live version) overwrote it or was skipped, and the lost one never came back. It is now saved next to it with its id in the name.
- **Titles that look like download leftovers stay**: a song called e.g. "Ferrari.f40" was taken for a half-finished download, hidden in the vault and deleted a week later. It's a song again, and files the download history knows are never cleared as leftovers.
- **Purging the history keeps your library**: PURGE HISTORY in Config also forgot every folder linked to a playlist and its sync settings. It now clears the download history only.
- **No downloading twice**: downloading something already in the folder fetched and converted it again (audio) and added a second history entry. It is now found already there.
- **Auto-sync backs off a failing folder**: a folder whose sync kept failing was retried every hour, forever, and a cancelled sync started again at the next check. Failures now wait longer each time (up to a day), a cancel waits for the folder's next turn, and the folder card says how many syncs failed and when it will try again.
- **A faster Vault**: big folders open and count quicker, most of all on Windows.

## 2.12.0
- **Pick what to download**: an analyzed playlist lists its items with checkboxes: untick the ones you don't want, or use ALL / NONE / INVERT. The list shows how many are ticked and how long they last together.
- **Several search results at once**: tick results in a YouTube search and LIST them: they become one list you download together, with the format and options you choose.
- **✕ really skips**: removing a pending item from a download that had already started only hid it; it was downloaded anyway. ✕ now leaves it out (one already downloading finishes). In a vault sync it skips the item this time; the next sync tries again.
- **Move a folder**: picked the wrong folder for a playlist? ⇄ MOVE in the folder (or Move to… in a folder card's ⋯ menu) puts it somewhere else, with its linked playlists, sync settings, name, budget, history and archive file, so nothing downloads again.
- **The open folder shows a sync's new files**: a folder open in the vault stayed "no media here" after a sync filled it, until REFRESH.
- **Sync banner fix**: the "sync in progress" notice in the Feed had taken the look of 2.11.0's new sync banner.

## 2.11.0
- **See what a sync is doing**: a vault sync used to list its playlist's every song as QUEUED, the ones already in the folder too. It now reads the playlist first and the Queue says what it found: "✓ playlist read · 65 · ✓ 63 already in folder · ↓ 2 to download". PENDING lists only the songs it will download; a new IN FOLDER tab lists the rest. This works for SYNC NOW, SYNC ALL and the periodic auto-sync alike.
- **Every sync says how it went**: when a sync ends, a toast says "2 new · 63 already in the folder" or "up to date, nothing new", so you can tell the periodic sync is doing its job. Only a sync that brought something new plays the sound and shows a desktop notification.
- **The celebration counts the right songs**: a SYNC NOW started from the vault was celebrated with the whole playlist's count, even when nothing new came in. It now counts the songs that were actually downloaded.

## 2.10.1
- **Syncs are celebrated too**: Mellow's celebration only came after a playlist downloaded from the Feed. A vault sync (SYNC NOW, SYNC ALL, auto-sync) that brought new songs now ends with it as well, with the folder's name and how many came in; an up-to-date sync stays quiet. Config → Sync Completion Animation turns it off.
- **Folder covers line up**: in the Vault, a folder linked to a playlist showed a smaller cover than the others (its extra line squeezed it). Every cover now has the same shape.

## 2.10.0
- **Synced music plays as one album**: songs saved as audio from a playlist now carry the playlist's name as their album and their place in it as the track number, so a music app or your phone groups the folder as one album, in playlist order. Artists lose YouTube's " - Topic" and "VEVO" (e.g. "RickAstleyVEVO" becomes "Rick Astley"). A song with a real album of its own (YouTube Music) keeps it. The Album Tags option (on by default) turns it off.
- **♪ RE-TAG**: a vault folder with songs has a RE-TAG button that gives the songs already there the same tags, numbered in the linked playlist's current order, so a reordered playlist is renumbered too. Only the tags change: the files, their names and the sound stay as they are.
- **Open in Explorer shows the song, in front**: in a folder whose path has a space, Explorer opened Documents instead of the song's folder, and its window came up behind MellowDLP. It now opens on the song, selected, in front of MellowDLP.
- **Card menus stay in the window**: the ⋯ menu of a vault card in the last column or row opened past the window's edge, showing only its icons.

## 2.9.0
- **A video copied from a Mix or playlist is downloaded alone**: a link copied while a YouTube Mix or playlist plays ("watch?v=…&list=…") used to load the whole list, some 50 songs for a Mix. MellowDLP now takes just that video, and THE WHOLE MIX (or PLAYLIST) next to it reads the list instead.
- **Long titles no longer fail downloads**: a title too long for a file name (a TikTok or Instagram caption, a long Japanese title, a deep folder on Windows) is cut short to fit, instead of failing with "File name too long" or "No such file or directory".
- **The computer stays awake while downloading**: a laptop no longer goes to sleep in the middle of a playlist, and a ⏾ LATER download can start at night. The screen can still turn off, and closing the lid still sleeps. Config → App Behavior → Keep the Computer Awake turns it off.
- **"This video is not available" explained**: YouTube's catch-all refusal now says what usually lifts it (a signed-in browser's cookies, in Config → Authentication), with an OPEN CONFIG button, instead of the raw error.
- **Web pages can't reach into MellowDLP**: a site you visit could point an image tag at MellowDLP's local server and show your own pictures inside its page, or make it run ffmpeg on a video. The server now refuses anything a browser marks as coming from another site, and no other page may embed or frame it.
- **Releases you can check**: every file of a release now has a signed build provenance, so `gh attestation verify <file> --repo jenox645/Mellow` proves it was built by this repository's public workflow, not uploaded by hand. The README's new Safety and privacy section says what MellowDLP connects to (no telemetry) and how updates are checked.
- **Cancelled downloads don't lower the success rate**: Analytics leaves the ones you cancelled out of it.
- **What's new reads properly**: one 2.8.0 note showed as "— , once nothing is downloading".

## 2.8.0
- **Starts faster**: the installed app is now a folder of files instead of one exe that unpacked itself (and was scanned by the antivirus) at every launch. It starts about 2.5× faster, more on a laptop with Windows Defender. The portable exe stays a single file.
- **Big vault folders open about 4× faster**: only the thumbnails on screen load (the rest as you scroll), each one once, and cards off screen cost nothing until you scroll to them.
- **GET FFMPEG keeps your ffmpeg if an update can't finish**: the one already installed is set aside and put back, instead of being deleted first.
- **Unfinished parts are cleaned up**: a part of a video that no sync could finish for a week (the video left the playlist or stays private) is deleted, so it doesn't take space unseen.
- **YouTube Mixes aren't called private**: "This playlist type is unviewable" no longer suggests setting up cookies, which can't open a Mix.
- **Closing the tab quits MellowDLP**: when it runs in a browser tab (no Chrome or Edge on Linux), once nothing is downloading.
- **The GUIDE tidies up**: it closes the panels it opened, and fast key presses no longer close OPTIONS on it.

## 2.7.0
- **A deeper GUIDE**: more steps on every page (the archive file, add-only vs mirror, budgets, randomize, presets, file names, cookies…), a tip on almost every step, and made-up examples of what a part looks like before it shows up.
- **Private playlists explained**: a playlist that "does not exist" is usually private. MellowDLP now says so and how to fix it (your browser's sign-in, in Config → Authentication), with an OPEN CONFIG button on the Feed.
- **Clearer cookie errors**: when Chrome, Edge or Brave won't share their cookies, the message says what to use instead (Firefox, or a cookies.txt), without repeating yt-dlp's raw error.
- **No more silent videos in the vault**: when a playlist item failed halfway, the video part yt-dlp had already downloaded ("Title.f399.mp4", no sound) showed up as a finished video and was marked as downloaded. It's now ignored, and the next sync finishes that video properly.
- **Messages stay up long enough to read**: long explanations no longer vanish after 6 seconds.

## 2.6.0
- **GUIDE on every page**: click **? GUIDE** at the top (or press G) and MellowDLP walks you through the page you're on, one part at a time: it lights the part up, scrolls to it, opens collapsed panels, and says what it does. ← / → to step, Esc to stop.

## 2.5.1
- **Opens without Chrome or Edge**: on a Linux system with no Chromium-based browser, MellowDLP opens in your default browser instead of starting with no window.
- **GET FFMPEG and antivirus**: when an antivirus scan briefly locks the new ffmpeg on Windows, GET FFMPEG waits for it instead of failing with "Access is denied".

## 2.5.0
- **One-click updates for the portable exe**: the MellowDLP.exe you build with SETUP.bat ("App only") or keep anywhere updates itself too — UPDATE downloads the new exe, checks it, swaps it in when MellowDLP closes and reopens it. No installer, no release page.
- **Why not?**: when a copy can't update itself, the "new version" message says why.

## 2.4.0
- **GET FFMPEG**: no ffmpeg? MellowDLP downloads it for you (Windows and Linux), checks it against its published checksum and uses it right away — no PATH changes, no restart. Offered at launch, in the status bar, in Config → FFmpeg, and on every "ffmpeg missing" message.
- **What's new**: after an update, this list shows up once. Read it again any time from Config → WHAT'S NEW.

## 2.3.0
- **SAVE TO under the URL bar**: pick each download's folder right in the Feed. ↑/↓ step through the folders you used before, like a terminal prompt; typing narrows the list.
- **Updates show up by themselves**: MellowDLP looks for a new version at every launch and every few hours, and keeps an UPDATE button in the status bar until you take it.

## 2.2.0
- **Updates from the app itself**: UPDATE downloads the new version, checks it, installs it and reopens MellowDLP. Downloads that were running are offered again afterwards.

## 2.1.0
- **First self-updating release**: from this version on, new versions install from inside the app.

## 2.0.0
- **Search YouTube from the Feed**: type words instead of a link and pick a result.
- **Normalize Volume**: audio downloads at an even loudness (-14 LUFS).
- **Subtitles**: languages, auto captions and keeping the subtitle files.
- **yt-dlp updates in the installed app**: checked against yt-dlp's published checksums.
- **Chapter picker, download later, per-folder sync reports, retry with the original options** and a size estimate before downloading.
