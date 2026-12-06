// Theme Studio's ornament kit (gui/themes/studio/DIRECTION.md): typographic instruments drawn in ink on
// paper. Hairline rules that extend, a 12-column ruler, a timeline with a playhead, a level meter, readouts
// in mono figures, the rotated page name (the spine), a dot matrix of days, numbered section heads.
// Each piece takes the data it shows. Styles: ../studio.css (`st-` classes).
'use strict';

const clamp01 = v => Math.max(0, Math.min(1, Number(v) || 0));

// A hairline rule that extends from the left when it appears (`draw`), `weight` 1 or 2 px
export function Rule({ weight = 1, draw = true, className = '' }) {
  return <span className={`st-rule w${weight}${draw ? ' draw' : ''} ${className}`} aria-hidden="true" />;
}

// The sheet's 12-column ruler: the grid every page lays itself on
export function ColumnRuler({ cols = 12, className = '' }) {
  return (
    <div className={`st-cols ${className}`} aria-hidden="true">
      {Array.from({ length: cols }, (_, i) => <span key={i} style={{ animationDelay: i * 18 + 'ms' }}>{i + 1}</span>)}
    </div>
  );
}

// A numbered section head: "§ 2 — Quality", a rule under it
export function SectionHead({ n, title, aside, className = '', ...rest }) {
  return (
    <div className={`st-head ${className}`} {...rest}>
      <span className="st-head-n">{n}</span>
      <span className="st-head-t">{title}</span>
      {aside != null && <span className="st-head-a">{aside}</span>}
      <Rule className="st-head-rule" />
    </div>
  );
}

// A timeline: ruled scale, the part done filled in blue, a playhead at `value` 0..1. `marks` = labels at 0/½/1
export function Timeline({ value = 0, idle = false, marks = null, className = '' }) {
  const v = clamp01(value);
  return (
    <div className={`st-timeline${idle ? ' idle' : ''} ${className}`} aria-hidden="true">
      <span className="st-tl-scale" />
      <span className="st-tl-done" style={{ transform: `scaleX(${idle ? 0 : v})` }} />
      {!idle && <span className="st-tl-headwrap" style={{ transform: `translateX(${v * 100}%)` }}><span className="st-tl-head" /></span>}
      {marks && <span className="st-tl-marks">{marks.map((m, i) => <i key={i}>{m}</i>)}</span>}
    </div>
  );
}

// A level meter: `bars` bars rising in height, lit up to `value` 0..1, the top lit one in blue
export function LevelMeter({ value = 0, bars = 12, className = '', title }) {
  const lit = Math.round(clamp01(value) * bars);
  return (
    <span className={`st-meter ${className}`} title={title} aria-hidden={title ? undefined : 'true'}>
      {Array.from({ length: bars }, (_, i) => (
        <i key={i} className={i < lit ? (i === lit - 1 ? 'hot' : 'on') : ''} style={{ height: 4 + (i / (bars - 1)) * 18 }} />
      ))}
    </span>
  );
}

// A readout: big mono figures with a small unit/label after them
export function Readout({ value, label, className = '' }) {
  return (
    <span className={`st-readout ${className}`}>
      <b>{value}</b>{label && <small>{label}</small>}
    </span>
  );
}

// The page's name set huge and rotated up the margin, like a book's spine, with its number
export function Spine({ text, index, total }) {
  return (
    <div className="st-spine" aria-hidden="true">
      <span className="st-spine-t" key={text}>{text}</span>
      <span className="st-spine-n">{String(index).padStart(2, '0')} / {String(total).padStart(2, '0')}</span>
    </div>
  );
}

// The chosen-item dot (blue), or an empty ring
export function Dot({ on = true, className = '' }) {
  return <i className={`st-dot${on ? ' on' : ''} ${className}`} aria-hidden="true" />;
}

// A dot matrix of days (a calendar): each day a dot sized by its count, weeks as columns
export function DotMatrix({ days = [], className = '' }) {
  if (!days.length) return null;
  const max = Math.max(1, ...days.map(d => d.y));
  const first = new Date(days[0].x + 'T00:00:00').getDay();
  const cells = [...Array(first).fill(null), ...days];
  const weeks = Math.ceil(cells.length / 7);
  const S = 14;
  return (
    <svg className={`st-matrix ${className}`} width={weeks * S} height={7 * S} viewBox={`0 0 ${weeks * S} ${7 * S}`} role="img"
      aria-label={`Downloads per day over ${days.length} days, at most ${max} a day`}>
      {cells.map((d, i) => {
        const cx = Math.floor(i / 7) * S + S / 2, cy = (i % 7) * S + S / 2;
        if (!d) return null;
        const r = d.y ? 1.8 + (d.y / max) * 4.4 : 1;
        return (
          <circle key={d.x} cx={cx} cy={cy} r={r} className={d.y ? 'st-matrix-dot' : 'st-matrix-none'}
            style={{ animationDelay: Math.min(i, 120) * 4 + 'ms' }}>
            <title>{d.x}: {d.y}</title>
          </circle>
        );
      })}
    </svg>
  );
}

// A speed trace: a polyline of the newest samples, scrolling as samples arrive
export function Trace({ points = [], width = 140, height = 22, className = '' }) {
  const max = Math.max(1, ...points);
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${(i * step).toFixed(1)} ${(height - 1 - (p / max) * (height - 3)).toFixed(1)}`).join('');
  return (
    <svg className={`st-trace ${className}`} width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <path d={`M0 ${height - 0.5}H${width}`} stroke="var(--border)" strokeWidth="1" />
      {d && <path d={d} fill="none" stroke="var(--t1)" strokeWidth="1.25" strokeLinejoin="round" />}
    </svg>
  );
}

// An empty layout sheet for a state with nothing in it yet: the page's twelve columns faint inside a dashed
// frame, crop marks at its corners, and one big figure for what will stand there (a length, a count)
export function BlankSheet({ fig = '00', className = '' }) {
  return (
    <div className={'st-void ' + className} aria-hidden="true">
      <i className="st-void-crop tl" /><i className="st-void-crop tr" /><i className="st-void-crop bl" /><i className="st-void-crop br" />
      <span className="st-void-fig">{fig}</span>
    </div>
  );
}

// "FIG. 3 —" caption under a picture
export function Fig({ n, children }) {
  return <span className="st-fig">FIG. {n} — {children}</span>;
}

// The owner's line art of Mellow (static/art/), in ink through a CSS mask. `draw`: a sheet of paper lifts off
// her from the bottom once (a window moving up while she stays put: transforms only); then she stays still
const LINE_ART = {
  peace: { file: 'art/peace_mellow_vector.svg', ratio: 583.9 / 543.9, label: 'Mellow giving a peace sign' },
  sleeping: { file: 'art/sleeping_mellow_vector.svg', ratio: 451.9 / 586.9, label: 'Mellow asleep in her headphones' },
};
export function LineArt({ name, width, height, draw = false, className = '' }) {
  const art = LINE_ART[name];
  if (!art) return null;
  const size = width ? { width, aspectRatio: String(art.ratio) } : { height, aspectRatio: String(art.ratio) };
  const ink = <span className="st-art-ink" style={{ maskImage: `url(${art.file})`, WebkitMaskImage: `url(${art.file})` }} />;
  return (
    <div className={`st-art${draw ? ' draw' : ''} ${className}`} style={size} role="img" aria-label={art.label}>
      {draw ? <span className="st-art-window"><span className="st-art-hold">{ink}</span></span> : ink}
    </div>
  );
}
