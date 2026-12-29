// CONFIG page — storage, auth, network, database, behavior, danger zone.
// The logic is useConfigPage (config-logic.js); this file is Classic's view of it. A theme can
// register its own view of the page (gui/themes/slots.jsx, `pages: { config: … }`).
'use strict';

import { fmtBytes, qualityName, themeCards } from '../lib/util.js';
import { Toggle, Modal, Mascot } from '../components/common.jsx';
import { ApiAccessPanel } from '../components/api-access.jsx';
import { DesktopAppPanel } from '../components/desktop-app.jsx';
import { MASCOT_FRUSTRATED } from '../lib/mascots.js';
import { AUDIO_FORMATS, AUDIO_QUALITIES, CONTAINERS, QUALITIES, SPONSORBLOCK_CATEGORIES } from '../lib/constants.js';
import { useConfigPage } from './config-logic.js';
import { onLanguageChange, t, tp } from '../lib/i18n.js';

// Words that are the same in every language: names, a path, examples of what to type
const DB_FILE = '~/.mellow_dlp.duckdb';
const FFMPEG = 'FFmpeg';
const TEMPLATE_EXAMPLE = '%(title)s [%(id)s].%(ext)s';
const SUB_LANGS_EXAMPLE = 'en';
const COOKIES_FILE_EXAMPLE = 'cookies.txt';

// The Config page: its logic, drawn by the theme's view (Classic's unless the theme has one)
export function ConfigPage({ View = ClassicConfigView, ...props }) {
  const cfg = useConfigPage(props);
  return <View {...cfg} />;
}

export function ClassicConfigView(props) {
  const {
    showNotif, sysInfo, local, set, handleSave, handleReset,
  } = props;
  return (
    <div className="content active">
      <div className="vhead">
        <div>
          <div className="vlabel">{'システム設定 / ' + t('config.label')}</div>
          <div className="vtitle"><span style={{ color: 'var(--t1)' }}>{t('config.title')}</span> <span className="a">{t('config.titleAccent')}</span></div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }} data-tour="config-save">
          <button className="btn btn-secondary btn-sm" onClick={handleReset}>{t('config.resetDefaults')}</button>
          <button className="btn btn-primary btn-sm" onClick={handleSave}>{t('config.save')}</button>
        </div>
      </div>

      <div className="cfg-layout">
        {/* LEFT COLUMN */}
        <div>
          {/* STORAGE */}
          <CfgStorage {...props} />

          {/* DOWNLOAD DEFAULTS */}
          <CfgDefaults {...props} />

          {/* AUTHENTICATION */}
          <CfgAuth {...props} />
        </div>

        {/* RIGHT COLUMN */}
        <div>
          {/* NETWORK */}
          <CfgNetwork {...props} />

          {/* BEHAVIOR */}
          <CfgBehavior {...props} />

          {/* DATABASE */}
          <CfgDatabase {...props} />

          {/* APPEARANCE */}
          <CfgAppearance {...props} />

          {/* UI PREFERENCES */}
          <CfgInterface {...props} />

          <DesktopAppPanel local={local} set={set} sysInfo={sysInfo} />

          <ApiAccessPanel local={local} set={set} showNotif={showNotif} />

          {/* DANGER ZONE */}
          <CfgDanger {...props} />
        </div>
      </div>

      <CfgDangerModal {...props} />
    </div>
  );
}

// Config's sections, shared by every theme's view of the page (each lays them out its own way). Each takes
// the page's hook values (useConfigPage) as props.
export function CfgStorage(props) {
  const {
    local, set, browseFolder, namePreview, openArchiveFolder,
  } = props;
  return (
    <div className="cfg-panel" data-tour="config-storage">
      <div className="cfg-ph">
        <span className="ptag">{t('config.storage.tag')}</span>
        <span className="ptitle">{t('config.storage.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.storage.path')}</div>
            <div className="sl-sub">{t('config.storage.pathSub')}</div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <input className="inp-sm" style={{ width: 180 }} value={local.output_dir || ''} onChange={e => set('output_dir', e.target.value)} />
            <button className="btn btn-secondary btn-sm" onClick={browseFolder}>{t('config.browse')}</button>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.storage.db')}</div>
            <div className="sl-sub">{t('config.storage.dbSub')}</div>
          </div>
          <div className="settings-ctrl">
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)' }}>{DB_FILE}</span>
          </div>
        </div>
        <div className="settings-row" data-tour="config-template">
          <div className="settings-label">
            <div className="sl-name">{t('config.storage.template')}</div>
            <div className="sl-sub">{t('config.storage.templateSub')}</div>
            {namePreview && (
              <div className="sl-sub" title={t('config.storage.templateExample')}
                style={{ color: namePreview.ok ? 'var(--accent)' : 'var(--danger)', wordBreak: 'break-all' }}>
                {namePreview.ok ? '→ ' + namePreview.example : '✕ ' + namePreview.error}
              </div>
            )}
          </div>
          <div className="settings-ctrl">
            <input className="inp-sm" style={{ width: 220, borderColor: namePreview && !namePreview.ok ? 'var(--danger)' : undefined }}
              value={local.filename_template || ''} onChange={e => set('filename_template', e.target.value)} placeholder={TEMPLATE_EXAMPLE} />
          </div>
        </div>
        <div className="settings-row" data-tour="config-archive">
          <div className="settings-label">
            <div className="sl-name">{t('config.storage.archive')}</div>
            <div className="sl-sub">{t('config.storage.archiveSub')}</div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t3)' }}>
              {local.output_dir ? (local.output_dir.replace(/\\/g, '/').split('/').pop() || local.output_dir) + '/mellow_archive.txt' : t('config.storage.archiveDefault')}
            </span>
            <button className="btn btn-secondary btn-sm" onClick={openArchiveFolder}>{t('config.openFolder')}</button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgDefaults(props) {
  const {
    local, set,
  } = props;
  const sponsorTypes = local.sponsorblock_categories || [];
  return (
    <div className="cfg-panel" data-tour="config-defaults">
      <div className="cfg-ph">
        <span className="ptag">{t('config.defaults.tag')}</span>
        <span className="ptitle">{t('config.defaults.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.mode')}</div>
            <div className="sl-sub">{t('config.defaults.modeSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.default_mode || 'video'} onChange={e => set('default_mode', e.target.value)}>
              <option value="video">{t('config.defaults.video')}</option>
              <option value="audio">{t('config.defaults.audio')}</option>
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.quality')}</div>
            <div className="sl-sub">{t('config.defaults.qualitySub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.default_quality || '1080p'} onChange={e => set('default_quality', e.target.value)}>
              {QUALITIES.map(q => (
                <option key={q} value={q}>{qualityName(q)}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.container')}</div>
            <div className="sl-sub">{t('config.defaults.containerSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.default_container || 'mp4'} onChange={e => set('default_container', e.target.value)}>
              {CONTAINERS.map(c => <option key={c} value={c}>{c.toUpperCase()}</option>)}
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.audioFormat')}</div>
            <div className="sl-sub">{t('config.defaults.audioFormatSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.default_audio_format || 'mp3'} onChange={e => set('default_audio_format', e.target.value)}>
              {AUDIO_FORMATS.map(f => <option key={f} value={f}>{f.toUpperCase()}</option>)}
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.bitrate')}</div>
            <div className="sl-sub">{t('config.defaults.bitrateSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.default_audio_quality || 'best'} onChange={e => set('default_audio_quality', e.target.value)}>
              {AUDIO_QUALITIES.map(([v, label]) => <option key={v} value={v}>{v === 'best' ? qualityName(v) : label}</option>)}
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.subLangs')}</div>
            <div className="sl-sub">{t('config.defaults.subLangsSub')}</div>
          </div>
          <div className="settings-ctrl">
            <input className="inp-sm" style={{ width: 160 }} value={local.sub_langs || ''} placeholder={SUB_LANGS_EXAMPLE}
              onChange={e => set('sub_langs', e.target.value)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.autoSubs')}</div>
            <div className="sl-sub">{t('config.defaults.autoSubsSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.auto_subs === true} onChange={v => set('auto_subs', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.keepSubs')}</div>
            <div className="sl-sub">{t('config.defaults.keepSubsSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.keep_sub_files === true} onChange={v => set('keep_sub_files', v)} />
          </div>
        </div>
        <div className="settings-row" style={{ flexWrap: 'wrap' }}>
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.sponsor')}</div>
            <div className="sl-sub">{t('config.defaults.sponsorSub')}</div>
          </div>
          <div className="opts-toggles sponsor-types">
            {SPONSORBLOCK_CATEGORIES.map(c => (
              <label key={c} className="opts-toggle-item">
                <input type="checkbox" checked={sponsorTypes.includes(c)}
                  onChange={e => set('sponsorblock_categories',
                    SPONSORBLOCK_CATEGORIES.filter(k => (k === c ? e.target.checked : sponsorTypes.includes(k))))} />
                {t('config.defaults.sponsorTypes.' + c)}
              </label>
            ))}
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.skipShorts')}</div>
            <div className="sl-sub">{t('config.defaults.skipShortsSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.skip_shorts === true} onChange={v => set('skip_shorts', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.defaults.skipLive')}</div>
            <div className="sl-sub">{t('config.defaults.skipLiveSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.skip_live !== false} onChange={v => set('skip_live', v)} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgAuth(props) {
  const {
    local, set, browseCookiesProfile, browseCookies, testCookies, testingCookies,
  } = props;
  return (
    <div className="cfg-panel" data-tour="config-auth">
      <div className="cfg-ph">
        <span className="ptag">{t('config.auth.tag')}</span>
        <span className="ptitle">{t('config.auth.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.auth.browser')}</div>
            <div className="sl-sub">
              {t('config.auth.browserSub')}<span style={{ color: 'var(--warn)' }}>{t('config.auth.browserLocked')}</span>
            </div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <select className="sel" value={local.cookies_browser || 'none'} onChange={e => set('cookies_browser', e.target.value)}>
              {['none','chrome','firefox','edge','brave','safari'].map(b => (
                <option key={b} value={b}>{b === 'none' ? t('config.auth.disabled') : b.charAt(0).toUpperCase() + b.slice(1)}</option>
              ))}
            </select>
            {local.cookies_browser && local.cookies_browser !== 'none' && (
              <span style={{ fontSize: 10.5, color: 'var(--success)', fontFamily: 'var(--font-mono)' }}>{t('config.auth.active')}</span>
            )}
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.auth.profile')}</div>
            <div className="sl-sub">{t('config.auth.profileSub')}</div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <input className="inp-sm" style={{ width: 200 }} value={local.cookies_browser_profile || ''} onChange={e => set('cookies_browser_profile', e.target.value)} placeholder={t('config.auth.profileAuto')} />
            <button className="btn btn-secondary btn-sm" onClick={browseCookiesProfile}>{t('config.browse')}</button>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.auth.file')}</div>
            <div className="sl-sub">{t('config.auth.fileSub')}</div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <input className="inp-sm" style={{ width: 160 }} value={local.cookies_file || ''} onChange={e => set('cookies_file', e.target.value)} placeholder={COOKIES_FILE_EXAMPLE} />
            <button className="btn btn-secondary btn-sm" onClick={browseCookies}>{t('config.browse')}</button>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.auth.status')}</div>
            <div className="sl-sub">{t('config.auth.statusSub')}</div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {(local.cookies_browser && local.cookies_browser !== 'none')
              ? <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--success)' }}>{tp('config.auth.usingBrowser', { browser: local.cookies_browser })}{local.cookies_browser_profile ? t('config.auth.customProfile') : ''}</span>
              : local.cookies_file
              ? <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--accent)' }}>{t('config.auth.usingFile')}</span>
              : <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--t4)' }}>{t('config.auth.none')}</span>
            }
            {((local.cookies_browser && local.cookies_browser !== 'none') || local.cookies_file) && (
              <button className="btn btn-secondary btn-sm" onClick={testCookies} disabled={testingCookies}
                title={t('config.auth.testHint')}>
                {testingCookies ? t('config.auth.testing') : t('config.auth.test')}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgNetwork(props) {
  const {
    local, set,
  } = props;
  return (
    <div className="cfg-panel" data-tour="config-network">
      <div className="cfg-ph">
        <span className="ptag">{t('config.network.tag')}</span>
        <span className="ptitle">{t('config.network.title')}</span>
      </div>
      <div className="cfg-body">
        {[
          { key: 'concurrent_fragments', label: t('config.network.fragments'), sub: t('config.network.fragmentsSub'), type: 'number', min: 1, max: 16 },
          { key: 'rate_limit', label: t('config.network.rateLimit'), sub: t('config.network.rateLimitSub'), type: 'text', placeholder: '5M' },
          { key: 'proxy', label: t('config.network.proxy'), sub: t('config.network.proxySub'), type: 'text', placeholder: 'http://...' },
          { key: 'external_downloader', label: t('config.network.external'), sub: t('config.network.externalSub'), type: 'text', placeholder: 'aria2c' },
          { key: 'sleep_interval', label: t('config.network.sleep'), sub: t('config.network.sleepSub'), type: 'number', min: 0, max: 60 },
          { key: 'retries', label: t('config.network.retries'), sub: t('config.network.retriesSub'), type: 'number', min: 0, max: 10 },
        ].map(f => (
          <div key={f.key} className="settings-row">
            <div className="settings-label">
              <div className="sl-name">{f.label}</div>
              <div className="sl-sub">{f.sub}</div>
            </div>
            <div className="settings-ctrl">
              <input
                className="inp-sm"
                style={{ width: 110 }}
                type={f.type}
                min={f.min}
                max={f.max}
                value={local[f.key] !== undefined ? local[f.key] : ''}
                placeholder={f.placeholder || ''}
                onChange={e => set(f.key, e.target.value)}
              />
            </div>
          </div>
        ))}
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.network.ipv4')}</div>
            <div className="sl-sub">{t('config.network.ipv4Sub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.force_ipv4 === true} onChange={v => set('force_ipv4', v)} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgBehavior(props) {
  const {
    local, set, setDesktopNotifications,
  } = props;
  return (
    <div className="cfg-panel" data-tour="config-behavior">
      <div className="cfg-ph">
        <span className="ptag">{t('config.behavior.tag')}</span>
        <span className="ptitle">{t('config.behavior.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.workers')}</div>
            <div className="sl-sub">{t('config.behavior.workersSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.download_workers || 1} onChange={e => set('download_workers', parseInt(e.target.value, 10))}>
              {[1, 2, 3].map(n => <option key={n} value={n}>{n}</option>)}
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.later')}</div>
            <div className="sl-sub">{t('config.behavior.laterSub')}</div>
          </div>
          <div className="settings-ctrl">
            <input type="time" className="inp-sm" style={{ width: 110 }} value={local.schedule_start || '02:00'}
              onChange={e => set('schedule_start', e.target.value)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.queueDone')}</div>
            <div className="sl-sub">{t('config.behavior.queueDoneSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.on_queue_done || 'nothing'} onChange={e => set('on_queue_done', e.target.value)}>
              <option value="nothing">{t('config.behavior.doNothing')}</option>
              <option value="open_folder">{t('config.behavior.openFolder')}</option>
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.awake')}</div>
            <div className="sl-sub">{t('config.behavior.awakeSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.keep_awake !== false} onChange={v => set('keep_awake', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.autoSync')}</div>
            <div className="sl-sub">{t('config.behavior.autoSyncSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.auto_sync_enabled === true} onChange={v => set('auto_sync_enabled', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.interval')}</div>
            <div className="sl-sub">{t('config.behavior.intervalSub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={local.auto_sync_default_interval || 'daily'} onChange={e => set('auto_sync_default_interval', e.target.value)}>
              <option value="6h">{t('config.behavior.every6h')}</option>
              <option value="daily">{t('config.behavior.daily')}</option>
              <option value="weekly">{t('config.behavior.weekly')}</option>
            </select>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.clipboard')}</div>
            <div className="sl-sub">{t('config.behavior.clipboardSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.clipboard_watch !== false} onChange={v => set('clipboard_watch', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.notifications')}</div>
            <div className="sl-sub">{t('config.behavior.notificationsSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.desktop_notifications === true} onChange={setDesktopNotifications} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.updateCheck')}</div>
            <div className="sl-sub">{t('config.behavior.updateCheckSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.update_check_on_launch !== false} onChange={v => set('update_check_on_launch', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.behavior.sound')}</div>
            <div className="sl-sub">{t('config.behavior.soundSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.completion_sound === true} onChange={v => set('completion_sound', v)} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgDatabase(props) {
  const {
    installAppUpdate, installFfmpeg, cancelFfmpeg, ffmpegInstall, showWhatsNew, sysInfo, local, set, vacuuming, doVacuum, openLog,
    downloadBackup, restoreInputRef, restoring, handleRestoreFile, appUpdate, checkingApp, checkAppUpdate, updateInfo,
    checking, checkUpdate, updating, updateYtdlp, openReleasePage,
  } = props;
  return (
    <div className="cfg-panel">
      <div className="cfg-ph">
        <span className="ptag amber">{t('config.db.tag')}</span>
        <span className="ptitle">{t('config.db.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.db.write')}</div>
            <div className="sl-sub">{t('config.db.writeSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.write_metadata !== false} onChange={v => set('write_metadata', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.db.engine')}</div>
            <div className="sl-sub">{t('config.db.engineSub')}</div>
          </div>
          <div className="settings-ctrl">
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--accent-2)' }}>{t('config.db.engineName')}</span>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.db.size')}</div>
            <div className="sl-sub">{t('config.db.sizeSub')}</div>
          </div>
          <div className="settings-ctrl">
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--accent)' }}>{fmtBytes(sysInfo.db_size_bytes || 0)}</span>
          </div>
        </div>
        <div className="settings-row" data-tour="config-log">
          <div className="settings-label">
            <div className="sl-name">{t('config.db.log')}</div>
            <div className="sl-sub">{sysInfo.log_path || t('config.db.logSub')}</div>
          </div>
          <div className="settings-ctrl">
            <button className="btn btn-secondary btn-sm" onClick={openLog}>{t('config.db.openLog')}</button>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.db.vacuum')}</div>
            <div className="sl-sub">{t('config.db.vacuumSub')}</div>
          </div>
          <div className="settings-ctrl">
            <button className="btn btn-secondary btn-sm" onClick={doVacuum} disabled={vacuuming}>
              {vacuuming ? t('config.db.vacuuming') : t('config.db.vacuumButton')}
            </button>
          </div>
        </div>
        <div className="settings-row" data-tour="config-backup">
          <div className="settings-label">
            <div className="sl-name">{t('config.db.backup')}</div>
            <div className="sl-sub">{t('config.db.backupSub')}</div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <button className="btn btn-secondary btn-sm" onClick={downloadBackup}>
              {t('config.db.backupButton')}
            </button>
            <button className="btn btn-secondary btn-sm" disabled={restoring}
              onClick={() => restoreInputRef.current && restoreInputRef.current.click()}>
              {restoring ? t('config.db.restoring') : t('config.db.restore')}
            </button>
            <input ref={restoreInputRef} type="file" accept=".zip" style={{ display: 'none' }} onChange={handleRestoreFile} />
          </div>
        </div>
        <div className="settings-row" data-tour="config-ffmpeg">
          <div className="settings-label">
            <div className="sl-name">{FFMPEG}</div>
            <div className="sl-sub" title={sysInfo.ffmpeg_path || ''}>
              {ffmpegInstall
                ? <span style={{ color: 'var(--warn)' }}>
                    {ffmpegInstall.stage === 'downloading' ? t(ffmpegInstall.waiting ? 'config.ffmpeg.waiting' : 'config.ffmpeg.downloading', { pct: ffmpegInstall.pct }) : t('config.ffmpeg.installing')}
                  </span>
                : sysInfo.ffmpeg
                ? <span style={{ color: 'var(--success)' }}>
                    {sysInfo.ffmpeg_installed_by_app ? t('config.ffmpeg.byApp') : t('config.ffmpeg.found')} — {sysInfo.ffmpeg_path}
                  </span>
                : sysInfo.ffmpeg_unusable
                ? <span style={{ color: 'var(--danger)' }} title={sysInfo.ffmpeg_unusable.path}>
                    {tp('config.ffmpeg.wontStart', { path: sysInfo.ffmpeg_unusable.path, reason: sysInfo.ffmpeg_unusable.reason })}
                    {sysInfo.ffmpeg_installable ? '' : '. ' + (sysInfo.ffmpeg_install_note || '')}
                  </span>
                : <span style={{ color: 'var(--danger)' }}>
                    {t('config.ffmpeg.missing')}{sysInfo.ffmpeg_installable ? '' : '. ' + (sysInfo.ffmpeg_install_note || '')}
                  </span>}
            </div>
          </div>
          <div className="settings-ctrl">
            {ffmpegInstall && ffmpegInstall.stage === 'downloading' ? (
              <button className="btn btn-ghost btn-sm" onClick={cancelFfmpeg}>{t('config.ffmpeg.cancel')}</button>
            ) : !sysInfo.ffmpeg && sysInfo.ffmpeg_installable && (
              <button className="btn btn-amber btn-sm" onClick={installFfmpeg} disabled={!!ffmpegInstall}>
                {ffmpegInstall ? '...' : t('config.ffmpeg.get')}
              </button>
            )}
          </div>
        </div>
        <div className="settings-row" data-tour="config-versions">
          <div className="settings-label">
            <div className="sl-name">{t('config.app.name')}</div>
            <div className="sl-sub">
              {'v' + (sysInfo.app_version || '?') + ' — '}
              {appUpdate && appUpdate.error ? <span style={{ color: 'var(--danger)' }}>{tp('config.app.checkFailed', { error: appUpdate.error })}</span>
                : appUpdate && appUpdate.update_available ? <span style={{ color: 'var(--warn)' }}>
                    {tp('config.app.available', { version: appUpdate.latest })}{!appUpdate.can_install && appUpdate.install_note ? ' — ' + appUpdate.install_note : ''}
                  </span>
                : appUpdate && appUpdate.message ? appUpdate.message
                : appUpdate ? <span style={{ color: 'var(--success)' }}>{t('config.upToDate')}</span>
                : t('config.app.published')}
            </div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <button className="btn btn-secondary btn-sm" onClick={showWhatsNew}>{t('config.app.whatsNew')}</button>
            <button className="btn btn-secondary btn-sm" title={t('config.app.githubHint')}
              onClick={() => openReleasePage('repo')}>{t('config.app.github')}</button>
            <button className="btn btn-secondary btn-sm" onClick={checkAppUpdate} disabled={checkingApp}>{checkingApp ? '...' : t('config.check')}</button>
            {appUpdate && appUpdate.update_available && (appUpdate.can_install
              ? <button className="btn btn-amber btn-sm" onClick={() => installAppUpdate()}
                  title={appUpdate.download_size ? t('config.app.sizeChecked', { size: fmtBytes(appUpdate.download_size) }) : undefined}>
                  {tp('config.app.updateTo', { version: appUpdate.latest })}
                </button>
              : <button className="btn btn-amber btn-sm" onClick={() => openReleasePage()}>{tp('config.app.get', { version: appUpdate.latest })}</button>
            )}
          </div>
        </div>
        <div className="settings-row" data-tour="config-js">
          <div className="settings-label">
            <div className="sl-name">{t('config.js.name')}</div>
            <div className="sl-sub" title={sysInfo.js_runtime ? sysInfo.js_runtime.path : ''}>
              {!sysInfo.js_runtime
                ? <span style={{ color: 'var(--warn)' }}>{t('config.js.none')}</span>
                : !sysInfo.js_runtime.supported
                ? <span style={{ color: 'var(--warn)' }}>
                    {tp('config.js.tooOld', { name: sysInfo.js_runtime.name, version: sysInfo.js_runtime.version })}
                  </span>
                : <span style={{ color: 'var(--success)' }}>
                    {tp('config.js.ok', { name: sysInfo.js_runtime.name, version: sysInfo.js_runtime.version })}
                  </span>}
            </div>
          </div>
          <div className="settings-ctrl">
            {!(sysInfo.js_runtime && sysInfo.js_runtime.supported) && (
              <button className="btn btn-secondary btn-sm" title={t('config.js.getHint')}
                onClick={() => openReleasePage('nodejs')}>{t('config.js.get')}</button>
            )}
          </div>
        </div>
        <div className="settings-row" data-tour="config-ytdlp">
          <div className="settings-label">
            <div className="sl-name">{t('config.ytdlp.name')}</div>
            <div className="sl-sub">
              {updateInfo && updateInfo.pending_restart
                ? <span style={{ color: 'var(--warn)' }}>{tp('config.ytdlp.pending', { version: updateInfo.pending_restart })}</span>
                : updateInfo && !updateInfo.error && updateInfo.update_available
                ? <span style={{ color: 'var(--warn)' }}>{tp('config.ytdlp.available', { latest: updateInfo.latest, installed: updateInfo.installed })}</span>
                : updateInfo && !updateInfo.error ? <span style={{ color: 'var(--success)' }}>{tp('config.ytdlp.upToDate', { installed: updateInfo.installed })}</span>
                : t('config.ytdlp.checkBelow')
              }
            </div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <button className="btn btn-secondary btn-sm" onClick={checkUpdate} disabled={checking}>{checking ? '...' : t('config.check')}</button>
            {updateInfo && updateInfo.update_available && (
              <button className="btn btn-amber btn-sm" disabled={updating} onClick={updateYtdlp}>{updating ? t('config.ytdlp.updating') : t('config.ytdlp.update')}</button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgAppearance(props) {
  const {
    currentTheme, pickTheme, currentLanguage, systemLanguage, languages, pickLanguage,
  } = props;
  return (
    <div className="cfg-panel" data-tour="config-appearance">
      <div className="cfg-ph">
        <span className="ptag" style={{ background: 'var(--accent-3)' }}>{t('config.appearance.tag')}</span>
        <span className="ptitle">{t('config.appearance.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="theme-grid">
          {themeCards(currentTheme).map(card => {
            const on = card.id === currentTheme;
            const swatches = (
              <div className="theme-swatches" aria-hidden="true">
                {card.swatches.map((colour, i) => <span key={i} className="theme-swatch" style={{ background: colour }} />)}
              </div>
            );
            if (!card.pair) return (
              <div key={card.id} className={'theme-card' + (on ? ' on' : '')}
                role="button" tabIndex={0} aria-pressed={on}
                aria-label={t('config.appearance.theme', { name: card.name })}
                onClick={() => pickTheme(card.id)}
                onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickTheme(card.id); } }}>
                {swatches}
                <div className="theme-name">{card.name}</div>
                <div className="theme-current">{on ? t('config.appearance.current') : ''}</div>
              </div>
            );
            // Two versions, one card: a click picks the version shown; the keyboard uses the switch
            return (
              <div key={card.pair.dark} className={'theme-card' + (on ? ' on' : '')}
                role="group" aria-label={t('config.appearance.theme', { name: card.name })}
                onClick={() => pickTheme(card.id)}>
                {swatches}
                <div className="theme-name">{card.name}</div>
                <div className="theme-mode">
                  {[['dark', t('config.appearance.dark')], ['light', t('config.appearance.light')]].map(([version, label]) => {
                    const id = card.pair[version];
                    const pressed = id === currentTheme;
                    return (
                      <button key={version} type="button" className={'theme-mode-btn' + (pressed ? ' on' : '')}
                        aria-pressed={pressed} aria-label={card.name + ' ' + label.toLowerCase()}
                        onClick={e => { e.stopPropagation(); pickTheme(id); }}>{label}</button>
                    );
                  })}
                </div>
                <div className="theme-current">{on ? t('config.appearance.current') : ''}</div>
              </div>
            );
          })}
        </div>
        <div className="settings-row" style={{ marginTop: 14 }}>
          <div className="settings-label">
            <div className="sl-name">{t('config.language.name')}</div>
            <div className="sl-sub">{t('config.language.sub')}</div>
          </div>
          <div className="settings-ctrl">
            <select className="sel" value={currentLanguage} aria-label={t('config.language.name')}
              onChange={e => pickLanguage(e.target.value)}>
              <option value="auto">{t('config.language.auto', { language: systemLanguage })}</option>
              {languages.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgInterface(props) {
  const {
    local, set,
  } = props;
  return (
    <div className="cfg-panel">
      <div className="cfg-ph">
        <span className="ptag" style={{ background: 'var(--accent-3)' }}>{t('config.appearance.tag')}</span>
        <span className="ptitle">{t('config.interface.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.interface.victory')}</div>
            <div className="sl-sub">{t('config.interface.victorySub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.ui_victory_animation !== false} onChange={v => set('ui_victory_animation', v)} />
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.interface.sync')}</div>
            <div className="sl-sub">{t('config.interface.syncSub')}</div>
          </div>
          <div className="settings-ctrl">
            <Toggle checked={local.ui_victory_sync !== false} onChange={v => set('ui_victory_sync', v)} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgDanger(props) {
  const {
    setDangerModal,
  } = props;
  return (
    <div className="cfg-panel cfg-danger" data-tour="config-danger">
      <div className="cfg-ph">
        <span className="ptag red">{t('config.danger.tag')}</span>
        <span className="ptitle" style={{ color: 'var(--danger)' }}>{t('config.danger.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.danger.purge')}</div>
            <div className="sl-sub">{t('config.danger.purgeSub')}</div>
          </div>
          <div className="settings-ctrl">
            <button className="btn btn-danger btn-sm" onClick={() => setDangerModal('purge')}>{t('config.danger.purgeButton')}</button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function CfgDangerModal(props) {
  const {
    dangerModal, setDangerModal, doPurge,
  } = props;
  return (
    <>
      {dangerModal === 'purge' && (
        <Modal
          title={t('config.danger.modalTitle')}
          onClose={() => setDangerModal(null)}
          footer={
            <>
              <button className="btn btn-secondary btn-sm" onClick={() => setDangerModal(null)}>{t('common.cancel')}</button>
              <button className="btn btn-danger btn-sm" onClick={doPurge}>{t('config.danger.purgeButton')}</button>
            </>
          }
        >
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
            <Mascot src={MASCOT_FRUSTRATED} className="error-mascot" wrapClass="error-mascot" style={{ width: 80 }} />
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--t2)', textAlign: 'center', lineHeight: 1.8 }}>
              {t('config.danger.text1')}<br />
              {t('config.danger.text2')}<br />
              <span style={{ color: 'var(--danger)' }}>{t('config.danger.text3')}</span>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

// The sections in Classic's order, for a theme's index: [id, label, component, data-tour]. The labels are in
// the current language: an imported `let` follows each change of it (as vault-logic's MISSING_HINT)
const configSections = () => [
  ['storage', CfgStorage], ['defaults', CfgDefaults], ['auth', CfgAuth], ['network', CfgNetwork], ['behavior', CfgBehavior],
  ['database', CfgDatabase], ['appearance', CfgAppearance], ['interface', CfgInterface], ['danger', CfgDanger],
].map(([id, component]) => [id, t('config.sections.' + id), component]);
export let CONFIG_SECTIONS = configSections();
onLanguageChange(() => { CONFIG_SECTIONS = configSections(); });
