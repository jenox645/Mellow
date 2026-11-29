# UI revamp: progress (design session)

## Where things are
- **Archive (#71):** branch `ui/71-archive-v2`, draft PR https://github.com/jenox645/Mellow/pull/146.
  Done: DIRECTION.md, mockup.html (Feed + Vault), fonts (Dela Gothic One Latin + 21 Japanese chunks,
  Barlow Semi Condensed), tokens in `gui/themes/archive.css`, ornament kit `gui/themes/archive/ornaments.jsx`
  + its CSS. Mockup screenshots: the side-session notes folder, `archive/mock-feed.png`, `mock-vault.png`.
- **Studio (#78), Tactical (#112), #119:** not started.

## Next (Archive), in order
1. `gui/themes/archive/chrome.jsx`: TopBar = ink band, title plate (page name in Dela 30px + Japanese
   name 17px beside it, number block), six slanted tabs `01 FEED … 06 CONFIG` (mono number above the
   label; no tiny kanji under tabs: Dela kanji under ~14px turn into blobs), pink marker sliding under
   the chosen tab, `? GUIDE` key. Sidebar = nothing (return null), StatusBar = 28px ink bulletin strip,
   PageFrame = field grid + `+` marks. Read Classic's props in `gui/components/chrome.jsx` and
   Tactical's `gui/themes/tactical/chrome.jsx` for the pattern. Register in `gui/themes/slots.jsx`.
2. Views (`pages: {...}`): feed, vault first (as in mockup.html), then queue, analytics, signal, config.
   Read each `<page>-logic.js` hook's return value and Classic's view for what must stay reachable.
3. Splash (sleeping line art) and victory (peace line art + Seal). The line art is filled paths:
   "draw on" = a clip/mask wipe, once.
4. Evidence: screenshots of every screen via Playwright on tests/browser fixtures, recordings, slop
   check, critique; Classic pixel-identical; npm test / lint / ruff / pytest / browser tests.

## Notes
- `node_modules` is missing in this worktree: run `npm ci` before `npm test` / `npm run lint`
  (an `npx eslint` without it tried to fetch eslint).
- Fonts came from the local npm cache offline (`npm pack --offline <tarball URL>`): Archivo and
  Bodoni Moda (variable) are cached there too, candidates for Studio.
- Tokens: any `--x:` in archive.css must be a token Classic has (tests/test_themes.py), so theme-only
  constants are literals in rules (the 12° slant) or JS (`SLANT` in ornaments.jsx).
