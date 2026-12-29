// Theme Archive's window (gui/themes/archive/DIRECTION.md): an ink band at the top with the screen's title
// plate and six slanted tabs (the Sidebar slot: it has the navigation), the GUIDE key (TopBar), the field
// every page sits on (PageFrame) and the bulletin strip at the bottom (StatusBar). Each part gets exactly
// the props Classic's part gets (gui/components/chrome.jsx). Styles: ../archive.css.
'use strict';

import { fmtBytes, fmtSpeed, fmtEta } from '../../lib/util.js';
import { ARCHIVE_SPARK_POINTS as SPARK_POINTS, ARCHIVE_DISK_LOG_RANGE as DISK_LOG_RANGE } from '../../lib/constants.js';
import { Chevrons, Decode, SegGauge, Spark } from './ornaments.jsx';

// The six screens, in the order of the 1–6 keys: the tab says the page's name, the title plate what the
// screen is in this app (a school game's menu) and its Japanese name
export const ARCHIVE_PAGES = [
  { id: 'feed', tab: 'FEED', num: '01', title: 'RECRUIT', jp: '募集', line: 'PASTE A LINK · ANALYZE · DOWNLOAD' },
  { id: 'queue', tab: 'QUEUE', num: '02', title: 'FORMATION', jp: '編成', line: 'RUNNING SLOTS · WAITING ROSTER' },
  { id: 'vault', tab: 'VAULT', num: '03', title: 'ARCHIVE', jp: '保管庫', line: 'FOLDERS · PLAYLISTS · SYNC' },
  { id: 'analytics', tab: 'ANALYTICS', num: '04', title: 'REPORT CARD', jp: '成績表', line: 'HISTORY · TOTALS · SOURCES' },
  { id: 'signal', tab: 'SIGNAL', num: '05', title: 'TALK', jp: '連絡', line: 'LIVE EVENTS · WEBHOOKS · SQL' },
  { id: 'config', tab: 'CONFIG', num: '06', title: 'SETTINGS', jp: '設定', line: 'DOWNLOADS · NETWORK · APPEARANCE' },
];
const pageOf = id => ARCHIVE_PAGES.find(p => p.id === id) || ARCHIVE_PAGES[0];

// The Sidebar slot: the top band. Title plate on the left (it slides in along its slant when the screen
// changes), the tabs on the right with a pink marker that slides to the chosen one
export function ArchiveSidebar({ page, setPage, speedHistory }) {
  const meta = pageOf(page);
  const live = speedHistory.length > 0 && speedHistory[speedHistory.length - 1] > 0;
  // The pink marker slides under the chosen tab: measured, since the tabs narrow on a small window
  const nav = React.useRef(null);
  const [mark, setMark] = React.useState(null);
  React.useLayoutEffect(() => {
    const place = () => {
      const on = nav.current && nav.current.querySelector('.ar-tab.on');
      if (on) setMark({ x: on.offsetLeft, w: on.offsetWidth });
    };
    place();
    window.addEventListener('resize', place);
    return () => window.removeEventListener('resize', place);
  }, [page]);
  return (
    <header className="ar-band">
      <div className="ar-plate" key={page}>
        <span className="ar-plate-no">{meta.num}</span>
        <span className="ar-plate-text">
          <span className="ar-plate-title"><Decode text={meta.title} /><span className="ar-plate-jp" lang="ja">{meta.jp}</span></span>
          <span className="ar-plate-line">{meta.tab} · {meta.line}</span>
        </span>
      </div>
      <nav className="ar-tabs" aria-label="Screens" ref={nav}>
        {ARCHIVE_PAGES.map(p => (
          <button key={p.id} type="button" className={'ar-tab' + (p.id === page ? ' on' : '')}
            aria-current={p.id === page ? 'page' : undefined} onClick={() => setPage(p.id)}
            title={`${p.tab} · ${p.title} (${Number(p.num)})`}>
            <span className="ar-tab-in">
              <i className="ar-tab-num">{p.num}{p.id === 'queue' && live && <b className="ar-tab-live" aria-label="downloading" />}</i>
              <b className="ar-tab-label">{p.tab}</b>
            </span>
          </button>
        ))}
        {mark && <span className="ar-tab-marker" aria-hidden="true"
          style={{ width: mark.w, transform: `translateX(${mark.x}px) skewX(-12deg)` }} />}
      </nav>
    </header>
  );
}

// The TopBar slot: only the GUIDE key, set into the band's right end (the band has the rest)
export function ArchiveTopBar({ onGuide }) {
  if (!onGuide) return null;
  return (
    <button type="button" className="ar-guide topbar-guide" onClick={onGuide} title="What each part of this page does (G)">
      <span className="ar-guide-in">? GUIDE</span>
    </button>
  );
}

// The PageFrame slot: the field (a fine grid with `+` marks) and a slanted rule that crosses it once when the
// screen changes. The page itself is rendered once and never re-keyed (the App moves its DOM node in)
export function ArchivePageFrame({ page, children }) {
  return (
    <div className="ar-frame" data-page={page}>
      <svg className="ar-field" aria-hidden="true">
        <defs>
          <pattern id="ar-grid" width="24" height="24" patternUnits="userSpaceOnUse">
            <path d="M24 0V24H0" fill="none" stroke="var(--bg3)" strokeWidth="1" />
          </pattern>
          <pattern id="ar-regs" width="96" height="96" patternUnits="userSpaceOnUse">
            <path d="M91 96H101M96 91V101" stroke="var(--border2)" strokeWidth="1" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#ar-grid)" />
        <rect width="100%" height="100%" fill="url(#ar-regs)" />
      </svg>
      <div className="ar-frame-body">{children}</div>
      <div className="ar-lockon" key={page} aria-hidden="true"><i className="tl" /><i className="tr" /><i className="bl" /><i className="br" /></div>
    </div>
  );
}

// A long folder path, shortened from the left: …\Music\Lo-fi
export function shortFolder(path, keep = 2) {
  if (!path) return '—';
  const sep = path.includes('\\') ? '\\' : '/';
  const parts = path.split(/[\\/]+/).filter(Boolean);
  if (parts.length <= keep + 1) return path;
  return '…' + sep + parts.slice(-keep).join(sep);
}

// 0..1 on the disk gauge's log scale (1 GB empty, 1 TB full)
function diskLevel(bytes) {
  if (!bytes || bytes <= 0) return 0;
  const [lo, hi] = DISK_LOG_RANGE;
  return Math.max(0, Math.min(1, (Math.log10(bytes) - lo) / (hi - lo)));
}

// The StatusBar slot: the bulletin strip (#102). Idle it says one quiet line: the download folder (click
// opens it), free disk on a slanted gauge and one health mark. What needs doing speaks up as its own key
// (GET FFMPEG, an update, a missing JS runtime, a low disk). Downloading, it becomes the live strip: what
// runs, how far, its speed line, items done, ETA, and a pink line along the window's bottom edge.
export function ArchiveStatusBar({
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
  const title = live && (dlState.current_item_title || dlState.title || dlState.filename);
  const home = config.output_dir || '';
  const folder = (live && dlState.job_folder) || home;
  const elsewhere = !!(live && dlState.job_folder && dlState.job_folder !== home);

  // What needs the user, the most urgent first (the same list as Classic's bar)
  const actions = [];
  if (ffmpegInstall) {
    actions.push({ key: 'ffmpeg', kind: 'warn', text: 'FFMPEG ' + (ffmpegInstall.stage === 'downloading' ? (ffmpegInstall.pct || 0) + '%' + (ffmpegInstall.waiting ? ' · NO CONNECTION' : '') : 'INSTALLING…'),
      onClick: onOpenConfig,       title: 'Downloading and checking FFmpeg. Click for Config, where it can be cancelled' });
  } else if (sysInfo.ffmpeg === false) {
    actions.push(sysInfo.ffmpeg_installable
      ? { key: 'ffmpeg', kind: 'err', text: 'FFMPEG MISSING — GET IT', onClick: onGetFfmpeg, cls: 'sb-ffmpeg-get',
        title: 'FFmpeg merges, converts and trims. Click to download it into MellowDLP (checked against its published checksum)' }
      : { key: 'ffmpeg', kind: 'err', text: 'FFMPEG MISSING', onClick: onOpenConfig,
        title: (sysInfo.ffmpeg_install_note || 'FFmpeg is needed to merge, convert and trim.') + ' Click for Config.' });
  }
  if (sysInfo.disk_low && sysInfo.disk_free_bytes != null && live) {
    actions.push({ key: 'disk', kind: 'err', text: 'DISK LOW — ' + fmtBytes(sysInfo.disk_free_bytes),
      onClick: () => onOpenFolder && onOpenFolder(folder),
      title: 'Little free space left on the download drive. Click to open the download folder' });
  }
  if (appUpdate) {
    actions.push({ key: 'app', kind: 'warn', text: '⬆ MELLOWDLP ' + appUpdate.latest + ' — ' + (appUpdate.can_install ? 'UPDATE' : 'GET IT'),
      onClick: onAppUpdate, title: appUpdate.can_install
        ? 'Download, check and install MellowDLP ' + appUpdate.latest + ', then restart' : (appUpdate.install_note || 'Open the release page') });
  }
  if (ytdlpUpdate) {
    actions.push({ key: 'ytdlp', kind: 'warn', text: 'YT-DLP ' + ytdlpUpdate.latest + ' — UPDATE', onClick: onUpdateYtdlp,
      title: 'yt-dlp ' + ytdlpUpdate.installed + ' → ' + ytdlpUpdate.latest + ': sites change, a newer yt-dlp keeps up' });
  }
  const js = sysInfo.js_runtime;
  const jsBad = 'js_runtime' in sysInfo && !(js && js.supported !== false);
  if (jsBad) {
    actions.push({ key: 'js', kind: 'warn', text: 'NO JS RUNTIME', onClick: onOpenConfig,
      title: 'YouTube needs a JavaScript runtime (Node.js, Deno…) to read some videos. Click for Config → JavaScript Runtime' });
  }
  const health = [
    'yt-dlp ' + (sysInfo.ytdlp_version || '—'),
    'FFmpeg ' + (sysInfo.ffmpeg ? (sysInfo.ffmpeg_path || 'found') : sysInfo.ffmpeg === false ? 'missing' : '—'),
    'JS runtime ' + (js ? js.name + (js.version ? ' ' + js.version : '') : jsBad ? 'missing' : '—'),
  ].join('\n');

  return (
    <div className={'statusbar ar-strip' + (live ? ' live' : '') + (paused ? ' paused' : '')}>
      <span className="ar-strip-line" aria-hidden="true" style={{ transform: `scaleX(${pct / 100})` }} />
      {live ? (
        <>
          <span className="ar-strip-state"><Chevrons running={!paused} />{paused ? 'ON HOLD' : processing ? 'PROCESSING' : 'RECEIVING'}</span>
          {title && <span className="ar-strip-title" title={title}>{title}</span>}
          <span className="ar-strip-fig">{Math.round(pct)}%</span>
          <Spark className="ar-strip-spark" points={speedHistory.slice(-SPARK_POINTS)} width={84} height={12} />
          <span className="ar-strip-fig">{fmtSpeed(speed)}</span>
          {total > 1 && <span className="ar-strip-fig" title="Items done in this playlist">{done}/{total}</span>}
          {dlState.eta != null && !paused && <span className="ar-strip-fig">ETA {fmtEta(dlState.eta)}</span>}
          {jobs > 1 && <span className="ar-strip-fig" title="Downloads running at once">+{jobs - 1} MORE</span>}
        </>
      ) : (
        <span className="ar-strip-state idle"><i className="ar-strip-dia" aria-hidden="true" />READY</span>
      )}
      <span className="ar-strip-gap" />
      <button type="button" className={'ar-strip-item ar-strip-folder sb-path' + (elsewhere ? ' elsewhere' : '')}
        title={folder || undefined} onClick={() => folder && onOpenFolder && onOpenFolder(folder)} disabled={!folder}>
        <span className="ar-strip-cap">{elsewhere ? 'SAVING TO' : 'OUT'}</span><span className="ar-strip-path">{shortFolder(folder)}</span>
      </button>
      {sysInfo.disk_free_bytes != null && (
        <span className={'ar-strip-item' + (sysInfo.disk_low ? ' ar-strip-err' : '')}
          title={fmtBytes(sysInfo.disk_free_bytes) + ' free on the download drive (gauge: 1 GB → 1 TB)'}>
          <span className="ar-strip-cap">{sysInfo.disk_low ? 'DISK LOW' : 'DISK'}</span>
          <SegGauge value={diskLevel(sysInfo.disk_free_bytes)} warn={sysInfo.disk_low} />
          {fmtBytes(sysInfo.disk_free_bytes)}
        </span>
      )}
      {actions.map(a => (
        a.onClick ? (
          <button key={a.key} type="button" className={'ar-strip-key sb-update ' + a.kind + (a.cls ? ' ' + a.cls : '')}
            onClick={a.onClick} title={a.title}>
            <span className="ar-strip-key-in">{a.kind === 'err' && <i className="ar-strip-tri" aria-hidden="true" />}{a.text}</span>
          </button>
        ) : (
          <span key={a.key} className="ar-strip-item sb-update ar-strip-warn" title={a.title}>{a.text}</span>
        )
      ))}
      {!actions.length && (
        <span className="ar-strip-item ar-strip-quiet" title={health}><i className="ar-strip-dia" aria-hidden="true" />TOOLS OK</span>
      )}
    </div>
  );
}
