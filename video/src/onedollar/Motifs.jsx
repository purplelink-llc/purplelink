import React from "react";
import { FONT_BODY, FONT_DISPLAY, clamp01, expoOut } from "../theme.js";

// The five data motifs of the One Dollar Short. Each draws only values that come from frozen snapshots (episode.js motifData):
// no placeholder points, no padding rows. `t` is seconds since the motif scene began; `P` is the palette from OneDollar.jsx.
export const fmtVal = (v, fmt) => (fmt === "money" ? `${v < 0 ? "\u2212" : ""}$${(Math.abs(v) / 100).toFixed(2)}` : fmt === "plus" ? `+${Math.round(v)}` : String(Math.round(v)));

// ---- D: mechanical counter. Every digit is a column that rolls from its old digit to its new one.
function Digit({ from, to, p, h, color }) {
  const dist = (to - from + 10) % 10 + (from !== to && p > 0 ? 10 : 0), pos = from + dist * p; // one extra full spin when it changes
  const cells = Array.from({ length: 20 }, (_, i) => i % 10);
  return (
    <div style={{ width: h * 0.5, height: h, overflow: "hidden", display: "inline-block", position: "relative" }}>
      <div style={{ transform: `translateY(${-pos * h}px)` }}>
        {cells.map((d, i) => <div key={i} style={{ height: h, lineHeight: `${h}px`, textAlign: "center", color }}>{d}</div>)}
      </div>
    </div>
  );
}
function Odometer({ from, to, fmt, p, h, P }) {
  const a = fmtVal(from, fmt), b = fmtVal(to, fmt), len = Math.max(a.length, b.length);
  const A = fmt === "money" ? a.padStart(len, "0") : a.padStart(len, "0"), B = b.padStart(len, " ");
  return (
    <div style={{ display: "flex", alignItems: "center", fontFamily: FONT_DISPLAY, fontWeight: 600, fontSize: h * 0.82, height: h }}>
      {[...B].map((ch, i) => /\d/.test(ch)
        ? <Digit key={i} from={Number(/\d/.test(A[i]) ? A[i] : 0)} to={Number(ch)} p={p} h={h} color={P.text} />
        : ch === " " ? null : <div key={i} style={{ width: h * 0.34, textAlign: "center", color: P.accent }}>{ch}</div>)}
    </div>
  );
}
export function Counter({ data, t, starts, P }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 34, alignItems: "stretch", width: "100%", boxSizing: "border-box" }}>
      {data.rows.map((r, i) => {
        const at = i === 2 ? Math.max(starts.cum - 0.1, 1.2) : 0.5 + i * 0.6, p = expoOut(clamp01((t - at) / 1.5)), lit = clamp01((t - at + 0.15) / 0.3);
        const same = r.from === r.to && !data.sinceLaunch;
        return (
          <div key={r.label} style={{ background: P.card, border: `2px solid ${lit > 0.5 ? P.accent : P.line}`, borderRadius: 32, padding: "26px 40px 30px", opacity: 0.4 + 0.6 * lit }}>
            <div style={{ fontFamily: FONT_BODY, fontSize: 34, color: P.muted, fontWeight: 600, letterSpacing: 0.4, display: "flex", justifyContent: "space-between" }}>
              <span>{r.label}</span><span style={{ color: P.accent }}>{same ? "no change today" : data.sinceLaunch ? "since the start" : r.to > r.from ? `${fmtVal(r.to - r.from, r.fmt === "money" ? "money" : "plus")} today` : ""}</span>
            </div>
            <Odometer from={r.from} to={r.to} fmt={r.fmt} p={lit > 0 ? p : 0} h={150} P={P} />
          </div>
        );
      })}
    </div>
  );
}

// ---- B: ledger. One row per day; a refund is its own labelled reversal row.
export function Ledger({ data, t, P }) {
  const W = 3, rowH = 108;
  return (
    <div style={{ width: "100%", fontFamily: FONT_BODY, color: P.text }}>
      <div style={{ display: "grid", gridTemplateColumns: "1.5fr 1fr 0.8fr 1fr", padding: "0 28px 14px", fontSize: 30, color: P.muted, fontWeight: 700, letterSpacing: 1 }}>
        <div>DAY</div><div style={{ textAlign: "right" }}>VISITORS</div><div style={{ textAlign: "right" }}>GIFTS</div><div style={{ textAlign: "right" }}>KEPT</div>
      </div>
      {data.earlier > 0 && <div style={{ padding: "0 28px 10px", fontSize: 28, color: P.muted }}>{`${data.earlier} earlier ${data.earlier === 1 ? "row" : "rows"} not shown`}</div>}
      {data.rows.map((r, i) => {
        const p = expoOut(clamp01((t - 0.3 - i * 0.38) / 0.5)), last = i === data.rows.length - 1;
        const tint = r.reversal ? P.warn : last ? P.accent : P.line;
        return (
          <div key={i} style={{ display: "grid", gridTemplateColumns: "1.5fr 1fr 0.8fr 1fr", alignItems: "center", height: rowH - 12, marginBottom: 12, padding: "0 28px", background: P.card, borderRadius: 24, border: `2px solid ${tint}`, fontSize: 42, fontWeight: 600, opacity: p, transform: `translateX(${(1 - p) * -60}px)`, fontVariantNumeric: "tabular-nums" }}>
            <div style={{ fontSize: r.reversal ? 36 : 40, color: r.reversal ? P.warn : P.text }}>{r.label}</div>
            <div style={{ textAlign: "right" }}>{r.reversal ? "" : `+${r.visitors}`}</div>
            <div style={{ textAlign: "right", color: r.reversal ? P.warn : P.text }}>{r.reversal ? r.gifts : `+${r.gifts}`}</div>
            <div style={{ textAlign: "right" }}>{r.reversal ? "" : fmtVal(r.net, "money")}</div>
          </div>
        );
      })}
    </div>
  );
}

// ---- C: timeline. Cumulative visitors, one point per snapshot, a marker where a gift arrived, today highlighted.
export function Timeline({ data, t, P }) {
  const W = 936, H = 760, L = 70, R = 64, T = 70, B = 90, pts = data.points, n = pts.length;
  const max = Math.max(...pts.map((p) => p.visitors), 1), top = max <= 10 ? Math.ceil(max / 2) * 2 + 2 : Math.ceil((max * 1.15) / 5) * 5;
  const x = (i) => L + (n === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (n - 1)), y = (v) => T + (1 - v / top) * (H - T - B);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.visitors).toFixed(1)}`).join(" ");
  const draw = expoOut(clamp01((t - 0.3) / 1.6)), pulse = 0.5 + 0.5 * Math.sin(t * 5);
  const ticks = [0, 0.5, 1].map((f) => Math.round(top * f));
  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ overflow: "visible" }}>
      {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke={P.line} strokeWidth={2} strokeDasharray="6 10" /><text x={L - 14} y={y(v) + 12} textAnchor="end" fontFamily={FONT_BODY} fontSize={32} fill={P.muted}>{v}</text></g>)}
      <path d={line} fill="none" stroke={P.accent} strokeWidth={8} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - draw} />
      {pts.map((p, i) => {
        const on = clamp01((draw * (n - 1 || 1) - (i - 0.4)) / 0.6), last = i === n - 1;
        return (
          <g key={p.date} opacity={n === 1 ? 1 : on}>
            {p.gift && <><line x1={x(i)} x2={x(i)} y1={y(p.visitors)} y2={H - B} stroke={P.text} strokeWidth={3} opacity={0.6} /><circle cx={x(i)} cy={y(p.visitors)} r={22} fill={P.bg} stroke={P.text} strokeWidth={6} /></>}
            <circle cx={x(i)} cy={y(p.visitors)} r={last ? 18 + 4 * pulse : 9} fill={last ? P.text : P.accent} />
            {(i === 0 || last || n <= 7) && <text x={x(i)} y={H - B + 46} textAnchor="middle" fontFamily={FONT_BODY} fontSize={30} fill={last ? P.text : P.muted} fontWeight={last ? 700 : 500}>{p.label}</text>}
            {last && <text x={x(i) - (n === 1 ? 0 : 14)} y={y(p.visitors) - 40} textAnchor={n === 1 ? "middle" : "end"} fontFamily={FONT_DISPLAY} fontSize={64} fontWeight={600} fill={P.text}>{p.visitors}</text>}
          </g>
        );
      })}
      <text x={L} y={30} fontFamily={FONT_BODY} fontSize={32} fill={P.muted} fontWeight={600}>Visitors, running total</text>
      {pts.some((p) => p.gift) && <g><circle cx={W - 250} cy={22} r={14} fill={P.bg} stroke={P.text} strokeWidth={5} /><text x={W - 224} y={33} fontFamily={FONT_BODY} fontSize={30} fill={P.muted}>a gift arrived</text></g>}
    </svg>
  );
}

// ---- A: jar. Each coin is a fixed amount of kept money (the scale is printed). A refund removes coins.
export function Jar({ data, t, P }) {
  const iw = 440, ih = 560, N = data.coins, d = Math.min(46, Math.max(10, Math.sqrt((iw * ih * 0.72) / Math.max(N, 1)))), cols = Math.max(1, Math.floor(iw / d));
  const label = data.perCoin === 1 ? "1 coin = 1 cent kept" : `1 coin = ${data.perCoin} cents kept`;
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 22 }}>
      <svg width={560} height={700} viewBox="0 0 560 700">
        <path d="M110 40 H450 V90 Q500 120 500 190 V620 Q500 670 450 670 H110 Q60 670 60 620 V190 Q60 120 110 90 Z" fill={P.card} stroke={P.accent} strokeWidth={6} />
        <rect x={100} y={20} width={360} height={34} rx={10} fill={P.line} />
        {Array.from({ length: N }, (_, i) => {
          const row = Math.floor(i / cols), col = i % cols, rowsTotal = Math.ceil(N / cols), off = row % 2 ? d / 2 : 0;
          const cx = 60 + (500 - 60 - cols * d) / 2 + col * d + d / 2 + off * 0.5, cy = 670 - 20 - d / 2 - row * d * 0.9;
          const delay = 0.3 + (i / Math.max(N, 1)) * 1.5, p = clamp01((t - delay) / 0.45), drop = (1 - expoOut(p)) * -520;
          return <g key={i} opacity={p > 0 ? 1 : 0} transform={`translate(0 ${drop})`}><circle cx={cx} cy={cy} r={d / 2 - 1.5} fill={P.accent} stroke={P.bg} strokeWidth={2} /><circle cx={cx - d * 0.12} cy={cy - d * 0.12} r={d * 0.14} fill={P.text} opacity={0.55} /></g>;
        })}
      </svg>
      <div style={{ fontFamily: FONT_BODY, fontSize: 34, color: P.muted, fontWeight: 600 }}>{label}{data.removed > 0 ? `, refunds take coins out` : ""}</div>
    </div>
  );
}

// ---- E: participation field. One dot per visitor (or per N visitors, printed), a ringed dot per gift.
export function Field({ data, t, P }) {
  const W = 936, H = 660, n = data.dots, cols = Math.max(1, Math.ceil(Math.sqrt((n * W) / H))), rows = Math.ceil(n / cols), cell = Math.min(W / cols, H / rows), r = Math.min(cell * 0.34, 64);
  const gx = (W - cols * cell) / 2, gy = (H - rows * cell) / 2, giftAt = new Set();
  for (let k = 0; k < data.gifts; k++) giftAt.add(Math.floor(((k + 0.5) * n) / data.gifts)); // spread across the field
  const fresh = data.newVisitors === null ? 0 : Math.ceil(data.newVisitors / data.unit);
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 22 }}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
        {Array.from({ length: n }, (_, i) => {
          const cx = gx + (i % cols) * cell + cell / 2, cy = gy + Math.floor(i / cols) * cell + cell / 2, p = expoOut(clamp01((t - 0.3 - (i / n) * 1.6) / 0.4));
          const gift = giftAt.has(i), isNew = i >= n - fresh;
          return <g key={i} opacity={p}><circle cx={cx} cy={cy} r={r * (0.4 + 0.6 * p)} fill={isNew ? P.text : P.accent} opacity={isNew ? 1 : 0.8} />{gift && <circle cx={cx} cy={cy} r={r * 1.45} fill="none" stroke={P.text} strokeWidth={6} />}</g>;
        })}
      </svg>
      <div style={{ fontFamily: FONT_BODY, fontSize: 32, color: P.muted, fontWeight: 600, textAlign: "center" }}>
        {data.unit === 1 ? "1 dot = 1 visitor" : `1 dot = ${data.unit} visitors`}, ringed dot = a gift{fresh > 0 ? ", bright = new today" : ""}
      </div>
    </div>
  );
}
