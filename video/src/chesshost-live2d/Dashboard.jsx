// Stream-dashboard template: board with our own pieces, eval bar, engine lines, eval history, move list, goals, the host
// zoomed on the face, and word-by-word captions. Everything chess-related is read from the track (analysis.json from the
// repo's Stockfish plus board events from the storyboard); goal numbers are sample values and say so on screen.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";

export const C = { bg: "#12141a", panel: "#1b1e26", edge: "#2a2f3b", ink: "#e9e6df", mute: "#9aa0ac", dim: "#6c7280", light: "#c9c2b1", dark: "#6f7f73",
  mark: "#d9a441", good: "#7fb88a", warn: "#d9a441", last: "rgba(217,164,65,0.38)" };
export const SANS = "-apple-system, 'Helvetica Neue', Arial, sans-serif";
export const MONO = "ui-monospace, 'SF Mono', Menlo, monospace";
const smooth = (x) => { const c = Math.min(1, Math.max(0, x)); return c * c * (3 - 2 * c); };
const FILES = "abcdefgh";

const winPct = (p) => { // white's share, 0..100, from the first engine line (or the mate itself)
  if (p.over) return p.move.color === "w" ? 100 : 0;
  const s = p.lines[0].score, white = p.turn === "w" ? 1 : -1;
  if (s.mate !== undefined) return s.mate * white > 0 ? 100 : 0;
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * s.cp * white)) - 1);
};
export const scoreText = (s, turn) => {
  const w = turn === "w" ? 1 : -1;
  if (s.mate !== undefined) return `${s.mate * w > 0 ? "" : "-"}M${Math.abs(s.mate)}`;
  const v = (s.cp * w) / 100; return `${v > 0 ? "+" : ""}${v.toFixed(2)}`;
};

export function Panel({ title, style, children, right }) {
  return (
    <div style={{ background: C.panel, border: `1px solid ${C.edge}`, borderRadius: 18, padding: "18px 22px", display: "flex", flexDirection: "column", boxSizing: "border-box", ...style }}>
      {title && <div style={{ display: "flex", justifyContent: "space-between", font: `600 15px ${SANS}`, letterSpacing: "0.09em", textTransform: "uppercase", color: C.dim, marginBottom: 12 }}><span>{title}</span><span>{right}</span></div>}
      {children}
    </div>
  );
}

export function Board({ size, fen, last = [], marks = [], arrows = [], set = "pieces", light = C.light, dark = C.dark, flip = false, coordSize = 0.16 }) {
  const sq = size / 8, rows = fen.split(" ")[0].split("/");
  const at = (name) => ({ x: FILES.indexOf(name[0]) * sq + sq / 2, y: (8 - Number(name[1])) * sq + sq / 2 });
  const cells = [];
  rows.forEach((row, r) => { let c = 0; for (const ch of row) { if (/\d/.test(ch)) c += Number(ch); else { cells.push({ r, c, p: (ch === ch.toUpperCase() ? "w" : "b") + ch.toUpperCase() }); c++; } } });
  return (
    <div style={{ width: size, height: size, position: "relative", borderRadius: 12, overflow: "hidden", boxShadow: "0 18px 50px rgba(0,0,0,0.5)" }}>
      {Array.from({ length: 64 }, (_, i) => {
        const r = Math.floor(i / 8), c = i % 8, name = FILES[c] + (8 - r), hot = last.includes(name), mk = marks.includes(name);
        return <div key={i} style={{ position: "absolute", left: c * sq, top: r * sq, width: sq, height: sq, background: (r + c) % 2 ? dark : light,
          boxShadow: mk ? `inset 0 0 0 ${Math.round(sq * 0.07)}px ${C.mark}` : "none" }}>
          {hot && <div style={{ position: "absolute", inset: 0, background: C.last }} />}
          {c === 0 && <span style={{ position: "absolute", left: 5, top: 3, font: `700 ${Math.round(sq * 0.16)}px ${SANS}`, color: (r + c) % 2 ? light : dark }}>{8 - r}</span>}
          {r === 7 && <span style={{ position: "absolute", right: 5, bottom: 3, font: `700 ${Math.round(sq * 0.16)}px ${SANS}`, color: (r + c) % 2 ? light : dark }}>{FILES[c]}</span>}
        </div>;
      })}
      {cells.map((k) => <img key={`${k.r}${k.c}${k.p}`} src={staticFile(`chess-host-live2d/${set}/${k.p}.svg`)} style={{ position: "absolute", left: k.c * sq, top: k.r * sq, width: sq, height: sq }} />)}
      <svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0 }}>
        {arrows.map(([a, b], i) => {
          const p = at(a), q = at(b), d = Math.hypot(q.x - p.x, q.y - p.y), ux = (q.x - p.x) / d, uy = (q.y - p.y) / d;
          const head = sq * 0.3, wid = sq * 0.2, bx = q.x - ux * sq * 0.12 - ux * head, by = q.y - uy * sq * 0.12 - uy * head, tipx = q.x - ux * sq * 0.12, tipy = q.y - uy * sq * 0.12;
          return <g key={i} opacity="0.92"><line x1={p.x + ux * sq * 0.3} y1={p.y + uy * sq * 0.3} x2={bx} y2={by} stroke={C.mark} strokeWidth={sq * 0.09} strokeLinecap="round" />
            <polygon points={`${tipx},${tipy} ${bx - uy * wid},${by + ux * wid} ${bx + uy * wid},${by - ux * wid}`} fill={C.mark} /></g>; })}
      </svg>
    </div>
  );
}

function EvalBar({ pct, vertical, size, thick }) {
  const w = Math.round(pct * 10) / 10;
  return vertical ? (
    <div style={{ width: thick, height: size, borderRadius: 10, overflow: "hidden", background: "#0c0d11", position: "relative", border: `1px solid ${C.edge}`, boxSizing: "border-box" }}>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: `${w}%`, background: "#ece8df" }} />
      <div style={{ position: "absolute", left: 0, right: 0, top: "50%", height: 2, background: C.mark, opacity: 0.7 }} />
    </div>
  ) : null;
}

export const mateDist = (p) => (p.over ? 0 : p.lines[0].score.mate !== undefined ? Math.abs(p.lines[0].score.mate) : null);
export function Sparkline({ vals, cur, w, h, labels }) {
  const x = (i) => 8 + (i * (w - 16)) / (vals.length - 1), y = (v) => h - 8 - (v / 100) * (h - 16);
  const d = vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return <svg width={w} height={h}><line x1="8" x2={w - 8} y1={h / 2} y2={h / 2} stroke={C.edge} strokeDasharray="4 5" />
    <path d={d} fill="none" stroke={C.good} strokeWidth="3" strokeLinejoin="round" />
    {vals.map((v, i) => <circle key={i} cx={x(i)} cy={y(v)} r={i === cur ? 7 : 4} fill={i === cur ? C.mark : C.panel} stroke={i === cur ? C.mark : C.good} strokeWidth="2.5" />)}
    {labels && labels.map((l, i) => <text key={i} x={Math.max(22, x(i))} y={y(vals[i]) < 26 ? y(vals[i]) + 24 : y(vals[i]) - 13} textAnchor="middle" fill={i === cur ? C.mark : C.dim} style={{ font: `600 15px ${MONO}` }}>{l}</text>)}</svg>;
}

function Goal({ label, value, goal, unit = "" }) {
  const f = Math.min(1, value / goal);
  return (
    <div style={{ flex: 1, minWidth: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", font: `600 17px ${SANS}`, color: C.ink, marginBottom: 8 }}><span>{label}</span><span style={{ fontFamily: MONO, color: C.mute }}>{value.toLocaleString()} / {goal.toLocaleString()}{unit}</span></div>
      <div style={{ height: 12, borderRadius: 8, background: "#0c0d11", overflow: "hidden" }}><div style={{ width: `${Math.max(f * 100, 1.5)}%`, height: "100%", background: C.good, borderRadius: 8 }} /></div>
    </div>
  );
}

// Captions break at sentence ends (or after 8 words), so a line never straddles two sentences and never jumps mid-phrase.
function chunk(words) {
  const out = []; let cur = [];
  for (const w of words) { cur.push(w); if (/[.!?]$/.test(w.word) || cur.length >= 8) { out.push(cur); cur = []; } }
  if (cur.length) out.push(cur);
  return out;
}
export function Captions({ words, size, t }) {
  const chunks = React.useMemo(() => chunk(words), [words]);
  const c = chunks.find((ch) => t < ch[ch.length - 1].end + 0.35);
  if (!c || t < c[0].start - 0.15) return null;
  return <div style={{ font: `600 ${size}px ${SANS}`, color: C.ink, lineHeight: 1.28 }}>
    {c.map((w, k) => <span key={k} style={{ opacity: t >= w.start ? 1 : 0.3 }}>{w.word} </span>)}</div>;
}

export const Pill = ({ children, strong }) => <span style={{ font: `600 16px ${SANS}`, color: strong ? C.bg : C.mute, background: strong ? C.ink : "transparent", border: `1px solid ${strong ? C.ink : C.edge}`, borderRadius: 999, padding: "5px 14px", whiteSpace: "nowrap" }}>{children}</span>;

export function useState_(track, t) {
  const ev = track.board, an = track.analysis.plies;
  let k = -1; for (let i = 0; i < ev.length; i++) if (ev[i].t <= t) k = i;
  const cur = ev[Math.max(0, k)], prev = ev[Math.max(0, k - 1)];
  const mix = k <= 0 ? 1 : smooth((t - cur.t) / 0.6);
  const pct = winPct(an[prev.evalPly]) * (1 - mix) + winPct(an[cur.evalPly]) * mix;
  return { cur, pct, an };
}

export function Moves({ an, cur, size, wrap }) {
  const items = an.slice(1).map((p, i) => ({ n: i + 1, p }));
  return <div style={{ display: "flex", flexWrap: wrap ? "wrap" : "nowrap", gap: "8px 10px", font: `600 ${size}px ${MONO}` }}>
    {items.map(({ n, p }) => { const on = cur.ply === n && !cur.varSan, done = cur.ply > n || (cur.ply === n && cur.varSan);
      const num = p.move.color === "w" ? `${26 + Math.ceil(n / 2) - (n % 2 ? 0 : 0)}.` : `${25 + Math.ceil(n / 2)}...`;
      return <span key={n} style={{ padding: "5px 12px", borderRadius: 10, background: on ? C.mark : "transparent", color: on ? C.bg : done ? C.ink : C.dim, border: `1px solid ${on ? C.mark : C.edge}` }}>{num}{p.move.san}</span>; })}
    {cur.varSan && <span style={{ padding: "5px 12px", borderRadius: 10, color: C.mark, border: `1px dashed ${C.mark}` }}>or {cur.varSan}</span>}
  </div>;
}

export function Dashboard({ track, lipMode }) {
  const { width, height, fps } = useVideoConfig();
  const t = useCurrentFrame() / fps, tall = height > width;
  const { cur, pct, an } = useState_(track, t);
  const A = track.analysis, p = an[cur.evalPly], hist = an.map(winPct);
  const top = p.lines || [], dists = an.map(mateDist), distMode = dists.every((d) => d !== null);
  const sparkVals = distMode ? dists.map((d) => (d / Math.max(...dists)) * 78 + 8) : hist, sparkLabels = distMode ? dists.map((d) => (d ? `M${d}` : "#")) : null;
  const engine = (
    <Panel title="Engine" right={`Stockfish 19 lite  depth ${p.depth}`} style={{ flex: tall ? 1 : "none", height: tall ? undefined : 332 }}>
      {p.over ? <div style={{ font: `600 30px ${SANS}`, color: C.ink, margin: "auto 0" }}>Checkmate</div> : top.map((l, i) => (
        <div key={i} style={{ display: "flex", gap: 14, alignItems: "baseline", padding: "13px 0", borderTop: i ? `1px solid ${C.edge}` : "none" }}>
          <span style={{ fontFamily: MONO, font: `700 ${tall ? 24 : 26}px ${MONO}`, color: i === 0 ? C.good : C.mute, minWidth: 74 }}>{scoreText(l.score, p.turn)}</span>
          <span style={{ font: `600 ${tall ? 24 : 25}px ${MONO}`, color: i === 0 ? C.ink : C.mute }}>{l.san.slice(0, 4).join(" ")}</span>
        </div>))}
      <div style={{ marginTop: "auto", font: `500 15px ${MONO}`, color: C.dim }}>{p.nodes ? `${p.nodes.toLocaleString()} nodes  ${Math.round(p.nps / 1000)}k n/s` : "game over"}</div>
    </Panel>);
  const history = (
    <Panel title={distMode ? "Distance to mate" : "Evaluation"} right={distMode ? "moves" : "white's chances"} style={{ height: tall ? 170 : 168 }}>
      <Sparkline vals={sparkVals} labels={sparkLabels} cur={cur.evalPly} w={tall ? 450 : 356} h={tall ? 104 : 100} />
    </Panel>);
  const info = (
    <Panel title="Puzzle" style={{ flex: tall ? "none" : 1, height: tall ? 190 : undefined }}>
      <div style={{ font: `600 28px ${SANS}`, color: C.ink }}>Mate in two</div>
      <div style={{ font: `500 19px ${SANS}`, color: C.mute, marginTop: 8, lineHeight: 1.45 }}>Rated {A.rating}. White to move.<br />Lichess puzzle {A.id}, CC0.</div>
    </Panel>);
  const goals = (
    <Panel title="Channel goals" right="sample numbers" style={{ height: tall ? 150 : 190 }}>
      <div style={{ display: "flex", gap: 36, margin: "auto 0" }}>
        <Goal label="Subscribers" value={412} goal={1000} /><Goal label="Watch hours" value={1380} goal={4000} />{!tall && <Goal label="Daily Shorts streak" value={9} goal={30} unit=" d" />}
      </div>
    </Panel>);
  const moves = <Panel title="Puzzle line" right={cur.varSan ? "variation" : ""} style={{ height: tall ? 170 : 190, justifyContent: "flex-start" }}><Moves an={an} cur={cur} size={tall ? 22 : 24} wrap />
    <div style={{ marginTop: "auto", font: `500 ${tall ? 22 : 23}px ${SANS}`, color: C.ink }}><span style={{ color: C.dim, font: `600 14px ${SANS}`, letterSpacing: "0.09em", textTransform: "uppercase", marginRight: 12 }}>Key idea</span>{cur.note}</div></Panel>;
  const hostW = tall ? 500 : 588, hostH = tall ? 560 : 560;
  const host = (
    <div style={{ width: hostW, height: hostH, borderRadius: 22, overflow: "hidden", position: "relative", background: `linear-gradient(180deg, #232733, #2c3140)`, border: `1px solid ${C.edge}`, flex: "none" }}>
      <Host width={hostW} height={hostH} track={track} lipMode={lipMode} framing="face" dpr={2} />
      <div style={{ position: "absolute", left: 16, top: 16 }}><Pill>AI voice</Pill></div>
    </div>);
  const cap = <div style={{ minHeight: tall ? 110 : 150 }}><Captions words={track.words} size={tall ? 40 : 40} t={t} /></div>;
  const topbar = (
    <div style={{ display: "flex", alignItems: "center", gap: 14, height: 56 }}>
      <span style={{ font: `700 28px ${SANS}`, color: C.ink, letterSpacing: "-0.01em", marginRight: 8 }}>Puzzle of the day</span>
      <Pill strong>Mate in 2</Pill><Pill>Rated {A.rating}</Pill><Pill>{A.id}</Pill>
      <span style={{ marginLeft: "auto", font: `500 15px ${SANS}`, color: C.dim }}>Working title, template check</span>
    </div>);

  if (tall) {
    const bs = 900;
    return (
      <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
        <div style={{ position: "absolute", left: 36, top: 28, right: 36 }}>{topbar}</div>
        <div style={{ position: "absolute", left: 70, top: 100, display: "flex", gap: 12 }}>
          <EvalBar pct={pct} vertical size={bs} thick={28} />
          <Board size={bs} fen={cur.fen} last={cur.last} marks={cur.marks} arrows={cur.arrows} />
        </div>
        <div style={{ position: "absolute", left: 36, top: 1024, width: 500, height: 560, display: "flex", flexDirection: "column", gap: 14 }}>{engine}{history}</div>
        <div style={{ position: "absolute", left: 556, top: 1024 }}>{host}</div>
        <div style={{ position: "absolute", left: 36, top: 1604, width: 1008, display: "flex", flexDirection: "column", gap: 10 }}>
          {moves}
          <div>{cap}</div>
        </div>
        <Audio src={staticFile("chess-host-live2d/narration.wav")} />
      </AbsoluteFill>);
  }
  const bs = 744;
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <div style={{ position: "absolute", left: 36, top: 24, right: 36 }}>{topbar}</div>
      <div style={{ position: "absolute", left: 36, top: 100, display: "flex", gap: 14 }}>
        <EvalBar pct={pct} vertical size={bs} thick={34} />
        <Board size={bs} fen={cur.fen} last={cur.last} marks={cur.marks} arrows={cur.arrows} />
      </div>
      <div style={{ position: "absolute", left: 842, top: 100, width: 400, display: "flex", flexDirection: "column", gap: 14, height: bs }}>{engine}{history}{info}</div>
      <div style={{ position: "absolute", left: 1266, top: 100, width: hostW, display: "flex", flexDirection: "column", gap: 18 }}>{host}{cap}</div>
      <div style={{ position: "absolute", left: 36, top: 868, width: 1806, display: "flex", gap: 14, height: 190 }}>
        <div style={{ width: 792 }}>{moves}</div><div style={{ flex: 1 }}>{goals}</div>
      </div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>);
}
