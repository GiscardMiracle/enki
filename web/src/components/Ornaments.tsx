/** Decorative SVG: cuneiform-like wedges, circuit traces and the rotating medallion rings. All aria-hidden. */
import { useMemo } from "react";

/** Deterministic pseudo-random generator, so ornaments look the same on every render. */
function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

/** One wedge (the basic cuneiform stroke): a triangle head with a thin tail. */
function wedge(x: number, y: number, angle: number, len: number) {
  const r = (angle * Math.PI) / 180;
  const c = Math.cos(r), s = Math.sin(r);
  const p = (dx: number, dy: number) => `${(x + dx * c - dy * s).toFixed(1)},${(y + dx * s + dy * c).toFixed(1)}`;
  return `M${p(0, -2.6)}L${p(4.2, 0)}L${p(0, 2.6)}Z M${p(4.2, 0)}L${p(len, 0)}`;
}

/** A "sign": 2 to 5 wedges in a 24×24 box. */
export function Sign({ seed, size = 22 }: { seed: number; size?: number }) {
  const d = useMemo(() => {
    const r = rng(seed);
    const n = 2 + Math.floor(r() * 4);
    const parts: string[] = [];
    for (let i = 0; i < n; i++) {
      const vertical = r() > 0.55;
      const angle = vertical ? 90 : r() > 0.8 ? 45 : 0;
      parts.push(wedge(3 + r() * 9, 3 + r() * 14, angle, 7 + r() * 9));
    }
    return parts.join(" ");
  }, [seed]);
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <path d={d} fill="currentColor" stroke="currentColor" strokeWidth={1.1} strokeLinecap="round" />
    </svg>
  );
}

/** Columns of signs slowly falling behind the login hero. */
export function GlyphRain({ columns = 14 }: { columns?: number }) {
  const cols = useMemo(() => {
    const r = rng(7);
    return Array.from({ length: columns }, (_, i) => ({
      left: `${(i + 0.5) * (100 / columns) + (r() - 0.5) * 3}%`,
      duration: `${40 + r() * 50}s`,
      delay: `${-r() * 60}s`,
      opacity: 0.35 + r() * 0.65,
      signs: Array.from({ length: 16 }, () => Math.floor(r() * 10000)),
    }));
  }, [columns]);
  return (
    <div className="glyph-rain" aria-hidden="true">
      {cols.map((c, i) => (
        <div key={i} className="col" style={{ left: c.left, animationDuration: c.duration, animationDelay: c.delay, opacity: c.opacity }}>
          {c.signs.map((s, j) => <Sign key={j} seed={s} size={18} />)}
        </div>
      ))}
    </div>
  );
}

/** Concentric rings around the emblem: tick marks, a band of signs, circuit nodes. */
export function MedallionRings() {
  const ticks = Array.from({ length: 120 }, (_, i) => i);
  const nodes = [18, 52, 97, 140, 203, 248, 290, 331];
  return (
    <svg viewBox="0 0 400 400" aria-hidden="true">
      <defs>
        <linearGradient id="ring-gold" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="currentColor" stopOpacity=".9" />
          <stop offset=".5" stopColor="currentColor" stopOpacity=".25" />
          <stop offset="1" stopColor="currentColor" stopOpacity=".8" />
        </linearGradient>
      </defs>
      <circle cx="200" cy="200" r="198" fill="none" stroke="url(#ring-gold)" strokeWidth=".8" />
      <g className="spin-slow">
        {ticks.map((i) => (
          <line key={i} x1="200" y1={i % 10 === 0 ? 8 : 12} x2="200" y2="17" stroke="currentColor"
            strokeOpacity={i % 10 === 0 ? 0.8 : 0.35} strokeWidth={i % 10 === 0 ? 1.4 : 0.8}
            transform={`rotate(${i * 3} 200 200)`} />
        ))}
      </g>
      <circle cx="200" cy="200" r="181" fill="none" stroke="currentColor" strokeOpacity=".22" strokeWidth=".8" strokeDasharray="2 5" />
      <g className="spin-rev">
        {nodes.map((a, i) => (
          <g key={a} transform={`rotate(${a} 200 200)`}>
            <path d={`M200 22 v${10 + (i % 3) * 6} h${i % 2 ? 8 : -8}`} fill="none" stroke="currentColor" strokeOpacity=".7" strokeWidth="1" />
            <circle cx={200 + (i % 2 ? 8 : -8)} cy={32 + (i % 3) * 6} r="2.4" fill="currentColor" />
          </g>
        ))}
      </g>
    </svg>
  );
}

/** Circuit traces bleeding off the sidebar edge. */
export function Circuit({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 220 320" fill="none" aria-hidden="true">
      <g stroke="currentColor" strokeWidth="1" strokeOpacity=".5">
        <path d="M220 20 H150 V80 H110 V140" />
        <path d="M220 60 H170 V120 H140 V200 H90" />
        <path d="M220 110 H190 V170 H160 V260 H120 V300" />
        <path d="M220 160 H200 V230 H180 V320" />
        <path d="M220 210 H120 V250 H60" />
      </g>
      <g fill="currentColor">
        <circle cx="110" cy="140" r="3" /><circle cx="90" cy="200" r="3" /><circle cx="120" cy="300" r="3" />
        <circle cx="60" cy="250" r="3" /><circle cx="150" cy="80" r="2" /><circle cx="160" cy="170" r="2" />
      </g>
    </svg>
  );
}

/** A clay tablet with wedge writing (empty and pending states). */
export function Tablet({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 120 120" fill="none" aria-hidden="true">
      <rect x="22" y="10" width="76" height="100" rx="14" stroke="currentColor" strokeWidth="1.5" />
      <rect x="28" y="16" width="64" height="88" rx="10" stroke="currentColor" strokeOpacity=".35" />
      {[30, 44, 58, 72, 86].map((y, i) => (
        <g key={y} transform={`translate(${36 + (i % 2) * 4} ${y})`} fill="currentColor" stroke="currentColor" strokeWidth="1" strokeLinecap="round">
          <path d="M0 -2.4L4 0L0 2.4Z M4 0H12" />
          <path d="M16 -2.4L20 0L16 2.4Z M20 0H26" opacity={i === 4 ? 0.3 : 1} />
          {i % 2 === 0 && <path d="M32 -6L34.4 -2L36.8 -6Z M34.4 -2V5" />}
        </g>
      ))}
    </svg>
  );
}
