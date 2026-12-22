// Theme Tactical's Config: SYSTEMS, a settings console (gui/themes/tactical/DIRECTION.md). A status strip
// reads the system (versions, FFmpeg, the JavaScript runtime, the database, the disk); a subsystem index on
// the left jumps to a module, follows the one you read and keeps the COMMIT keys in reach; each module is one
// of Config's shared sections (pages/config.jsx), its settings laid out as a grid of control cells.
// The logic is useConfigPage (pages/config-logic.js).
'use strict';

import { ApiAccessPanel } from '../../components/api-access.jsx';
import { DesktopAppPanel } from '../../components/desktop-app.jsx';
import { CONFIG_SECTIONS, CfgDangerModal } from '../../pages/config.jsx';
import { t } from '../../lib/i18n.js';
import { fmtBytes } from '../../lib/util.js';
import { Node, Reg } from './ornaments.jsx';
import { PageHead } from './feed.jsx';

const pad = n => String(n).padStart(2, '0');
// Config's sections plus IN THE BACKGROUND and API ACCESS (components of their own), in the order they are read
// (built at each render: the labels follow the language)
const Background = ({ local, set, sysInfo }) => <DesktopAppPanel local={local} set={set} sysInfo={sysInfo} />;
const Api = ({ local, set, showNotif }) => <ApiAccessPanel local={local} set={set} showNotif={showNotif} />;
const sections = () => [
  ...CONFIG_SECTIONS.slice(0, 8), ['background', t('config.background.title'), Background], ['api', t('config.api.title'), Api],
  CONFIG_SECTIONS[8],
];
const JP = {
  storage: '保存', defaults: '既定', auth: '認証', network: '通信網', behavior: '動作', database: '資料庫',
  appearance: '外観', interface: '画面', background: '常駐', api: '外部接続', danger: '危険区域',
};

export function TacticalConfigView(props) {
  const { handleSave, handleReset, sysInfo } = props;
  const SECTIONS = sections();
  const mods = React.useRef(null);
  const [current, setCurrent] = React.useState(SECTIONS[0][0]);
  const si = sysInfo || {};
  const js = si.js_runtime;   // {name, version, path, supported} or null

  // The index follows the module being read: the last one whose head has passed the top
  React.useEffect(() => {
    const root = mods.current && mods.current.closest('.content');
    if (!root) return undefined;
    const follow = () => {
      const top = root.getBoundingClientRect().top + 110;
      let id = SECTIONS[0][0];
      mods.current.querySelectorAll('[data-section]').forEach(el => {
        if (el.getBoundingClientRect().top <= top) id = el.dataset.section;
      });
      // Scrolled to the end: the last module can't reach the top, but it is the one being read
      if (root.scrollTop + root.clientHeight >= root.scrollHeight - 4) id = SECTIONS[SECTIONS.length - 1][0];
      setCurrent(id);
    };
    root.addEventListener('scroll', follow, { passive: true });
    return () => root.removeEventListener('scroll', follow);
  }, []);

  const jump = id => {
    const el = mods.current && mods.current.querySelector(`[data-section="${id}"]`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    setCurrent(id);
  };

  return (
    <div className="content active">
      <div className="tx-page tc">
        <PageHead num="06" kicker={t('tactical.config.kicker')} title={t('tactical.config.title')} jp="設定">
          <span className="tx-micro">~/.MELLOW_DLP.JSON</span>
          <Reg />
          <span className="tx-micro">{t('tactical.config.subsystems', { count: SECTIONS.length })}</span>
        </PageHead>

        <div className="tc-status" role="group" aria-label={t('tactical.config.statusLabel')}>
          <Stat code="S1" label="MellowDLP" value={si.app_version ? 'v' + si.app_version : '—'} tone="ok" />
          <Stat code="S2" label="yt-dlp" value={si.ytdlp_version || '—'} tone={si.ytdlp_version ? 'ok' : 'bad'} />
          <Stat code="S3" label="FFmpeg" value={si.ffmpeg ? t('tactical.config.found') : t('tactical.config.missing')} tone={si.ffmpeg ? 'ok' : 'bad'} />
          <Stat code="S4" label={t('tactical.config.jsRuntime')} value={js ? (js.name + ' ' + (js.version || '')).trim().toUpperCase() : t('tactical.config.none')}
            tone={js && js.supported !== false ? 'ok' : 'warn'} />
          <Stat code="S5" label={t('tactical.config.database')} value={si.db_size_bytes != null ? fmtBytes(si.db_size_bytes) : '—'} tone="ok" />
          <Stat code="S6" label={t('tactical.config.diskFree')} value={si.disk_free_bytes != null ? fmtBytes(si.disk_free_bytes) : '—'} tone={si.disk_low ? 'warn' : 'ok'} />
        </div>

        <div className="tc-body">
          <nav className="tc-index" aria-label={t('tactical.config.sections')}>
            <span className="tx-micro tc-index-cap">{t('tactical.config.sectionsCap')}</span>
            <ol>
              {SECTIONS.map(([id, label], i) => (
                <li key={id}>
                  <button type="button" className={'tc-ix' + (current === id ? ' on' : '') + (id === 'danger' ? ' danger' : '')}
                    aria-current={current === id ? 'true' : undefined} onClick={() => jump(id)}>
                    <i className="tc-led" aria-hidden="true" />
                    <span className="tc-ix-code">SYS-{pad(i + 1)}</span>
                    <span className="tc-ix-label">{label}</span>
                  </button>
                </li>
              ))}
            </ol>
            <div className="tc-commit" data-tour="config-save">
              <span className="tx-micro">{t('tactical.config.kept')}</span>
              <button type="button" className="tx-btn go" onClick={handleSave}>{t('tactical.config.commit')}</button>
              <button type="button" className="tx-btn" onClick={handleReset}>{t('tactical.config.reset')}</button>
            </div>
          </nav>

          <div className="tc-mods" ref={mods}>
            {SECTIONS.map(([id, label, Section], i) => (
              <section key={id} className={'tx-block tc-mod' + (id === 'danger' ? ' danger' : '')} data-section={id}>
                <div className="tc-mod-head">
                  <span className="tc-mod-code">SYS-{pad(i + 1)}</span>
                  <span className="tc-mod-title">{label}</span>
                  <span className="tc-mod-jp">{JP[id]}</span>
                  <svg className="tx-cap-rule" aria-hidden="true" preserveAspectRatio="none">
                    <line className="tx-draw" x1="0" y1="0.5" x2="100%" y2="0.5" pathLength="1" />
                  </svg>
                  <Node kind={id === 'danger' ? 'triangle' : 'diamond'} size={8} filled={current === id} className={id === 'danger' ? 'bad' : current === id ? 'hot' : ''} />
                </div>
                <Section {...props} />
              </section>
            ))}
          </div>
        </div>

        <CfgDangerModal {...props} />
      </div>
    </div>
  );
}

function Stat({ code, label, value, tone }) {
  return (
    <div className={'tc-stat ' + tone}>
      <span className="tc-stat-top"><span className="tc-stat-code">{code}</span><span className="tx-micro">{label}</span><i className="tc-stat-led" aria-hidden="true" /></span>
      <b title={value}>{value}</b>
    </div>
  );
}
