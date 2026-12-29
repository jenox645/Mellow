// App chrome: sidebar navigation, top bar, bottom status bar.
'use strict';

import { fitCanvas, fmtBytes, fmtEta, fmtNumber, fmtSpeed, logScale, shortFolder, themeRgba } from '../lib/util.js';
import { everyWhileVisible, useCanvasWidth } from '../lib/hooks.js';
import { DISK_RULER_MAX_BYTES, DISK_RULER_MIN_BYTES, STATUS_SPARK_SAMPLES } from '../lib/constants.js';
import { dateLocale, t, tp } from '../lib/i18n.js';
import { SVG } from './icons.jsx';
import { Mascot } from './common.jsx';
import {
  MASCOT_DJ, MASCOT_VIBING, MASCOT_CHILLING,
  MASCOT_COMFY_SAFE, MASCOT_SUCCESS_SAFE, MASCOT_TROUBLESHOOTING_SAFE,
} from '../lib/mascots.js';

export function Sidebar({ page, setPage, appState, stats, speedHistory, theme, sysInfo }) {
  const canvasRef = React.useRef(null);
  // Drawn at every speed sample, so a redraw reads no layout and no style (#144): the width comes from a
  // ResizeObserver and the colour is read once per theme (a canvas can't resolve var())
  const graphWidth = useCanvasWidth(canvasRef);
  const graphColor = React.useMemo(() => themeRgba('--accent-rgb', 0.6), [theme]);

  React.useEffect(() => {
    const c = canvasRef.current;
    const w = graphWidth, h = 28;
    const ctx = c && fitCanvas(c, w, h);
    if (!ctx) return;
    const pts = speedHistory.length ? speedHistory.slice(-20) : Array(20).fill(0);
    const maxV = Math.max(...pts, 1);
    ctx.strokeStyle = graphColor;
    ctx.lineWidth = 1;
    ctx.beginPath();
    pts.forEach((v, i) => {
      const x = (i / (pts.length - 1)) * w;
      const y = h - (v / maxV) * h * 0.85 - h * 0.05;
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke();
  }, [speedHistory, graphColor, graphWidth]);

  const CORE_PAGES = [
    { id: 'feed', num: '01', icon: 'feed' },
    { id: 'queue', num: '02', icon: 'queue' },
    { id: 'vault', num: '03', icon: 'vault' },
  ];
  const LAKE_PAGES = [
    { id: 'analytics', num: '04', icon: 'analytics' },
    { id: 'signal', num: '05', icon: 'signal' },
    { id: 'config', num: '06', icon: 'config' },
  ];

  const PAGE_MASCOT = {
    feed:      MASCOT_VIBING,
    queue:     MASCOT_DJ,
    vault:     MASCOT_COMFY_SAFE || MASCOT_CHILLING,
    analytics: MASCOT_CHILLING,
    signal:    MASCOT_SUCCESS_SAFE || MASCOT_VIBING,
    config:    MASCOT_TROUBLESHOOTING_SAFE || MASCOT_VIBING,
  };
  const mascotSrc = PAGE_MASCOT[page] || MASCOT_VIBING;
  const LAKE_IDS = ['analytics', 'signal', 'config'];
  const isLakePage = LAKE_IDS.includes(page);
  const mascotAreaClass = 'mascot-area' + (isLakePage ? ' lake-color' : ' core-color');
  const currentSpeed = speedHistory.length ? speedHistory[speedHistory.length - 1] : 0;

  return (
    <aside className="sidebar">
      <div className="logo-area">
        <div className="logo">
          <img src="assets/mellow.ico" className="logo-img" alt="M" onError={(e) => { e.target.style.display = 'none'; }} />
          <span className="logo-text">MELLOW</span>
        </div>
        <div className="logo-sub">{tp('chrome.system', { version: sysInfo.app_version ? 'v' + sysInfo.app_version : '—' })}</div>
      </div>

      <nav className="nav">
        <div className="nav-section">{t('chrome.nav.core')}</div>
        {CORE_PAGES.map(p => (
          <div
            key={p.id}
            className={'nav-item' + (page === p.id ? ' active-core' : '')}
            onClick={() => setPage(p.id)}
          >
            <span className="nav-icon" dangerouslySetInnerHTML={{ __html: SVG[p.icon] }} />
            {t('chrome.nav.' + p.id)}
            <span className="nnum">{p.num}</span>
          </div>
        ))}
        <div className="nav-section">{t('chrome.nav.lake')}</div>
        {LAKE_PAGES.map(p => (
          <div
            key={p.id}
            className={'nav-item' + (page === p.id ? ' active-lake' : '')}
            onClick={() => setPage(p.id)}
          >
            <span className="nav-icon" dangerouslySetInnerHTML={{ __html: SVG[p.icon] }} />
            {t('chrome.nav.' + p.id)}
            <span className="nnum">{p.num}</span>
          </div>
        ))}
      </nav>

      <div className={mascotAreaClass}>
        <Mascot key={page} src={mascotSrc} className="mascot-img" />
      </div>

      <div className="sys-panel">
        <div className="sys-title">{t('chrome.stats.title')}</div>
        <div className="sys-stat"><span>{t('chrome.stats.speed')}</span><span>{fmtSpeed(currentSpeed)}</span></div>
        <div className="sys-stat"><span>{t('chrome.stats.records')}</span><span>{(stats.total_downloads || 0).toLocaleString(dateLocale())}</span></div>
        <div className="sys-stat"><span>{t('chrome.stats.total')}</span><span>{fmtBytes(stats.total_size_bytes || 0)}</span></div>
        <div className="sys-stat"><span>{t('chrome.stats.library')}</span><span>{stats.library_playlists || 0}</span></div>
        <div className="sys-online">
          <div className={'sdot' + (!sysInfo.ffmpeg ? ' warn' : appState === 'error' ? ' warn' : '')} />
          <div className="stext">
            {t('chrome.stats.' + (!sysInfo.ffmpeg ? 'ffmpegMissing' : appState === 'error' ? 'lastFailed' : 'nominal'))}
          </div>
        </div>
        <div className="mini-graph">
          <canvas ref={canvasRef} style={{ width: '100%', height: '28px' }} />
        </div>
      </div>
    </aside>
  );
}

// `path` is the word's key (gui/i18n); the Japanese stays as it is in every language
const PAGE_META = {
  feed:      { path: 'chrome.path.feed', ja: 'ダッシュボード', isLake: false },
  queue:     { path: 'chrome.nav.queue', ja: 'キュー管理', isLake: false },
  vault:     { path: 'chrome.nav.vault', ja: 'メディアボールト', isLake: false },
  analytics: { path: 'chrome.nav.analytics', ja: 'データレイク', isLake: true },
  signal:    { path: 'chrome.nav.signal', ja: 'APIシグナル', isLake: true },
  config:    { path: 'chrome.nav.config', ja: 'システム設定', isLake: true },
};

export function TopBar({ page, onGuide }) {
  const [time, setTime] = React.useState('');
  const [date, setDate] = React.useState('');

  React.useEffect(() => {
    const update = () => {
      const now = new Date();
      setTime(now.toLocaleTimeString('en-US', { hour12: false }));
      setDate(now.toLocaleDateString('en-CA'));
    };
    update();
    return everyWhileVisible(update, 1000);   // a hidden window's clock isn't redrawn every second
  }, []);

  const meta = PAGE_META[page] || PAGE_META.feed;
  const accClass = meta.isLake ? 'acc-a' : 'acc';

  return (
    <div className="topbar">
      <div className="topbar-path">
        MELLOW · <span className={accClass}>{t(meta.path)}</span> · {meta.ja}
      </div>
      <div className="topbar-spacer" />
      {onGuide && (
        <div className="topbar-guide" onClick={onGuide} title={t('chrome.top.guideHint')}>{t('chrome.top.guide')}</div>
      )}
      <div className="topbar-time">{time}</div>
      <div className="topbar-tag">{date}</div>
      <div className="topbar-tag amber">ADMIN</div>
    </div>
  );
}

// ── Status bar ───────────────────────────────────────────────────────────────
// Says something only when it matters. Idle: one quiet line (the link lamp, the download folder, the
// free disk on a ruler, three marks for yt-dlp / FFmpeg / the JS runtime). Downloading: the live
// strip (what's downloading, items left, the speed as a scrolling trace, the ETA, a progress line
// along the window's bottom edge). Anything that needs the user (FFmpeg missing, a newer yt-dlp or
// MellowDLP, no JS runtime, a low disk) speaks up as its action, idle or not.

const SPARK_W = 150, SPARK_H = 18;

// A diamond lamp: hollow when idle, filled and pinging while receiving
function Lamp() {
  return (
    <svg className="sb-lamp" viewBox="0 0 9 9" aria-hidden="true">
      <path className="ping" d="M4.5 .5 8.5 4.5 4.5 8.5 .5 4.5Z" />
      <path className="core" d="M4.5 .5 8.5 4.5 4.5 8.5 .5 4.5Z" />
    </svg>
  );
}

// Hatching for an action (and the disk's low zone)
function Hatch() {
  return (
    <svg className="hatch" viewBox="0 0 10 16" preserveAspectRatio="none" aria-hidden="true">
      {[-12, -6, 0, 6, 12].map(x => <line key={x} x1={x} y1="16" x2={x + 10} y2="0" stroke="currentColor" strokeWidth="1.2" />)}
    </svg>
  );
}

// The speed: the last samples in a frame with corner marks. Each new sample scrolls the trace one
// step left (the group remounts with `seq`, starting one step to the right).
function SpeedTrace({ samples, seq }) {
  const pts = samples.slice(-STATUS_SPARK_SAMPLES);
  const max = Math.max(...pts, 1);
  const step = SPARK_W / (STATUS_SPARK_SAMPLES - 1);
  const x0 = SPARK_W - (pts.length - 1) * step;
  const xy = pts.map((v, i) => [x0 + i * step, SPARK_H - 2 - (v / max) * (SPARK_H - 5)]);
  const line = xy.map(([x, y]) => x.toFixed(1) + ',' + y.toFixed(1)).join(' ');
  const c = 3;   // corner mark length
  return (
    <svg className="sb-spark" viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} aria-hidden="true">
      <path className="frame" d={`M0 ${c}V0H${c}M${SPARK_W - c} 0H${SPARK_W}V${c}M${SPARK_W} ${SPARK_H - c}V${SPARK_H}H${SPARK_W - c}M${c} ${SPARK_H}H0V${SPARK_H - c}`} />
      <line className="base" x1="0" x2={SPARK_W} y1={SPARK_H - 1.5} y2={SPARK_H - 1.5} />
      <svg x="0" y="0" width={SPARK_W} height={SPARK_H} overflow="hidden">
        <g className="run" key={seq} style={{ '--step': step + 'px' }}>
          <polygon className="area" points={`${xy[0][0]},${SPARK_H - 1.5} ${line} ${SPARK_W},${SPARK_H - 1.5}`} />
          <polyline className="trace" points={line} />
        </g>
      </svg>
    </svg>
  );
}

// Free disk on a log ruler: a tick per decade (0.1 · 1 · 10 · 100 GB · 1 TB) and a red mark where
// "low" starts; when it is low, the zone under the mark is hatched
function DiskRuler({ free, low, isLow }) {
  const W = 56, at = b => logScale(b, DISK_RULER_MIN_BYTES, DISK_RULER_MAX_BYTES) * W;
  const lowX = low ? at(low) : 0;
  return (
    <svg className="sb-ruler" viewBox={`0 0 ${W} 12`} aria-hidden="true">
      <defs>
        <pattern id="sb-hatch" className="hz" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="3" stroke="currentColor" strokeWidth="1.2" />
        </pattern>
      </defs>
      <rect className="trk" x="0" y="4" width={W} height="3" />
      <rect className="bar" x="0" y="4" width={W} height="3" style={{ '--v': at(free) / W }} />
      {[0, 1, 2, 3, 4].map(d => <line key={d} className="tk" x1={d * W / 4 || 0.5} x2={d * W / 4 || 0.5} y1="8" y2="12" />)}
      {lowX > 0 && <>{isLow && <rect className="low" x="0" y="3" width={lowX} height="5" />}
        <line className="lowmk" x1={lowX} x2={lowX} y1="1" y2="10" /></>}
    </svg>
  );
}

export function StatusBar({
  sysInfo, speedHistory, config, appUpdate, onAppUpdate, ffmpegInstall, onGetFfmpeg,
  appState, dlState, isPaused, activeJobs, playlistTotalCount, playlistCompletedCount,
  ytdlpUpdate, onUpdateYtdlp, onOpenFolder, onOpenConfig,
}) {
  // Count the samples, so the trace scrolls once per new one
  const seq = React.useRef(0);
  const lastSamples = React.useRef(speedHistory);
  if (lastSamples.current !== speedHistory) { lastSamples.current = speedHistory; seq.current += 1; }

  const live = (appState === 'downloading' || appState === 'processing') && !!dlState;
  const processing = live && (appState === 'processing' || dlState.status === 'processing');
  const paused = live && isPaused;
  const speed = live && !paused ? (dlState.speed || 0) : 0;
  const pct = live ? (processing ? 100 : Math.max(0, Math.min(100, dlState.pct || 0))) : 0;
  const jobs = Object.keys(activeJobs || {}).length;
  const total = playlistTotalCount || 0;
  const done = Math.min(playlistCompletedCount || 0, total);

  const home = config.output_dir || '';
  const folder = (live && dlState.job_folder) || home;
  const elsewhere = !!(live && dlState.job_folder && dlState.job_folder !== home);

  // What needs the user: each is its own action, the most urgent first
  const actions = [];
  if (ffmpegInstall) {
    actions.push({ key: 'ffmpeg', kind: 'warn', busy: true, pct: ffmpegInstall.stage === 'downloading' ? ffmpegInstall.pct || 0 : 100,
      text: ffmpegInstall.stage === 'downloading' ? t(ffmpegInstall.waiting ? 'chrome.status.ffmpegWaiting' : 'chrome.status.ffmpegPct', { pct: ffmpegInstall.pct || 0 }) : t('chrome.status.ffmpegInstalling'),
      onClick: onOpenConfig, title: t('chrome.status.ffmpegGetting') });
  } else if (sysInfo.ffmpeg === false) {
    actions.push(sysInfo.ffmpeg_installable
      ? { key: 'ffmpeg', kind: 'err', text: t('chrome.status.ffmpegGet'), onClick: onGetFfmpeg, cls: 'sb-ffmpeg-get',
        title: t('chrome.status.ffmpegGetHint') }
      : { key: 'ffmpeg', kind: 'err', text: t('chrome.status.ffmpegMissing'), onClick: onOpenConfig,
        title: t('chrome.status.clickConfig', { why: sysInfo.ffmpeg_install_note || t('chrome.status.ffmpegNeeded') }) });
  }
  if (sysInfo.disk_low && sysInfo.disk_free_bytes != null && live) {
    actions.push({ key: 'disk', kind: 'err', text: t('chrome.status.diskLowAction', { size: fmtBytes(sysInfo.disk_free_bytes) }), onClick: () => onOpenFolder && onOpenFolder(folder),
      title: t('chrome.status.diskLowHint') });
  }
  if (appUpdate) {
    actions.push({ key: 'app', kind: 'warn', text: t(appUpdate.can_install ? 'chrome.status.appUpdate' : 'chrome.status.appGet', { version: appUpdate.latest }),
      onClick: onAppUpdate, title: appUpdate.can_install
        ? t('chrome.status.appUpdateHint', { version: appUpdate.latest })
        : (appUpdate.install_note || t('chrome.status.releasePage')) });
  }
  if (ytdlpUpdate) {
    actions.push({ key: 'ytdlp', kind: 'warn', text: t('chrome.status.ytdlpUpdate', { version: ytdlpUpdate.latest }), onClick: onUpdateYtdlp,
      title: t('chrome.status.ytdlpHint', { installed: ytdlpUpdate.installed, latest: ytdlpUpdate.latest }) });
  }
  const js = sysInfo.js_runtime;
  const jsBad = 'js_runtime' in sysInfo && !(js && js.supported !== false);
  if (jsBad) {
    actions.push({ key: 'js', kind: 'warn', text: t('chrome.status.noJs'), onClick: onOpenConfig,
      title: t('chrome.status.noJsHint') });
  }

  const health = [
    ['yt-dlp', !!sysInfo.ytdlp_version, 'yt-dlp ' + (sysInfo.ytdlp_version || '—')],
    ['FFmpeg', sysInfo.ffmpeg !== false, 'FFmpeg ' + (sysInfo.ffmpeg ? (sysInfo.ffmpeg_path || t('chrome.status.found')) : sysInfo.ffmpeg === false ? t('chrome.status.missing') : '—')],
    ['JS', !jsBad, t('chrome.status.jsRuntime', { state: js ? js.name + (js.version ? ' ' + js.version : '') : jsBad ? t('chrome.status.missing') : '—' })],
  ];
  const quietHealth = !actions.some(a => a.key === 'ffmpeg' || a.key === 'js');

  let i = 0;   // the cells' entrance stagger
  const cell = (cls, children, extra = {}) => (
    <div className={'sb-cell ' + cls} style={{ '--i': i++ }} {...extra}>{children}</div>
  );

  return (
    <div className={'statusbar sbc' + (live ? ' live' : '') + (processing ? ' processing' : '') + (paused ? ' paused' : '')}>
      <React.Fragment key={live ? 'live' : 'idle'}>
        {cell('sb-link' + (live ? (paused ? ' paused' : ' live') : ''), <>
          <Lamp />
          {t('chrome.status.' + (!live ? 'idle' : paused ? 'paused' : processing ? 'processing' : 'receiving'))}
          <span className="sb-ja">{!live ? '待機' : paused ? '一時停止' : processing ? '処理中' : '受信中'}</span>
        </>)}

        {live && total > 1 && done < total && cell('sb-items', <>
          <span className="sb-cap">{t('chrome.status.item')}</span>
          <span className="sb-num">{String(Math.min(done + 1, total)).padStart(String(total).length, '0')}</span>
          <span className="sb-cap">/ {total}</span>
        </>, { title: t('chrome.status.itemHint', { done, total }) })}
        {live && cell('sb-pct', <span className="sb-num">{tp('units.percent', { value: fmtNumber(pct, 1) })}</span>)}
        {live && cell('sb-speed-cell', <>
          <SpeedTrace samples={speedHistory} seq={seq.current} />
          <span className="sb-speed"><span className="sb-num">{paused || processing ? '—' : fmtSpeed(speed).split(' ')[0]}</span>
            {!paused && !processing && <span className="sb-cap">{(fmtSpeed(speed).split(' ')[1] || '').toUpperCase()}</span>}</span>
        </>, { title: t('chrome.status.speedHint') })}
        {live && cell('sb-eta', <>
          <span className="sb-cap">{t('chrome.status.eta')}</span><span className="sb-num">{paused || processing ? '—' : fmtEta(dlState.eta)}</span>
        </>)}

        {live && cell('sb-title', <>
          <span title={dlState.current_item_title || ''}>{dlState.current_item_title || dlState.filename || t('chrome.status.starting')}</span>
          {jobs > 1 && <span className="sb-more" title={t('chrome.status.moreJobsHint', { count: jobs })}>{tp('chrome.status.moreJobs', { count: jobs - 1 })}</span>}
        </>)}
        {!live && <div className="sb-fill" />}

        {actions.length > 0 && <div className="sb-acts">
          {actions.map(a => (
            <button key={a.key} type="button" className={'sb-cell sb-act sb-update' + (a.kind === 'err' ? ' err' : '') + (a.busy ? ' busy' : '') + (a.cls ? ' ' + a.cls : '')}
              style={{ '--i': i++ }} title={a.title} onClick={a.onClick} disabled={a.busy && !a.onClick}>
              <Hatch />{a.text}
              {a.busy && <span className="meter" style={{ '--p': a.pct }}><b /></span>}
            </button>
          ))}
        </div>}

        {!live && quietHealth && cell('sb-sys', <>
          <span className="sb-cap">{t('chrome.status.sys')}</span>
          {health.map(([k, ok]) => <span key={k} className={'mk' + (ok ? '' : ' bad')} />)}
        </>, { title: health.map(h => h[2]).join('\n'), 'aria-label': t('chrome.status.systems', { list: health.map(h => h[2]).join(', ') }) })}

        {!live && sysInfo.disk_free_bytes != null && cell('sb-disk' + (sysInfo.disk_low ? ' low' : ''), <>
          <span className="sb-cap">{t(sysInfo.disk_low ? 'chrome.status.diskLow' : 'chrome.status.disk')}</span>
          <DiskRuler free={sysInfo.disk_free_bytes} low={sysInfo.disk_low_bytes} isLow={sysInfo.disk_low} />
          <span className="sb-val">{fmtBytes(sysInfo.disk_free_bytes)}</span>
        </>, { title: t('chrome.status.diskHint') })}

        <button type="button" className={'sb-cell sb-out sb-path' + (elsewhere ? ' job' : '')} style={{ '--i': i++ }}
          title={folder} aria-label={t('chrome.status.outHint', { folder })} onClick={() => folder && onOpenFolder && onOpenFolder(folder)}>
          <i aria-hidden="true" /><span className="sb-cap">{t('chrome.status.out')}</span><span className="sb-val">{shortFolder(folder) || '—'}</span><i aria-hidden="true" />
        </button>
      </React.Fragment>

      {live && (
        <>
          <div className="sb-prog" style={{ '--p': pct }} aria-hidden="true">
            <div className="sb-prog-fill" />{processing && <div className="sb-prog-scan" />}
          </div>
          <div className="sb-head" style={{ '--p': pct }} aria-hidden="true" />
        </>
      )}
    </div>
  );
}
