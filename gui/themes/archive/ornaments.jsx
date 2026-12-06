// Theme Archive's ornament kit (gui/themes/archive/DIRECTION.md): the drawn pieces every Archive screen
// is built from. Lines in currentColor or theme tokens, 1.25 px, square ends; the slant is 12°.
// Each piece takes the data it shows. Styles: ../archive.css (`ar-` classes).
'use strict';

export const SLANT = 12;   // degrees: every slanted plate, tab and key

const clamp01 = v => Math.max(0, Math.min(1, Number(v) || 0));

// A slanted plate: the box leans, its content stands upright. `as` = the element (button, div…)
export function Slant({ as = 'div', className = '', on = false, children, ...rest }) {
  const Tag = as;
  return (
    <Tag className={`ar-slant${on ? ' on' : ''} ${className}`} {...rest}>
      <span className="ar-slant-in">{children}</span>
    </Tag>
  );
}

// The halo: a ring gauge drawn like a school-game halo. value 0..1 fills the inner arc (null = idle,
// the arc stays empty); `spin` turns the broken outer ring while something runs. main/sub are its text.
export function Halo({ value = null, size = 200, main = '', sub = '', spin = false, className = '' }) {
  const v = value == null ? 0 : clamp01(value);
  const ticks = [];
  for (let i = 0; i < 24; i++) {
    const major = i % 6 === 0;
    ticks.push(<path key={i} d={`M0 -${major ? 81 : 79}V-76`} transform={`rotate(${i * 15})`} />);
  }
  return (
    <svg className={`ar-halo ${className}`} width={size} height={size} viewBox="-100 -100 200 200" aria-hidden="true">
      <g className={spin ? 'ar-halo-ring spin' : 'ar-halo-ring'}>
        <circle r="88" fill="none" stroke="currentColor" strokeWidth="1.25" pathLength="100"
          strokeDasharray="22 3 4 3 40 3 4 3 15 3" />
        {[0, 120, 240].map(a => <path key={a} d="M0 -99L5 -92H-5Z" fill="currentColor" transform={`rotate(${a})`} />)}
      </g>
      <circle r="68" fill="none" stroke="var(--bg3)" strokeWidth="9" />
      <circle className="ar-halo-fill" r="68" fill="none" stroke="var(--accent)" strokeWidth="9" pathLength="100"
        strokeDasharray="100 100" strokeDashoffset={100 - v * 100} transform="rotate(-90)" />
      <g stroke="currentColor" strokeWidth="1.25">{ticks}</g>
      {main && <text className="ar-halo-main" y={sub ? 4 : 8} textAnchor="middle">{main}</text>}
      {sub && <text className="ar-halo-sub" y="24" textAnchor="middle">{sub}</text>}
    </svg>
  );
}

// `+` registration mark
export function Reg({ size = 11, className = '' }) {
  const h = size / 2;
  return (
    <svg className={`ar-reg ${className}`} width={size} height={size} viewBox={`${-h} ${-h} ${size} ${size}`} aria-hidden="true">
      <path d={`M${-h} 0H${h}M0 ${-h}V${h}`} stroke="currentColor" strokeWidth="1" />
    </svg>
  );
}

// Numbered label block: a solid ink square with the number, the label boxed beside it, the Japanese name after
export function LabelBlock({ n, label, jp, className = '' }) {
  return (
    <div className={`ar-label ${className}`}>
      <span className="ar-label-n">{n}</span>
      <span className="ar-label-t">{label}</span>
      {jp && <span className="ar-label-jp" lang="ja">{jp}</span>}
    </div>
  );
}

// Diagonal hatched band (busy, syncing, warning). tone: 'accent' | 'ink' | 'danger'
let hatchSeq = 0;
export function Hatch({ width = 48, height = 9, tone = 'accent', className = '' }) {
  const id = React.useMemo(() => `ar-hatch-${++hatchSeq}`, []);
  const color = tone === 'danger' ? 'var(--danger)' : tone === 'ink' ? 'var(--t1)' : 'var(--accent)';
  return (
    <svg className={`ar-hatch ${className}`} width={width} height={height} aria-hidden="true">
      <defs>
        <pattern id={id} width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
          <path d="M0 0V7" stroke={color} strokeWidth="2" />
        </pattern>
      </defs>
      <rect width={width} height={height} fill={`url(#${id})`} />
    </svg>
  );
}

// A round seal stamp (hanko): double ring, a big word, a small line. Stamped by .ar-seal.stamp
export function Seal({ text = '完了', sub = 'COMPLETE', size = 120, stamp = false, className = '' }) {
  return (
    <svg className={`ar-seal${stamp ? ' stamp' : ''} ${className}`} width={size} height={size} viewBox="-60 -60 120 120" aria-hidden="true">
      <g transform={`rotate(${-SLANT})`}>
        <circle r="56" fill="none" stroke="currentColor" strokeWidth="3" />
        <circle r="49" fill="none" stroke="currentColor" strokeWidth="1.25" />
        <path d="M-40 14H40" stroke="currentColor" strokeWidth="1.25" />
        <text className="ar-seal-main" y="4" textAnchor="middle" lang="ja">{text}</text>
        <text className="ar-seal-sub" y="30" textAnchor="middle">{sub}</text>
      </g>
    </svg>
  );
}

// Rarity tier: `tier` filled stars of `of`
const STAR = 'M9 1l2.4 5.2 5.6.6-4.2 3.8 1.2 5.6L9 13.4 4 16.2l1.2-5.6L1 6.8l5.6-.6z';
export function Rarity({ tier = 0, of = 3, className = '' }) {
  return (
    <svg className={`ar-rarity ${className}`} width={of * 22} height="18" aria-label={`${tier} of ${of}`} role="img">
      {Array.from({ length: of }, (_, i) => (
        <path key={i} d={STAR} transform={`translate(${i * 22})`}
          fill={i < tier ? 'var(--accent)' : 'none'} stroke={i < tier ? 'none' : 'currentColor'} strokeWidth="1.25" />
      ))}
    </svg>
  );
}

// Tick ruler with a marker: value 0..1 (filled up to it), `labels` under the major ticks
export function Ruler({ value = 0, width = 220, warn = false, labels = null, className = '' }) {
  const v = clamp01(value), x = Math.round(v * width);
  const minor = [], major = [];
  for (let i = 0; i <= 20; i++) {
    const tx = (i / 20) * width;
    (i % 5 === 0 ? major : minor).push(tx);
  }
  return (
    <svg className={`ar-ruler ${className}`} width={width} height={labels ? 34 : 24} viewBox={`-1 0 ${width + 2} ${labels ? 34 : 24}`} aria-hidden="true">
      <path d={`M0 14H${width}`} stroke="currentColor" strokeWidth="1.25" />
      <path d={major.map(t => `M${t} 8V20`).join('') + minor.map(t => `M${t} 12V16`).join('')} stroke="currentColor" strokeWidth="1" />
      <rect x="0" y="12" width={x} height="4" fill={warn ? 'var(--danger)' : 'currentColor'} />
      <path d={`M${x} 2L${x + 4} 8H${x - 4}Z`} fill={warn ? 'var(--danger)' : 'var(--accent)'} />
      {labels && labels.map((l, i) => (
        <text key={i} className="ar-ruler-l" x={(i / (labels.length - 1)) * width} y="32"
          textAnchor={i === 0 ? 'start' : i === labels.length - 1 ? 'end' : 'middle'}>{l}</text>
      ))}
    </svg>
  );
}

// Chevron run ››› (runs while `running`)
export function Chevrons({ running = false, count = 3, className = '' }) {
  return (
    <svg className={`ar-chev${running ? ' run' : ''} ${className}`} width={count * 10 + 6} height="16" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <path key={i} d={`M${2 + i * 10} 2l6 6-6 6`} fill="none" stroke="currentColor" strokeWidth="2"
          style={{ animationDelay: `${i * 120}ms` }} />
      ))}
    </svg>
  );
}

// Sparkline in a framed box with crop corners: `points` (numbers, oldest first)
export function Spark({ points = [], width = 120, height = 22, className = '' }) {
  const max = Math.max(1, ...points);
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${(i * step).toFixed(1)} ${(height - 2 - (p / max) * (height - 4)).toFixed(1)}`).join('');
  return (
    <svg className={`ar-spark ${className}`} width={width + 8} height={height + 8} viewBox={`-4 -4 ${width + 8} ${height + 8}`} aria-hidden="true">
      <path d={`M-4 2V-4H2M${width - 2} -4H${width + 4}V2M-4 ${height - 2}V${height + 4}H2M${width - 2} ${height + 4}H${width + 4}V${height - 2}`}
        fill="none" stroke="currentColor" strokeWidth="1" />
      {d && <path d={d} fill="none" stroke="var(--accent)" strokeWidth="1.5" strokeLinejoin="round" />}
    </svg>
  );
}

// A drawer's pull handle (the vault cabinet)
export function DrawerPull({ className = '' }) {
  return (
    <svg className={`ar-pull ${className}`} width="16" height="30" aria-hidden="true">
      <path d="M2 4H13M2 4V26M2 26H13" fill="none" stroke="currentColor" strokeWidth="1.25" />
      <path d="M8 11V19" stroke="currentColor" strokeWidth="2" />
    </svg>
  );
}

// Crop corners around a block: put inside a position:relative parent
export function Crops({ className = '' }) {
  return (
    <span className={`ar-crops ${className}`} aria-hidden="true">
      <i className="tl" /><i className="tr" /><i className="bl" /><i className="br" />
    </span>
  );
}

// A slanted segment gauge (disk free, worker load): `value` 0..1 over `count` segments
export function SegGauge({ value = 0, count = 10, warn = false, className = '' }) {
  const lit = Math.round(clamp01(value) * count);
  return (
    <span className={`ar-seg${warn ? ' warn' : ''} ${className}`} aria-hidden="true">
      {Array.from({ length: count }, (_, i) => <i key={i} className={i < lit ? 'f' : ''} />)}
    </span>
  );
}

// The owner's line art of Mellow (static/art/, copied by the build), drawn in the ink colour through a
// CSS mask. `draw` reveals her once along a 12° slant (a window sliding over her while she stays put:
// transforms only); then she stays still. Never animated again, never anything laid over her.
const LINE_ART = {
  peace: { file: 'art/peace_mellow_vector.svg', ratio: 583.9 / 543.9, label: 'Mellow giving a peace sign' },
  sleeping: { file: 'art/sleeping_mellow_vector.svg', ratio: 451.9 / 586.9, label: 'Mellow asleep in her headphones' },
  flower: { file: 'art/flower_girl_vector.svg', ratio: 1207 / 1311.5, label: 'A girl with flowers' },
};
export function LineArt({ name, width, height, draw = false, className = '' }) {
  const art = LINE_ART[name];
  if (!art) return null;
  const size = width ? { width, aspectRatio: String(art.ratio) } : { height, aspectRatio: String(art.ratio) };
  const ink = <span className="ar-art-ink" style={{ maskImage: `url(${art.file})`, WebkitMaskImage: `url(${art.file})` }} />;
  return (
    <div className={`ar-art${draw ? ' draw' : ''} ${className}`} style={size} role="img" aria-label={art.label}>
      {draw ? <span className="ar-art-window"><span className="ar-art-hold">{ink}</span></span> : ink}
    </div>
  );
}


// ── The HUD kit: small Japanese sci-fi instruments (the owner's "Gundam HUD" language) ──────────────────

// A block framed by corner brackets with tick marks, a tag at the top left (◆ LABEL 日本語) and a code at the
// top right. The brackets close in when the block appears (and on hover, a little)
export function HudFrame({ tag, jp, code, className = '', children, as = 'section', ...rest }) {
  const Tag = as;
  return (
    <Tag className={`ar-hud ${className}`} {...rest}>
      <span className="ar-hud-c tl" aria-hidden="true" /><span className="ar-hud-c tr" aria-hidden="true" />
      <span className="ar-hud-c bl" aria-hidden="true" /><span className="ar-hud-c br" aria-hidden="true" />
      {(tag || code) && (
        <span className="ar-hud-top">
          {tag && <span className="ar-hud-tag"><i aria-hidden="true" />{tag}{jp && <em lang="ja">{jp}</em>}</span>}
          <span className="ar-hud-ticks" aria-hidden="true" />
          {code && <span className="ar-hud-code">{code}</span>}
        </span>
      )}
      {children}
    </Tag>
  );
}

// A compact ring instrument: a 270° scale with ticks, the value as an arc, a figure in the middle
export function HudRing({ value = 0, size = 72, main = '', sub = '', tone = 'accent', spin = false, className = '' }) {
  const v = clamp01(value);
  const ticks = [];
  for (let i = 0; i <= 18; i++) {
    const a = -135 + i * 15;
    ticks.push(<path key={i} d={`M0 -40V${i % 3 === 0 ? -35 : -37.5}`} transform={`rotate(${a})`} />);
  }
  const color = tone === 'danger' ? 'var(--danger)' : tone === 'warn' ? 'var(--warn)' : tone === 'ink' ? 'var(--t1)' : 'var(--accent)';
  return (
    <svg className={`ar-ring ${className}`} width={size} height={size} viewBox="-50 -50 100 100" aria-hidden="true">
      <g className={spin ? 'ar-ring-outer spin' : 'ar-ring-outer'}>
        <circle r="46" fill="none" stroke="currentColor" strokeWidth="1" pathLength="100" strokeDasharray="12 4 2 4 30 4 2 4 12 26" />
      </g>
      <circle r="30" fill="none" stroke="var(--bg3)" strokeWidth="5" pathLength="100" strokeDasharray="75 100" transform="rotate(135)" />
      <circle className="ar-ring-fill" r="30" fill="none" stroke={color} strokeWidth="5" pathLength="100"
        strokeDasharray="75 100" strokeDashoffset={75 - v * 75} transform="rotate(135)" />
      <g stroke="currentColor" strokeWidth="1">{ticks}</g>
      {main !== '' && <text className="ar-ring-main" y={sub ? 3 : 5} textAnchor="middle">{main}</text>}
      {sub && <text className="ar-ring-sub" y="17" textAnchor="middle">{sub}</text>}
    </svg>
  );
}

// A readout on a callout line (the halo's satellites): label, figure, and a leader line with an elbow and a
// dot pointing to the side (`toward` = 'right' | 'left')
export function Callout({ label, value, unit, toward = 'right', live = false, className = '' }) {
  return (
    <div className={`ar-callout ${toward} ${live ? 'live' : ''} ${className}`}>
      <svg className="ar-callout-line" width="64" height="22" viewBox="0 0 64 22" aria-hidden="true">
        {toward === 'right'
          ? <><path d="M0 21H40L60 4" fill="none" stroke="currentColor" strokeWidth="1" /><circle cx="60" cy="4" r="2.5" fill="currentColor" /></>
          : <><path d="M64 21H24L4 4" fill="none" stroke="currentColor" strokeWidth="1" /><circle cx="4" cy="4" r="2.5" fill="currentColor" /></>}
      </svg>
      <span className="ar-callout-label">{label}</span>
      <span className="ar-callout-value">{value}{unit && <small>{unit}</small>}</span>
    </div>
  );
}

// A status marker: ◆ diamond, ▲ triangle or ● dot with a label; `tone` accent | ink | warn | danger | quiet
export function Marker({ kind = 'diamond', tone = 'ink', children, className = '' }) {
  return (
    <span className={`ar-marker ${tone} ${className}`}>
      <i className={kind} aria-hidden="true" />{children}
    </span>
  );
}

// A strip of ticks; the first `lit` of `count` light up (a small level indicator)
export function TickStrip({ count = 16, lit = 0, className = '' }) {
  return (
    <span className={`ar-ticks ${className}`} aria-hidden="true">
      {Array.from({ length: count }, (_, i) => <i key={i} className={i < lit ? 'on' : ''} />)}
    </span>
  );
}

// A targeting reticle: crosshair, a dashed ring that turns while `scanning`, four corner pips
export function Reticle({ size = 120, scanning = false, className = '' }) {
  return (
    <svg className={`ar-reticle ${className}`} width={size} height={size} viewBox="-60 -60 120 120" aria-hidden="true">
      <g className={scanning ? 'ar-reticle-ring spin' : 'ar-reticle-ring'}>
        <circle r="44" fill="none" stroke="currentColor" strokeWidth="1" strokeDasharray="6 5" />
      </g>
      <circle r="28" fill="none" stroke="currentColor" strokeWidth="1.25" />
      <circle r="2.5" fill="var(--accent)" />
      <path d="M0 -58V-34M0 34V58M-58 0H-34M34 0H58" stroke="currentColor" strokeWidth="1.25" />
      <path d="M-52 -40V-52H-40M40 -52H52V-40M52 40V52H40M-40 52H-52V40" fill="none" stroke="currentColor" strokeWidth="1.25" />
    </svg>
  );
}

// A title that decodes when it changes: random glyphs settle into the text, left to right (~300 ms)
const GLYPHS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%+=';
export function Decode({ text, className = '' }) {
  const [shown, setShown] = React.useState(text);
  React.useEffect(() => {
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setShown(text); return undefined; }
    let frame = 0, raf;
    const total = 18;
    const step = () => {
      frame += 1;
      const settled = Math.floor((frame / total) * text.length);
      setShown(text.split('').map((ch, i) => (i < settled || ch === ' ' ? ch : GLYPHS[(i * 7 + frame * 3) % GLYPHS.length])).join(''));
      if (frame < total) raf = requestAnimationFrame(step); else setShown(text);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [text]);
  return <span className={className} aria-label={text}>{shown}</span>;
}
