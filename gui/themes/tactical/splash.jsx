// Theme Tactical's splash: a console coming up (the LoadingScreen slot). What it waits for is
// Classic's (useSplash: the floor, click to skip, the server check, the 401 answer).
'use strict';

import { useSplash } from '../../components/loading.jsx';
import { TACTICAL_SPLASH_SEGMENTS as BAR_SEGMENTS, TACTICAL_SPLASH_STEP_MS as BAR_STEP_MS } from '../../lib/constants.js';


const OPERATOR_ART = 'themes/tactical/military-mellow.webp';

// The military Mellow: scanned in once, in two passes (a dim proof, then the print under a moving scan
// edge), then a lock-on closes on her face and a leader line runs to her tag. After that nothing moves.
function Operator({ ready }) {
  return (
    <figure className="tac-boot-figure" aria-hidden="true">
      <span className="tac-scan dim"><img src={OPERATOR_ART} alt="" draggable={false} /></span>
      <span className="tac-scan full"><img src={OPERATOR_ART} alt="" draggable={false} /></span>
      <span className="tac-boot-lock">
        <i className="tl" /><i className="tr" /><i className="bl" /><i className="br" />
        <b>LOCK</b>
      </span>
      <svg className="tac-boot-leader" viewBox="0 0 900 961">
        <path d="M440 120 L380 56 L64 56" pathLength="1" />
        <rect x="58" y="50" width="12" height="12" />
      </svg>
      <div className="tac-boot-tag">
        <div className="tac-boot-tag-jp">作戦要員</div>
        <div><span>OPERATOR</span><b>MELLOW</b></div>
        <div><span>UNIT</span><b>DLP-01</b></div>
        <div><span>STATUS</span><b className={ready ? 'ok' : 'wait'}>{ready ? 'READY' : 'STANDBY'}</b></div>
      </div>
    </figure>
  );
}

function Reticle() {
  return (
    <svg className="tac-boot-reticle" viewBox="0 0 64 64" aria-hidden="true">
      <circle className="tac-boot-reticle-ring" cx="32" cy="32" r="22" fill="none" stroke="currentColor" strokeWidth="1" strokeDasharray="3 5" />
      <path d="M32 2v12M32 50v12M2 32h12M50 32h12" stroke="currentColor" strokeWidth="1.5" />
      <path className="tac-boot-reticle-hot" d="M32 26v12M26 32h12" strokeWidth="1.5" />
    </svg>
  );
}

export function TacticalLoadingScreen({ onReady }) {
  const { attempts, appVersion, signedOut, skip } = useSplash(onReady);

  if (signedOut) {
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

  const server = appVersion ? 'ONLINE' : attempts > 0 ? 'RETRY ' + attempts + '/5' : 'CONNECTING';

  return (
    <div className="tac-boot" onClick={skip} title="Click to skip">
      <Operator ready={!!appVersion} />
      <div className="tac-boot-box">
        <div className="tac-boot-top">
          <span>MELLOWDLP // OPS CONSOLE</span>
          <span>{appVersion ? 'v' + appVersion : 'STARTING'}</span>
        </div>
        <div className="tac-boot-main">
          <div className="tac-boot-id">
            <Reticle />
            <div>
              <div className="tac-boot-title">MELLOW<span>DLP</span></div>
              <div className="tac-boot-sub">WELCOME, ADMINISTRATOR</div>
            </div>
          </div>
        </div>
        <div className="tac-boot-log">
          <div className="tac-boot-line"><span>01</span><span>INTERFACE</span><i /><b>LOADED</b></div>
          <div className={'tac-boot-line' + (appVersion ? '' : ' wait')}>
            <span>02</span><span>LOCAL SERVER</span><i /><b>{server}</b>
          </div>
          <div className={'tac-boot-line' + (appVersion ? '' : ' wait')}>
            <span>03</span><span>SESSION</span><i /><b>{appVersion ? 'SIGNED IN' : 'CHECKING'}</b>
          </div>
        </div>
        <div className="tac-boot-bar" aria-hidden="true">
          {Array.from({ length: BAR_SEGMENTS }, (_, i) => <i key={i} style={{ animationDelay: (i * BAR_STEP_MS) + 'ms' }} />)}
        </div>
        <div className="tac-boot-foot"><span>CLICK TO SKIP</span><span>LOCAL ONLY</span></div>
      </div>
    </div>
  );
}
