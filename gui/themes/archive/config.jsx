// Theme Archive's Config: SETTINGS 設定 (gui/themes/archive/DIRECTION.md), a school form. A column of
// numbered index tabs on the left jumps to a section and follows the one you read; the sections are ruled
// sheets on the right (Config's shared sections, pages/config.jsx), and the SUBMIT strip stays in reach.
// The logic is useConfigPage (pages/config-logic.js).
'use strict';

import { ApiAccessPanel } from '../../components/api-access.jsx';
import { CONFIG_SECTIONS, CfgDangerModal } from '../../pages/config.jsx';
import { t } from '../../lib/i18n.js';
import { LabelBlock } from './ornaments.jsx';

const pad = n => String(n).padStart(2, '0');
// Config's sections plus API ACCESS (its own component), in the order they are read
// Built at each render: the labels follow the language
const sections = () => [...CONFIG_SECTIONS.slice(0, 8), ['api', t('config.api.title'), null], CONFIG_SECTIONS[8]];

export function ArchiveConfigView(props) {
  const { local, set, showNotif, handleSave, handleReset, sysInfo } = props;
  const SECTIONS = sections();
  const sheet = React.useRef(null);
  const [current, setCurrent] = React.useState(SECTIONS[0][0]);

  // The index follows the section being read: the last one whose heading has passed the top
  React.useEffect(() => {
    const root = sheet.current && sheet.current.closest('.content');
    if (!root) return undefined;
    const follow = () => {
      const top = root.getBoundingClientRect().top + 120;
      let id = SECTIONS[0][0];
      sheet.current.querySelectorAll('[data-section]').forEach(el => {
        if (el.getBoundingClientRect().top <= top) id = el.dataset.section;
      });
      // Scrolled to the end: the last section can't reach the top, but it is the one being read
      if (root.scrollTop + root.clientHeight >= root.scrollHeight - 4) id = SECTIONS[SECTIONS.length - 1][0];
      setCurrent(id);
    };
    root.addEventListener('scroll', follow, { passive: true });
    return () => root.removeEventListener('scroll', follow);
  }, []);

  const jump = id => {
    const el = sheet.current && sheet.current.querySelector(`[data-section="${id}"]`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    setCurrent(id);
  };

  return (
    <div className="content active ar-page ar-settings">
      <nav className="ar-index-tabs" aria-label="Sections">
        <LabelBlock n="§" label="SECTIONS" jp="設定" />
        <ol>
          {SECTIONS.map(([id, label], i) => (
            <li key={id}>
              <button type="button" className={'ar-itab' + (current === id ? ' on' : '') + (id === 'danger' ? ' danger' : '')}
                aria-current={current === id ? 'true' : undefined} onClick={() => jump(id)}>
                <span className="ar-key-in"><i>{pad(i + 1)}</i>{label}</span>
              </button>
            </li>
          ))}
        </ol>
        <div className="ar-version ar-micro">
          MELLOWDLP {sysInfo && sysInfo.app_version ? 'V' + sysInfo.app_version : ''}<br />
          YT-DLP {sysInfo && sysInfo.ytdlp_version ? sysInfo.ytdlp_version : '—'}
        </div>
      </nav>

      <div className="ar-form" ref={sheet}>
        <div className="ar-submit" data-tour="config-save">
          <span className="ar-micro">CHANGES ARE KEPT WHEN YOU SUBMIT · THEMES APPLY AT ONCE</span>
          <span className="ar-files-gap" />
          <button type="button" className="ar-key line" onClick={handleReset}><span className="ar-key-in">RESET DEFAULTS</span></button>
          <button type="button" className="ar-key accent small" onClick={handleSave}><span className="ar-key-in">SAVE CONFIG ›</span></button>
        </div>
        {SECTIONS.map(([id, label, Section], i) => (
          <section key={id} className={'ar-form-sec' + (id === 'danger' ? ' danger' : '')} data-section={id}>
            <div className="ar-form-head">
              <span className="ar-form-no">{pad(i + 1)}</span>
              <span className="ar-form-title">{label}</span>
            </div>
            {Section ? <Section {...props} /> : <ApiAccessPanel local={local} set={set} showNotif={showNotif} />}
          </section>
        ))}
      </div>

      <CfgDangerModal {...props} />
    </div>
  );
}
