// Theme Tactical's victory (the Victory slot): MISSION COMPLETE, a debrief on the operator console. Two
// hairlines cross the screen, the panel opens like a display powering on and its corner brackets lock on,
// Mellow's peace-sign line art is scanned in once (the splash's scan, top to bottom) and then stays still,
// the ring gauge fills to 100 while the item count rolls up, and a segmented bar runs down the seconds
// before it closes by itself. Transform, opacity and stroke-dashoffset only. Same props as Classic's
// (components/victory.jsx): `data` = {playlistName, itemCount}, `dismissing`, `onDismiss`.
'use strict';

import { Node, Reg, RingGauge } from './ornaments.jsx';
import { t } from '../../lib/i18n.js';
import {
  VICTORY_AUTO_DISMISS_MS, TACTICAL_VICTORY_FILL_DELAY_MS, TACTICAL_VICTORY_FILL_MS, TACTICAL_VICTORY_SEGMENTS,
} from '../../lib/constants.js';

// The owner's line art (build_setup.py copies it to static/art/), drawn as a mask in the ink colour
const PEACE_ART = 'art/peace_mellow_vector.svg';

// The art is a large drawing (~400 KB of paths): the window parses it once while Tactical is on, so the
// victory's first frames don't wait for it (TacticalPageFrame calls this)
export function usePreloadedVictoryArt() {
  React.useEffect(() => {
    const img = new window.Image();
    img.src = PEACE_ART;
    if (img.decode) img.decode().catch(() => {});
  }, []);
}

// A new celebration while one shows (two lists finishing within seconds) restarts the readout: the App
// restarts its timer too, so the countdown bar must start over with it
const runs = new WeakMap();
let lastRun = 0;
const runOf = data => {
  if (!data) return 0;
  if (!runs.has(data)) runs.set(data, ++lastRun);
  return runs.get(data);
};

// A number that rolls up from 0 once, in step with the ring filling
function Rolling({ to, pad = 2 }) {
  const [n, setN] = React.useState(0);
  React.useEffect(() => {
    if (!to) return undefined;
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) { setN(to); return undefined; }
    let raf, start;
    const step = t => {
      if (start === undefined) start = t;
      const f = Math.min(1, Math.max(0, t - start - TACTICAL_VICTORY_FILL_DELAY_MS) / TACTICAL_VICTORY_FILL_MS);
      setN(Math.round(to * (1 - Math.pow(1 - f, 3))));
      if (f < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <>{String(n).padStart(pad, '0')}</>;
}

export function TacticalVictory({ data, dismissing, onDismiss }) {
  const name = data && data.playlistName;
  const count = (data && data.itemCount) || 0;
  const run = runOf(data);
  // When it finished, local time: the debrief's time stamp
  const stamp = React.useMemo(() => new Date().toTimeString().slice(0, 8), [run]);
  const timing = {
    '--tav-fill-delay': TACTICAL_VICTORY_FILL_DELAY_MS + 'ms',
    '--tav-fill': TACTICAL_VICTORY_FILL_MS + 'ms',
    '--tav-step': VICTORY_AUTO_DISMISS_MS / TACTICAL_VICTORY_SEGMENTS + 'ms',
  };
  return (
    <div className={'tav' + (dismissing ? ' dismissing' : '')} data-victory onClick={onDismiss} style={timing}
      role="dialog" aria-label={t('tactical.victory.label') + (name ? ': ' + name : '')}>
      <div className="tav-panel" key={run}>
        <i className="tav-lock tl" aria-hidden="true" /><i className="tav-lock tr" aria-hidden="true" />
        <i className="tav-lock bl" aria-hidden="true" /><i className="tav-lock br" aria-hidden="true" />

        <header className="tav-head">
          <span className="tav-code">OP-END</span>
          <span className="tx-micro">{t('tactical.victory.debrief')}</span>
          <span className="tav-jp-sm" lang="ja">作戦終了</span>
          <Reg />
          <span className="tx-micro tav-stamp">{t('tactical.victory.unit')}</span>
        </header>

        <div className="tav-body">
          <figure className="tav-art" role="img" aria-label={t('tactical.victory.peace')}>
            <span className="tav-art-win">
              <span className="tav-art-hold">
                <span className="tav-art-ink" style={{ maskImage: `url(${PEACE_ART})`, WebkitMaskImage: `url(${PEACE_ART})` }} />
              </span>
            </span>
            <span className="tav-art-tick t" aria-hidden="true" /><span className="tav-art-tick b" aria-hidden="true" />
          </figure>

          <div className="tav-read">
            <div className="tav-kicker"><Node kind="diamond" size={8} filled className="hot" />{t('tactical.victory.status')}</div>
            <h2 className="tav-title">
              <span><span>{t('tactical.victory.mission')}</span></span>
              <span><span className="tav-done">{t('tactical.victory.complete')}</span></span>
            </h2>
            <div className="tav-jp" lang="ja">任務完了</div>
            {name && (
              <div className="tav-name">
                <span className="tx-micro">{t('tactical.victory.operation')}</span>
                <b title={name}>{name}</b>
              </div>
            )}
            <div className="tav-gauge">
              <RingGauge value={1} size={156}>
                <b className="tav-pct"><Rolling to={100} pad={1} /></b>
                <span className="tx-micro">{t('tactical.victory.percentDone')}</span>
              </RingGauge>
              <dl className="tav-lines">
                {count > 0 && (
                  <div className="tav-line">
                    <dt>{t('tactical.victory.items')}</dt>
                    <dd className="big"><Rolling to={count} /></dd>
                  </div>
                )}
                <div className="tav-line">
                  <dt>{t('tactical.victory.state')}</dt>
                  <dd className="ok">{t('tactical.victory.complete')}</dd>
                </div>
                <div className="tav-line">
                  <dt>{t('tactical.victory.finished')}</dt>
                  <dd>{stamp}</dd>
                </div>
              </dl>
            </div>
          </div>
        </div>

        <footer className="tav-foot">
          <span className="tav-count" aria-hidden="true">
            {Array.from({ length: TACTICAL_VICTORY_SEGMENTS }, (_, i) => (
              <i key={i} style={{ '--n': TACTICAL_VICTORY_SEGMENTS - i }} />
            ))}
          </span>
          <span className="tx-micro">{t('tactical.victory.closes', { secs: Math.round(VICTORY_AUTO_DISMISS_MS / 1000) })}</span>
        </footer>
      </div>
    </div>
  );
}
