# UI revamp: progress (design session)

## Where things are
- **Archive (#71):** done, PR https://github.com/jenox645/Mellow/pull/146 (ready for review; branch
  `ui/71-archive-v2`, `origin/main` merged in). Gallery: https://claude.ai/artifact/1q9bUaMkpXU7UQUHhu5E6o
- **Studio (#78):** built, draft PR (branch `ui/78-studio`, stacked on `ui/71-archive-v2`: retarget to
  `main` once #146 merges). Theme id in the three lists, tokens, Archivo, DIRECTION.md, mockup.html, ornament
  kit, its own window (margin contents + rotated spine, sheet with a 12-column ruler, the transport bar,
  splash, victory poster) and its own views of all six pages. Screens shot and checked by eye.
- **Tactical (#112):** not started. #119 (Linux title bar): not started.

## Studio: what's left before it leaves draft
1. Evidence: gallery artifact (screens from `python scripts/theme_shots.py studio <out>`; the list view needs
   the script to click `List` too), motion strips (`side-session-notes/.../theme_motion_strips.py`, its
   nav selector now includes `.st-entry`), the slop check, impeccable critique/audit notes in the PR.
2. Checks on the branch: `npm test`, `npm run lint`, `ruff`, pytest, browser tests (compare failures with
   `main`: on this machine 14 browser tests fail on `main` too, no `mutagen`), Classic pixel diff.
3. Polish seen in the shots: the shared modal internals (sync dialog) still use Classic's chip classes in
   Studio's tokens; the Library's LG grid could become a real Loupe (large focused file + filmstrip).

## How to work (what this session learned)
- Shots: `python build_setup.py --frontend-only`, then `python scripts/theme_shots.py <theme> <out>`
  (`--only=05,09`). Classic pixel check: a worktree of origin/main, same script with `classic`, diff PNGs
  (only live data differs: clock, free disk, heatmap hour, speed trace, random splash mascot).
- `node_modules`: junction to `.claude/worktrees/main-base/node_modules` (same lockfile).
- Fonts came from the local npm cache offline (`npm pack --offline <tarball URL>`).
- A theme's CSS may only set tokens Classic has (tests/test_themes.py); theme constants are literals in
  rules or JS. `color-mix(in srgb, var(--x) N%, transparent)` for a token with alpha.
- Shell heredocs with quotes break here: write patch scripts to files and run them.
- Shared for themes: Config sections (`CONFIG_SECTIONS`, `CfgDangerModal`), the Vault's dialogs
  (`VaultRootDialogs` / `VaultFolderDialogs`), `WrappedModal`, `SyncReport`, the `Victory` slot.
- Starting a separate session for a theme was refused by the permission classifier: do the work here.

## Next
1. Finish Studio's evidence and checks (above), mark its PR ready.
2. Tactical (#112): Queue, Analytics, Signal, Config views + its own Victory (the slot exists); add clip
   start/end and chapter controls to its Intake.
