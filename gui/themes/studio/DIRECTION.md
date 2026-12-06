# Studio — direction

Made with Opus 5.5, max effort.

## The idea in one line
MellowDLP as **a professional media tool set like a Swiss poster**: paper, black ink and one signal blue;
a strict grid; big grotesque type doing the work boxes do elsewhere; hairline rules; the media itself as the
hero; and an audio workstation's **transport** at the bottom that turns a download into a timeline with a
playhead.

## References (what I take from each)
1. **Josef Müller-Brockmann, *Grid Systems in Graphic Design* and his concert posters.** The grid as the
   design: 12 columns, a baseline, type that hangs from rules; asymmetry, flush-left ragged-right.
2. **Neue Grafik (1958–65) and Wim Crouwel's Stedelijk catalogues.** Numbers set huge, captions tiny, the
   contrast between them; page numbers and section numbers as structure, not decoration.
3. **Ableton Live / Teenage Engineering OP-1 (the screens, not the orange).** The transport (play, a
   position readout in big mono digits, a level meter), meters that move with the signal, a timeline with
   a playhead: the bottom bar.
4. **Adobe Lightroom's Library: Grid, Loupe, Filmstrip.** The Vault: thumbnails as the hero, a loupe of the
   focused file with its metadata in columns, a filmstrip; chrome reduced to words.
5. **Dieter Rams / Braun T3 and ET66.** Quiet, exact controls; one colour used only for what you press or
   what is live; round dots as the only round things.
6. **Magazine contents pages (Wallpaper*, Bloomberg Businessweek's index pages).** Navigation as a contents
   list: numbered, set in type, with the current entry marked by a rule; the page's name set huge and
   rotated along the margin like a spine.
7. **Film title sequences by Pablo Ferro / Saul Bass's typographic ones.** Type as motion: words slide
   along their baseline, rules extend, numerals count; nothing bounces.

## Layout and navigation (not Classic's, not Archive's)
- **The margin column (left, 220 px, paper, no panel):** the page's name set huge and rotated 90° up the
  margin like a book's spine; above it the **contents**: `1 Feed 2 Queue 3 Vault 4 Analytics 5 Signal
  6 Config` in plain type, the current entry marked by a black rule that slides to it. No icons, no dark band.
- **The sheet (right):** a 12-column grid, generous margins, hairline rules; each page lays its content on
  the grid with type sizes from one scale (11 / 13 / 16 / 24 / 40 / 72 / 120).
- **The transport (bottom, 56 px):** what the status bar is in this app. Idle: the download folder, free disk
  as a level meter, the tools' health in one word. Downloading: ▶ / ❚❚ / ■, a big mono position readout
  (00:42 elapsed · ETA 01:03), a timeline ruler with a playhead at the progress, the speed as a level
  meter and a scrolling trace.

## Pages
- **Feed · Intake:** the link is a single huge input set in the display face along a rule (the text you
  paste is set big, like a headline); the analyzed video becomes a **spread**: the thumbnail large on the
  left 7 columns, the title set big beside it, the facts in a two-column spec table (format, quality, size,
  free disk), the options as typeset choice lists (the chosen one in ink, the others grey, a blue dot).
- **Queue · Running order:** a timetable: each job a row on a time ruler; the running ones with a playhead
  and their own level meter; numbers in mono.
- **Vault · Library:** folders as a typographic index (name, count set big, size, last sync in columns);
  an open folder as Grid / Loupe / List (Loupe = the focused file large with its metadata, a filmstrip).
- **Analytics · Report:** an annual-report spread: a few huge figures, small multiples of bar charts on one
  baseline, a calendar of days as a dot matrix.
- **Signal · Console:** the SQL as a typeset document with its result table, events as a log column.
- **Config · Preferences:** a long typeset document with numbered sections and a contents list.

## Type
- **Archivo** (variable: width 62–125, weight 100–900, OFL): the display at weight 800 and wide (125) for
  page names and numerals, normal width for text. One family, many voices, as Swiss typography does.
- **JetBrains Mono** (bundled) for the transport's readouts, paths and tables.

## Colour
Paper `#F4F4F1` (a cool, barely warm white, not cream), white sheet `#FFFFFF`, ink `#111111`, greys from the
ink. **One signal colour: blue `#1F3FD6`** (International-Klein-like, white text on it 7:1) for what is live
or chosen. Danger is a red used only for danger.

## Shape and ornaments
No boxes: hairline rules (1 px ink), whitespace and alignment. Round only in dots (live, chosen) and the
transport's buttons. Ornaments are typographic: rules, ticks, section numbers, the rotated spine title,
level meters, a timeline ruler with a playhead, a dot-matrix calendar, crop-free.

## Motion
- Page change: the spine title slides along its baseline, the contents rule slides to the entry, the
  sheet's rules extend from the left (transform: scaleX), text lines rise 6 px, staggered 25 ms.
- Downloading: the playhead moves, the level meter's bars move with the speed, the readout counts.
- Victory: a poster: the item count set at 280 px counts up, the playlist name runs in on its baseline,
  a rule sweeps the page, Mellow's line art draws on once in a corner.
- Mellow never breathes, bobs or floats.
