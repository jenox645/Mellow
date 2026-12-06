// Theme Archive's victory (the Victory slot): a school game's RESULT screen. Two ink bands sweep in, the
// result sheet slides in on its slant, Mellow's peace-sign line art draws on once, the count rolls up and
// the round seal stamps down. Transforms and opacity only. Same props as Classic's (components/victory.jsx).
'use strict';

import { LineArt, Seal } from './ornaments.jsx';
import { ARCHIVE_COUNT_ROLL_MS } from '../../lib/constants.js';

// A number that rolls up from 0 once
function Rolling({ to }) {
  const [n, setN] = React.useState(0);
  React.useEffect(() => {
    if (!to) return undefined;
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) { setN(to); return undefined; }
    let raf, start;
    const step = t => {
      if (start === undefined) start = t;
      const f = Math.min(1, (t - start) / ARCHIVE_COUNT_ROLL_MS);
      setN(Math.round(to * (1 - Math.pow(1 - f, 3))));
      if (f < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <>{String(n).padStart(2, '0')}</>;
}

export function ArchiveVictory({ data, dismissing, onDismiss }) {
  const name = data && data.playlistName;
  const count = (data && data.itemCount) || 0;
  return (
    <div className={'ar-victory' + (dismissing ? ' dismissing' : '')} data-victory onClick={onDismiss}
      role="dialog" aria-label={'Playlist complete' + (name ? ': ' + name : '')}>
      <div className="ar-vic-band top"><span>RESULT</span><span lang="ja">完了</span><span>MELLOWDLP</span></div>
      <div className="ar-vic-sheet">
        <LineArt name="peace" draw className="ar-vic-art" />
        <div className="ar-vic-body">
          <div className="ar-micro">MISSION RESULT · PLAYLIST</div>
          <div className="ar-vic-title">COMPLETE<span>!</span></div>
          {name && <div className="ar-vic-name">{name}</div>}
          {count > 0 && (
            <div className="ar-vic-count">
              <b><Rolling to={count} /></b>
              <span className="ar-micro">ITEMS<br />DOWNLOADED</span>
            </div>
          )}
        </div>
        <Seal className="ar-vic-seal" text="完了" sub="COMPLETE" size={150} stamp />
      </div>
      <div className="ar-vic-band bottom"><span>CLICK ANYWHERE TO CLOSE</span><span>CLOSES BY ITSELF IN 5 S</span></div>
    </div>
  );
}
