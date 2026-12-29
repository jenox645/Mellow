// Theme Tactical's window: a header strip with section tabs, an instrument rail on the right, a
// command bar and an annunciator row (gui/themes/tactical/DIRECTION.md). Registered in ../slots.jsx;
// each part gets exactly the props Classic's part gets (gui/components/chrome.jsx) and offers the same
// things. Styles: ../tactical.css.
'use strict';

import { fitCanvas, fmtBytes, fmtPct, fmtSpeed, themeRgba } from '../../lib/util.js';
import { dateLocale, t } from '../../lib/i18n.js';
import { everyWhileVisible, useCanvasWidth } from '../../lib/hooks.js';
import { SVG } from '../../components/icons.jsx';
import { SegBar } from './ornaments.jsx';
import {
  TACTICAL_GAUGE_SEGMENTS as GAUGE_SEGMENTS, TACTICAL_RAIL_GRAPH_BARS as RAIL_GRAPH_BARS,
  TACTICAL_RAIL_GRAPH_H as RAIL_GRAPH_H, TACTICAL_DISK_SEGMENTS as DISK_SEGMENTS,
} from '../../lib/constants.js';
import { usePreloadedVictoryArt } from './victory.jsx';

// The six sections, in the order of the 1–6 keys. Their names: tactical.chrome.nav.ID in gui/i18n;
// tactical.chrome.role.ID is what the command bar calls the page
const navName = id => t('tactical.chrome.nav.' + id);
const PAGES = [
  { id: 'feed', num: '01' },
  { id: 'queue', num: '02' },
  { id: 'vault', num: '03' },
  { id: 'analytics', num: '04', lake: true },
  { id: 'signal', num: '05', lake: true },
  { id: 'config', num: '06', lake: true },
];

// The Sidebar slot: the header strip (brand, section tabs, system state) and the instrument rail
export function TacticalSidebar({ page, setPage, appState, stats, speedHistory, theme, sysInfo }) {
  const canvasRef = React.useRef(null);
  // Drawn at every speed sample, so a redraw reads no layout and no style (#144): the width comes from a
  // ResizeObserver and the colours are read once per theme (a canvas can't resolve var())
  const graphWidth = useCanvasWidth(canvasRef);
  const graphColors = React.useMemo(() => ({
    live: themeRgba('--accent-rgb', 1), on: themeRgba('--t2-rgb', 0.55), off: themeRgba('--t2-rgb', 0.25),
  }), [theme]);

  // Speed history as bars: the newest on the right, the last one in the accent
  React.useEffect(() => {
    const c = canvasRef.current;
    const w = graphWidth;
    const ctx = c && fitCanvas(c, w, RAIL_GRAPH_H);
    if (!ctx) return;
    const pts = speedHistory.slice(-RAIL_GRAPH_BARS);
    while (pts.length < RAIL_GRAPH_BARS) pts.unshift(0);
    const maxV = Math.max(...pts, 1);
    const step = w / RAIL_GRAPH_BARS;
    pts.forEach((v, i) => {
      const h = Math.max(1, Math.round((v / maxV) * (RAIL_GRAPH_H - 2)));
      const live = i === pts.length - 1 && v > 0;
      ctx.fillStyle = live ? graphColors.live : v > 0 ? graphColors.on : graphColors.off;
      ctx.fillRect(Math.round(i * step), RAIL_GRAPH_H - h, Math.max(1, Math.floor(step) - 1), h);
    });
  }, [speedHistory, graphColors, graphWidth]);

  const currentSpeed = speedHistory.length ? speedHistory[speedHistory.length - 1] : 0;
  const peak = Math.max(...speedHistory, 1);
  const lit = currentSpeed > 0 ? Math.max(1, Math.round((currentSpeed / peak) * GAUGE_SEGMENTS)) : 0;
  const [speedNum, speedUnit] = fmtSpeed(currentSpeed).split(' ');
  const trouble = !sysInfo.ffmpeg || appState === 'error';
  const statusText = !sysInfo.ffmpeg ? t('tactical.chrome.ffmpegMissing') : appState === 'error' ? t('tactical.chrome.lastFailed') : t('tactical.chrome.nominal');
  const [dbNum, dbUnit] = fmtBytes(stats.total_size_bytes || 0).split(' ');

  return (
    <>
      <header className={'tac-head' + (lit ? ' live' : '')}>
        <div className="tac-brand">
          <img src="assets/mellow.ico" className="tac-brand-img" alt="" onError={(e) => { e.target.style.display = 'none'; }} />
          <div className="tac-brand-text">
            <div className="tac-brand-name">MELLOW<span>DLP</span></div>
            <div className="tac-brand-sub">{t('tactical.chrome.console', { version: sysInfo.app_version ? 'v' + sysInfo.app_version : '—' })}</div>
          </div>
        </div>

        <nav className="tac-tabs" aria-label={t('tactical.chrome.sections')}>
          {PAGES.map((p, i) => (
            <button
              type="button"
              key={p.id}
              className={'tac-tab nav-item' + (page === p.id ? ' on' : '') + (p.lake && !PAGES[i - 1].lake ? ' tac-tab-gap' : '')}
              aria-current={page === p.id ? 'page' : undefined}
              title={t('tactical.chrome.tabHint', { page: navName(p.id), key: i + 1 })}
              onClick={() => setPage(p.id)}
            >
              <span className="tac-tab-num">{p.num}</span>
              <span className="tac-tab-icon" dangerouslySetInnerHTML={{ __html: SVG[p.id] }} />
              <span className="tac-tab-label">{navName(p.id)}</span>
            </button>
          ))}
        </nav>

        <div className={'tac-annun' + (trouble ? ' warn' : '')} title={t('tactical.chrome.statusHint', { status: statusText })}>
          <div className="tac-annun-cap">{t('tactical.chrome.sysStatus')}</div>
          <div className="tac-annun-state"><i className="tac-lamp" /><span>{statusText}</span></div>
        </div>
      </header>

      <aside className="tac-rail" aria-label={t('tactical.chrome.telemetry')}>
        <div className="tac-rail-cap">TLM</div>

        <div className={'tac-gauge' + (lit ? ' live' : '')} title={t('tactical.chrome.speedHint')}>
          <div className="tac-rail-label">{t('tactical.chrome.dlSpeed')}</div>
          <div className="tac-gauge-segs" aria-hidden="true">
            {Array.from({ length: GAUGE_SEGMENTS }, (_, i) => (
              <i key={i} className={'tac-seg' + (GAUGE_SEGMENTS - i <= lit ? ' on' : '')} />
            ))}
          </div>
          <div className="tac-gauge-val">{speedNum}<span>{speedUnit}</span></div>
        </div>

        <div className="tac-rail-graph" title={t('tactical.chrome.samples')}>
          <canvas ref={canvasRef} />
        </div>

        {/* keyed by their value: a readout that changes ticks (tactical.css tac-tick) */}
        <div className="tac-read" title={t('tactical.chrome.recordsHint')}>
          <div className="tac-rail-label">{t('tactical.chrome.records')}</div>
          <div className="tac-read-val" key={stats.total_downloads || 0}>{(stats.total_downloads || 0).toLocaleString(dateLocale())}</div>
        </div>
        <div className="tac-read" title={t('tactical.chrome.totalHint')}>
          <div className="tac-rail-label">{t('tactical.chrome.total')}</div>
          <div className="tac-read-val" key={dbNum + dbUnit}>{dbNum}<span>{dbUnit}</span></div>
        </div>
        <div className="tac-read" title={t('tactical.chrome.libraryHint')}>
          <div className="tac-rail-label">{t('tactical.chrome.library')}</div>
          <div className="tac-read-val" key={stats.library_playlists || 0}>{stats.library_playlists || 0}</div>
        </div>

        {/* The rail is 92 px wide: too narrow for a mascot to be seen (it was a 71 px box), so the
            scale runs to the bottom; Tactical's Mellow is on the splash */}
        <div className="tac-rail-fill" aria-hidden="true" />
      </aside>
    </>
  );
}

// The TopBar slot: the command bar under the header (where you are, GUIDE, the clock)
export function TacticalTopBar({ page, onGuide }) {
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

  const meta = PAGES.find(p => p.id === page) || PAGES[0];

  return (
    <div className="tac-cmd">
      <div className="tac-cmd-sec" key={meta.id}>SEC {meta.num}</div>
      <div className="tac-cmd-path">
        MELLOW <i>/</i> <b>{meta.id === 'feed' ? t('tactical.chrome.path.feed') : navName(meta.id)}</b> <i>/</i> {t('tactical.chrome.role.' + meta.id)}
      </div>
      <div className="tac-cmd-ticks" aria-hidden="true" />
      <div className="tac-cmd-keys" title={t('tactical.chrome.keysHint')}>
        <kbd>1</kbd>–<kbd>6</kbd> {t('tactical.chrome.section')} <kbd>?</kbd> {t('tactical.chrome.keys')}
      </div>
      {onGuide && (
        <button type="button" className="tac-cmd-guide topbar-guide" onClick={onGuide}
          title={t('tactical.chrome.guideHint')}>
          ? {t('tactical.chrome.guide')} <kbd>G</kbd>
        </button>
      )}
      <div className="tac-cmd-date">{date}</div>
      <div className="tac-cmd-time">{time}</div>
      <div className="tac-cmd-opr">ADMIN</div>
    </div>
  );
}

// The PageFrame slot: the page sits in a bracketed frame; a line sweeps it when the section changes
export function TacticalPageFrame({ page, children }) {
  usePreloadedVictoryArt();
  return (
    <div className="tac-frame" data-page={page}>
      {children}
      <div className="tac-frame-sweep" key={page} aria-hidden="true" />
    </div>
  );
}

// The download folder, short: its last two parts ("…/Music/Lo-fi"), the whole path on hover
function shortPath(p) {
  if (!p) return '—';
  const parts = p.split(/[\\/]+/).filter(Boolean);
  return parts.length <= 2 ? p : '…/' + parts.slice(-2).join('/');
}

// Free space as lit segments on a log scale: 1 GB lights 2 of 10, 10 GB 6, 100 GB and more all 10
function diskSegments(free) {
  if (!free) return 0;
  return Math.max(1, Math.min(DISK_SEGMENTS, Math.round(2 + 4 * Math.log10(free / 1e9))));
}

// The StatusBar slot: a telemetry strip. It says something only when it matters: the link lamp, a tick
// tape that carries the live speed trace (STANDBY when idle), one health lamp that stays quiet while
// yt-dlp and FFmpeg are fine and turns into its action when not (GET FFMPEG, its progress, a newer
// MellowDLP), the disk as a segment gauge, and the download folder, short.
export function TacticalStatusBar({ sysInfo, speedHistory, config, appUpdate, onAppUpdate, ffmpegInstall, onGetFfmpeg, onOpenConfig, dlState, isPaused }) {
  const paused = !!dlState && isPaused;
  const pts = speedHistory.length ? speedHistory : [0];
  const currentSpeed = pts[pts.length - 1] || 0;
  const live = currentSpeed > 0;
  const max = Math.max(...pts, 1);
  const W = 600, H = 26;
  const line = pts.map((v, i) => `${(i * W / Math.max(pts.length - 1, 1)).toFixed(1)},${(H - 4 - (v / max) * (H - 9)).toFixed(1)}`).join(' ');
  const [num, unit] = fmtSpeed(currentSpeed).split(' ');
  const health = t('tactical.chrome.health', {
    ytdlp: sysInfo.ytdlp_version || '—',
    ffmpeg: sysInfo.ffmpeg ? 'OK' + (sysInfo.ffmpeg_path ? ' (' + sysInfo.ffmpeg_path + ')' : '') : t('tactical.chrome.healthMissing'),
  });
  const free = sysInfo.disk_free_bytes;

  return (
    <div className="statusbar tac-status tx-strip">
      <div className={'tx-strip-link' + (live ? ' live' : '')}><i aria-hidden="true" />{t('tactical.chrome.' + (live ? 'linkLive' : paused ? 'linkPaused' : 'linkIdle'))}</div>

      <div className={'tx-strip-tape' + (live ? ' live' : '')} title={t('tactical.chrome.samples')}>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
          {Array.from({ length: 61 }, (_, i) => (
            <line key={i} className="tk" x1={i * 10} x2={i * 10} y1={i % 10 ? H - 5 : H - 9} y2={H} vectorEffect="non-scaling-stroke" />
          ))}
          {live && <polyline className="ln" points={line} vectorEffect="non-scaling-stroke" />}
        </svg>
        <span className="rd">{live ? <><b>{num}</b> {(unit || '').toUpperCase()}</> : paused ? t('tactical.feed.paused') : t('tactical.chrome.standby')}</span>
      </div>

      {ffmpegInstall ? (
        <button type="button" className="tx-strip-health warn sb-update" onClick={onOpenConfig} title={t('tactical.chrome.ffmpegGetting')}>
          <i aria-hidden="true" />FFMPEG {ffmpegInstall.stage === 'downloading' ? fmtPct(ffmpegInstall.pct || 0) : t('tactical.chrome.installing')}
          {ffmpegInstall.waiting && ' · ' + t('tactical.chrome.noConnection')}
        </button>
      ) : !sysInfo.ffmpeg && sysInfo.ffmpeg_installable ? (
        <button type="button" className="err sb-update sb-ffmpeg-get" onClick={onGetFfmpeg}
          title={t('tactical.chrome.ffmpegGetHint')}>
          {t('tactical.chrome.ffmpegGet')}
        </button>
      ) : (
        <div className={'tx-strip-health' + (sysInfo.ffmpeg ? '' : ' err')}
          title={sysInfo.ffmpeg ? health : (sysInfo.ffmpeg_install_note || t('tactical.chrome.ffmpegNeeded'))}>
          <i aria-hidden="true" />{sysInfo.ffmpeg ? t('tactical.chrome.systems') : t('tactical.chrome.ffmpegMissing')}
        </div>
      )}
      {appUpdate && (
        <button type="button" className="sb-update" onClick={onAppUpdate}
          title={appUpdate.can_install
            ? t('tactical.chrome.updateHint', { version: appUpdate.latest })
            : (appUpdate.install_note || t('tactical.chrome.releasePage'))}>
          ⬆ MELLOWDLP {appUpdate.latest} — {appUpdate.can_install ? t('tactical.chrome.update') : t('tactical.chrome.getIt')}
        </button>
      )}

      {free != null && (
        <div className={'tx-strip-disk' + (sysInfo.disk_low ? ' err' : '')} title={t('tactical.chrome.diskHint')}>
          {sysInfo.disk_low ? t('tactical.chrome.diskLow') : t('tactical.chrome.disk')}
          <SegBar value={diskSegments(free) / DISK_SEGMENTS} segments={DISK_SEGMENTS} className={sysInfo.disk_low ? 'err' : ''} />
          <b>{fmtBytes(free)}</b>
        </div>
      )}
      <div className="tx-strip-out sb-path" title={config.output_dir || undefined}>{t('tactical.chrome.out')} <span>{shortPath(config.output_dir)}</span></div>
    </div>
  );
}
