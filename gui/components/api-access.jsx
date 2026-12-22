// Config → API ACCESS: keys for other programs (/api/v1), and a fixed port
// so they can find the app (mellow/api_keys.py, server.py /api/keys).
'use strict';

import { API } from '../lib/api.js';
import { Modal } from './common.jsx';
import { timeAgo } from '../lib/util.js';
import { t, tp } from '../lib/i18n.js';

const when = (secs) => (secs ? timeAgo(secs * 1000) : t('config.api.never'));

// What a key may do, by the scope's id (the server's English for one this page doesn't know)
const scopeName = (id, label) => { const key = 'config.api.scopes.' + id, name = t(key); return name === key ? label || id : name; };

export function ApiAccessPanel({ local, set, showNotif }) {
  const [keys, setKeys] = React.useState([]);
  const [scopes, setScopes] = React.useState({});
  const [name, setName] = React.useState('');
  const [chosen, setChosen] = React.useState({ 'downloads:create': true });
  const [made, setMade] = React.useState(null);   // the new key, shown this once
  const base = window.location.origin;

  const refresh = React.useCallback(() => {
    API.get('/api/keys')
      .then(d => { setKeys(d.keys || []); setScopes(d.scopes || {}); })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  }, [showNotif]);
  React.useEffect(() => { refresh(); }, [refresh]);

  const create = () => {
    const wanted = Object.keys(chosen).filter(s => chosen[s]);
    API.post('/api/keys', { name, scopes: wanted })
      .then(d => { setMade(d); setName(''); refresh(); })
      .catch(e => showNotif(t('config.api.notMade'), e.message, 'error'));
  };
  const revoke = (key) => {
    API.del('/api/keys/' + encodeURIComponent(key.id))
      .then(() => { showNotif(t('config.api.revoked'), key.name, 'info'); refresh(); })
      .catch(e => showNotif(t('common.error'), e.message, 'error'));
  };
  const copy = (text) => navigator.clipboard.writeText(text)
    .then(() => showNotif(t('config.api.copied'), '', 'success'))
    .catch(() => {});

  const example = made && `curl -X POST ${base}/api/v1/downloads \\\n  -H "Authorization: Bearer ${made.key}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"url": "https://www.youtube.com/watch?v=…"}'`;

  return (
    <div className="cfg-panel" data-tour="config-api">
      <div className="cfg-ph">
        <span className="ptag">{t('config.api.tag')}</span>
        <span className="ptitle">{t('config.api.title')}</span>
      </div>
      <div className="cfg-body">
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.api.address')}</div>
            <div className="sl-sub">{tp('config.api.addressSub', { base })}</div>
          </div>
          <div className="settings-ctrl">
            <button className="btn btn-secondary btn-sm" onClick={() => copy(base + '/api/v1')}>{t('config.api.copy')}</button>
          </div>
        </div>
        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.api.port')}</div>
            <div className="sl-sub">{t('config.api.portSub')}</div>
          </div>
          <div className="settings-ctrl">
            <input className="inp-sm" style={{ width: 90 }} inputMode="numeric" placeholder={t('config.api.auto')}
              value={local.api_port ? String(local.api_port) : ''}
              onChange={e => set('api_port', e.target.value.replace(/\D/g, '').slice(0, 5))} />
          </div>
        </div>

        {keys.map(k => (
          <div className="settings-row" key={k.id}>
            <div className="settings-label">
              <div className="sl-name">{k.name}</div>
              <div className="sl-sub">
                {tp('config.api.lastUsed', { scopes: (k.scopes || []).map(s => scopeName(s, scopes[s])).join(' · '), when: when(k.last_used) })}
              </div>
            </div>
            <div className="settings-ctrl">
              <button className="btn btn-danger btn-sm" onClick={() => revoke(k)}>{t('config.api.revoke')}</button>
            </div>
          </div>
        ))}

        <div className="settings-row">
          <div className="settings-label">
            <div className="sl-name">{t('config.api.newKey')}</div>
            <div className="sl-sub" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 4 }}>
              {Object.entries(scopes).map(([scope, label]) => (
                <label key={scope} style={{ display: 'flex', gap: 4, alignItems: 'center', cursor: 'pointer' }}>
                  <input type="checkbox" checked={!!chosen[scope]}
                    onChange={e => setChosen(c => ({ ...c, [scope]: e.target.checked }))} />
                  {scopeName(scope, label)}
                </label>
              ))}
            </div>
          </div>
          <div className="settings-ctrl" style={{ display: 'flex', gap: 6 }}>
            <input className="inp-sm" style={{ width: 150 }} placeholder={t('config.api.keyName')} value={name}
              maxLength={60} onChange={e => setName(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && name.trim()) create(); }} />
            <button className="btn btn-secondary btn-sm" disabled={!name.trim()} onClick={create}>{t('config.api.make')}</button>
          </div>
        </div>
      </div>

      {made && (
        <Modal title={t('config.api.keyTitle', { name: made.name.toUpperCase() })} onClose={() => setMade(null)} footer={
          <button className="btn btn-primary btn-sm" onClick={() => setMade(null)}>{t('config.api.done')}</button>
        }>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, lineHeight: 1.8 }}>
            <div style={{ color: 'var(--warn)', marginBottom: 8 }}>
              {t('config.api.copyNow')}
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12 }}>
              <code style={{ wordBreak: 'break-all', color: 'var(--accent)' }} data-testid="new-api-key">{made.key}</code>
              <button className="btn btn-secondary btn-sm" onClick={() => copy(made.key)}>{t('config.api.copy')}</button>
            </div>
            <div style={{ color: 'var(--t3)' }}>{t('config.api.example')}</div>
            <pre style={{ whiteSpace: 'pre-wrap', color: 'var(--t2)', margin: '4px 0 0' }}>{example}</pre>
          </div>
        </Modal>
      )}
    </div>
  );
}
