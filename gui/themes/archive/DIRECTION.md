# Archive — direction

Made with Opus 5.5, max effort. Replaces the rejected first attempt (#87: pills, rounded white cards,
Nunito, sky blue + yellow, a bottom dock, Classic's pages recoloured). Nothing of it is kept.

## After the owner's review (2026-11-30)
The owner kept the IDLE halo ("the custom Gundam HUD thingy") and asked for that language everywhere: small
Japanese sci-fi instruments drawn in SVG (HUD rings, ticks, corner brackets, readouts on callout lines, status
markers, reticles). The Feed is now a centred console (the halo with its readouts) over a column of HUD frames;
buttons are Archive's own chamfered plates; the page change is a bracket lock-on with a decoding title; the
detailed line art only appears in moments (the flower girl on the splash, Mellow's peace sign on the victory).
The sections below are the first direction; where they disagree, this paragraph wins.

## The idea in one line
MellowDLP as the **menus of a bright Japanese school game**: a white, airy office of the student
council where every screen is a game menu with a job (Recruit, Formation, Archive cabinet, Report card,
Talk, Settings), built from **slanted shapes, halo rings and stamped paper**, drawn in one navy ink with one
magenta-pink accent. Mellow is the character on screen; the instruments are her halo.

## References (what I take from each)
1. **Blue Archive — Recruitment and Formation screens.** The slant: every button, tab and title plate is a
   parallelogram at one angle (here 12°). Formation's row of tall character slots becomes the Queue's
   worker slots. Bright white field, lots of air.
2. **Blue Archive — halos.** Each student's halo is a geometric ring with notches, pips and broken arcs.
   Archive's ring gauge (progress, disk, worker load) is drawn as a halo: an arc that fills, notch ticks, small
   triangular pips, a broken outer arc. The halo sits beside Mellow, never over her.
3. **Blue Archive — MomoTalk.** The messenger list (unread counts, timestamps, a thread view) is the model
   for Signal's live event stream: events read as a conversation log of the app, with square-cut speech
   tags, not rounded bubbles.
4. **Heaven Burns Red / Uma Musume — result and training screens.** Big rank letters and stamped
   results, stats as tick bars with a value at the end: the victory screen's result sheet and grade.
5. **Japanese school paperwork (成績表 report cards, 出席簿 attendance books, hanko seals).** Analytics is
   a report card: a grid of boxed figures, an attendance sheet of days (downloads per day as stamped
   cells), a round red-ink seal for "complete". The paper rules and box grids replace dashboard cards.
6. **NIKKE — Inventory / Outpost menus.** Functional density inside the airy frame: compact technical
   labels, solid selected tab, numbered rows, a thin black band top and bottom.
7. **Zenless Zone Zero — menus.** The confidence of huge display type cut by slanted plates and a
   halftone-free flat graphic language; type as image.
8. **Film FUI (the owner's white reference: dotted grid, `+` marks, crop corners, black label blocks with
   big numerals).** The background is a faint sky grid with `+` registration marks; every block has crop
   corners; numbered label blocks (`01 RECRUIT 募集`) head each section.

## Layout and navigation (not Classic's: no left sidebar, no card grid, no dock)
- **Top band (ink navy, 64 px):** at the left, the screen's **title plate**: a slanted white parallelogram
  cut into the band holding the page name in Dela Gothic One (28 px) and its Japanese name small under it.
  At the right, the **menu**: six slanted tabs `01 FEED · 02 QUEUE · 03 VAULT · 04 ANALYTICS · 05 SIGNAL ·
  06 CONFIG` (the app's page names, so the GUIDE and the docs still match; the plate names the screen in
  this app's world: RECRUIT, FORMATION, ARCHIVE, REPORT CARD, TALK, SETTINGS). The chosen tab is solid white
  with ink text; a pink marker slides under it. `? GUIDE` sits at the far right as a slanted key. On a small
  window the plate's line, then its Japanese name and the tab numbers give way so every tab stays.
- **Field:** white with a faint sky-grey 24 px grid and `+` marks at every fourth crossing. Content is
  laid out on slanted columns, with large empty space; fewer, bigger things per screen.
- **Bottom band (ink navy, 28 px) = the bulletin strip:** idle it says one quiet line (the download folder,
  short, clickable; free disk as a small slanted segment gauge; one health mark that speaks up only when
  something needs doing). While downloading, a pink progress line runs along the window's bottom edge, the
  strip shows the title, items left, ETA and a scrolling speed sparkline.

## Pages
- **Feed = RECRUIT 募集.** Left 40 %: Mellow's art standing large on the field with her halo ring
  instrument beside her (idle: an empty halo; downloading: it fills). Right: the link goes into a long
  slanted input plate with a big slanted ANALYZE key. An analyzed video becomes a **recruit ticket**: a
  cut-corner frame with the thumbnail, the file name in Dela Gothic, figures in mono, the quality shown as
  a **rarity tier** (★★★ 2160p…) above the slanted quality tabs, VIDEO / AUDIO as two big slanted
  plates, then DOWNLOAD as the largest slanted key on screen. A playlist becomes a numbered roster.
- **Queue = FORMATION 編成.** The running jobs are tall **slots** side by side (as many as the workers),
  each with its own halo, title, speed figure and chevron progress; empty slots show `EMPTY SLOT` and a
  dashed outline. Below, the waiting jobs as a numbered roster with slanted index numbers.
- **Vault = ARCHIVE CABINET 保管庫.** Left: a cabinet of **drawers**, one per folder: index number, name,
  file count in big numerals, sync state mark, a drawer pull line. Right: the open drawer: files on a
  contact sheet with cut corners (SM/MD/LG) or the numbered ☰ list. The sync dialog is a form sheet.
- **Analytics = REPORT CARD 成績表.** A boxed report-card grid of totals, an attendance sheet of days,
  a hexagon chart of the formats, the top sources as tick bars, a seal.
- **Signal = TALK 連絡.** Left: the conversations (live events, webhooks, SQL); right: the thread,
  events as square-cut speech tags with time stamps; SQL as a note being written with its answer table.
- **Config = SETTINGS 設定.** A school form: vertical slanted index tabs at the left for the sections,
  form rows with boxed fields and underlines at the right; APPEARANCE shows the themes as slanted plates.

## Type
- **Dela Gothic One** (OFL): page titles, big numerals, the Japanese names. Heavy, square, poster-like
  Japanese gothic: character without being rounded.
- **Barlow Semi Condensed** (OFL), 500–800, italic for tabs and keys (the slant again), upright for body.
- **JetBrains Mono** (OFL, bundled) for figures, paths and micro-labels, tabular.
- Micro-labels 9.5–10 px tracked caps; numerals up to 64 px. Japanese names quiet but never under 14 px:
  Dela Gothic One is so heavy that its kanji turn into blobs below that (found in the mockup), so they sit
  beside the English names instead of under the tabs.

## Colour
- Field `#F6F8FB`, paper `#FFFFFF`, rules and grid in cool grey, **ink navy `#141C33`** for text, lines and
  the two bands.
- **One accent: halo pink `#D41F6B`** (white text on it 5:1): the live state, the main action, the
  selection, the progress line. Under 5 % of the surface.
- Danger is a deep red `#B42318`, always with the hatched band and the `!` triangle, never alone.
- No yellow, no sky blue fills, no gradients, no glow, no shadows except a 1 px offset ink shadow on keys.

## Shape
Zero radius. Parallelograms at 12° (`clip-path` / SVG) for keys, tabs and plates; frames with one cut
corner (the top right, 12 px) plus crop corners; 1.25 px ink rules. Round only in the halo rings and the
seal, which are instruments.

## Ornament kit (`ornaments.jsx`)
Halo ring gauge · slant plate · cut-corner frame with crop marks · `+` registration mark · numbered label
block · hatched band · seal stamp · rarity tier · tick ruler · chevron run · sparkline box · drawer pull.

## Motion
- Enter: the title plate slides in along its slant (translateX + opacity), the menu marker slides to the
  tab, frames' crop corners snap from 6 px out to their place, rules draw on (dashoffset), staggered 30 ms.
- Downloading: the halo fills and its notch ring turns slowly (transform), chevrons run, numerals roll,
  the bottom line advances.
- Press: keys sink 1 px onto their ink shadow. Hover: a slant marker extends under the item.
- Victory: a result sheet slides in on a slant, the round seal stamps down (scale 1.4 → 1, opacity), Mellow's
  peace-sign line art draws on once, the counts roll up. Transforms, opacity and dashoffset only.
- Splash: Mellow asleep (her sleeping line art) draws on, then the menu bands close in.
- Screens: the blocks of a screen come in 30 ms apart (260 ms each, 120 ms at most): a tool used all day
  must not make anyone wait through choreography; the label blocks unfold from their number plates.
- Mellow never breathes, bobs or floats.
