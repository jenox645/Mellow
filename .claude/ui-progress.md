# UI revamp: progress (design session)

## Rules now (maestro, 2026-12-06)
Stop at 70% weekly (no 5-hour stop; paid extra usage allowed up to the owner's cap). Before any stop: push,
update the PR and this file. Order: 1) Archive #146 (needs-fix), 2) Tactical #112, 3) Studio #148 evidence.
Detailed line art (sleeping/peace/portrait/flower girl/military Mellow) is never a main UI object: only the
start/loading screen, a success moment (victory) or an easter egg. Model/effort at the top of each PR.

## Archive #146: the owner's review (comment on the PR, 2026-11-30) and the plan
Keep: the IDLE halo ring (the "Gundam HUD" look = the whole theme's language from now on: small Japanese
sci-fi tech elements in SVG: HUD rings, ticks, brackets, readouts, status markers), the bottom bar, the FORMATS
radar and GRADE stamp in Analytics, the Queue layout.
Fix (status in brackets):
1. [ ] Remove the big black Mellow from the Feed (and the sleeping art from empty states: HUD standby instead).
2. [ ] Rethink RECRUIT SLOT – EMPTY, the LOADOUT row and the RECORDS/STORAGE/SOURCES/LIBRARY ledger in the
       HUD language (plan: the halo at the top with readouts on callout lines around it; a HUD standby panel).
3. [ ] Archive's own buttons from scratch (shape, states, press, focus), for every button incl. shared ones
       (`.btn` in dialogs, FolderInput's BROWSE): chamfered plate, inner outline, status pip, ink sweep on hover.
4. [ ] New page transition (not the pink sweep + rising blocks): corner brackets lock on, content fades.
5. [ ] Remove the ★★☆ tier stars.
6. [ ] Feed layout distinct from Tactical (no big left panel + form right): centred HUD console.
7. [ ] Custom scrollbars (::-webkit-scrollbar) and sliders / rulers drawn in the theme.
8. [ ] HUD decorations on the Queue and on TALK.
9. [ ] Config scroll-spy: at the bottom the last section is active (Archive and Studio).
10. [ ] Splash: the flower girl (`assets/flower_girl_vector.svg`, copy it to static/art/ in the build),
        drawn on once, then still.
Vault: put the ↻ / ⋮ marks inside each drawer card.
Then: shots, checks, update the PR body/gallery, ask to remove needs-fix (the maestro does labels).

## Then
- Tactical #112: the owner's notes are in the comment on issue #112 (progress line behind the tab icons is
  weird; rework Analytics and Signal; military Mellow `assets/military_mellow_halftone.webp` as the start
  animation; Queue/Config/victory per the issue; add clip and chapter controls to its Intake).
- Studio #148 (draft, branch `ui/78-studio`, stacked on `ui/71-archive-v2`): gallery, motion strips, slop
  check, critique, browser tests, Classic diff. Fix its Config scroll-spy too.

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
