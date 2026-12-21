// Config → IN THE BACKGROUND: the daily sync's time, and in the desktop app
// (src-tauri/, sysInfo.shell === 'tauri') the tray: run in the background,
// start with the system, notify from the tray (mellow/shell.py, scheduler.py).
'use strict';

import { Toggle } from './common.jsx';
import { t } from '../lib/i18n.js';

// The key names are the same in every language
const SHORTCUT_EXAMPLE = 'Ctrl+Alt+D';

const systemName = () => {
  const p = (typeof navigator !== 'undefined' && navigator.platform) || '';
  if (/Win/i.test(p)) return 'Windows';
  if (/Mac/i.test(p)) return 'macOS';
  return '';
};

function Row({ name, sub, children }) {
  return (
    <div className="settings-row">
      <div className="settings-label">
        <div className="sl-name">{name}</div>
        <div className="sl-sub">{sub}</div>
      </div>
      <div className="settings-ctrl">{children}</div>
    </div>
  );
}

export function DesktopAppPanel({ local, set, sysInfo }) {
  const tray = sysInfo && sysInfo.shell === 'tauri';
  const system = systemName();
  return (
    <div className="cfg-panel" data-tour="config-background">
      <div className="cfg-ph">
        <span className="ptag">{t('config.background.tag')}</span>
        <span className="ptitle">{t('config.background.title')}</span>
      </div>
      <div className="cfg-body">
        {tray && (
          <Row name={t('config.background.run')}
            sub={t('config.background.runSub')}>
            <Toggle checked={local.run_in_background !== false} onChange={v => set('run_in_background', v)} />
          </Row>
        )}
        {tray && (
          <Row name={system ? t('config.background.startWith', { system }) : t('config.background.startAtLogin')}
            sub={t('config.background.startSub')}>
            <Toggle checked={local.start_with_system === true} onChange={v => set('start_with_system', v)} />
          </Row>
        )}
        {tray && (
          <Row name={t('config.background.shortcut')}
            sub={t('config.background.shortcutSub')}>
            <input type="text" className="inp-sm" style={{ width: 130 }} value={local.global_shortcut || ''}
              placeholder={SHORTCUT_EXAMPLE} onChange={e => set('global_shortcut', e.target.value)} />
          </Row>
        )}
        <Row name={t('config.background.syncTime')}
          sub={t('config.background.syncTimeSub')}>
          <input type="time" className="inp-sm" style={{ width: 110 }} value={local.auto_sync_time || '03:00'}
            onChange={e => set('auto_sync_time', e.target.value)} />
        </Row>
        {tray && (
          <Row name={t('config.background.notify')}
            sub={t('config.background.notifySub')}>
            <Toggle checked={local.background_notifications !== false} onChange={v => set('background_notifications', v)} />
          </Row>
        )}
      </div>
    </div>
  );
}
