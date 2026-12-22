// Classic's victory overlay (the Victory slot): Mellow celebrates a finished playlist or sync. A theme
// may draw its own (gui/themes/slots.jsx); it gets the same props. `data` = {playlistName, itemCount},
// `dismissing` = fading out, `onDismiss` = close it now.
'use strict';

import { Mascot } from './common.jsx';
import { t, tp } from '../lib/i18n.js';
import { MASCOT_VICTORY_SAFE } from '../lib/mascots.js';

export function VictoryOverlay({ data, dismissing, onDismiss }) {
  if (!MASCOT_VICTORY_SAFE) return null;
  return (
    <div className={'victory-overlay' + (dismissing ? ' dismissing' : '')} onClick={onDismiss}>
      {[
        { delay: '0s',    tx: '80px',   ty: '-60px'  },
        { delay: '0.1s',  tx: '-70px',  ty: '-80px'  },
        { delay: '0.15s', tx: '100px',  ty: '20px'   },
        { delay: '0.2s',  tx: '-90px',  ty: '30px'   },
        { delay: '0.05s', tx: '40px',   ty: '100px'  },
        { delay: '0.25s', tx: '-40px',  ty: '90px'   },
        { delay: '0.3s',  tx: '120px',  ty: '-30px'  },
        { delay: '0.12s', tx: '-110px', ty: '-20px'  },
        { delay: '0.18s', tx: '60px',   ty: '-110px' },
        { delay: '0.22s', tx: '-60px',  ty: '-100px' },
        { delay: '0.08s', tx: '90px',   ty: '80px'   },
        { delay: '0.35s', tx: '-80px',  ty: '70px'   },
      ].map((s, i) => (
        <div key={i} className="victory-sparkle" style={{ '--delay': s.delay, '--tx': s.tx, '--ty': s.ty, top: '50%', left: '50%' }} />
      ))}
      <Mascot src={MASCOT_VICTORY_SAFE} className="victory-mascot" wrapClass="victory-mascot" />
      <div className="victory-text">{t('app.victory.title')}</div>
      {data && data.playlistName && (
        <div style={{ fontFamily: 'var(--font-body)', fontSize: 16, color: 'var(--t-bright)', fontStyle: 'italic', textAlign: 'center', maxWidth: 400 }}>
          "{data.playlistName}"
        </div>
      )}
      {data && (data.itemCount > 0) && (
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: 'var(--t-muted)', letterSpacing: '0.1em' }}>
          {tp('app.victory.items', { count: data.itemCount })}
        </div>
      )}
      <div className="victory-dismiss">{t('app.victory.dismiss')}</div>
    </div>
  );
}
