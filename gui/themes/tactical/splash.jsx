// Theme Tactical's start screen (the LoadingScreen slot): a boot sequence. A monitor powers on (a line
// across the dark, the bands part to the edges, the corners snap), the military Mellow prints in as a
// halftone and is inked by a scan pass, a lock-on closes on her face; the console ticks through the real
// boot (the server, ffmpeg, yt-dlp, the JS runtime, the library's database) and its ring, count and bar
// follow it until STANDBY turns LAUNCH READY. She never moves after she has appeared. What it waits for
// is Classic's (useSplash: the floor, click to skip, the server check, the 401 answer); the CSS is the
// "Splash: the boot sequence" block in tactical.css (mocked up first in mockup-splash.html).
'use strict';

import { useSplash } from '../../components/loading.jsx';
import { fmtBytes } from '../../lib/util.js';
import {
  TACTICAL_SPLASH_SEGMENTS as SEGMENTS, TACTICAL_SPLASH_MIN_MS as MIN_MS,
  TACTICAL_SPLASH_FIRST_ROW_MS as FIRST_ROW_MS, TACTICAL_SPLASH_ROW_MS as ROW_MS,
} from '../../lib/constants.js';

const PRINT_STAGES = 5;    // she prints in: four dot screens, each finer than the last, then the full proof
const RING_LABELS = Array.from({ length: 12 }, (_, i) => i * 30);

// One row per part of the boot: its value once the answer is in (null: still waiting), and whether it
// is well (ok) or needs a look later (warn: no ffmpeg, no JS runtime…). Nothing here holds the app up.
function bootRows(system, attempts) {
  const gaveUp = !system && attempts >= 5;
  const none = gaveUp ? 'NO ANSWER' : null;
  const rt = system && system.js_runtime;
  return [
    { label: 'INTERFACE', value: 'LOADED', ok: true },
    { label: 'BACKEND', value: system ? 'v' + system.app_version + ' ONLINE' : none, ok: !!system,
      waiting: attempts ? 'RETRY ' + attempts + '/5' : 'CONNECTING' },
    { label: 'FFMPEG', value: system ? (system.ffmpeg ? 'FOUND' : 'MISSING') : none, ok: !!(system && system.ffmpeg) },
    { label: 'YT-DLP', value: system ? (system.ytdlp_version || 'UNKNOWN') : none, ok: !!(system && system.ytdlp_version) },
    { label: 'JS RUNTIME', value: system ? (rt ? (rt.name + ' ' + (rt.version || '')).trim().toUpperCase() : 'NONE') : none,
      ok: !!(rt && rt.supported) },
    // the library's database (its size comes with the server's answer: a count of its records would
    // wait for a cold database query, which can take longer than this whole screen)
    { label: 'LIBRARY DB', value: system ? (system.db_size_bytes != null ? fmtBytes(system.db_size_bytes) + ' OPEN' : 'OPEN') : none,
      ok: !!system },
  ];
}

// Rows tick in one after the other, each once its answer is in, never sooner than FIRST_ROW_MS after the
// start and ROW_MS after the row before (so a fast boot still reads as a sequence)
function useTicked(rows) {
  const known = rows.findIndex(r => r.value == null);
  const ready = known < 0 ? rows.length : known;
  const [ticked, setTicked] = React.useState(0);
  const start = React.useRef(window.performance.now());
  const last = React.useRef(-Infinity);
  React.useEffect(() => {
    if (ticked >= ready) return undefined;
    const now = window.performance.now() - start.current;
    const at = Math.max(FIRST_ROW_MS + ticked * ROW_MS, last.current + ROW_MS);
    const t = setTimeout(() => {
      last.current = window.performance.now() - start.current;
      setTicked(n => n + 1);
    }, Math.max(0, at - now));
    return () => clearTimeout(t);
  }, [ticked, ready]);
  return ticked;
}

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

// The bearing ring behind her head, one SVG per moving part so each turns or fades as a layer of its own
// (an animated circle inside one big SVG repaints all of it, every frame): the tick rings and the dotted
// inner ring turn into place, the outer line draws on, the bearings fade in; the accent arc is the boot's
// progress (0…1)
const RING_BOX = '-300 -300 600 600';
const RingParts = React.memo(function RingParts() {
  return (
    <>
      <svg className="tsp-ring-l tsp-ring-ticks" viewBox={RING_BOX}>
        <circle className="tsp-r-minor" r="262" />
        <circle className="tsp-r-major" r="263" />
      </svg>
      <svg className="tsp-ring-l tsp-ring-in" viewBox={RING_BOX}><circle className="tsp-r-in" r="214" /></svg>
      <svg className="tsp-ring-l tsp-ring-out" viewBox={RING_BOX}><circle className="tsp-r-out" r="250" pathLength="1" /></svg>
      <svg className="tsp-ring-l tsp-ring-marks" viewBox={RING_BOX}>
        {RING_LABELS.map(d => {
          const a = (d - 90) * Math.PI / 180;
          return <text key={d} x={(Math.cos(a) * 286).toFixed(1)} y={(Math.sin(a) * 286).toFixed(1)}>{String(d).padStart(3, '0')}</text>;
        })}
        {[0, 90, 180, 270].map(d => <path key={d} className="tsp-r-tri" d="M0 -246 L-7 -232 L7 -232 Z" transform={'rotate(' + d + ')'} />)}
      </svg>
    </>
  );
});

function Ring({ progress }) {
  return (
    <div className="tsp-ring" aria-hidden="true">
      <RingParts />
      <svg className="tsp-ring-l tsp-ring-arc" viewBox={RING_BOX}>
        <circle className="tsp-r-track" r="236" />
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
        <div><span>OPERATOR</span><b>MELLOW</b></div>
        <div><span>UNIT</span><b>DLP-01</b></div>
        <div><span>STATUS</span><b className={ready ? 'ok' : 'wait'}>{ready ? 'READY' : 'STANDBY'}</b></div>
      </div>
    </figure>
  );
}

// The black bands that part to the edges: the console's name and the boot clock; the unit and a 2 s ruler
// whose marker runs along it (an element of its own, so it slides on the compositor)
const TopBand = React.memo(function TopBand() {
  return (
    <header className="tsp-band top">
      <span>MELLOWDLP <em>//</em> OPS CONSOLE</span>
      <span className="tsp-band-jp">起動シークエンス <em>·</em> BOOT SEQUENCE</span>
      <Clock />
    </header>
  );
});

const BottomBand = React.memo(function BottomBand() {
  return (
    <footer className="tsp-band bottom">
      <span>UNIT DLP-01 <em>·</em> LOCAL SERVER</span>
      <span className="tsp-ruler" aria-hidden="true">
        <svg viewBox="0 0 400 14" preserveAspectRatio="none">
          {Array.from({ length: 41 }, (_, i) => <line key={i} x1={i * 10} x2={i * 10} y1={i % 10 ? 9 : 3} y2="14" />)}
        </svg>
        <span className="tsp-ruler-run"><i /></span>
      </span>
      <span>0.0 — 2.0 S</span>
    </footer>
  );
});

function SignedOut({ signedOut }) {
  return (
    <div className="tac-boot tac-boot-denied">
      <div className="tac-boot-box">
        <div className="tac-boot-top"><span>MELLOWDLP // OPS CONSOLE</span><span>NO SESSION</span></div>
        <div className="tac-boot-title">NOT SIGNED IN</div>
        <div className="tac-boot-msg">
          This page wasn't opened by MellowDLP, or MellowDLP has restarted since.
          Open MellowDLP from its icon: it opens a signed-in window.
        </div>
        {signedOut.download && (
          <div className="tac-boot-msg">
            Still not working? Get the latest MellowDLP:{' '}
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
  const { attempts, signedOut, skip, system } = useSplash(onReady, MIN_MS);
  const rows = bootRows(system, attempts);
  const ticked = useTicked(rows);
  if (signedOut) return <SignedOut signedOut={signedOut} />;

  const progress = ticked / rows.length;
  const ready = ticked === rows.length;
  const lit = Math.round(progress * SEGMENTS);
  return (
    <div className={'tsp' + (ready ? ' ready' : '')} onClick={skip} title="Click to skip">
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
            <div className="tsp-sub">汎用ダウンロード機 <em>·</em> {system ? 'v' + system.app_version : 'STARTING'}</div>
          </div>
          <div className="tsp-count"><b>{String(ticked).padStart(2, '0')}</b><span>SYSTEMS<br />ONLINE</span></div>
        </div>
        <div className="tsp-hazard">
          <span className="tsp-hz wait">STANDBY <em>待機中</em></span>
          <span className="tsp-hz go">LAUNCH READY <em>発進可能</em></span>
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
          {Array.from({ length: SEGMENTS }, (_, i) => <i key={i} className={i < lit ? 'on' : ''} style={{ '--n': i % 4 }} />)}
        </div>
        <div className="tsp-foot"><span>CLICK ANYWHERE TO SKIP</span><span>LINK {window.location.host || 'LOCAL'}</span></div>
      </section>
      <BottomBand />
    </div>
  );
}
