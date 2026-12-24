// Stream-dashboard template: board with our own pieces as the hero, the host zoomed on the face, large word-by-word captions,
// one engine card, the puzzle line and key idea, and a slim goals strip. Everything chess-related is read from the track (analysis.json from the
// repo's Stockfish plus board events from the storyboard); goal numbers are sample values and say so on screen.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";
import { RichBoard, RichCorner, RichReadout, richPanelOn, zoomAt, endSwapAt } from "./Rich.jsx";
import { Tall2 } from "./Rich2.jsx";

export const C = { bg: "#12141a", panel: "#1b1e26", edge: "#2a2f3b", ink: "#e9e6df", mute: "#9aa0ac", dim: "#8c93a1", light: "#c9c2b1", dark: "#6f7f73",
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
      {title && <div style={{ display: "flex", justifyContent: "space-between", font: `600 19px ${SANS}`, color: C.mute, marginBottom: 12 }}><span>{title}</span><span>{right}</span></div>}
      {children}
    </div>
  );
}

// flip: Black at the bottom. inCoords: letters and numbers inside the edge squares (the default); outside: false hides them so the
// layout can draw large ones around the board. glow: { square: 0..1 } soft highlight on squares the host is naming right now.
export function Board({ size, fen, last = [], marks = [], arrows = [], set = "pieces", light = C.light, dark = C.dark, flip = false, coordSize = 0.16, appear = 1, inCoords = true, glow = {}, arrowColor = C.mark, rings = [], radius = 10, hide = [], under = null }) {
  const sq = size / 8, rows = fen.split(" ")[0].split("/");
  const dc = (fileIdx) => (flip ? 7 - fileIdx : fileIdx), dr = (rankNum) => (flip ? rankNum - 1 : 8 - rankNum); // board file/rank -> display column/row
  const at = (name) => ({ x: dc(FILES.indexOf(name[0])) * sq + sq / 2, y: dr(Number(name[1])) * sq + sq / 2 });
  const cells = [];
  rows.forEach((row, r) => { let c = 0; for (const ch of row) { if (/\d/.test(ch)) c += Number(ch); else { if (!hide.includes(FILES[c] + (8 - r))) cells.push({ r: dr(8 - r), c: dc(c), p: (ch === ch.toUpperCase() ? "w" : "b") + ch.toUpperCase() }); c++; } } }); // hide: squares a --rich overlay draws itself
  return (
    <div style={{ width: size, height: size, position: "relative", borderRadius: radius, overflow: "hidden", boxShadow: "0 18px 50px rgba(0,0,0,0.5), 0 0 0 3px #0b0c10" }}>
      {Array.from({ length: 64 }, (_, i) => {
        const r = Math.floor(i / 8), c = i % 8, file = flip ? 7 - c : c, rank = flip ? r + 1 : 8 - r, name = FILES[file] + rank;
        const hot = last.includes(name), mk = marks.includes(name), g = glow[name] || 0, isDark = (file + rank) % 2 === 1; // a1: file 0 + rank 1, dark
        return <div key={i} style={{ position: "absolute", left: c * sq, top: r * sq, width: sq, height: sq, background: isDark ? dark : light,
          boxShadow: mk ? `inset 0 0 0 ${Math.round(sq * 0.07)}px ${C.mark}` : "none" }}>
          {hot && <div style={{ position: "absolute", inset: 0, background: C.last }} />}
          {g > 0 && <div style={{ position: "absolute", inset: 0, background: `rgba(120,190,255,${(0.5 * g).toFixed(3)})`, boxShadow: `inset 0 0 0 ${Math.round(sq * 0.06)}px rgba(150,205,255,${(0.95 * g).toFixed(3)})` }} />}
          {inCoords && c === 0 && <span style={{ position: "absolute", left: 5, top: 3, font: `700 ${Math.round(sq * coordSize)}px ${SANS}`, color: isDark ? light : dark }}>{rank}</span>}
          {inCoords && r === 7 && <span style={{ position: "absolute", right: 5, bottom: 3, font: `700 ${Math.round(sq * coordSize)}px ${SANS}`, color: isDark ? light : dark }}>{FILES[file]}</span>}
        </div>;
      })}
      {under /* --rich: arrows, between the squares and the pieces, so they never cover a piece */}
      {cells.map((k) => <img key={`${k.r}${k.c}${k.p}`} src={staticFile(`chess-host-live2d/${set}/${k.p}.svg`)} style={{ position: "absolute", left: k.c * sq, top: k.r * sq, width: sq, height: sq, filter: "drop-shadow(0 3px 3px rgba(0,0,0,0.35))" }} />)}
      <svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0 }}>
        {arrows.map(([a, b], i) => {
          const p = at(a), q = at(b), d = Math.hypot(q.x - p.x, q.y - p.y), ux = (q.x - p.x) / d, uy = (q.y - p.y) / d;
          const head = sq * 0.3, wid = sq * 0.2, bx = q.x - ux * sq * 0.12 - ux * head, by = q.y - uy * sq * 0.12 - uy * head, tipx = q.x - ux * sq * 0.12, tipy = q.y - uy * sq * 0.12;
          return <g key={i} opacity={0.92 * appear}><line x1={p.x + ux * sq * 0.3} y1={p.y + uy * sq * 0.3} x2={bx} y2={by} stroke={arrowColor} strokeWidth={sq * 0.09} strokeLinecap="round" />
            <polygon points={`${tipx},${tipy} ${bx - uy * wid},${by + ux * wid} ${bx + uy * wid},${by - ux * wid}`} fill={arrowColor} /></g>; })}
        {rings.map((s, i) => { const p = at(s); return <circle key={`r${i}`} cx={p.x} cy={p.y} r={sq * 0.62} fill="none" stroke={arrowColor} strokeWidth={sq * 0.1} opacity={appear} />; })}
      </svg>
    </div>
  );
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
  for (const w of words) { cur.push(w); if (/[.!?]$/.test(w.word) || cur.length >= 11) { out.push(cur); cur = []; } }
  if (cur.length) out.push(cur);
  return out;
}
function evenChunk(words) {
  const sents = []; let cur = [];
  for (const w of words) { cur.push(w); if (/[.!?]$/.test(w.word)) { sents.push(cur); cur = []; } }
  if (cur.length) sents.push(cur);
  return sents.flatMap((s) => { const n = Math.ceil(s.length / 11), per = Math.ceil(s.length / n); return Array.from({ length: n }, (_, i) => s.slice(i * per, (i + 1) * per)); });
}
// Narration spells moves out for the voice ("knight takes e five"); captions show them in notation ("Nxe5", "e4", "Bc4+").
// A bare "a" plus a number is left alone unless a piece word or "takes" comes first, so "a five minute game" stays prose.
const PIECE = { king: "K", queen: "Q", rook: "R", bishop: "B", knight: "N" };
const RANK = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8 };
export function notate(words) {
  const bare = (w) => w.word.toLowerCase().replace(/[^a-z]/g, "");
  const tail = (w) => (w.word.match(/[^A-Za-z]+$/) || [""])[0];
  const out = [];
  for (let i = 0; i < words.length; ) {
    let j = i, pc = "", file = "", takes = false;
    if (PIECE[bare(words[j])] && !tail(words[j])) { pc = PIECE[bare(words[j])]; j++; }
    if (!pc && /^[a-h]$/.test(bare(words[j] || { word: "" })) && bare(words[j + 1] || { word: "" }) === "takes" && !tail(words[j])) { file = bare(words[j]); j++; }
    if (words[j] && bare(words[j]) === "takes" && !tail(words[j])) { takes = true; j++; }
    const f = words[j] && bare(words[j]), r = words[j + 1] && RANK[bare(words[j + 1])];
    const fileOk = f && /^[a-h]$/.test(f) && !tail(words[j]) && (f !== "a" || pc || takes);
    if (fileOk && r) {
      let end = j + 1, mark = "";
      const nx = words[end + 1] && bare(words[end + 1]);
      if (!tail(words[end]) && (nx === "check" || nx === "checkmate")) { mark = nx === "check" ? "+" : "#"; end++; }
      out.push({ word: `${pc}${file}${takes ? "x" : ""}${f}${r}${mark}${tail(words[end])}`, start: words[i].start, end: words[end].end });
      i = end + 1; continue;
    }
    out.push(words[i]); i++;
  }
  return out;
}

// Squares the host is naming right now, for the board glow: "h seven" -> h7 (via notate, so "a five minute game" stays prose),
// and "the c file" -> every square of the c file, fainter. Fades in over 0.15 s at the word, holds 0.5 s past it, fades out over 0.4 s.
export function glowAt(words, t) {
  const env = (s, e) => (t < s - 0.15 || t > e + 0.9 ? 0 : Math.min(1, (t - s + 0.15) / 0.15, t <= e + 0.5 ? 1 : (e + 0.9 - t) / 0.4));
  const out = {}, put = (sqr, v) => { if (v > (out[sqr] || 0)) out[sqr] = v; };
  for (const w of notate(words)) for (const m of w.word.matchAll(/([a-h][1-8])/g)) put(m[1], env(w.start, w.end));
  const bare = (w) => w.word.toLowerCase().replace(/[^a-z]/g, "");
  words.forEach((w, i) => { const f = bare(w); if (/^[a-h]$/.test(f) && words[i + 1] && bare(words[i + 1]) === "file") { const v = 0.55 * env(w.start, words[i + 1].end); if (v > 0) for (let r = 1; r <= 8; r++) put(f + r, v); } });
  return out;
}

export function Captions({ words, size, t, balance = false }) { // balance (--rich2): a long sentence splits into even parts, so no word is left alone
  const chunks = React.useMemo(() => (balance ? evenChunk : chunk)(notate(words)), [words, balance]);
  const c = chunks.find((ch) => t < ch[ch.length - 1].end + 0.35);
  if (!c || t < c[0].start - 0.15) return null;
  return <div style={{ font: `650 ${size}px ${SANS}`, color: C.ink, lineHeight: 1.22, letterSpacing: "-0.012em", textWrap: "pretty" }}>
    {c.map((w, k) => <span key={k} style={{ color: t >= w.start ? C.ink : C.mute }}>{w.word} </span>)}</div>;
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

const meta_ = (tr) => tr.meta || null;
// Shorts: the hook question sits over the board from frame 0 until the hook scene ends, and again from the close scene to
// the last frame, so the end matches the start and a replay flows back into the question (readable with the sound off).
export const hookCardOn = (tr, t) => { const h = tr.meta?.hookCard, s = tr.sceneStarts || []; if (!h) return false;
  return t < (s[h.until] ?? 0) || (s[h.from] != null && t >= s[h.from]); };
// Seconds left (3, 2, 1) in the visible countdown right before the first solve scene; 0 outside it.
export const countdownAt = (tr, t) => { const n = tr.meta?.countdown || 0, r = tr.revealAt || 0;
  return n && t >= r - n && t < r ? Math.ceil(r - t) : 0; };
export const headSize = (h) => { const n = (h || []).join(" ").length; return n <= 34 ? 58 : Math.max(40, Math.floor(980 / (n * 0.5))); }; // one line, always
export function Dashboard({ track, lipMode }) {
  const { width, height, fps } = useVideoConfig();
  const t = useCurrentFrame() / fps, tall = height > width;
  const { cur, an } = useState_(track, t);
  const A = track.analysis, p = an[cur.evalPly], top = p.lines || [];
  const reveal = !meta_(track) || (t >= (track.revealAt || 0) && cur.ply >= 2 && meta_(track).chip !== false); // Shorts hold the engine line back until the answer is spoken
  const appear = smooth((t - cur.t) / 0.4); // arrows ease in after each move lands
  const bs = tall ? 984 : 880;
  const hs = tall ? 288 : 400, meta = track.meta || null;
  const host = (
    <div style={{ width: hs, height: hs, borderRadius: 22, overflow: "hidden", position: "relative", background: "linear-gradient(180deg, #232733, #2c3140)", border: `1px solid ${C.edge}`, flex: "none" }}>
      <Host width={hs} height={hs} track={track} lipMode={lipMode} framing="face" dpr={2} />
    </div>);
  const engine = (
    <div style={{ flex: 1, minWidth: 0, height: hs, background: C.panel, border: `1px solid ${C.edge}`, borderRadius: 22, padding: tall ? "22px 26px" : "28px 32px", boxSizing: "border-box", display: "flex", flexDirection: "column" }}>
      <div style={{ font: `700 ${tall ? 38 : 44}px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", lineHeight: 1.1 }}>{meta?.title || "Mate in two"}</div>
      <div style={{ font: `500 ${tall ? 20 : 22}px ${SANS}`, color: C.mute, marginTop: 6 }}>{meta?.sub || `White to move, rated ${A.rating}`}</div>
      {p.over ? <div style={{ font: `650 34px ${SANS}`, color: C.ink, marginTop: "auto" }}>Checkmate</div> : !reveal ? null : (
        <div style={{ marginTop: "auto" }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 16 }}>
            <span style={{ font: `700 ${tall ? 44 : 56}px ${MONO}`, color: C.good, letterSpacing: "-0.02em" }}>{scoreText(top[0].score, p.turn)}</span>
            <span style={{ font: `650 ${tall ? 24 : 28}px ${MONO}`, color: C.ink }}>{top[0].san.slice(0, 3).join(" ")}</span>
          </div>
          {!tall && top.slice(1, 3).map((l, i) => (
            <div key={i} style={{ font: `500 20px ${MONO}`, color: C.mute, marginTop: 8 }}>{scoreText(l.score, p.turn)}  {l.san.slice(0, 3).join(" ")}</div>))}
          <div style={{ font: `500 ${tall ? 15 : 16}px ${MONO}`, color: C.dim, marginTop: 12 }}>Stockfish 19 lite, depth {p.depth}</div>
        </div>)}
    </div>);
  const cap = <div style={{ minHeight: tall ? 210 : 190 }}><Captions words={track.words} size={tall ? 58 : 54} t={t} /></div>;
  const moves = (
    <div style={{ background: C.panel, border: `1px solid ${C.edge}`, borderRadius: 22, padding: "20px 26px", boxSizing: "border-box", height: 188, display: "flex", flexDirection: "column", gap: 12 }}>
      <Moves an={an} cur={cur} size={23} wrap />
      <div style={{ marginTop: "auto", font: `500 26px ${SANS}`, color: C.ink, lineHeight: 1.25 }}><span style={{ color: C.mark, fontWeight: 650 }}>Key idea </span>{cur.note}</div>
    </div>);
  const goals = (
    <div style={{ display: "flex", alignItems: "center", gap: 28, height: 40 }}>
      <span style={{ font: `600 16px ${SANS}`, color: C.dim, whiteSpace: "nowrap" }}>Channel goals, sample numbers</span>
      <Goal label="Subscribers" value={412} goal={1000} /><Goal label="Watch hours" value={1380} goal={4000} /><Goal label="Shorts streak" value={9} goal={30} unit=" d" />
    </div>);
  const board = <Board size={bs} fen={cur.fen} last={cur.last} marks={cur.marks} arrows={cur.arrows} appear={appear} />;

  if (tall && track.rich?.version === 3) return <Tall2 track={track} t={t} cur={cur} lipMode={lipMode} />; // --rich2
  if (tall && meta?.layout === "hosttop") { // host takes the top of the frame; board below; captions between, all clear of the Shorts UI:
    // everything ends above y 1536 (the bottom 20%: title, channel, music) and left of x 900 below y 900 (the like/comment/share rail).
    // Host (bust framing, upper body, no panel: she sits on the page and fades out at the bottom) y 180-790. Slot over her faded lower edge (y 650-790, text shadow) holds the captions, or the hook card while it shows (the captions would only repeat it).
    // Board 780 px centred (x 150-930, y 800-1580) with large coordinates outside it: ranks at x 102-142, files at y 1586-1616.
    // Owner call 2026-12-06 (centred, lower): the board edge passes the conservative rail line (x 900) by 30 px; Ben 2026-12-06 asked for it lower again, so the bottom row and file letters sit 44-80 px into the bottom 20%.
    // The board is drawn from the solver's side: flipped when Black is to move in the puzzle position (meta.flip overrides).
    const hw = 984, hh = 610, slot = 650, b2 = 780, bx = 150, by = 800, card = !!hookCardOn(track, t), sq2 = b2 / 8;
    const flip = meta.flip ?? (track.board[0]?.fen.split(" ")[1] === "b");
    const glow = glowAt(track.words, t);
    const coord = { position: "absolute", font: `700 30px ${SANS}`, color: C.mute, textAlign: "center", lineHeight: 1, ...(track.rich ? { opacity: 1 - 0.8 * zoomAt(track.rich, t) } : {}) }; // --rich: labels fade while the board is zoomed
    return (
      <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
        <div style={{ position: "absolute", left: 48, top: 126, width: 984 }}>
          {(() => { const sw = endSwapAt(track.rich, t), hs = { font: `700 ${headSize(meta.headline)}px ${SANS}`, color: C.ink, letterSpacing: "-0.025em", lineHeight: 1.05, whiteSpace: "nowrap" }; // --rich end swap: the headline crossfades into the site line, same slot and type
            return sw > 0 ? <div style={{ position: "relative", height: "1.05em", fontSize: 0 }}><div style={{ ...hs, position: "absolute", left: 0, top: 0, opacity: 1 - sw }}>{(meta.headline || []).join(" ")}</div><div style={{ ...hs, position: "absolute", left: 0, top: 0, opacity: sw }}>{track.rich.endChip.text}</div></div>
              : <div style={hs}>{(meta.headline || []).join(" ")}</div>; })()}
          {meta.disclosure && <div style={{ font: `500 27px ${SANS}`, color: C.mute, marginTop: 10 }}>{meta.disclosure}</div>}
        </div>
        <div style={{ position: "absolute", left: 48, top: 180, width: hw, height: hh, overflow: "hidden", WebkitMaskImage: "linear-gradient(to bottom, #000 80%, transparent 100%)", maskImage: "linear-gradient(to bottom, #000 80%, transparent 100%)" }}>
          <Host width={hw} height={hh} track={track} lipMode={lipMode} framing="upper" dpr={2} />
          {!p.over && reveal && !card && !richPanelOn(track.rich, t) && <div style={{ position: "absolute", left: 22, bottom: 200, display: "flex", alignItems: "baseline", gap: 14, background: "rgba(18,20,26,0.82)", borderRadius: 14, padding: "10px 18px" }}>
            <span style={{ font: `700 36px ${MONO}`, color: C.good }}>{scoreText(top[0].score, p.turn)}</span>
            <span style={{ font: `650 24px ${MONO}`, color: C.ink }}>{top[0].san.slice(0, 3).join(" ")}</span></div>}
        </div>
        {!card && <div style={{ position: "absolute", left: bx, top: slot, width: 800, textShadow: "0 2px 14px rgba(0,0,0,0.95), 0 0 4px rgba(0,0,0,0.9)" }}><div style={{ minHeight: 140 }}><Captions words={track.words} size={52} t={t} /></div></div>}
        <div style={{ position: "absolute", left: bx, top: by }}>{track.rich ? <RichBoard track={track} t={t} cur={cur} size={b2} flip={flip} glow={glow} />
          : <Board size={b2} fen={cur.fen} last={cur.last} marks={cur.marks} arrows={cur.arrows} appear={appear} flip={flip} inCoords={false} glow={glow} />}</div>
        {track.rich && <RichReadout track={track} t={t} />}
        {track.rich && <RichCorner track={track} t={t} />}
        {Array.from({ length: 8 }, (_, i) => { const rank = flip ? i + 1 : 8 - i, file = FILES[flip ? 7 - i : i], gr = Math.max(...[...FILES].map((f) => glow[f + rank] || 0)), gf = Math.max(...[1, 2, 3, 4, 5, 6, 7, 8].map((r) => glow[file + r] || 0));
          return <React.Fragment key={i}>
            <div style={{ ...coord, left: bx - 48, width: 40, top: by + i * sq2 + sq2 / 2 - 15, color: gr >= 0.9 ? C.ink : C.mute }}>{rank}</div>
            <div style={{ ...coord, left: bx + i * sq2, width: sq2, top: by + b2 + 6, color: gf >= 0.5 ? C.ink : C.mute }}>{file}</div></React.Fragment>; })}
        {card && <div style={{ position: "absolute", left: 114, top: slot, width: 852, height: 140, display: "flex", alignItems: "center", justifyContent: "center", background: "rgba(18,20,26,0.95)", border: `1px solid ${C.edge}`, borderRadius: 18 }}>
          <div style={{ font: `700 ${meta.hookCard.text.length > 24 ? 52 : 60}px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", textAlign: "center", padding: "0 24px", whiteSpace: "nowrap" }}>{meta.hookCard.text}</div></div>}
        {countdownAt(track, t) > 0 && <div style={{ position: "absolute", left: bx + b2 / 2 - 110, top: by + b2 / 2 - 110, width: 220, height: 220, borderRadius: "50%", display: "flex", alignItems: "center", justifyContent: "center", background: "rgba(18,20,26,0.86)", border: `6px solid ${C.mark}` }}>
          <span style={{ font: `700 120px ${MONO}`, color: C.ink }}>{countdownAt(track, t)}</span></div>}
        {track.rich?.ring && countdownAt(track, t) > 0 && (() => { // --rich: a ring around the countdown that empties as the reveal nears
          const n = track.meta.countdown, left = Math.max(0, (track.revealAt - t) / n), r = 128, L = 2 * Math.PI * r;
          return <svg width={300} height={300} style={{ position: "absolute", left: bx + b2 / 2 - 150, top: by + b2 / 2 - 150 }}>
            <circle cx={150} cy={150} r={r} fill="none" stroke="rgba(18,20,26,0.86)" strokeWidth={16} />
            <circle cx={150} cy={150} r={r} fill="none" stroke={C.mark} strokeWidth={10} strokeLinecap="round" strokeDasharray={`${L * left} ${L}`} transform="rotate(-90 150 150)" />
          </svg>; })()}
        <Audio src={staticFile("chess-host-live2d/narration.wav")} />
      </AbsoluteFill>);
  }
  if (tall) {
    return (
      <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
        <div style={{ position: "absolute", left: 48, top: 130, width: 984 }}>
          <div style={{ font: `700 66px ${SANS}`, color: C.ink, letterSpacing: "-0.025em", lineHeight: 1.05 }}>{(meta?.headline || ["White to move.", "Mate in two."]).map((l, i) => <div key={i}>{l}</div>)}</div>
          {meta?.disclosure && <div style={{ font: `500 27px ${SANS}`, color: C.mute, marginTop: 14 }}>{meta.disclosure}</div>}
        </div>
        <div style={{ position: "absolute", left: 48, top: 340 }}>{board}</div>
        <div style={{ position: "absolute", left: 48, top: 1352, width: 984 }}>{cap}</div>
        <div style={{ position: "absolute", left: 48, top: 1584, width: 984, display: "flex", gap: 20 }}>{host}{engine}</div>
        <Audio src={staticFile("chess-host-live2d/narration.wav")} />
      </AbsoluteFill>);
  }
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <div style={{ position: "absolute", left: 48, top: 26, right: 48, height: 56, display: "flex", alignItems: "center", gap: 18 }}>
        <span style={{ font: `700 30px ${SANS}`, color: C.ink, letterSpacing: "-0.015em" }}>Puzzle of the day</span>
        <span style={{ font: `500 20px ${SANS}`, color: C.mute }}>Lichess puzzle {A.id}, CC0</span>
      </div>
      <div style={{ position: "absolute", left: 48, top: 100 }}>{board}</div>
      <div style={{ position: "absolute", left: 968, top: 100, width: 904, display: "flex", flexDirection: "column", gap: 22 }}>
        <div style={{ display: "flex", gap: 20 }}>{host}{engine}</div>
        {cap}
        {moves}
      </div>
      <div style={{ position: "absolute", left: 48, right: 48, top: 1004 }}>{goals}</div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>);
}
