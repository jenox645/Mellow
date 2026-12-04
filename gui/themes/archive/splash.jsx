// Theme Archive's splash (the LoadingScreen slot): Mellow asleep, drawn on once along the slant, while the
// two ink bands wait for the app. What it waits for is Classic's (useSplash: the floor, click to skip, the
// server check, the 401 answer).
'use strict';

import { useSplash } from '../../components/loading.jsx';
import { LineArt, LabelBlock, Halo } from './ornaments.jsx';

export function ArchiveLoadingScreen({ onReady }) {
  const { attempts, appVersion, signedOut, skip } = useSplash(onReady);

  if (signedOut) {
    return (
      <div className="ar-boot ar-boot-denied">
        <div className="ar-boot-band" />
        <div className="ar-boot-body">
          <LabelBlock n="!" label="NOT SIGNED IN" jp="未接続" />
          <p className="ar-boot-msg">
            This page wasn't opened by MellowDLP, or MellowDLP has restarted since.
            Open MellowDLP from its icon: it opens a signed-in window.
          </p>
          {signedOut.download && (
            <p className="ar-boot-msg">
              Still not working? Get the latest MellowDLP:{' '}
              <a href={signedOut.download} target="_blank" rel="noreferrer">
                {signedOut.download.replace(/^https:\/\//, '')}
              </a>
            </p>
          )}
        </div>
        <div className="ar-boot-band bottom" />
      </div>
    );
  }

  const server = appVersion ? 'ONLINE' : attempts > 0 ? 'RETRY ' + attempts + '/5' : 'CONNECTING';
  return (
    <div className="ar-boot" onClick={skip} title="Click to skip">
      <div className="ar-boot-band"><span>MELLOWDLP</span><span>{appVersion ? 'v' + appVersion : 'STARTING'}</span></div>
      <div className="ar-boot-body">
        <LineArt name="sleeping" height="min(62vh, 520px)" draw className="ar-boot-art" />
        <div className="ar-boot-side">
          <div className="ar-boot-title">MELLOW<span>DLP</span></div>
          <div className="ar-boot-jp" lang="ja">起動中</div>
          <div className="ar-boot-rows">
            <div><span>01</span><b>INTERFACE</b><i>LOADED</i></div>
            <div className={appVersion ? '' : 'wait'}><span>02</span><b>LOCAL SERVER</b><i>{server}</i></div>
            <div className={appVersion ? '' : 'wait'}><span>03</span><b>SESSION</b><i>{appVersion ? 'SIGNED IN' : 'CHECKING'}</i></div>
          </div>
          <Halo className="ar-boot-halo" size={92} value={appVersion ? 1 : null} spin={!appVersion} />
        </div>
      </div>
      <div className="ar-boot-band bottom"><span>CLICK TO SKIP</span><span>LOCAL ONLY</span></div>
    </div>
  );
}
