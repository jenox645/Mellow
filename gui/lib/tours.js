// The GUIDE: a step-by-step tour of each page. A step points at an element
// marked data-tour="<target>"; the Tour component lights it up and explains
// it. `reveal` opens what the target sits in first: each {click, unless}
// clicks `click` when `unless` is collapsed (OPTIONS, ADVANCED). A step
// without a target explains an idea rather than a part of the page. A step
// whose part isn't on screen is shown in the middle, with `missing` saying
// when it appears.
//
// `example` shows a made-up sample inside the card:
//   {kind: 'rows', rows: [{text, sub, badge, tone}]}   a list, like the real one
//   {kind: 'file', name, lines: []}                     a text file's content
//   {kind: 'pairs', pairs: [[left, right]]}             what turns into what
// `onlyMissing: true` shows it only while the real part isn't on screen.
'use strict';

import { TOUR_CARD_GAP_PX, TOUR_CARD_MARGIN_PX } from './constants.js';

const OPTIONS = { click: 'feed-options-btn', unless: 'feed-options' };

export const TOURS = {
  feed: [
    {
      target: 'feed-url', title: 'Paste a link',
      text: 'A video, a whole playlist or a channel, from YouTube, SoundCloud, Bandcamp, Twitch, Vimeo or any of the '
        + '1000+ sites yt-dlp knows. ANALYZE reads it first and shows what you\'ll get. Type words instead of a link '
        + 'and it searches YouTube: click a result and it is analyzed, or tick several and LIST them to download '
        + 'together.',
      tip: 'Ctrl+V or dropping a link anywhere in the window does the same. Enter goes paste → analyze → download.',
      example: { kind: 'pairs', pairs: [
        ['youtube.com/watch?v=…', 'one video'],
        ['youtube.com/playlist?list=…', 'every video of the playlist'],
        ['youtube.com/@channel', 'the whole channel'],
        ['lofi hip hop', 'YouTube search results'],
      ] },
    },
    {
      target: 'feed-paste', title: 'PASTE',
      text: 'Puts whatever link you copied into the box. Copied a link before switching to MellowDLP? '
        + 'It offers to analyze it as soon as the window comes back to the front.',
      tip: 'That suggestion can be turned off: Config → Clipboard Watcher.',
    },
    {
      target: 'feed-import', title: 'Many links at once',
      text: 'IMPORT FILE reads a .txt with one link per line and queues them all as one download. It also reads a '
        + 'mellow_archive.txt from another computer, which turns back into the links of everything in that folder.',
      tip: 'Moving to a new PC? Import each folder\'s mellow_archive.txt and the same library downloads again.',
      example: { kind: 'file', name: 'links.txt', lines: [
        'https://youtu.be/dQw4w9WgXcQ',
        'https://soundcloud.com/artist/track',
        'https://youtube.com/playlist?list=PL…',
      ] },
    },
    {
      target: 'feed-save-to', title: 'SAVE TO',
      text: 'Where this download goes. Leave it empty for your default folder (Config → Download Path), type a path, '
        + 'or BROWSE for one. A folder that doesn\'t exist yet is created.',
      tip: '↑ / ↓ step through the folders you used before, like a terminal. Typing narrows the list to the matching ones.',
      example: { kind: 'rows', rows: [
        { text: 'D:/Music/Lofi', badge: '↑ 1' },
        { text: 'D:/Videos/Courses', badge: '↑ 2' },
        { text: 'C:/Users/you/Downloads/MellowDLP', badge: '↑ 3' },
      ] },
    },
    {
      target: 'feed-options', reveal: [OPTIONS], title: 'Format and quality',
      text: 'VIDEO or AUDIO ONLY. For video: the quality (BEST takes the highest the site has) and the container — '
        + 'MP4 plays everywhere, MKV holds anything, WebM is smaller. For audio: MP3 for any player, M4A/AAC/Opus are '
        + 'smaller at the same quality, FLAC/WAV are lossless.',
      tip: 'These choices stay when you paste the next link, and survive switching pages.',
    },
    {
      target: 'feed-presets', reveal: [OPTIONS], title: 'Presets',
      text: '+ SAVE CURRENT keeps every option you set (format, quality, extras) under a name. One click on it '
        + 'sets them all again. ✕ deletes one.',
      tip: 'Make one per habit: "Music" (MP3 320, cover art, normalized) and "Lectures" (720p, subtitles, SponsorBlock).',
      example: { kind: 'rows', rows: [
        { text: 'MUSIC', sub: 'MP3 · 320k · cover art · normalize volume' },
        { text: 'LECTURES', sub: 'MP4 · 720p · subtitles · SponsorBlock' },
      ] },
    },
    {
      target: 'feed-toggles', reveal: [OPTIONS], title: 'Extras',
      text: 'Embed Thumbnail puts the cover art into the file. Chapters and Metadata (title, artist, date) are written '
        + 'in too. Subtitles (video) embeds them. SponsorBlock cuts sponsor segments, intros and "like and subscribe" '
        + 'reminders out of YouTube videos. Normalize Volume (audio) evens out loudness from one track to the next.',
      tip: 'Hover a checkbox to see exactly what it does. Subtitle languages: Config → Subtitle Languages.',
    },
    {
      target: 'feed-advanced', reveal: [OPTIONS, { click: 'feed-advanced-toggle', unless: 'feed-advanced-body' }],
      title: 'Only part of a video',
      text: 'CLIP START / END keeps just that stretch. A video with chapters also shows a CHAPTERS list above: tick '
        + 'the ones you want and each becomes its own file. CUSTOM FORMAT STRING is a yt-dlp format for experts.',
      example: { kind: 'pairs', pairs: [
        ['CLIP 00:01:30 → 00:03:00', 'just those 90 seconds'],
        ['CHAPTERS: 2, 5', 'Mix - 02 Intro.mp3, Mix - 05 Outro.mp3'],
      ] },
    },
    {
      target: 'feed-info', title: 'Before you download',
      missing: 'Shows up after ANALYZE.',
      text: 'Title, length, the site and an estimated size, in red when it won\'t fit the drive. If you already '
        + 'downloaded this video, it says when, with OPEN and SHOW IN FOLDER.',
      tip: 'DOWNLOAD starts now. ⏾ LATER queues it for a set time, like the night (Config → "Later" Downloads Start At). '
        + '↺ RESCAN reads the link again.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: 'Lofi Girl — beats to relax/study to', sub: 'Lofi Girl · YouTube · 1:02:13' },
        { text: '≈ 84 MB', badge: '1080P', tone: 'cyan' },
        { text: '✓ ALREADY DOWNLOADED 3 DAYS AGO', badge: 'OPEN', tone: 'green' },
      ] },
    },
    {
      target: 'feed-file-name', title: 'Rename the file',
      missing: 'Shows up once a single video is analyzed.',
      text: 'The title is the file\'s name: click it and type to save the video under another name. The extension '
        + 'follows the format you pick; Esc or ↺ goes back to the name from Config\'s file name template.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: 'Never Gonna Give You Up (Live) ✎', sub: '.mp3 — the title, typed over', badge: 'CLICK TO RENAME', tone: 'cyan' },
      ] },
    },
    {
      target: 'feed-from-list', title: 'A video from a playlist or Mix',
      missing: 'Shows up when a link was copied while a playlist or YouTube Mix played.',
      text: 'A link copied while a playlist or Mix plays ("watch?v=…&list=…") names both the video and the list. '
        + 'MellowDLP takes just the video; THE WHOLE PLAYLIST (or MIX) reads the list instead.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: 'youtube.com/watch?v=dQw4…&list=RDdQw4…', sub: 'just this video', badge: 'FROM A YOUTUBE MIX', tone: 'amber' },
      ] },
    },
    {
      target: 'feed-progress', title: 'Live progress',
      missing: 'Shows up while something downloads.',
      text: 'Speed, time left, and every playlist item as it finishes, fails or waits. ⏸ PAUSE stops every download '
        + 'where it is; CANCEL stops this one.',
      tip: 'You can keep browsing other pages: the window title shows the progress, and a chime plays at the end.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: '3 / 12 — Track three', sub: '4.2 MB/s · 0:12 left', badge: '62%', tone: 'cyan' },
        { text: 'Track two', badge: 'DONE', tone: 'green' },
        { text: 'Track one', badge: 'DONE', tone: 'green' },
      ] },
    },
  ],

  queue: [
    {
      target: 'queue-stats', title: 'At a glance',
      text: 'What is downloading, waiting, paused and failed right now.',
      tip: 'Keys 1 to 6 jump between pages: 2 brings you here from anywhere.',
    },
    {
      target: 'queue-jobs', title: 'Jobs',
      missing: 'Shows up when downloads or syncs are waiting.',
      text: 'Every download and vault sync waits its turn here. ▲ ▼ change the order, ✕ cancels or removes, '
        + '↻ RETRY runs a failed job again with the same options, ▶ START NOW skips a ⏾ LATER wait.',
      tip: 'Unfinished jobs survive closing the app: you\'re asked to resume them at the next start. '
        + 'Run up to 3 at once with Config → Concurrent Downloads.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: 'FEED  Lofi Girl — beats to relax', sub: '62% · 4.2 MB/s', badge: 'ACTIVE', tone: 'cyan' },
        { text: 'SYNC  Music/Chill', badge: 'QUEUED' },
        { text: 'FEED  Conference talk', badge: '⏾ 02:00', tone: 'purple' },
        { text: 'FEED  Old upload', sub: 'Private video', badge: '↻ RETRY', tone: 'red' },
      ] },
    },
    {
      target: 'queue-active', title: 'Now downloading',
      missing: 'Shows up while something downloads.',
      text: '⏸ pauses every running download where it is, ▶ carries on, ✕ cancels this one. A paused download '
        + 'keeps what it already has.',
      tip: 'Pause before a video call or a game: nothing is lost.',
    },
    {
      target: 'queue-playlist', title: 'Playlist items',
      text: 'The items of the playlist being downloaded, in three tabs: PENDING, COMPLETED and FAILED. A failed '
        + 'item says why; ↻ RETRY downloads it again with the same options, RETRY ALL does every one.',
      tip: 'Before you download, untick what you don\'t want (ALL / NONE / INVERT). Once it runs, ✕ skips an item '
        + 'for real. CLEAR ✕ empties a tab.',
      example: { kind: 'rows', rows: [
        { text: 'Track four', badge: 'PENDING' },
        { text: 'Track two', sub: 'Not available in your country', badge: '↻ RETRY', tone: 'red' },
      ] },
    },
    {
      target: 'sync-plan', title: 'What a sync found',
      text: 'A vault sync (SYNC NOW, SYNC ALL or the periodic auto-sync) first reads its playlist and checks the '
        + 'folder: PENDING lists only what it will download, IN FOLDER what the folder already has. When it ends, a '
        + 'toast says how it went: "2 new", or "up to date".',
      tip: 'Open the folder in the VAULT to see its last sync item by item: what was added, skipped or failed.',
      missing: 'Shows up while a vault sync runs.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: '✓ PLAYLIST READ · 65', sub: '63 already in the folder', badge: '↓ 2 TO DOWNLOAD', tone: 'cyan' },
      ] },
    },
  ],

  vault: [
    {
      target: 'vault-folders', title: 'Your library',
      text: 'Every folder MellowDLP downloads into, with a mosaic of what\'s inside, the number of files and their '
        + 'size. Click one to open it. ↻ on a linked card opens its sync; a red OVER BUDGET badge means it grew past its limit.',
      tip: 'SM / MD / LG at the top change the card size; ↻ REFRESH rescans the disk.',
      example: { onlyMissing: true, kind: 'rows', rows: [
        { text: 'Chill', sub: '214 MEDIA · 1.8 GB', badge: '↻ SYNCED', tone: 'cyan' },
        { text: 'Courses', sub: '36 MEDIA · 9.2 GB', badge: 'OVER BUDGET', tone: 'red' },
      ] },
    },
    {
      target: 'vault-add', title: 'Keep a playlist in sync',
      text: 'ADD PLAYLIST links a folder to a playlist or channel. The first sync downloads everything; each sync '
        + 'after that only brings in what was added since. Pick the format once, it\'s remembered for that folder.',
      tip: 'A private playlist (like your Liked videos) needs Config → Browser Cookies from a signed-in browser.',
      example: { kind: 'pairs', pairs: [
        ['Playlist "Chill" (214 videos)', 'folder Chill/'],
        ['+ 3 new videos tomorrow', 'next sync downloads just those 3'],
      ] },
    },
    {
      target: null, title: 'Add-only or mirror',
      text: 'Each linked folder syncs one of two ways. ADD ONLY never deletes anything: videos removed from the '
        + 'playlist stay on your disk. MIRROR makes the folder match the playlist exactly, so a video removed from the '
        + 'playlist is deleted here too — after it shows you the list and you confirm.',
      tip: 'Choose it in SYNC OPTIONS (the ⋮ menu → Sync); a playlist added as MIRROR opens there on MIRROR. '
        + 'SYNC NOW and auto-sync only ever add. Not sure? ADD ONLY.',
      example: { kind: 'rows', rows: [
        { text: 'video removed from the playlist', badge: 'ADD ONLY: kept', tone: 'green' },
        { text: 'video removed from the playlist', badge: 'MIRROR: deleted', tone: 'red' },
      ] },
    },
    {
      target: null, title: 'The archive file',
      text: 'Each folder holds a mellow_archive.txt: one line per video already in it (site + video id). Before '
        + 'downloading, yt-dlp checks it, so nothing ever downloads twice, even when you rename or move the files. '
        + 'MellowDLP keeps it up to date when you download, sync and delete.',
      tip: 'It doubles as a backup of your library: import it in the Feed (IMPORT FILE) on another computer and '
        + 'everything in it downloads again. ⋮ → Generate Archive File creates one for a folder that has none.',
      example: { kind: 'file', name: 'Chill/mellow_archive.txt', lines: [
        'youtube dQw4w9WgXcQ',
        'youtube 5qap5aO4i9A',
        'soundcloud 1873462291',
      ] },
    },
    {
      target: 'vault-watch', title: 'Folders you already have',
      text: 'WATCH FOLDER shows any folder on your computer here, even ones MellowDLP didn\'t fill, so you can browse, '
        + 'play and clean it up like the others. It gets a WATCHED badge.',
      tip: 'A watched folder can be linked to a playlist later (⋮ → Link Playlist).',
    },
    {
      target: 'vault-sync-all', title: 'Sync everything',
      missing: 'Shows up once a folder is linked to a playlist.',
      text: 'SYNC ALL queues a sync of every linked folder, each in its own format.',
      tip: 'Or let it happen by itself: Config → Auto-Sync Vault Folders, then each folder\'s schedule (every 6 h, '
        + 'daily, weekly) in its sync options.',
    },
    {
      target: 'vault-dupes', title: 'Duplicates',
      text: 'FIND DUPES looks for the same video saved in more than one folder and can delete the smaller copies.',
      tip: 'Handy after importing old downloads with WATCH FOLDER.',
    },
    {
      target: 'vault-card-menu', title: 'Folder menu',
      missing: 'Each folder card has a ⋮ menu in its corner.',
      text: '⋮ on a card: Stats & Budget, Link Playlist, Sync, Open in Explorer, Rename, Generate Archive File, '
        + 'Remove from Vault (which only forgets the folder: your files stay).',
      tip: 'Stats & Budget sets a size limit. Past it, the card says OVER BUDGET and suggests which files to remove, '
        + 'oldest first.',
      example: { kind: 'pairs', pairs: [
        ['Budget 5 GB, folder 6.3 GB', 'OVER BUDGET'],
        ['Suggested', '4 oldest files · frees 1.4 GB'],
      ] },
    },
  ],

  vault_folder: [
    {
      target: 'vault-sync', title: 'Sync this folder',
      missing: 'Shows up when the folder is linked to a playlist.',
      text: 'SYNC NOW downloads what the playlist gained since the last sync, in the folder\'s format.',
      tip: 'A private playlist needs Config → Browser Cookies from the account that owns it, or the sync fails '
        + 'with "playlist does not exist".',
    },
    {
      target: 'vault-sync-options', title: 'Sync options',
      missing: 'Shows up when the folder is linked to a playlist.',
      text: 'The format and extras for this folder, ADD ONLY or MIRROR, and its auto-sync schedule: off, every 6 h, '
        + 'daily or weekly. MIRROR previews what it would delete before you confirm.',
      example: { kind: 'rows', rows: [
        { text: 'SYNC MODE', badge: 'ADD ONLY', tone: 'cyan' },
        { text: 'AUTO-SYNC', badge: 'DAILY', tone: 'cyan' },
        { text: 'FORMAT', badge: 'MP3 · 320K' },
      ] },
    },
    {
      target: 'vault-report', title: 'Sync report',
      missing: 'Shows up after this folder\'s first sync.',
      text: 'What the last syncs did: what came in, what was skipped and why (already there, a Short, a live '
        + 'stream), and what failed, with ↻ RETRY for each failed item.',
      example: { kind: 'rows', rows: [
        { text: 'Today 09:14 — 3 new · 211 already there', badge: 'OK', tone: 'green' },
        { text: 'Old upload', sub: 'Private video', badge: '↻ RETRY', tone: 'red' },
      ] },
    },
    {
      target: 'vault-tools', title: 'Search and sort',
      text: 'Find a file by name, and sort by name, size or date.',
      tip: 'TOTAL shows how many files match the search.',
    },
    {
      target: 'vault-random', title: 'Randomize',
      text: 'Pick a number (type it, or − / +), PICK, and MellowDLP chooses that many files at random; ▶ PLAY '
        + 'opens them in your player as a playlist.',
      tip: 'Can\'t decide what to watch tonight? Pick 3.',
    },
    {
      target: 'vault-play-all', title: 'Play everything',
      text: '▶ PLAY ALL opens every file shown here in your player as one playlist, in the order you see: '
        + 'search first to play only some, sort by date to play the newest first.',
    },
    {
      target: 'vault-select', title: 'Several at once',
      text: 'As in a file explorer: drag a rectangle over files, Ctrl+click to add one, Shift+click for a range, '
        + 'Ctrl+A for all and Esc to let go. ▶ PLAY plays them together, DELETE (or the Delete key) removes them '
        + 'after asking. SELECT makes a plain click tick files too.',
    },
    {
      target: 'vault-view', title: 'List or cards',
      text: '☰ LIST shows one line per file (name, type, size, date): many files at a glance. SM, MD and LG are '
        + 'cards with their thumbnail, small to large.',
      tip: 'Your choice stays for every folder, and the next time you open MellowDLP.',
    },
    {
      target: 'vault-files', title: 'Your files',
      text: 'Click a file to play it in your usual player. ⋮ on a file: Preview in App, Open in Explorer, or Delete '
        + '(its thumbnail, subtitles and history line go with it).',
      tip: 'A deleted file stays listed in the archive file, so the next sync won\'t download it again.',
    },
    {
      target: 'vault-retag', title: 'Album tags (RE-TAG)',
      missing: 'Shows up in a folder with songs (MP3, M4A, Opus, FLAC).',
      text: 'Music apps sort songs by their tags. Audio downloads get the playlist as their album and their place in it '
        + 'as the track number (Album Tags option). ♪ RE-TAG gives the same tags to the songs already here, numbered '
        + 'in the playlist\'s current order, so a reordered playlist is renumbered too.',
      tip: 'A song with a real album of its own (YouTube Music) keeps it. Only the tags change, never the sound or the file names.',
      example: { kind: 'pairs', pairs: [
        ['Album: (none)', 'Album: Chill Mix'],
        ['Track: (none)', 'Track: 7'],
        ['Artist: RickAstleyVEVO', 'Artist: Rick Astley'],
      ] },
    },
    {
      target: 'vault-lyrics', title: 'Lyrics that follow the song',
      missing: 'Shows up in a folder with songs that have no lyrics yet.',
      text: '≡ LYRICS looks up synced lyrics for the songs here without any and saves each one next to its song as a '
        + '.lrc file, which music players show line by line. A ≡ after a song\'s type or size means it has them.',
      tip: 'They come from LRCLIB, a free lyrics site: it is sent the artist, the title and the length, nothing else. '
        + 'For new downloads, tick Synced Lyrics in the Feed or in the folder\'s sync options.',
    },
    {
      target: 'vault-playlist', title: 'Take it to another player',
      text: 'SAVE AS PLAYLIST writes this folder as an .m3u8 file inside it: VLC, a phone or a car stereo then plays '
        + 'it in the album\'s order. MellowDLP updates the file after each sync and re-tag.',
      tip: 'The file names in it are relative: copy or move the whole folder and the playlist still works.',
    },
    {
      target: 'vault-open', title: 'The real folder',
      text: 'OPEN IN EXPLORER shows this folder on your disk. ↻ REFRESH rescans it after you add or remove files '
        + 'outside MellowDLP.',
    },
    {
      target: 'vault-move', title: 'Wrong folder?',
      text: '⇄ MOVE puts this folder somewhere else. Its linked playlists, sync format and schedule, name, budget and '
        + 'download history follow it, and so does its archive file: the next sync downloads nothing again.',
      tip: 'Every folder card\'s ⋯ menu has it too (Move to…).',
    },
    {
      target: 'vault-back', title: 'Back',
      text: 'VAULT ROOT returns to all folders.',
      tip: 'Press G again there for the folder list\'s own guide.',
    },
  ],

  analytics: [
    {
      target: 'analytics-range', title: 'Time range',
      text: 'Every number and chart below covers this period: the last 7 days, 30 days, or all time.',
    },
    {
      target: 'analytics-stats', title: 'Your numbers',
      text: 'Downloads, disk space, sites and average speed, read from your download history.',
      tip: 'Click a number to set it yourself, for example to count downloads from before MellowDLP. '
        + 'Empty it to go back to the real count.',
    },
    {
      target: 'analytics-wrapped', title: 'Wrapped',
      text: 'Your year in review: top uploaders, month by month, your busiest day, hours of content and how you '
        + 'split video and audio.',
    },
    {
      target: 'analytics-export', title: 'Export',
      text: 'EXPORT CSV saves the whole download history as a spreadsheet: titles, links, sizes, dates, formats.',
    },
    {
      target: 'analytics-charts', title: 'Charts',
      text: 'Which sites you download from, the hours you download at, storage growing over time, speed per day, '
        + 'failures per day, and a day × hour heatmap.',
      tip: 'Many failures on one day usually means yt-dlp needed an update that day.',
    },
    {
      target: 'analytics-sync-health', title: 'Sync health',
      text: 'The last 10 vault syncs: how many new files each brought, what it skipped, its errors and how long it took.',
    },
    {
      target: 'analytics-recent', title: 'Recent downloads',
      text: 'The last 10 downloads, newest first.',
    },
  ],

  signal: [
    {
      target: 'signal-presets', title: 'Quick queries',
      text: 'Ready-made questions about your history: most downloaded channels, storage by format, largest files, '
        + 'failed downloads, sync history… Click one to load it, then EXECUTE.',
    },
    {
      target: 'signal-query', title: 'Ask anything',
      text: 'Write your own SQL and EXECUTE. Only SELECT works, so nothing can be changed or deleted. Results can be '
        + 'exported as CSV.',
      example: { kind: 'file', name: 'example query', lines: [
        'SELECT uploader, COUNT(*) AS videos',
        'FROM downloads',
        "WHERE platform = 'youtube'",
        'GROUP BY uploader ORDER BY videos DESC',
      ] },
    },
    {
      target: 'signal-schema', title: 'Tables and columns',
      text: 'SCHEMA REFERENCE lists what you can query: your downloads, your library and the sync log.',
      tip: 'Every download is one row of downloads, with its title, url, uploader, platform, format, size and status.',
    },
    {
      target: 'signal-api', title: 'Local API',
      text: 'API REFERENCE: the HTTP endpoints scripts and other apps can call to start downloads, read the queue or '
        + 'your history.',
      tip: 'Everything stays on this computer: the server only answers 127.0.0.1.',
      example: { kind: 'file', name: 'from a script', lines: [
        'POST /api/download',
        '{"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "audio"}',
      ] },
    },
    {
      target: 'signal-webhooks', title: 'Webhooks',
      text: 'MellowDLP sends a JSON message to each URL you add here when a download finishes or fails: '
        + 'a phone notification service, a home server, a Discord channel…',
      example: { kind: 'file', name: 'what your URL receives', lines: [
        '{"status": "complete",',
        ' "title": "Lofi beats",',
        ' "file_path": "D:/Music/Lofi beats.mp3",',
        ' "file_size": 8421376}',
      ] },
    },
    {
      target: 'signal-events', title: 'Live events',
      text: 'LIVE EVENT STREAM shows every progress event as it happens, the same ones the app and the API see.',
      tip: 'Useful to see exactly what goes wrong in a download.',
    },
  ],

  config: [
    {
      target: 'config-save', title: 'Save your changes',
      text: 'Changes on this page apply when you click SAVE CONFIG. RESET DEFAULTS goes back to the original '
        + 'settings; your presets, recent folders, budgets and history stay.',
    },
    {
      target: 'config-storage', title: 'Where files go',
      text: 'Download Path is the default folder (the Feed\'s SAVE TO can pick another each time).',
    },
    {
      target: 'config-template', title: 'File names',
      text: 'How downloaded files are named, with yt-dlp fields. A "/" makes subfolders. The line under it names a '
        + 'sample video with your template.',
      tip: 'A title too long for a file name (a TikTok caption, a deep folder on Windows) is cut short to fit.',
      example: { kind: 'pairs', pairs: [
        ['%(title)s.%(ext)s', 'Never Gonna Give You Up.mp4'],
        ['%(uploader)s/%(title)s.%(ext)s', 'Rick Astley/Never Gonna Give You Up.mp4'],
        ['%(playlist_index)03d - %(title)s.%(ext)s', '003 - Never Gonna Give You Up.mp4'],
      ] },
    },
    {
      target: 'config-archive', title: 'Archive file',
      text: 'Every download folder keeps a mellow_archive.txt of what it holds, so nothing downloads twice, and the '
        + 'file can rebuild the library on another computer. OPEN FOLDER shows where it is.',
      tip: 'The Vault\'s GUIDE explains it in detail.',
      example: { kind: 'file', name: 'mellow_archive.txt', lines: ['youtube dQw4w9WgXcQ', 'youtube 5qap5aO4i9A'] },
    },
    {
      target: 'config-defaults', title: 'Download defaults',
      text: 'What the Feed starts with: video or audio, quality, container, audio format and bitrate. Subtitle '
        + 'languages, automatic captions and keeping .srt files. Skipping Shorts and live streams in playlists.',
      tip: 'Subtitle languages: "en", "en,fr", "en.*" (every English variant) or "all".',
    },
    {
      target: 'config-auth', title: 'Private playlists, age-restricted and members-only videos',
      text: 'MellowDLP can borrow the sign-in of a browser where you\'re logged in to YouTube. Pick it under Browser '
        + 'Cookies, then TEST: it says how many cookies it read and whether you\'re signed in.',
      tip: 'On Windows, Chrome, Edge and Brave lock their cookies away ("cookies are encrypted"). Use Firefox, or '
        + 'export a cookies.txt with the "Get cookies.txt LOCALLY" extension, set Browser Cookies to Disabled and '
        + 'choose the file under Cookies File.',
      example: { kind: 'rows', rows: [
        { text: 'Private playlist, "does not exist"', badge: 'needs cookies', tone: 'amber' },
        { text: '"Sign in to confirm you\'re not a bot"', badge: 'needs cookies', tone: 'amber' },
        { text: 'Firefox → TEST', badge: 'Cookies OK', tone: 'green' },
      ] },
    },
    {
      target: 'config-network', title: 'Network',
      text: 'Proxy (to reach videos blocked in your country), a speed limit so downloads don\'t take all your '
        + 'bandwidth, retries, a pause between playlist items, and more parallel pieces for faster downloads.',
      tip: 'Analyze or downloads hang for minutes? Turn on Force IPv4.',
      example: { kind: 'pairs', pairs: [['Rate Limit 5M', 'at most 5 MB/s, all downloads together'], ['Proxy socks5://host:1080', 'through that server']] },
    },
    {
      target: 'config-behavior', title: 'Behavior',
      text: 'How many downloads run at once, the ⏾ LATER start time, what happens when the queue finishes (open the '
        + 'folder), keeping the computer awake while downloads run or wait, auto-sync of vault folders, the '
        + 'copied-link suggestion, notifications, update checks and the completion sound.',
      tip: 'A laptop that goes to sleep stops its downloads, and a ⏾ LATER download can\'t start in a sleeping '
        + 'computer: Keep the Computer Awake (on by default) prevents that. Auto-Sync Vault Folders must be on for '
        + 'the folders\' sync schedules to run.',
    },
    {
      target: 'config-background', title: 'In the background',
      text: 'Daily Sync Time: folders set to Daily sync then, or as soon as MellowDLP runs after it. In the '
        + 'desktop app, Run in the Background keeps it in the tray when you close the window while downloads run '
        + 'or wait or folders sync by themselves, and Start with Windows starts it there when you log in.',
    },
    {
      target: 'config-backup', title: 'Backup',
      text: '⬇ BACKUP saves your settings and download history as one zip; ⬆ RESTORE brings them back, here or on '
        + 'another computer. The current ones are kept as .pre-restore copies.',
      tip: 'Your media files aren\'t in the zip; the archive files in each folder are their backup.',
    },
    {
      target: 'config-api', title: 'API access',
      text: 'Other programs on this computer (a script, a launcher, home automation) can add downloads and follow '
        + 'them through /api/v1 with a key you make here. Each key does only what you tick, and REVOKE stops it.',
      tip: 'The key is shown once. Set a Fixed Port so the program always finds MellowDLP at the same address.',
    },
    {
      target: 'config-ffmpeg', title: 'FFmpeg',
      text: 'The tool that merges video and audio, converts to MP3 and others, trims clips and embeds cover art. '
        + 'Missing? GET FFMPEG downloads it, checks it and uses it right away.',
    },
    {
      target: 'config-versions', title: 'Updates',
      text: 'CHECK looks for a new MellowDLP; UPDATE installs it and restarts, no browser needed. It also checks at '
        + 'every start and every 6 hours. WHAT\'S NEW lists every release.',
    },
    {
      target: 'config-ytdlp', title: 'yt-dlp',
      text: 'The engine that talks to the sites. Sites change often, so when downloads start failing (HTTP 403, '
        + '"Sign in to confirm", "Unable to extract"), CHECK, UPDATE and restart MellowDLP.',
    },
    {
      target: 'config-js', title: 'JavaScript runtime',
      text: 'YouTube hides its video links behind a small JavaScript puzzle; yt-dlp solves it with a JavaScript '
        + 'runtime installed on this computer (Node.js, Deno, QuickJS or Bun). Without one, YouTube may offer fewer '
        + 'formats or none. GET NODE.JS opens its download page; after installing it, restart MellowDLP and it is used by itself.',
    },
    {
      target: 'config-log', title: 'Log file',
      text: 'What MellowDLP did, step by step. OPEN LOG shows it: useful when something fails without a clear reason, '
        + 'or to attach to a bug report.',
    },
    {
      target: 'config-appearance', title: 'Appearance',
      text: 'How MellowDLP looks. Click a theme and the whole app changes at once; it is saved right away, '
        + 'without SAVE CONFIG. Classic is the look it has always had; its DARK / LIGHT switch picks Classic Light, '
        + 'the same app in light colours.',
      tip: 'RESET DEFAULTS goes back to Classic.',
    },
    {
      target: 'config-danger', title: 'Danger zone',
      text: 'PURGE HISTORY deletes the whole download history (the analytics and the "already downloaded" notes). '
        + 'Your files, vault folders and linked playlists stay.',
      tip: 'Make a BACKUP first if you might want it back.',
    },
  ],
};

// A theme that draws a page its own way (gui/themes/slots.jsx `pages`) marks the same data-tour parts, but
// where its part looks or is named differently, the step says so in its words: per theme, per tour, per
// target, the fields that replace the shared step's (title, text, tip, missing, example).
export const THEME_STEPS = {
  tactical: {
    feed: {
      'feed-import': {
        text: 'IMPORT .TXT reads a .txt with one link per line and queues them all as one download. It also reads a '
          + 'mellow_archive.txt from another computer, which turns back into the links of everything in that folder.',
      },
      'feed-options': {
        title: 'The loadout',
        text: 'VID or AUD. For video: slide the marker along the QUALITY ruler (BEST takes the highest the site has) '
          + 'and pick a CONTAINER — MP4 plays everywhere, MKV holds anything, WEBM is smaller. For audio: MP3 for any '
          + 'player, M4A/AAC/Opus are smaller at the same quality, FLAC/WAV are lossless.',
        tip: 'The loadout stays open, and keeps its settings when you paste the next link or switch pages.',
      },
      'feed-toggles': {
        text: 'Each is a switch: ■ on, □ off. EMBED THUMBNAIL puts the cover art into the file; CHAPTERS and '
          + 'METADATA (title, artist, date) are written in too. SUBTITLES (video) embeds them. SPONSORBLOCK cuts '
          + 'sponsor segments, intros and "like and subscribe" reminders out of YouTube videos. NORMALIZE VOLUME '
          + '(audio) evens out loudness from one track to the next.',
        tip: 'Hover a switch to see exactly what it does. Subtitle languages: Config → Subtitle Languages.',
      },
      'feed-advanced': {
        text: 'EXTENDED ▸ opens it. CLIP START / END keeps just that stretch. A video with chapters also shows '
          + 'CHAPTERS ▸ beside it: tick the ones you want and each becomes its own file. CUSTOM FORMAT STRING is a '
          + 'yt-dlp format for experts.',
      },
      'feed-info': {
        text: 'The target\'s dossier: title, length, channel, the site and an estimated size, flagged when it won\'t '
          + 'fit the drive. If you already downloaded this video, it says when, with OPEN and SHOW IN FOLDER.',
      },
      'feed-progress': {
        title: 'Transfer',
        text: 'The ring fills with the download, the SPEED TRACE draws the speed, and the stages light up as it goes '
          + '(FETCH → META → DL → MERGE → INDEX → DB). Idle, it stands by. ❚❚ PAUSE stops every download where it '
          + 'is; CANCEL stops this one.',
      },
    },
    vault: {
      'vault-folders': {
        title: 'The index',
        text: 'Every folder MellowDLP downloads into is a numbered bay: its files, their size, a bar for how big it '
          + 'is next to the biggest, and a lamp (SYNCED, LINKED, WATCHED, LOCAL, FAILED, OVER BUDGET). Click a bay to '
          + 'open its record on the right; ↻ on a linked bay opens its sync.',
        tip: 'Until a bay is open, the right side is the ALLOCATION: where the space goes, biggest first. REFRESH '
          + 'rescans the disk.',
        example: { onlyMissing: true, kind: 'rows', rows: [
          { text: '01  Chill', sub: '214 MEDIA · 1.8 GB', badge: 'SYNCED 2H', tone: 'cyan' },
          { text: '02  Courses', sub: '36 MEDIA · 9.2 GB', badge: 'OVER BUDGET', tone: 'red' },
        ] },
      },
      'vault-watch': {
        text: '+ WATCH shows any folder on your computer here as a bay, even ones MellowDLP didn\'t fill, so you can '
          + 'browse, play and clean it up like the others. Its lamp says WATCHED.',
      },
      'vault-dupes': {
        text: 'DUPES looks for the same video saved in more than one folder and can delete the smaller copies.',
        tip: 'Handy after importing old downloads with + WATCH.',
      },
      'vault-card-menu': {
        missing: 'Each bay has a ⋮ menu at its right end.',
        text: '⋮ on a bay: Stats & Budget, Link Playlist, Sync, Open in Explorer, Rename, Generate Archive File, '
          + 'Remove from Vault (which only forgets the folder: your files stay).',
        tip: 'Stats & Budget sets a size limit. Past it, the bay\'s lamp says OVER BUDGET and Stats suggests which '
          + 'files to remove, oldest first.',
      },
    },
    vault_folder: {
      'vault-tools': {
        tip: '"13 OF 40 SHOWN" under the tools says how many files match the search.',
      },
      'vault-view': {
        text: '☰ LIST shows one ruled line per file (name, type, size, date): many files at a glance. SM, MD and LG '
          + 'are framed covers with their thumbnail, small to large.',
      },
      'vault-move': {
        tip: 'Each bay\'s ⋮ menu in the index has it too (Move to…).',
      },
      'vault-back': {
        text: '◂ INDEX closes this record and the right side shows the ALLOCATION again. Another bay in the index '
          + 'opens that one instead.',
      },
    },
  },
};

// The steps of a tour as `theme` shows them. The same array every time for the same tour and theme:
// the GUIDE re-runs a step (scrolls, opens panels) when its step object changes.
const merged = new Map();
export function tourSteps(id, theme) {
  const steps = TOURS[id];
  const own = (THEME_STEPS[theme] || {})[id];
  if (!steps || !own) return steps;
  const key = theme + '|' + id;
  if (!merged.has(key)) merged.set(key, steps.map(s => (s.target && own[s.target] ? { ...s, ...own[s.target] } : s)));
  return merged.get(key);
}

// Which tour the GUIDE button starts: the vault has one for the folder list
// and one for an open folder.
export function tourIdFor(page, vaultFolderOpen) {
  if (page === 'vault' && vaultFolderOpen) return 'vault_folder';
  return TOURS[page] ? page : null;
}

// Where the explanation card goes: below the target if it fits, else above,
// else beside it; always inside the window. Rects are {left, top, width, height}.
export function placeCard(target, card, viewport, gap = TOUR_CARD_GAP_PX, margin = TOUR_CARD_MARGIN_PX) {
  const clampX = x => Math.max(margin, Math.min(x, viewport.width - card.width - margin));
  const clampY = y => Math.max(margin, Math.min(y, viewport.height - card.height - margin));
  if (!target) {
    return { side: 'center', left: clampX((viewport.width - card.width) / 2), top: clampY((viewport.height - card.height) / 2) };
  }
  const below = target.top + target.height + gap;
  if (below + card.height + margin <= viewport.height) {
    return { side: 'below', left: clampX(target.left), top: below };
  }
  const above = target.top - gap - card.height;
  if (above >= margin) {
    return { side: 'above', left: clampX(target.left), top: above };
  }
  const right = target.left + target.width + gap;
  if (right + card.width + margin <= viewport.width) {
    return { side: 'right', left: right, top: clampY(target.top) };
  }
  const left = target.left - gap - card.width;
  if (left >= margin) {
    return { side: 'left', left, top: clampY(target.top) };
  }
  // A target as big as the window: the card sits over its lower part
  return { side: 'over', left: clampX(target.left + 16), top: clampY(viewport.height - card.height - margin) };
}
