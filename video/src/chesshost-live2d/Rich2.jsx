// --rich2 layout and overlays for the daily puzzle Short. Draws only what track.rich (version 3, chess-host-live2d/rich2.mjs) holds.
// Frame 1080x1920: headline y 126; left column x 48-560 (top slot y 214-392: difficulty meter, then the engine panel or the "why"
// label; under it, y 410-640, the captions, the hook question or the countdown); host on the right, x 560-1060, y 180-650;
// board 880 px at x 20-900, y 656-1536, so nothing sits under the Shorts buttons (right of x 900) or the title (below y 1536).
import React from "react";
import { AbsoluteFill, Audio, staticFile } from "remotion";
import { Host } from "./Host.jsx";
import { Board, C, Captions, MONO, SANS, countdownAt, glowAt, headSize, hookCardOn } from "./Dashboard.jsx";
import { Arrow, GLYPH, clamp, easeInOut, easeOut, endSwapAt, fade } from "./Rich.jsx";

const FILES = "abcdefgh", FPS = 30, RED = "#e07a6b";
const tone = (x) => (x === "good" ? C.mark : RED);
const pop = (t, t0, t1, still) => { if (t < t0 || t > t1) return null; const f = (t - t0) * FPS;
  return { s: still ? 1 : f < 5 ? 1.18 * easeOut(f / 5) : f < 9 ? 1.18 - 0.18 * ((f - 5) / 4) : 1, o: clamp(Math.min(still ? 1 : f / 3, ((t1 - t) * FPS) / 6)) }; };

// One shape per marker, so they read without colour: ?? octagon, ? diamond, ! circle, !! star.
const poly = (n, r, a0 = 0, r2 = r) => Array.from({ length: n }, (_, i) => { const a = a0 + (i * 2 * Math.PI) / n, q = i % 2 ? r2 : r; return `${q * Math.sin(a)},${-q * Math.cos(a)}`; }).join(" ");
function Mark({ x, y, glyph, k }) {
  const r = 44, f = GLYPH[glyph], st = { fill: f, stroke: C.bg, strokeWidth: 5, strokeLinejoin: "round" };
  return <g transform={`translate(${x},${y}) scale(${k.s})`} opacity={k.o}>
    {glyph === "??" ? <polygon points={poly(8, r + 2, Math.PI / 8)} {...st} /> : glyph === "?" || glyph === "?!" ? <polygon points={poly(4, r + 9)} {...st} /> : glyph === "!!" ? <polygon points={poly(20, r + 8, 0, r - 3)} {...st} /> : <circle r={r} {...st} />}
    <text textAnchor="middle" dominantBaseline="central" y={2} style={{ font: `800 ${glyph.length > 1 ? 46 : 56}px ${SANS}`, letterSpacing: "-0.04em" }} fill={C.bg}>{glyph}</text></g>;
}

const pieceOn = (fen, n) => { let c = 0; for (const ch of fen.split(" ")[0].split("/")[8 - Number(n[1])]) { if (/\d/.test(ch)) c += Number(ch); else { if (FILES[c] === n[0]) return (ch === ch.toUpperCase() ? "w" : "b") + ch.toUpperCase(); c++; } } return null; };
const occupied = (fen) => { const out = []; fen.split(" ")[0].split("/").forEach((row, r) => { let c = 0; for (const ch of row) { if (/\d/.test(ch)) c += Number(ch); else out.push(FILES[c++] + (8 - r)); } }); return out; };
// Where a tag goes: above or below (three alignments), left or right of its square, inside the board, hiding as few pieces as possible (the selected piece counts ten).
function tagBox({ W, H, half, p, size, sq, busy }) {
  const inX = (x) => clamp(x, 8, size - W - 8), inY = (y) => clamp(y, 8, size - H - 8), r = sq * 0.36;
  const xs = [p.x - W / 2, p.x - sq / 2, p.x + sq / 2 - W].map(inX); // centred, or flush with either side of the square
  const opts = [...xs.map((x) => [x, p.y - half - H]), ...xs.map((x) => [x, p.y + half]), [p.x + half, inY(p.y - H / 2)], [p.x - half - W, inY(p.y - H / 2)]].filter(([x, y]) => x >= 0 && y >= 0 && x + W <= size && y + H <= size);
  const cost = ([x, y]) => busy.reduce((n, b) => n + (b.x + r > x && b.x - r < x + W && b.y + r > y && b.y - r < y + H ? b.w : 0), 0);
  const [x, y] = opts.reduce((a, b) => (cost(b) < cost(a) ? b : a)); return { x, y };
}

export function RichBoard2({ track, t, cur, size, flip, glow }) {
  const R = track.rich, sq = size / 8, G = R.ghost, S = R.slot;
  const at = (n) => ({ x: (flip ? 7 - FILES.indexOf(n[0]) : FILES.indexOf(n[0])) * sq + sq / 2, y: (flip ? Number(n[1]) - 1 : 8 - Number(n[1])) * sq + sq / 2 });
  const img = (code, x, y, extra = {}) => <img key={code + x + y} src={staticFile(`chess-host-live2d/pieces/${code}.svg`)} style={{ position: "absolute", left: x - sq / 2, top: y - sq / 2, width: sq, height: sq, filter: "drop-shadow(0 4px 4px rgba(0,0,0,0.4))", ...extra }} />;
  const flight = (s, u0) => { const u = easeInOut(u0), a = at(s.from), b = at(s.to), c = s.captured && at(s.capSq), r0 = s.rook && at(s.rook.from), r1 = s.rook && at(s.rook.to);
    return <>{c && img(s.captured, c.x, c.y, { opacity: 1 - clamp((u - 0.5) / 0.2) })}{s.rook && img(s.rook.piece, r0.x + (r1.x - r0.x) * u, r0.y)}
      {img(s.piece.color + s.piece.type.toUpperCase(), a.x + (b.x - a.x) * u, a.y + (b.y - a.y) * u, { transform: `scale(${1 + 0.08 * Math.sin(Math.PI * u)})` })}</>; };
  const m = R.moves.find((x) => t >= x.t && t < x.t1 && cur.ply === x.ply && (!x.decoy || cur.varSan));
  const ghostOn = G && t >= G.t0 && t < G.t1, v = ghostOn ? G.visits.find((x) => t >= x.t0 && t < x.t1) : null;
  const taken = v && t > v.land - 0.15 && v.to !== G.from ? v.to : null, hide = m ? [m.to, m.rook?.to] : taken ? [taken] : [];

  const ringSq = ghostOn ? { sq: G.from, o: clamp((t - G.t0) / 0.15) } : m?.ring && t < m.t0 + 0.15 ? { sq: m.from, o: fade(t, m.t, m.t0 + 0.15, 0.08, 0.15) } : null;
  const ring = ringSq && <circle cx={at(ringSq.sq).x} cy={at(ringSq.sq).y} r={sq * 0.47} fill="none" stroke={C.mark} strokeWidth={sq * 0.06} opacity={ringSq.o} />;

  const arrows = R.arrows.filter((a) => t >= a.t0 && t < a.t1).map((a, i) => <Arrow key={i} p={at(a.from)} q={at(a.to)} sq={sq} color={a.kind === "best" ? C.mark : C.good} alpha={a.kind === "best" ? 0.95 : 0.5}
    width={a.kind === "best" ? 22 : 11} dash={a.kind === "best" ? null : "4 20"} draw={(t - a.t0) / 0.4} />);
  const spot = (n, from) => { const p = at(n), right = p.x < sq || (p.x < size - sq && !(from && at(from).x > p.x)); return { x: clamp(p.x + (right ? 1 : -1) * sq * 0.46, 50, size - 50), y: Math.max(52, p.y - sq * 0.46) }; };
  const marks = [], flashes = [];
  if (R.stamp) for (const [w0, w1] of R.stamp.windows) { const k = pop(t, w0, w1, w0 === 0); if (k) marks.push(<Mark key={"s" + w0} {...spot(R.stamp.to, R.stamp.from)} glyph={R.stamp.glyph} k={k} />); }
  for (const g of R.marks) { const k = pop(t, g.t0, g.t1); if (!k) continue; marks.push(<Mark key={g.t0} {...spot(g.sq, g.from)} glyph={g.glyph} k={k} />);
    const f = 0.55 * (1 - clamp((t - g.t0) / 0.45)); if (f > 0) flashes.push(<rect key={g.t0} x={at(g.sq).x - sq / 2} y={at(g.sq).y - sq / 2} width={sq} height={sq} fill={GLYPH[g.glyph]} opacity={f} />); }

  let k = 1, tx = 0, ty = 0; const Z = R.zoom;
  if (Z && t >= Z.t0 && t < Z.t1) { const zf = easeInOut(Math.min((t - Z.t0) / 0.6, (Z.t1 - t) / 0.6, 1)), h = size / 2; k = 1 + (Z.s - 1) * zf;
    const cx = (flip ? 8 - Z.cf : Z.cf) * sq, cy = (flip ? Z.cr : 8 - Z.cr) * sq; tx = h - k * clamp(h + (cx - h) * zf, h / k, size - h / k); ty = h - k * clamp(h + (cy - h) * zf, h / k, size - h / k); }

  // the ghost: a see-through copy that leaves the real piece where it is; dashed square and a word on each square it tries
  let ghost = null, tag = null;
  if (v) { const p0 = at(G.from), p1 = at(v.to), u = easeInOut((t - v.t0) / (v.land - v.t0)), x = p0.x + (p1.x - p0.x) * u, y = p0.y + (p1.y - p0.y) * u, col = v.best ? C.mark : RED, o = clamp((t - v.land) / 0.15);
    const pc = R.moves.find((q) => q.ply === 2 && !q.decoy).piece;
    const tk = taken && pieceOn(cur.fen, taken);
    ghost = <>{tk && img(tk, p1.x - sq * 0.24, p1.y - sq * 0.24, { opacity: 0.5, transform: "scale(0.5)" })}{img(pc.color + pc.type.toUpperCase(), x, y, { opacity: 0.62 })}</>;
    const W = v.best ? 150 : Math.max(190, v.word.length * 17 + 30), H = v.best ? 58 : 88, half = sq / 2 + 10;
    const box = tagBox({ W, H, half, p: p1, size, sq, busy: occupied(cur.fen).map((n) => ({ ...at(n), w: n === G.from ? 10 : 1 })) });
    tag = o > 0 && <><div style={{ position: "absolute", left: p1.x - sq / 2, top: p1.y - sq / 2, width: sq, height: sq, border: `6px dashed ${col}`, boxSizing: "border-box", borderRadius: 8, opacity: o }} />
      <div style={{ position: "absolute", left: box.x, top: box.y, width: W, height: H, boxSizing: "border-box", borderRadius: 14, background: "rgba(14,15,20,0.94)", border: `3px solid ${col}`, textAlign: "center", opacity: o, display: "flex", flexDirection: "column", justifyContent: "center" }}>
        <div style={{ font: `700 33px ${SANS}`, color: v.best ? C.mark : C.ink, letterSpacing: "-0.02em", lineHeight: 1.1, whiteSpace: "nowrap" }}>{v.word}</div>
        {!v.best && <div style={{ font: `500 25px ${SANS}`, color: "#b6bbc6", lineHeight: 1.15 }}>not played</div>}</div></>; }

  // ending slot on a temporary board: the line forward, then visibly rewound
  let slot = null;
  if (S && t >= S.t0 && t < S.t1) {
    const n = S.steps.length, back = t >= S.rewind, pos = back ? n * (1 - clamp((t - S.rewind) / (S.t1 - S.rewind - 0.15))) : S.steps.reduce((q, s) => q + clamp((t - s.t0) / (s.t1 - s.t0)), 0);
    const i = Math.min(n - 1, Math.floor(pos)), u = pos - i, live = u > 0 && u < 1 ? S.steps[i] : null, done = Math.floor(pos + 1e-9), fenAt = (j) => (j ? S.steps[j - 1].fen : S.root), last = S.steps[done - 1], shown = live || last;
    slot = <div style={{ position: "absolute", inset: 0, opacity: fade(t, S.t0, S.t1, 0.25, 0.15) }}>
      <Board size={size} fen={fenAt(live ? i : done)} last={!live && last ? [last.from, last.to] : []} flip={flip} hide={live ? [live.from, live.to, live.capSq, live.rook?.from] : []}
        under={<svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0 }}>{shown && !back && <Arrow p={at(shown.from)} q={at(shown.to)} sq={sq} color={S.kind === "side" ? "#e8ebf0" : C.mark} alpha={0.9} width={16} dash={S.kind === "side" ? "26 16" : null} draw={(t - shown.t0) / 0.3} />}</svg>} />
      {live && flight(live, u)}
      {!back && shown?.n && (() => { const p = spot(shown.to, shown.from); return <svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0 }}><circle cx={p.x} cy={p.y} r={38} fill={C.mark} stroke={C.bg} strokeWidth={5} /><text x={p.x} y={p.y + 2} textAnchor="middle" dominantBaseline="central" style={{ font: `800 48px ${SANS}` }} fill={C.bg}>{shown.n}</text></svg>; })()}
      <div style={{ position: "absolute", inset: 0, border: `9px ${S.kind === "side" ? "dashed #e8ebf0" : `solid ${C.mark}`}`, borderRadius: 10, boxSizing: "border-box" }} /></div>;
  }
  const D = R.decoy && t >= R.decoy.t0 && t < R.decoy.t1 ? fade(t, R.decoy.t0, R.decoy.t1, 0.2, 0.15) : 0;
  const svg = (x) => <svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>{x}</svg>;
  return <div style={{ width: size, height: size, position: "relative", overflow: "hidden", borderRadius: 10 }}>
    <div style={{ position: "absolute", left: 0, top: 0, width: size, height: size, transformOrigin: "0 0", transform: `translate(${tx}px, ${ty}px) scale(${k})` }}>
      <Board size={size} fen={cur.fen} last={cur.last} flip={flip} glow={ghostOn ? {} : glow} hide={hide} coordSize={0.2} under={svg(<>{flashes}{arrows}</>)} />
      {m && flight(m, (t - m.t0) / (m.t1 - m.t0))}{ghost}{svg(<>{ring}{marks}</>)}{tag}{slot}
    </div>
    {D > 0 && <div style={{ position: "absolute", inset: 0, border: "9px dashed #e8893c", borderRadius: 10, boxSizing: "border-box", opacity: 0.9 * D }} />}
  </div>;
}

// Top-left slot: the difficulty meter, replaced by the engine panel while a piece is selected, by the "why" label after the key move,
// or by the ending slot's title.
function TopSlot({ track, t }) {
  const R = track.rich, box = { position: "absolute", left: 48, top: 214, width: 500, boxSizing: "border-box" }, S = R.slot && t >= R.slot.t0 && t < R.slot.t1 ? R.slot : null;
  const pn = !S && R.panels.find((x) => t >= x.t0 && t < x.t1), W = !S && !pn && R.why && t >= R.why.t0 && t < R.why.t1 ? R.why : null;
  const head = { font: `600 28px ${SANS}`, color: C.mute, marginBottom: 6, whiteSpace: "nowrap" };
  if (S) return <div style={{ ...box, opacity: fade(t, S.t0, S.t1, 0.25, 0.15) }}><div style={head}>{S.kind === "side" ? "Another line, not played" : "One more time"}</div>
    <div style={{ font: `700 42px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", lineHeight: 1.12 }}>{S.title}</div>{S.tag && <div style={{ font: `600 34px ${SANS}`, color: C.mark, marginTop: 6 }}>{S.tag}</div>}</div>;
  if (pn) return <div style={{ ...box, opacity: 0.88 * fade(t, pn.t0, pn.t1, 0.2, 0.2) }}><div style={head}>{pn.title}</div>
    {pn.rows.map((r, i) => <div key={i} style={{ display: "flex", gap: 20, alignItems: "baseline", lineHeight: "46px", opacity: clamp((t - r.t) / 0.15) }}><span style={{ font: `650 36px ${MONO}`, color: C.ink, minWidth: 118 }}>{r.san}</span><span style={{ font: `600 34px ${SANS}`, color: tone(r.tone), whiteSpace: "nowrap" }}>{r.text}</span></div>)}</div>;
  if (W) return <div style={{ ...box, opacity: fade(t, W.t0, W.t1, 0.25, 0.25) }}><div style={{ font: `700 50px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", lineHeight: 1.1 }}>{W.title}</div>{W.sub && <div style={{ font: `500 32px ${SANS}`, color: C.mute, marginTop: 6 }}>{W.sub}</div>}</div>;
  const M = R.meter; if (!M) return null; const h = (x) => `hsl(${x}, 62%, 58%)`;
  return <div style={{ ...box, width: 380 }}><div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}><span style={{ font: `700 34px ${SANS}`, color: `hsl(${M.hue}, 62%, 62%)` }}>{M.word}</span><span style={{ font: `600 28px ${MONO}`, color: C.mute }}>{M.rating}</span></div>
    <div style={{ position: "relative", height: 14, marginTop: 12, borderRadius: 7, background: `linear-gradient(90deg, ${h(130)}, ${h(60)}, ${h(0)})` }}><div style={{ position: "absolute", left: `calc(${M.x * 100}% - 13px)`, top: -6, width: 26, height: 26, borderRadius: "50%", background: C.ink, border: `4px solid ${C.bg}`, boxSizing: "border-box" }} /></div></div>;
}

export function Tall2({ track, t, cur, lipMode }) {
  const meta = track.meta, R = track.rich, flip = meta.flip ?? (track.board[0]?.fen.split(" ")[1] === "b"), card = !!hookCardOn(track, t), n = countdownAt(track, t), sw = endSwapAt(R, t);
  const hs = { font: `700 ${headSize(meta.headline)}px ${SANS}`, color: C.ink, letterSpacing: "-0.025em", lineHeight: 1.05, whiteSpace: "nowrap", position: "absolute", left: 48, top: 126 }, mask = "linear-gradient(to bottom, #000 88%, transparent 100%)";
  return <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
    <div style={{ ...hs, opacity: 1 - sw }}>{meta.headline.join(" ")}</div>{sw > 0 && <div style={{ ...hs, opacity: sw }}>{R.endChip.text}</div>}
    <div style={{ position: "absolute", left: 560, top: 180, width: 500, height: 476, overflow: "hidden", WebkitMaskImage: mask, maskImage: mask }}><Host width={500} height={476} track={track} lipMode={lipMode} framing="bust" dpr={2} /></div>
    <TopSlot track={track} t={t} />
    {card ? <div style={{ position: "absolute", left: 48, top: 412, width: 520, font: `700 62px ${SANS}`, color: C.ink, letterSpacing: "-0.025em", lineHeight: 1.1, textWrap: "balance" }}>{meta.hookCard.text}</div>
      : n > 0 ? <svg width={220} height={220} style={{ position: "absolute", left: 48, top: 410 }}><circle cx={110} cy={110} r={98} fill="none" stroke={C.edge} strokeWidth={14} />
        <circle cx={110} cy={110} r={98} fill="none" stroke={C.mark} strokeWidth={14} strokeLinecap="round" strokeDasharray={`${2 * Math.PI * 98 * clamp((track.revealAt - t) / meta.countdown)} 999`} transform="rotate(-90 110 110)" />
        <text x={110} y={114} textAnchor="middle" dominantBaseline="central" style={{ font: `700 116px ${MONO}` }} fill={C.ink}>{n}</text></svg>
      : <div style={{ position: "absolute", left: 48, top: 412, width: 520 }}><Captions words={track.words} size={48} t={t} balance /></div>}
    <div style={{ position: "absolute", left: 20, top: 656 }}><RichBoard2 track={track} t={t} cur={cur} size={880} flip={flip} glow={glowAt(track.words, t)} /></div>
    <Audio src={staticFile("chess-host-live2d/narration.wav")} />
  </AbsoluteFill>;
}
