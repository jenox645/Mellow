// Theme Studio's window (gui/themes/studio/DIRECTION.md): the margin column (the contents and the page's
// name as a spine; the Sidebar slot), the GUIDE link (TopBar), the sheet on its 12-column ruler (PageFrame),
// the transport at the bottom (StatusBar), the splash (LoadingScreen) and the victory poster (Victory).
// Each part gets exactly the props Classic's gets. Styles: ../studio.css.
'use strict';

import { fmtBytes, fmtEta, fmtSpeed } from '../../lib/util.js';
import { useSplash } from '../../components/loading.jsx';
import { STUDIO_COUNT_ROLL_MS, STUDIO_TRACE_POINTS } from '../../lib/constants.js';
import { ColumnRuler, Dot, LevelMeter, LineArt, Readout, Rule, Spine, Timeline, Trace } from './ornaments.jsx';

export const STUDIO_PAGES = [
  { id: 'feed', label: 'Feed', spine: 'Intake' },
  { id: 'queue', label: 'Queue', spine: 'Queue' },
  { id: 'vault', label: 'Vault', spine: 'Library' },
  { id: 'analytics', label: 'Analytics', spine: 'Report' },
  { id: 'signal', label: 'Signal', spine: 'Console' },
  { id: 'config', label: 'Config', spine: 'Settings' },
];

// The Sidebar slot: the margin column. The contents (the current entry marked by a black bar that slides to
// it) and the page's name rotated up the margin
export function StudioSidebar({ page, setPage, speedHistory }) {
  const index = Math.max(0, STUDIO_PAGES.findIndex(p => p.id === page));
  const live = speedHistory.length > 0 && speedHistory[speedHistory.length - 1] > 0;
  const list = React.useRef(null);
  const [mark, setMark] = React.useState(null);
  React.useLayoutEffect(() => {
    const on = list.current && list.current.querySelector('.st-entry.on');
    if (on) setMark({ y: on.offsetTop, h: on.offsetHeight });
  }, [page]);
  return (
    <aside className="st-margin">
      <div className="st-brand">MellowDLP <i>· Studio</i></div>
      <nav aria-label="Contents">
        <ol className="st-contents" ref={list}>
          {STUDIO_PAGES.map((p, i) => (
            <li key={p.id}>
              <button type="button" className={'st-entry' + (p.id === page ? ' on' : '')} aria-current={p.id === page ? 'page' : undefined}
                onClick={() => setPage(p.id)}>
                <b>{i + 1}</b>{p.label}{p.id === 'queue' && live && <Dot className="st-entry-live" />}
              </button>
            </li>
          ))}
          {mark && <span className="st-contents-mark" aria-hidden="true" style={{ transform: `translateY(${mark.y}px)`, height: mark.h }} />}
        </ol>
      </nav>
      <Spine text={STUDIO_PAGES[index].spine} index={index + 1} total={STUDIO_PAGES.length} />
    </aside>
  );
}

// The TopBar slot: the GUIDE, a plain link at the sheet's top right
export function StudioTopBar({ onGuide }) {
  if (!onGuide) return null;
  return (
    <button type="button" className="st-guide topbar-guide" onClick={onGuide} title="What each part of this page does (G)">
      Guide <kbd>G</kbd>
    </button>
  );
}

// The PageFrame slot: the sheet, its 12-column ruler redrawn when the page changes (the page itself is never
// re-keyed: the App moves its DOM node in)
export function StudioPageFrame({ page, children }) {
  return (
    <div className="st-sheet" data-page={page}>
      <ColumnRuler key={page} />
      <div className="st-sheet-body">{children}</div>
    </div>
  );
}

const shortFolder = path => {
  if (!path) return '—';
  const sep = path.includes('\\') ? '\\' : '/';
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.length <= 3 ? path : '…' + sep + parts.slice(-2).join(sep);
};

// The StatusBar slot: the transport. Lamps for stop / play / pause (the download's state), a big readout
// (ETA while it runs), a timeline with a playhead at the progress, the speed as a level meter and a trace.
// Idle it is one quiet line: the folder (click opens it), free disk, the tools; what needs doing speaks up
export function StudioStatusBar({
  sysInfo, speedHistory, config, appUpdate, onAppUpdate, ffmpegInstall, onGetFfmpeg,
  appState, dlState, isPaused, activeJobs, playlistTotalCount, playlistCompletedCount,
  ytdlpUpdate, onUpdateYtdlp, onOpenFolder, onOpenConfig,
}) {
  const live = (appState === 'downloading' || appState === 'processing') && !!dlState;
  const processing = live && (appState === 'processing' || dlState.status === 'processing');
  const paused = live && isPaused;
  const speed = live && !paused ? (dlState.speed || 0) : 0;
  const pct = live ? (processing ? 100 : Math.max(0, Math.min(100, Number(dlState.pct) || 0))) : 0;
  const jobs = Object.keys(activeJobs || {}).length;
  const total = playlistTotalCount || 0;
  const done = Math.min(playlistCompletedCount || 0, total);
  const peak = Math.max(1, ...speedHistory);
  const home = config.output_dir || '';
  const folder = (live && dlState.job_folder) || home;
  const elsewhere = !!(live && dlState.job_folder && dlState.job_folder !== home);
  const title = live && (dlState.current_item_title || dlState.title || dlState.filename);

  const actions = [];
  if (ffmpegInstall) {
    actions.push({ key: 'ffmpeg', text: 'FFmpeg ' + (ffmpegInstall.stage === 'downloading' ? (ffmpegInstall.pct || 0) + ' %' + (ffmpegInstall.waiting ? ' · no connection' : '') : 'installing…'),
      onClick: onOpenConfig, title: 'Downloading and checking FFmpeg. Click for Config, where it can be cancelled' });
  } else if (sysInfo.ffmpeg === false) {
    actions.push(sysInfo.ffmpeg_installable
      ? { key: 'ffmpeg', bad: true, text: 'FFmpeg missing — get it', onClick: onGetFfmpeg, cls: 'sb-ffmpeg-get',
        title: 'FFmpeg merges, converts and trims. Click to download it into MellowDLP (checked against its published checksum)' }
      : { key: 'ffmpeg', bad: true, text: 'FFmpeg missing', onClick: onOpenConfig,
        title: (sysInfo.ffmpeg_install_note || 'FFmpeg is needed to merge, convert and trim.') + ' Click for Config.' });
  }
  if (sysInfo.disk_low && sysInfo.disk_free_bytes != null && live) {
    actions.push({ key: 'disk', bad: true, text: 'Disk low — ' + fmtBytes(sysInfo.disk_free_bytes), onClick: () => onOpenFolder && onOpenFolder(folder),
      title: 'Little free space left on the download drive. Click to open the download folder' });
  }
  if (appUpdate) {
    actions.push({ key: 'app', text: 'MellowDLP ' + appUpdate.latest + ' — ' + (appUpdate.can_install ? 'update' : 'get it'), onClick: onAppUpdate,
      title: appUpdate.can_install ? 'Download, check and install MellowDLP ' + appUpdate.latest + ', then restart' : (appUpdate.install_note || 'Open the release page') });
  }
  if (ytdlpUpdate) {
    actions.push({ key: 'ytdlp', text: 'yt-dlp ' + ytdlpUpdate.latest + ' — update', onClick: onUpdateYtdlp,
      title: 'yt-dlp ' + ytdlpUpdate.installed + ' → ' + ytdlpUpdate.latest + ': sites change, a newer yt-dlp keeps up' });
  }
  const js = sysInfo.js_runtime;
  const jsBad = 'js_runtime' in sysInfo && !(js && js.supported !== false);
  if (jsBad) {
    actions.push({ key: 'js', text: 'No JS runtime', onClick: onOpenConfig,
      title: 'YouTube needs a JavaScript runtime (Node.js, Deno…) to read some videos. Click for Config → JavaScript Runtime' });
  }
  const health = ['yt-dlp ' + (sysInfo.ytdlp_version || '—'),
    'FFmpeg ' + (sysInfo.ffmpeg ? (sysInfo.ffmpeg_path || 'found') : sysInfo.ffmpeg === false ? 'missing' : '—'),
    'JS runtime ' + (js ? js.name + (js.version ? ' ' + js.version : '') : jsBad ? 'missing' : '—')].join('\n');

  return (
    <footer className={'statusbar st-transport' + (live ? ' live' : '') + (paused ? ' paused' : '')}>
      <span className="st-lamps" aria-label={live ? (paused ? 'Paused' : 'Downloading') : 'Idle'} role="img">
        <i className={!live ? 'on' : ''}>■</i><i className={live && !paused ? 'on' : ''}>▶</i><i className={paused ? 'on' : ''}>❚❚</i>
      </span>
      <Readout className="st-tr-readout" value={live && dlState.eta != null && !paused ? fmtEta(dlState.eta) : live ? Math.round(pct) + ' %' : '— : —'}
        label={live ? (paused ? 'PAUSED' : processing ? 'PROCESSING' : 'ETA') : 'IDLE'} />
      <div className="st-tr-track">
        <Timeline value={pct / 100} idle={!live} />
        <span className="st-tr-title" title={title || undefined}>
          {live ? (title || 'Downloading') : 'Nothing running'}
          {live && total > 1 && <em> · {done} / {total}</em>}
          {live && jobs > 1 && <em> · +{jobs - 1} more</em>}
        </span>
      </div>
      {live && (
        <span className="st-tr-speed" title="Download speed">
          <LevelMeter value={speed / peak} />
          <Trace points={speedHistory.slice(-STUDIO_TRACE_POINTS)} width={96} height={22} />
          <b>{fmtSpeed(speed)}</b>
        </span>
      )}
      <span className="st-tr-gap" />
      <button type="button" className={'st-tr-folder sb-path' + (elsewhere ? ' elsewhere' : '')} title={folder || undefined}
        onClick={() => folder && onOpenFolder && onOpenFolder(folder)} disabled={!folder}>
        <span>{elsewhere ? 'Saving to' : 'Folder'}</span><b>{shortFolder(folder)}</b>
      </button>
      {sysInfo.disk_free_bytes != null && (
        <span className={'st-tr-disk' + (sysInfo.disk_low ? ' bad' : '')} title={fmtBytes(sysInfo.disk_free_bytes) + ' free on the download drive'}>
          <span>{sysInfo.disk_low ? 'Disk low' : 'Free'}</span><b>{fmtBytes(sysInfo.disk_free_bytes)}</b>
        </span>
      )}
      {actions.map(a => a.onClick ? (
        <button key={a.key} type="button" className={'st-tr-act sb-update' + (a.bad ? ' bad' : '') + (a.cls ? ' ' + a.cls : '')} onClick={a.onClick} title={a.title}>{a.text}</button>
      ) : (
        <span key={a.key} className="st-tr-act sb-update busy" title={a.title}>{a.text}</span>
      ))}
      {!actions.length && <span className="st-tr-ok" title={health}><Dot on={false} /> Tools OK</span>}
    </footer>
  );
}

// The LoadingScreen slot: the name set big, Mellow asleep drawn on once, three lines checking in
export function StudioLoadingScreen({ onReady }) {
  const { attempts, appVersion, signedOut, skip } = useSplash(onReady);
  if (signedOut) {
    return (
      <div className="st-boot denied">
        <div className="st-boot-name">Not signed in</div>
        <p className="st-boot-msg">This page wasn't opened by MellowDLP, or MellowDLP has restarted since. Open MellowDLP from its icon: it opens a signed-in window.</p>
        {signedOut.download && (
          <p className="st-boot-msg">Still not working? Get the latest MellowDLP: <a href={signedOut.download} target="_blank" rel="noreferrer">{signedOut.download.replace(/^https:\/\//, '')}</a></p>
        )}
      </div>
    );
  }
  const server = appVersion ? 'online' : attempts > 0 ? 'retry ' + attempts + ' of 5' : 'connecting';
  return (
    <div className="st-boot" onClick={skip} title="Click to skip">
      <div className="st-boot-col">
        <div className="st-boot-name">MellowDLP</div>
        <Rule weight={2} />
        <ol className="st-boot-lines">
          <li><span>Interface</span><b>loaded</b></li>
          <li className={appVersion ? '' : 'wait'}><span>Local server</span><b>{server}</b></li>
          <li className={appVersion ? '' : 'wait'}><span>Session</span><b>{appVersion ? 'signed in' : 'checking'}</b></li>
        </ol>
        <div className="st-boot-foot"><span>{appVersion ? 'v' + appVersion : 'starting'}</span><span>Click to skip</span></div>
      </div>
      <LineArt name="sleeping" height="min(70vh, 600px)" draw className="st-boot-art" />
    </div>
  );
}

// A number that counts up once
function Count({ to }) {
  const [n, setN] = React.useState(0);
  React.useEffect(() => {
    if (!to) return undefined;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setN(to); return undefined; }
    let raf, start;
    const step = t => {
      if (start === undefined) start = t;
      const f = Math.min(1, (t - start) / STUDIO_COUNT_ROLL_MS);
      setN(Math.round(to * (1 - Math.pow(1 - f, 3))));
      if (f < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <>{n}</>;
}

// The Victory slot: a poster. The count set huge counts up, the playlist's name runs in on its baseline,
// a rule sweeps the sheet, Mellow's peace-sign line art draws on once in the corner
export function StudioVictory({ data, dismissing, onDismiss }) {
  const name = data && data.playlistName;
  const count = (data && data.itemCount) || 0;
  return (
    <div className={'st-victory' + (dismissing ? ' dismissing' : '')} data-victory onClick={onDismiss}
      role="dialog" aria-label={'Playlist complete' + (name ? ': ' + name : '')}>
      <div className="st-vic-top"><span>MellowDLP · Studio</span><span>Playlist complete</span><span>Click to close</span></div>
      <Rule weight={2} className="st-vic-rule" />
      <div className="st-vic-grid">
        <div className="st-vic-count">{count > 0 ? <Count to={count} /> : '✓'}</div>
        <div className="st-vic-text">
          <span className="st-vic-label">{count > 0 ? (count === 1 ? 'item downloaded' : 'items downloaded') : 'done'}</span>
          {name && <span className="st-vic-name">{name}</span>}
        </div>
        <LineArt name="peace" draw className="st-vic-art" />
      </div>
      <Rule className="st-vic-rule bottom" />
    </div>
  );
}
