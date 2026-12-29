// CHECK LENGTHS' answer: the open folder's files that are shorter than their site said, each with a
// button that downloads it again next to the short one. Every theme shows this dialog.
'use strict';

import { Modal } from './common.jsx';
import { t } from '../lib/i18n.js';
import { fmtDuration } from '../lib/util.js';

export function ShortFilesModal({ found, onFetch, onClose }) {
  const { short, unknown, asked } = found;
  const left = short.filter(f => f.url && !asked.includes(f.path));
  return (
    <Modal title={t('vault.short.title')} onClose={onClose}
      footer={
        <>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>{t('common.close')}</button>
          {left.length > 1 && (
            <button className="btn btn-primary btn-sm" onClick={() => onFetch(left)}>{t('vault.short.fetchAll', { count: left.length })}</button>
          )}
        </>
      }
    >
      <div className="retag-info">
        <p>{t('vault.short.intro', { count: short.length })}</p>
        <div className="short-files">
          {short.map(f => (
            <div className="short-file" key={f.path} title={f.path}>
              <span className="short-name">{f.title}</span>
              <span className="short-len">{t('vault.short.length', { length: fmtDuration(f.length), expected: fmtDuration(f.expected) })}</span>
              {f.url
                ? <button className="btn btn-secondary btn-sm" disabled={asked.includes(f.path)} onClick={() => onFetch([f])}>
                  {asked.includes(f.path) ? t('vault.short.asked') : t('vault.short.fetch')}
                </button>
                : <span className="short-len" title={t('vault.short.noLinkHint')}>{t('vault.short.noLink')}</span>}
            </div>
          ))}
        </div>
        <p className="retag-note">{t('vault.short.note')}{unknown ? ' ' + t('vault.short.unknown', { count: unknown }) : ''}</p>
      </div>
    </Modal>
  );
}
