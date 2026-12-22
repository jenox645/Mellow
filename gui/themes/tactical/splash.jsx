// Theme Tactical's start screen (the LoadingScreen slot): a boot sequence of about 3 s, calm enough to
// read. A monitor powers on (a line across the dark, the bands part to the edges, the corners close in),
// the bearing ring draws on behind her (its line, then its ticks one after another, the bearings with
// them), the military Mellow prints in slowly through four ever finer dot screens, the full proof, a scan
// pass inks her, a lock-on closes on her face and a leader runs to her tag; the console ticks through the
// real boot (the server, ffmpeg, yt-dlp, the JS runtime, the library's database), its bar and the ring's
// arc fill one segment at a time (never ahead of the log) until STANDBY turns LAUNCH READY, which holds a
// moment before the app opens. She never moves after she has appeared. What it waits for is Classic's
// (useSplash: the floor, click to skip, the server check, the 401 answer); the CSS is the "Splash: the
// boot sequence" block in tactical.css (mocked up first in mockup-splash.html).
'use strict';

import { useSplash } from '../../components/loading.jsx';
import { t } from '../../lib/i18n.js';
import { fmtBytes } from '../../lib/util.js';
import {
  LOADING_MIN_MS,
  TACTICAL_SPLASH_SEGMENTS as SEGMENTS, TACTICAL_SPLASH_MIN_MS as MIN_MS,
  TACTICAL_SPLASH_FIRST_ROW_MS as FIRST_ROW_MS, TACTICAL_SPLASH_ROW_MS as ROW_MS,
  TACTICAL_SPLASH_FILL_FROM_MS as FILL_FROM_MS, TACTICAL_SPLASH_FILL_TO_MS as FILL_TO_MS,
  TACTICAL_SPLASH_FILL_GAP_MS as FILL_GAP_MS,
} from '../../lib/constants.js';

const PRINT_STAGES = 5;    // she prints in: four dot screens, each finer than the last, then the full proof
const RING_LABELS = Array.from({ length: 12 }, (_, i) => i * 30);

// One row per part of the boot: its value once the answer is in (null: still waiting), and whether it
// is well (ok) or needs a look later (warn: no ffmpeg, no JS runtime…). Nothing here holds the app up.
function bootRows(system, attempts) {
  const gaveUp = !system && attempts >= 5;
  const none = gaveUp ? t('tactical.splash.noAnswer') : null;
  const rt = system && system.js_runtime;
  return [
    { label: t('tactical.splash.interface'), value: t('tactical.splash.loaded'), ok: true },
    { label: t('tactical.splash.backend'), value: system ? t('tactical.splash.online', { version: system.app_version }) : none, ok: !!system,
      waiting: attempts ? t('tactical.splash.retry', { count: attempts }) : t('tactical.splash.connecting') },
    { label: 'FFMPEG', value: system ? (system.ffmpeg ? t('tactical.splash.found') : t('tactical.splash.missing')) : none, ok: !!(system && system.ffmpeg) },
    { label: 'YT-DLP', value: system ? (system.ytdlp_version || t('tactical.splash.unknown')) : none, ok: !!(system && system.ytdlp_version) },
    { label: t('tactical.splash.jsRuntime'), value: system ? (rt ? (rt.name + ' ' + (rt.version || '')).trim().toUpperCase() : t('tactical.splash.none')) : none,
      ok: !!(rt && rt.supported) },
    // the library's database (its size comes with the server's answer: a count of its records would
    // wait for a cold database query, which can take longer than this whole screen)
    { label: t('tactical.splash.libraryDb'), value: system ? (system.db_size_bytes != null ? t('tactical.splash.openSize', { size: fmtBytes(system.db_size_bytes) }) : t('tactical.splash.open')) : none,
      ok: !!system },
  ];
}

// Steps through `total` items one after the other: item i comes at its slot (ms after the start) at the
// earliest, `gap` ms after the one before, and only once it is available (its answer is in), so a fast
// boot still reads as a sequence and a late answer is caught up one item at a time, never in a jump. With
// reduced motion (`instant`) every available item is there at once.
function useSteps(total, available, slot, gap, instant) {
  const can = Math.min(total, available);
  const [done, setDone] = React.useState(0);
  const start = React.useRef(window.performance.now());
  const last = React.useRef(-Infinity);
  React.useEffect(() => {
    if (instant || done >= can) return undefined;
    const now = window.performance.now() - start.current;
    const at = Math.max(slot(done), last.current + gap);
    const t = setTimeout(() => {
      last.current = window.performance.now() - start.current;
      setDone(n => n + 1);
    }, Math.max(0, at - now));
    return () => clearTimeout(t);
  }, [done, can, slot, gap, instant]);
  return instant ? can : done;
}

// The log's rows: the first at FIRST_ROW_MS, then one every ROW_MS. The bar's segments: spread over
// FILL_FROM_MS…FILL_TO_MS, each also waiting for its part of the log (four segments a row)
const rowSlot = i => FIRST_ROW_MS + i * ROW_MS;
const segSlot = i => FILL_FROM_MS + (i + 1) * (FILL_TO_MS - FILL_FROM_MS) / SEGMENTS;

// T+ seconds since the start, written straight into its node (no re-render of the screen per frame)
function Clock() {
  const ref = React.useRef(null);
  React.useEffect(() => {
    const t0 = window.performance.now();
    let raf = 0;
    const tick = () => {
      if (ref.current) ref.current.textContent = ((window.performance.now() - t0) / 1000).toFixed(2);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <span className="tsp-clock">T+<b ref={ref}>0.00</b> S</span>;
}

// The dotted field with + registration marks every 120 px (static: a tick never re-renders it)
const Grid = React.memo(function Grid() {
  const dots = [];
  for (let x = 24; x < 120; x += 24) for (let y = 24; y < 120; y += 24) dots.push(<circle key={x + '-' + y} cx={x} cy={y} r="0.9" />);
  return (
    <svg className="tsp-grid" aria-hidden="true">
      <defs>
        <pattern id="tsp-grid" width="120" height="120" patternUnits="userSpaceOnUse">
          <g>{dots}</g>
          <path d="M0 -6V6M-6 0H6M120 -6V6M114 0H126M0 114V126M-6 120H6M120 114V126M114 120H126" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill="url(#tsp-grid)" />
    </svg>
  );
});

// A tick ring that draws on one tick after another: its dash pattern is its ticks (in degrees: the circle
// has pathLength 360) followed by a 360° gap, and its dashoffset steps from 360 to 0 one tick period at a
// time (steps() in tactical.css), so each tick appears where it stays
function tickDashes(count, dash) {
  const period = 360 / count;
  const parts = [];
  for (let k = 0; k < count; k++) parts.push(dash, period - dash + (k === count - 1 ? 360 : 0));
  return parts.map(v => +v.toFixed(3)).join(' ');
}
const MINOR_DASH = tickDashes(72, 0.24);   // every 5°
const MAJOR_DASH = tickDashes(12, 0.35);   // every 30°, with the bearings

// The bearing ring behind her head, one SVG per moving part so each draws or turns as a layer of its own
// (an animated circle inside one big SVG repaints all of it, every frame): the outer line draws on, the
// ticks draw on one after another from 000 with the bearings, the dotted inner ring turns into place; the
// accent arc is the boot's progress (0…1) on a track that draws on too
const RING_BOX = '-300 -300 600 600';
const RingParts = React.memo(function RingParts() {
  return (
    <>
      <svg className="tsp-ring-l tsp-ring-ticks" viewBox={RING_BOX}>
        <circle className="tsp-r-minor" r="262" pathLength="360" strokeDasharray={MINOR_DASH} transform="rotate(-90.12)" />
        <circle className="tsp-r-major" r="263" pathLength="360" strokeDasharray={MAJOR_DASH} transform="rotate(-90.17)" />
      </svg>
      <svg className="tsp-ring-l tsp-ring-in" viewBox={RING_BOX}><circle className="tsp-r-in" r="214" /></svg>
      <svg className="tsp-ring-l tsp-ring-out" viewBox={RING_BOX}><circle className="tsp-r-out" r="250" pathLength="1" /></svg>
      <svg className="tsp-ring-l tsp-ring-marks" viewBox={RING_BOX}>
        {RING_LABELS.map((d, i) => {
          const a = (d - 90) * Math.PI / 180;
          return <text key={d} x={(Math.cos(a) * 286).toFixed(1)} y={(Math.sin(a) * 286).toFixed(1)} style={{ '--i': i }}>{String(d).padStart(3, '0')}</text>;
        })}
        {[0, 90, 180, 270].map(d => <path key={d} className="tsp-r-tri" d="M0 -246 L-7 -232 L7 -232 Z" transform={'rotate(' + d + ')'} style={{ '--i': d / 30 }} />)}
      </svg>
    </>
  );
});

function Ring({ progress }) {
  return (
    <div className="tsp-ring" aria-hidden="true">
      <RingParts />
      <svg className="tsp-ring-l tsp-ring-arc" viewBox={RING_BOX}>
        <circle className="tsp-r-track" r="236" pathLength="1" />
        <circle className="tsp-r-arc" r="236" pathLength="1" style={{ strokeDashoffset: 1 - progress }} />
      </svg>
    </div>
  );
}

// The military Mellow (the owner's halftone, assets/military_mellow_halftone.webp, a mask in tactical.css
// that tints her the theme's ink): printed in through ever finer dot screens, inked by the scan pass, then
// the lock-on and her tag. After that nothing on her moves.
const Art = React.memo(function Art() {
  return (
    <>
      <div className="tsp-art">
        {Array.from({ length: PRINT_STAGES }, (_, k) => <span key={k} className={'tsp-stage s' + (k + 1)}><i /></span>)}
        <span className="tsp-win"><span className="tsp-hold"><i className="tsp-ink" /></span></span>
      </div>
      <span className="tsp-scan" />
      <span className="tsp-lock"><i className="tl" /><i className="tr" /><i className="bl" /><i className="br" /><b>LOCK</b></span>
      {/* the leader from her to the tag, in the figure's 900 × 961 units (its box is just the line's) */}
      <svg className="tsp-leader" viewBox="52 44 396 84">
        <path d="M440 120 L380 56 L64 56" pathLength="1" />
        <rect x="58" y="50" width="12" height="12" />
      </svg>
    </>
  );
});

function Operator({ progress, ready }) {
  return (
    <figure className="tsp-op" aria-hidden="true">
      <Ring progress={progress} />
      <Art />
      <div className="tsp-tag">
        <div className="tsp-tag-jp">作戦要員</div>
        <div><span>{t('tactical.splash.operator')}</span><b>MELLOW</b></div>
        <div><span>{t('tactical.splash.unit')}</span><b>DLP-01</b></div>
        <div><span>{t('tactical.splash.status')}</span><b className={ready ? 'ok' : 'wait'}>{ready ? t('tactical.splash.ready') : t('tactical.splash.standby')}</b></div>
      </div>
    </figure>
  );
}

// The black bands that part to the edges: the console's name and the boot clock; the unit and a 3 s ruler
// (a mark every 0.1 s, a long one every second) whose marker runs along it (an element of its own, so it
// slides on the compositor)
const TopBand = React.memo(function TopBand() {
  return (
    <header className="tsp-band top">
      <span>MELLOWDLP <em>//</em> OPS CONSOLE</span>
      <span className="tsp-band-jp">起動シークエンス <em>·</em> {t('tactical.splash.bootSequence')}</span>
      <Clock />
    </header>
  );
});

const BottomBand = React.memo(function BottomBand() {
  return (
    <footer className="tsp-band bottom">
      <span>{t('tactical.splash.unit')} DLP-01 <em>·</em> {t('tactical.splash.localServer')}</span>
      <span className="tsp-ruler" aria-hidden="true">
        <svg viewBox="0 0 400 14" preserveAspectRatio="none">
          {Array.from({ length: 31 }, (_, i) => {
            const x = +(i * 400 / 30).toFixed(2);
            return <line key={i} x1={x} x2={x} y1={i % 10 ? 9 : 3} y2="14" />;
          })}
        </svg>
        <span className="tsp-ruler-run"><i /></span>
      </span>
      <span>0.0 — 3.0 S</span>
    </footer>
  );
});

function SignedOut({ signedOut }) {
  return (
    <div className="tac-boot tac-boot-denied">
      <div className="tac-boot-box">
        <div className="tac-boot-top"><span>MELLOWDLP // OPS CONSOLE</span><span>{t('tactical.splash.noSession')}</span></div>
        <div className="tac-boot-title">{t('tactical.splash.notSignedIn')}</div>
        <div className="tac-boot-msg">
          {t('tactical.splash.notOpened')}
        </div>
        {signedOut.download && (
          <div className="tac-boot-msg">
            {t('tactical.splash.stillNot')}{' '}
            <a href={signedOut.download} target="_blank" rel="noreferrer">
              {signedOut.download.replace(/^https:\/\//, '')}
            </a>
          </div>
        )}
      </div>
    </div>
  );
}

export function TacticalLoadingScreen({ onReady }) {
  // With reduced motion nothing plays (tactical.css shows the settled frame), so nothing is waited for
  // either: each row is there as soon as its answer is, and the floor is Classic's
  const [reduced] = React.useState(() => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches));
  const { attempts, signedOut, skip, system } = useSplash(onReady, reduced ? LOADING_MIN_MS : MIN_MS);
  const rows = bootRows(system, attempts);
  const known = rows.findIndex(r => r.value == null);
  const ticked = useSteps(rows.length, known < 0 ? rows.length : known, rowSlot, ROW_MS, reduced);
  const lit = useSteps(SEGMENTS, Math.round(ticked / rows.length * SEGMENTS), segSlot, FILL_GAP_MS, reduced);
  if (signedOut) return <SignedOut signedOut={signedOut} />;

  const progress = lit / SEGMENTS;
  const ready = lit === SEGMENTS;
  return (
    <div className={'tsp' + (ready ? ' ready' : '')} onClick={skip} title={t('tactical.splash.skip')}>
      <div className="tsp-power" />
      <Grid />
      <div className="tsp-corners"><i className="tsp-corner tl" /><i className="tsp-corner tr" /><i className="tsp-corner bl" /><i className="tsp-corner br" /></div>
      <Operator progress={progress} ready={ready} />
      <TopBand />
      <section className="tsp-console">
        <div className="tsp-kicker"><span>SYS//BOOT</span><i /><span>DLP-01</span></div>
        <div className="tsp-head">
          <div>
            <div className="tsp-title">MELLOW<span>DLP</span></div>
            <div className="tsp-sub">汎用ダウンロード機 <em>·</em> {system ? 'v' + system.app_version : t('tactical.splash.starting')}</div>
          </div>
          <div className="tsp-count"><b>{String(ticked).padStart(2, '0')}</b><span style={{ whiteSpace: 'pre-line' }}>{t('tactical.splash.systemsOnline')}</span></div>
        </div>
        <div className="tsp-hazard">
          <span className="tsp-hz wait">{t('tactical.splash.waiting')} <em>待機中</em></span>
          <span className="tsp-hz go">{t('tactical.splash.launchReady')} <em>発進可能</em></span>
        </div>
        <ol className="tsp-log">
          {rows.map((r, i) => {
            const shown = i < ticked;
            return (
              <li key={r.label} className={shown ? (r.ok ? 'ok' : 'warn') : 'wait'} style={{ '--i': i }}>
                <span>{String(i + 1).padStart(2, '0')}</span><span>{r.label}</span><i />
                <b>{shown ? r.value : (r.waiting || '· · ·')}</b><u />
              </li>
            );
          })}
        </ol>
        <div className="tsp-seg" aria-hidden="true">
          {Array.from({ length: SEGMENTS }, (_, i) => <i key={i} className={i < lit ? 'on' : ''} />)}
        </div>
        <div className="tsp-foot"><span>{t('tactical.splash.skipAnywhere')}</span><span>{t('tactical.splash.linkTo', { host: window.location.host || 'LOCAL' })}</span></div>
      </section>
      <BottomBand />
    </div>
  );
}
