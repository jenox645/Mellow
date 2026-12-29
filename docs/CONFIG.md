# MellowDLP's settings

Everything is set in the app, on the Config page. This is the list for when you want to look something up, or to
read a config file in a bug report. The file is `~/.mellow_dlp.json`: close MellowDLP before you edit it. A value of the
wrong type is dropped for its default when the app starts.

`tests/test_docs_in_step.py` keeps the keys, names and defaults below the same as the code's.

## On the Config page

| Key | In Config | Default | What it does |
|---|---|---|---|
| `output_dir` | Download Path | `~/Downloads/MellowDLP` | Where downloads go, and the folder the Vault lists |
| `filename_template` | Filename Template | `""` | yt-dlp output template, a `/` makes subfolders; empty = the title |
| `default_mode` | Default Mode | `"video"` | `video` or `audio`: how the Feed starts |
| `default_quality` | Default Quality | `"1080p"` | `best`, `4k`, `1080p`, `720p`, `480p`, `360p` |
| `default_container` | Default Container | `"mp4"` | `mp4`, `mkv`, `webm` |
| `default_audio_format` | Default Audio Format | `"mp3"` | `mp3`, `m4a`, `aac`, `flac`, `opus`, `wav` |
| `default_audio_quality` | Default Audio Bitrate | `"best"` | `best`, or `320`, `256`, `192`, `128` (kbps) |
| `sub_langs` | Subtitle Languages | `"en"` | `en,de`, `en.*` or `all` |
| `auto_subs` | Auto-Generated Subtitles | `false` | Automatic captions when nobody wrote any in those languages |
| `keep_sub_files` | Keep Subtitle Files | `false` | Also keep them as files next to the video |
| `sponsorblock_categories` | What SponsorBlock Cuts | `["sponsor", "intro", "outro", "selfpromo"]` | What the SponsorBlock option takes out |
| `skip_shorts` | Skip YouTube Shorts | `false` | In playlists, channels and syncs, never a single link |
| `skip_live` | Skip Live Streams | `true` | The same, for streams that are live or not started yet |
| `cookies_browser` | Browser Cookies | `"none"` | `none`, or the browser whose sign-in downloads use |
| `cookies_browser_profile` | Browser Profile Path | `""` | That browser's profile folder; empty = found by itself |
| `cookies_file` | Cookies File | `""` | A `cookies.txt`, used when no browser is picked |
| `concurrent_fragments` | Concurrent Fragments | `4` | Pieces of one file downloaded at the same time |
| `rate_limit` | Rate Limit | `""` | For all downloads together, `5M` = 5 MB/s; empty = none |
| `proxy` | Proxy | `""` | `http://host:port` or `socks5://host:port` |
| `external_downloader` | External Downloader | `""` | `aria2c`, when it is installed |
| `sleep_interval` | Sleep Interval (s) | `0` | Seconds between two items of a playlist |
| `retries` | Retries | `3` | How often a failed request is tried again |
| `force_ipv4` | Force IPv4 | `false` | For networks whose IPv6 is broken |
| `download_workers` | Concurrent Downloads | `1` | Downloads running at once, up to 3 |
| `schedule_start` | "Later" Downloads Start At | `"02:00"` | `HH:MM`, when a ⏾ LATER download starts |
| `on_queue_done` | When the Queue Finishes | `"nothing"` | `nothing` or `open_folder` |
| `keep_awake` | Keep the Computer Awake | `true` | No sleep while downloads run or wait |
| `auto_sync_enabled` | Auto-Sync Vault Folders | `false` | Linked folders sync by themselves |
| `auto_sync_default_interval` | Auto-Sync Interval | `"daily"` | `6h`, `daily` or `weekly`; a folder may have its own |
| `clipboard_watch` | Clipboard Watcher | `true` | Offers to analyze a link you copied |
| `desktop_notifications` | Desktop Notifications | `false` | When a download ends while the window is in the background |
| `update_check_on_launch` | Update Check on Launch | `true` | Looks for a newer MellowDLP (at start, then every 6 hours) and yt-dlp (at start, once a day) |
| `completion_sound` | Completion Sound | `false` | A chime when a download finishes |
| `auto_sync_time` | Daily Sync Time | `"03:00"` | `HH:MM`, when Daily folders sync |
| `run_in_background` | Run in the Background | `true` | Native app: closing the window keeps it in the tray while it has work |
| `start_with_system` | Start When You Log In | `false` | Native app: starts in the tray when you log in |
| `background_notifications` | Notify from the Tray | `true` | Native app: notifications while no window is open |
| `global_shortcut` | Download the Copied Link | `"Ctrl+Alt+D"` | Native app: downloads the copied link from any program; empty = off |
| `api_port` | Fixed Port | `0` | The port programs with an API key find MellowDLP on; `0` = a free one at each start |
| `write_metadata` | Write Metadata to DB | `true` | Records downloads in the history |
| `ui_theme` | APPEARANCE | `"classic"` | `classic`, `classic-light`, `tactical` (picked and saved at once) |
| `ui_language` | Language | `"auto"` | `auto` = the system's, `en`, `fr` (picked and saved at once) |
| `ui_victory_animation` | Playlist Completion Animation | `true` | The celebration after a playlist |
| `ui_victory_sync` | Sync Completion Animation | `true` | … and after a sync that brought something |

## Kept for you

The app writes these as you use it. RESET DEFAULTS leaves them alone. The first one, `ffmpeg_location`, is the exception: only you set it, and a reset clears it.

| Key | Default | What it holds |
|---|---|---|
| `ffmpeg_location` | `""` | An ffmpeg program or its folder, tried first. Only settable in this file; empty = found by itself |
| `vault_sync_schedule` | `{}` | How often each folder syncs, where it differs from the default |
| `vault_budgets` | `{}` | Each folder's storage budget, in bytes |
| `download_presets` | `[]` | The Feed's saved presets |
| `recent_output_dirs` | `[]` | The folders SAVE TO remembers, newest first |
| `last_seen_version` | `""` | The version whose notes you have seen |
| `tray_notice_seen` | `false` | Whether closing to the tray was explained |

These are absent until they are first used:

| Key | What it holds |
|---|---|
| `vault_playlists` | The playlists linked to each folder |
| `vault_sync_formats` | The format each folder syncs in |
| `vault_sync_times` | When each folder last synced |
| `vault_names` | Folders you renamed on their card |
| `watched_folders` | Folders added from outside the download folder |
| `vault_hidden` | Folders taken out of the Vault |
| `stat_overrides` | Numbers typed over on Analytics' cards |
| `webhooks` | The links Signal calls when a download ends |
