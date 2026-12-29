// Frontend tuning knobs — every timing/limit lives here, not inline.
'use strict';

// Splash
export const LOADING_MIN_MS = 1000;            // click-to-skip floor

// Toasts
export const NOTIF_TIMEOUT_MS = 6000;
export const NOTIF_ACTION_TIMEOUT_MS = 12000;  // toasts with buttons linger
export const NOTIF_READ_MS_PER_CHAR = 45;      // long explanations stay up long enough to read…
export const NOTIF_MAX_TIMEOUT_MS = 30000;     // …up to this

// Analyze
export const ANALYZE_SLOW_MS = 15000;          // show the "still analyzing" hint after this

// Polling
export const STATS_POLL_ACTIVE_MS = 3000;      // while downloading
export const STATS_POLL_IDLE_MS = 30000;
export const QUEUE_POLL_MS = 4000;             // jobs list on the Queue page
export const RESYNC_POLL_MS = 15000;           // re-read the job list while a download shows as running
export const EVENT_BATCH_MS = 100;            // progress messages are applied together, at most this late
export const ENDED_JOBS_KEEP = 50;             // ended job ids remembered (late duplicate terminal events)
export const PENDING_LIST_RENDER_MAX = 500;    // rows a pending list draws (the count is always whole)

// Victory overlay
export const VICTORY_AUTO_DISMISS_MS = 5000;
export const VICTORY_FADE_MS = 800;

// Buffers
export const SPEED_HISTORY_LEN = 60;
// The status bar: its speed trace shows the last samples; its disk ruler spans 0.1 GB … 1 TB (log)
export const STATUS_SPARK_SAMPLES = 40;
export const DISK_RULER_MIN_BYTES = 1024 ** 3 / 10;
export const DISK_RULER_MAX_BYTES = 1000 * 1024 ** 3;
export const COMPLETED_ITEMS_KEEP = 200;
export const FAILED_ITEMS_KEEP = 100;
export const LIVE_EVENTS_KEEP = 50;

// History browser
export const HISTORY_LIMIT = 25;
export const HISTORY_SEARCH_DEBOUNCE_MS = 250;
export const TEMPLATE_PREVIEW_DEBOUNCE_MS = 300;  // Config filename template → example name

// yt-dlp update check on launch
export const UPDATE_CHECK_EVERY_MS = 24 * 60 * 60 * 1000;
export const UPDATE_CHECK_STORAGE_KEY = 'mellow_ytdlp_check_ts';
// A new MellowDLP is looked for at every launch, then this often while it runs
export const APP_UPDATE_POLL_MS = 6 * 60 * 60 * 1000;

// Clipboard watcher
export const CLIPBOARD_URL_RE = /^https?:\/\/\S+$/;

// Gap kept between a pop-up menu and the window's edge
export const MENU_EDGE_PX = 8;

// Keyboard navigation — keys 1..N jump to these pages
export const PAGE_ORDER = ['feed', 'queue', 'vault', 'analytics', 'signal', 'config'];

// Tooltip of the SponsorBlock option (feed and library entries)
// Tooltip of the Normalize Volume option (audio downloads)
export const NORMALIZE_HINT = 'Even out loudness across tracks (EBU R128, -14 LUFS, as streaming services play them). Re-encodes the audio';

// Tooltip of the Album Tags option (audio downloads)
export const MUSIC_TAGS_HINT = 'A playlist plays as one album in music apps: its name as the album, each song\'s position as the track number, artists without "- Topic". A real album (YouTube Music) is kept';

export const SPONSORBLOCK_HINT = 'Cut sponsors and more out of YouTube downloads: pick what goes in Config → Download Defaults';

// What SponsorBlock can cut (Config) — mirrors mellow/constants.py SPONSORBLOCK_CATEGORIES (a test compares them)
export const SPONSORBLOCK_CATEGORIES = [
  'sponsor', 'selfpromo', 'interaction', 'intro', 'outro', 'preview', 'hook', 'filler', 'music_offtopic',
];

// Tooltip of the Synced Lyrics option (audio downloads)
export const LYRICS_HINT = 'Save a .lrc file next to each song, for players that show lyrics line by line. From the video\'s own subtitles, else from LRCLIB, a free lyrics site that is sent the song\'s name';

// The on/off download options — mirrors mellow/formats.py TOGGLES (a test
// keeps the keys and defaults in step). `only`: shown for that media alone.
export const FORMAT_TOGGLES = [
  { key: 'embed_thumbnail', label: 'Embed Thumbnail', def: true },
  { key: 'embed_subs', label: 'Subtitles', def: false, only: 'video' },
  { key: 'normalize_audio', label: 'Normalize Volume', def: false, only: 'audio', hint: NORMALIZE_HINT },
  { key: 'music_tags', label: 'Album Tags', def: true, only: 'audio', hint: MUSIC_TAGS_HINT },
  { key: 'lyrics', label: 'Synced Lyrics', def: false, only: 'audio', hint: LYRICS_HINT },
  { key: 'embed_chapters', label: 'Chapters', def: true },
  { key: 'embed_metadata', label: 'Metadata', def: true },
  { key: 'sponsorblock', label: 'SponsorBlock', def: false, hint: SPONSORBLOCK_HINT },
];

// Download choices — one list for the Feed, the vault dialogs and Config, so
// they can't drift apart (the vault dialog used to lack 4K and 360P)
export const QUALITIES = ['best', '4k', '1080p', '720p', '480p', '360p'];
export const CONTAINERS = ['mp4', 'mkv', 'webm'];
export const AUDIO_FORMATS = ['mp3', 'aac', 'flac', 'm4a', 'opus', 'wav'];
// Vault files that are video (▶, the preview player's <video>); the backend's VIDEO_EXTS, without dots
export const VIDEO_EXTS = ['mp4', 'webm', 'mkv', 'avi', 'mov', 'ts', 'm2ts', '3gp', 'flv', 'wmv',
  'm4v', 'mpg', 'mpeg', 'ogv', 'f4v', '3g2', 'asf', 'divx', 'mk3d'];
export const LOSSLESS_AUDIO = ['flac', 'wav'];
// Audio files RE-TAG can write tags into (mellow/music_tags.py TAGGABLE_EXTS)
export const TAGGABLE_AUDIO = ['mp3', 'm4a', 'aac', 'mp4a', 'flac', 'opus', 'ogg', 'm4b', 'm4r', 'f4a', 'f4b', 'alac',
  'oga', 'ogx', 'spx', 'vorbis', 'aiff', 'aif', 'wma'];
// [value, label]; 'best' = highest-quality VBR
export const AUDIO_QUALITIES = [['best', 'BEST'], ['320', '320K'], ['256', '256K'], ['192', '192K'], ['128', '128K']];

// Themes (Config → APPEARANCE). The ids are mellow/constants.py UI_THEMES and the list in index.html's
// early script (tests/test_themes.py compares the three); `swatches` = canvas, panel, text, accent, accent-2
// `hidden`: finished but not offered in Config → APPEARANCE yet (themeCards still shows it while it is the one in use)
export const THEMES = [
  { id: 'classic', name: 'Classic', swatches: ['#07090F', '#0C1118', '#D8ECF5', '#00D8FF', '#F9A900'] },
  { id: 'classic-light', name: 'Classic Light', swatches: ['#ECEEF1', '#FFFFFF', '#14171C', '#185FCF', '#995500'] },
  { id: 'archive', name: 'Archive', swatches: ['#F6F8FB', '#FFFFFF', '#141C33', '#D41F6B', '#4A5675'], hidden: true },
  { id: 'tactical', name: 'Tactical', swatches: ['#0D0E10', '#141619', '#E9E7E1', '#FF5A1F', '#D2C7A8'] },
  { id: 'studio', name: 'Studio', swatches: ['#F4F4F1', '#FFFFFF', '#111111', '#1F3FD6', '#8C8C86'], hidden: true },
];
// Two versions of one theme: Config → APPEARANCE shows them as one card with a Dark / Light switch
export const THEME_PAIRS = [{ dark: 'classic', light: 'classic-light' }];
export const DEFAULT_THEME = 'classic';
export const THEME_STORAGE_KEY = 'mellow-theme';   // localStorage: index.html applies it before the first paint
// Theme Tactical's window (gui/themes/tactical/)
export const TACTICAL_GAUGE_SEGMENTS = 14;     // the instrument rail's speed gauge
export const TACTICAL_RAIL_GRAPH_BARS = 18;    // its history, one bar per sample
export const TACTICAL_RAIL_GRAPH_H = 30;       // px
export const TACTICAL_DISK_SEGMENTS = 10;      // the telemetry strip's disk gauge (a log scale)
export const TACTICAL_SPEED_TRACE_SAMPLES = 48; // the Intake's transfer trace, one per progress event
export const TACTICAL_SPLASH_SEGMENTS = 24;    // the boot splash's segment bar (filled by the boot's real progress)
export const TACTICAL_SPLASH_MIN_MS = 3000;    // its floor: the ~2.6 s sequence plays in full, holds on LAUNCH READY, then the app opens (click skips)
export const TACTICAL_SPLASH_FIRST_ROW_MS = 1100; // its boot log's first row ticks in at the earliest…
export const TACTICAL_SPLASH_ROW_MS = 150;     // …and each next one this long after (once its answer is in)
export const TACTICAL_SPLASH_FILL_FROM_MS = 1100; // its bar fills one segment at a time over this window at the fastest…
export const TACTICAL_SPLASH_FILL_TO_MS = 2600;   // …(never ahead of the boot log), so LAUNCH READY comes as the sequence ends
export const TACTICAL_SPLASH_FILL_GAP_MS = 40;    // a segment catching up with a late answer still comes this long after the last
export const TACTICAL_VICTORY_FILL_DELAY_MS = 600; // the victory's ring starts filling once the panel is open…
export const TACTICAL_VICTORY_FILL_MS = 1100;   // …and fills to 100 while the item count rolls up with it
export const TACTICAL_VICTORY_SEGMENTS = 20;    // its countdown bar: one segment goes out per 1/20 of the wait
// Theme Archive's window (gui/themes/archive/)
export const ARCHIVE_SPARK_POINTS = 40;        // the bulletin strip's speed line, newest samples
export const ARCHIVE_DISK_LOG_RANGE = [9, 12]; // its disk gauge: log10(bytes free), 1 GB → 1 TB
export const ARCHIVE_COUNT_ROLL_MS = 900;      // the victory's item count rolling up
// Theme Studio's window (gui/themes/studio/)
export const STUDIO_TRACE_POINTS = 48;         // the transport's speed trace, newest samples
export const STUDIO_COUNT_ROLL_MS = 1100;      // the victory poster's count

// Error patterns that usually mean yt-dlp is outdated
export const BREAKAGE_RE = /unable to extract|unsupported url|extractor|sign in to confirm|http error 403/i;

// GUIDE (components/tour.jsx)
export const TOUR_PAD_PX = 6;               // spotlight margin around the part it explains
export const TOUR_REVEAL_WAIT_MS = 380;     // after opening OPTIONS/ADVANCED (their CSS transition is 0.3s)
export const TOUR_SCROLL_WAIT_MS = 320;     // smooth scroll to the part before pointing at it
export const TOUR_FOLLOW_MS = 900;          // the card follows every frame this long after a step change
export const TOUR_MIN_VISIBLE_PX = 4;       // a part thinner than this (a collapsed panel) isn't on screen
export const TOUR_CARD_SIZE = { width: 380, height: 240 };  // first guess, before the card is measured (CSS width)
export const TOUR_CARD_GAP_PX = 14;         // between the part and the card
export const TOUR_CARD_MARGIN_PX = 12;      // between the card and the window's edge

// Vault: selecting files by dragging a rectangle (components/marquee.jsx)
export const MARQUEE_START_PX = 5;             // a press that moves less than this is a click
export const MARQUEE_EDGE_PX = 40;             // dragging this close to the top/bottom scrolls…
export const MARQUEE_SCROLL_PX = 16;           // …this far each step
export const MARQUEE_SCROLL_MS = 30;

// Vault thumbnails being made in the background (components/thumb-img.jsx): asked for again after
// THUMB_RETRY_FIRST_MS, then THUMB_RETRY_GROWTH times longer each time up to THUMB_RETRY_MAX_MS,
// THUMB_RETRIES times (an answer is a few milliseconds: the server only looks whether it's made)
export const THUMB_RETRY_FIRST_MS = 150;
export const THUMB_RETRY_GROWTH = 1.6;
export const THUMB_RETRY_MAX_MS = 3000;
export const THUMB_RETRIES = 20;
// A vault folder card asks for its mosaic once it is this close to the screen
export const MOSAIC_PRELOAD_MARGIN = '300px';
// Long lists are drawn a chunk per frame (hooks.useProgressiveList): the first
// cards at once, the rest without a task long enough to freeze the window
export const PROGRESSIVE_FILES_FIRST = 120;     // an open folder's files: more than a screen holds
export const PROGRESSIVE_FILES_CHUNK = 150;     // ~30 ms of drawing each
export const PROGRESSIVE_FOLDERS_FIRST = 48;    // the vault's folder cards (each draws its mosaic)
export const PROGRESSIVE_FOLDERS_CHUNK = 60;
