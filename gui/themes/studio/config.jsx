// Theme Studio's Config (gui/themes/studio/DIRECTION.md): preferences set as a long document. A contents
// column follows the section you read and jumps to one; each section opens with a big number and a heavy
// rule; Save stays in reach at the top. Config's sections are the shared ones (pages/config.jsx).
'use strict';

import { ApiAccessPanel } from '../../components/api-access.jsx';
import { CONFIG_SECTIONS, CfgDangerModal } from '../../pages/config.jsx';
import { t } from '../../lib/i18n.js';
import { Rule } from './ornaments.jsx';

// Built at each render: the labels follow the language
const sections = () => [...CONFIG_SECTIONS.slice(0, 8), ['api', t('config.api.title'), null], CONFIG_SECTIONS[8]];
const title = label => (label.charAt(0) + label.slice(1).toLowerCase()).replace(/\bapi\b/i, 'API');

export function StudioConfigView(props) {
  const { local, set, showNotif, handleSave, handleReset, sysInfo } = props;
  const SECTIONS = sections();
  const doc = React.useRef(null);
  const [current, setCurrent] = React.useState(SECTIONS[0][0]);

  // The contents follow the section being read: the last one whose heading has passed the top
  React.useEffect(() => {
    const root = doc.current && doc.current.closest('.content');
    if (!root) return undefined;
    const follow = () => {
      const top = root.getBoundingClientRect().top + 140;
      let id = SECTIONS[0][0];
      doc.current.querySelectorAll('[data-section]').forEach(el => { if (el.getBoundingClientRect().top <= top) id = el.dataset.section; });
      // Scrolled to the end: the last section can't reach the top, but it is the one being read
      if (root.scrollTop + root.clientHeight >= root.scrollHeight - 4) id = SECTIONS[SECTIONS.length - 1][0];
      setCurrent(id);
    };
    root.addEventListener('scroll', follow, { passive: true });
    return () => root.removeEventListener('scroll', follow);
  }, []);
  const jump = id => {
    const el = doc.current && doc.current.querySelector(`[data-section="${id}"]`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    setCurrent(id);
  };

  return (
    <div className="content active st-page st-prefs">
      <nav className="st-prefs-toc" aria-label="Sections">
        <div className="st-kicker"><span>Contents</span></div>
        <ol>
          {SECTIONS.map(([id, label], i) => (
            <li key={id}>
              <button type="button" className={'st-toc' + (current === id ? ' on' : '') + (id === 'danger' ? ' danger' : '')}
                aria-current={current === id ? 'true' : undefined} onClick={() => jump(id)}>
                <b>{i + 1}</b>{title(label)}
              </button>
            </li>
          ))}
        </ol>
        <p className="st-prefs-ver">MellowDLP {sysInfo && sysInfo.app_version ? sysInfo.app_version : ''}<br />yt-dlp {sysInfo && sysInfo.ytdlp_version ? sysInfo.ytdlp_version : '—'}</p>
      </nav>
      <div className="st-prefs-doc" ref={doc}>
        <div className="st-prefs-save" data-tour="config-save">
          <span className="st-note">Changes are kept when you save. Themes apply at once.</span>
          <button type="button" className="st-text-btn" onClick={handleReset}>Reset defaults</button>
          <button type="button" className="st-btn blue" onClick={handleSave}>Save</button>
        </div>
        {SECTIONS.map(([id, label, Section], i) => (
          <section key={id} className={'st-prefs-sec' + (id === 'danger' ? ' danger' : '')} data-section={id}>
            <div className="st-prefs-head"><span className="st-prefs-n">{i + 1}</span><h2>{title(label)}</h2></div>
            <Rule weight={2} />
            {Section ? <Section {...props} /> : <ApiAccessPanel local={local} set={set} showNotif={showNotif} />}
          </section>
        ))}
      </div>
      <CfgDangerModal {...props} />
    </div>
  );
}
