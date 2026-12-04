# UI revamp: progress (design session)

## Where things are
- **Archive (#71):** done, PR https://github.com/jenox645/Mellow/pull/146 (branch `ui/71-archive-v2`,
  `origin/main` merged in). Every page is Archive's own view, every slot is its own (incl. the new
  `Victory` slot), gallery: https://claude.ai/artifact/1q9bUaMkpXU7UQUHhu5E6o (private to the owner).
- **Studio (#78):** not started. **Tactical (#112):** not started (#108 is merged; Tactical's Intake still
  lacks clip start/end and chapter controls: the hook has startTime/endTime/videoChapters/chapterSel…).
- **#119** (Linux title bar, Tauri): not started.

## How to work (what this session learned)
- Shots: `python build_setup.py --frontend-only`, then `python scripts/theme_shots.py <theme> <out>`
  (`--only=05,09`). Classic pixel check: a worktree of origin/main, the same script with `classic`, diff the
  PNGs (only live data differs: clock, free disk, heatmap hour, speed trace, random splash mascot).
- Motion strips: a scratch script took bursts of screenshots (splash, vault entering, download, victory).
- `node_modules`: junction to `.claude/worktrees/main-base/node_modules` (same lockfile).
- Fonts came from the local npm cache offline (`npm pack --offline <tarball URL>`): Archivo and Bodoni Moda
  (variable) are also cached there, candidates for Studio.
- A theme's CSS may only set tokens Classic has (tests/test_themes.py); theme constants are literals in
  rules or JS. `color-mix(in srgb, var(--x) N%, transparent)` for a token with alpha.
- Shell heredocs with quotes break in this environment: write patch scripts to a file and run them.
- Config's sections are exported from pages/config.jsx (`CONFIG_SECTIONS`); the Vault's dialogs are
  `VaultRootDialogs` / `VaultFolderDialogs`; `WrappedModal`, `SyncReport` exported; Victory is a slot.

## Next
1. Studio (#78): Swiss/editorial pro-tool, type and rules instead of boxes; its own views, slots, strip,
   victory, ornament kit, motion; DIRECTION.md + mockup first.
2. Tactical (#112): Queue, Analytics, Signal, Config views + its own Victory (use the slot); add clip and
   chapter controls to its Intake.
