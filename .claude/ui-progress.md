# UI revamp: progress (design session)

## Rules now (maestro, 2026-12-06)
Stop at 40% WEEKLY (owner, relayed by the maestro; replaces 70%): check get_usage before each big step and
about every 20 minutes. Paid extra usage is OFF, so the 5-hour window is a hard stop: the hourly watch resumes
after its reset. Before any stop: push, update the PR and this file. Now: the Tactical start screen (below).
Detailed line art (sleeping/peace/portrait/flower girl/military Mellow) is never a main UI object: only the
start/loading screen, a success moment (victory) or an easter egg. Model/effort at the top of each PR.

## Archive #146: the owner's review (comment on the PR, 2026-11-30) and the plan
Keep: the IDLE halo ring (the "Gundam HUD" look = the whole theme's language from now on: small Japanese
sci-fi tech elements in SVG: HUD rings, ticks, brackets, readouts, status markers), the bottom bar, the FORMATS
radar and GRADE stamp in Analytics, the Queue layout.
Fix (status in brackets):
1. [x] Remove the big black Mellow from the Feed (and the sleeping art from empty states: HUD standby instead).
2. [x] Rethink RECRUIT SLOT – EMPTY, the LOADOUT row and the RECORDS/STORAGE/SOURCES/LIBRARY ledger in the
       HUD language (plan: the halo at the top with readouts on callout lines around it; a HUD standby panel).
3. [x] Archive's own buttons from scratch (shape, states, press, focus), for every button incl. shared ones
       (`.btn` in dialogs, FolderInput's BROWSE): chamfered plate, inner outline, status pip, ink sweep on hover.
4. [x] New page transition (not the pink sweep + rising blocks): corner brackets lock on, content fades.
5. [x] Remove the ★★☆ tier stars.
6. [x] Feed layout distinct from Tactical (no big left panel + form right): centred HUD console.
7. [x] Custom scrollbars (::-webkit-scrollbar) and sliders / rulers drawn in the theme.
8. [x] HUD decorations on the Queue and on TALK (TALK could take more).
9. [x] Config scroll-spy: at the bottom the last section is active (Archive and Studio).
10. [x] Splash: the flower girl (`assets/flower_girl_vector.svg`, copy it to static/art/ in the build),
        drawn on once, then still.
Vault: [x] the ↻ / ⋮ marks sit inside each drawer card.
Done in commits 196334f and cf2d339 (pushed); PR comment with the 10 fixes posted; gallery republished
(https://claude.ai/artifact/1q9bUaMkpXU7UQUHhu5E6o, version 1796535356-bc31) and linked on #146; CI green.
Left: the maestro removes needs-fix (not us).

## Tactical #112 (branch `ui/112-tactical`, cut from `ui/71-archive-v2` for the Victory slot; PR base it)
Owner's notes (comment on #112, 2026-11-30) + the issue. Plan, status in brackets:
A. [x] The progress line behind the tabs = `.tac-head-scan` (chrome.jsx header + tactical.css ~l.128): remove it;
       progress stays in the status strip.
B. [x] Splash: the military Mellow (`assets/military_mellow_halftone.webp`, 266 KB) shown once (a reveal, then
       still); the build copies it next to tactical.css (like `sleeping-mellow.svg`). splash.jsx uses a mood-art pool.
C. [x] Its own Victory (gui/themes/tactical/victory.jsx, `.tav-*` CSS at the end of tactical.css): MISSION
       COMPLETE debrief, peace line art scanned in once, ring to 100 + rolling count, 5 s countdown bar.
       FPS (scratchpad/tac_victory.py, rAF intervals over 2.2 s in headless Chromium): 60.0 fps at 1440x900,
       1280x800, 1024x700, worst frame 16.8 ms; CPU 4x slower: 57.3-57.7 fps, only the mounting frame long
       (Classic 58.6 with 2 long, Archive 57.3 with 1). The art is preloaded by TacticalPageFrame.
D. [x] Queue view: a transfer board / manifest with per-job instruments; pending/completed/failed/in-folder tabs;
       reorder, skip, retry, start-now.
E. [x] Analytics view: its own layout (instruments, readouts, history browser, WRAPPED).
F. [x] Signal view: its own arrangement. G. [x] Config view: a dense settings console (CONFIG_SECTIONS), scroll-spy
       with the bottom fix.
H. [x] Console keys (lamp + tick ruler + hatch when locked), scale scrollbars (rail ticks, ribbed thumb), lamp
       checkboxes, OFF/ON key switch, drawn select chevrons (af3360c). Check with scratchpad/tac_controls.py (shows scrollbars).
I. [x] Intake (feed.jsx) (main already had them): add clip start/end and chapter controls (hook: startTime/setStartTime/endTime/
       setEndTime, videoChapters/chapterSel/toggleChapter/chooseAllChapters/chooseNoChapters).
J. [x] GUIDE walk of queue/analytics/signal/config (824553c, passes; run with PYTHONUTF8=1 on this Windows),
       FPS in the PR, PR #175 opened (base ui/71-archive-v2). CI had 2 browser failures (test_page_state same-node,
       queue-jobs absent): fixed in 2f8b05e (marks .page-host; absent read from the page). Gallery published and
       linked on #175: https://claude.ai/artifact/AncvJbbQKRN7gzG2tpmQav (scratchpad/gallery-tac). Left: CI result.
Done (pushed to ui/112-tactical): 6c834d0 splash (big military Mellow scanned in once: two passes, scan edge,
lock-on, leader to her tag; bigger console; owner asked "the svg is too small, make a bigger splash screen"),
Queue TRANSFER BOARD; 8e3e632 Analytics INTEL (ring + 8 readouts, LED day columns, hour dial, payload arcs,
sources, trends, sortie log, latest, archive log, WRAPPED = annual debrief); 26f2fc1 Signal COMMS (channels,
transmit/receive terminal, link log, relays/codebook/protocol drawers); 0ad2c0a Config SYSTEMS (status strip,
sticky subsystem index with COMMIT, modules of control cells); 61efa90+be3c0c0 Victory. Next: H buttons/scrollbars/sliders,
J (GUIDE walks for queue/analytics/signal/config in tests/browser/test_tactical.py, THEME_STEPS words where a
part is named differently, shots of every screen incl. `theme_shots.py --height=2200`, victory FPS, PR).
Scratch tools: scratchpad/splash_motion.py (splash frames by seeking paused animations), scratchpad/tac_victory.py
<repo> <theme> <out> [w h cpu] (victory FPS + frame strip).
Tactical's kit: gui/themes/tactical/ornaments.jsx (Brackets, Reg, Node, LabelBlock, Hatch, Ruler, RingGauge,
SegBar, Spark, Caption, ScanLine), classes `tx-*` / `tac-*` in gui/themes/tactical.css.

## Done: Archive #146, Tactical #175, Studio #148 merged; 2.15.0 published (Archive and Studio `hidden: true`)

## Tactical start screen (maestro 2026-12-06: "for Tactical we can do better for the animation splash screen")
Branch `ui/tactical-splash` from origin/main 894ecac; commit 06da70e. LoadingScreen slot = splash.jsx + the
"Splash: the boot sequence" block (`.tsp-*`) at the end of tactical.css; mockup `gui/themes/tactical/mockup-splash.html`
(the build skips `mockup*.html`). Sequence: power line, bands part, frame closes in (one scale on `.tsp-corners`),
the military Mellow prints in (stages s1-s4 = art mask ∩ dot holes, s5 = proof; ink under a scan window), lock-on,
leader, tag; console rows from /api/system tick (TACTICAL_SPLASH_FIRST_ROW_MS/ROW_MS), ring arc + count + segments
follow; floor TACTICAL_SPLASH_MIN_MS 1300 (useSplash(onReady, minMs) now also returns `system`).
Learned: a relative url() in an inline custom property resolves against the stylesheet using it; animating
children of a masked element re-applies the mask every frame (52 fps) -> masks on static layers inside moving
wrappers (58 fps after the first frame, p95 16.8 ms; 4x CPU 54.5); a theme CSS may not declare its own custom
properties (test_themes): no per-element --sx/--sy. Scratch tools: tsp_frames.py (fake-clock frames + webp + fps
+ sizes + reduced), tsp_fps*.py, tsp_trace*.py, same_shots.py (Classic/Archive/Studio main vs branch: identical),
gallery_tsp.py. Left: PR with the gallery, CI.

## How to work (what this session learned)
- Shots: `python build_setup.py --frontend-only`, then `python scripts/theme_shots.py <theme> <out>`
  (`--only=05,09`). Classic pixel check: a worktree of origin/main, same script with `classic`, diff PNGs.
- `node_modules`: junction to `.claude/worktrees/main-base/node_modules` (same lockfile).
- Fonts from the local npm cache offline (`npm pack --offline <tarball URL>`).
- A theme's CSS may only set tokens Classic has (tests/test_themes.py). `color-mix(...)` for alpha.
- Shell heredocs with quotes break here: write patch scripts to files (scratchpad) and run them.
- Shared for themes: `CONFIG_SECTIONS`/`CfgDangerModal`, `VaultRootDialogs`/`VaultFolderDialogs`,
  `WrappedModal`, `SyncReport`, the `Victory` slot.
- Local test failures that also fail on main here: 14 browser tests and ~27 pytest (no `mutagen`).
