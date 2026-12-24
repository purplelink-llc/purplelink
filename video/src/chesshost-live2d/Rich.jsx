// --rich overlays for the daily puzzle Short (hosttop layout). Draws only what track.rich holds (chess-host-live2d/rich.mjs):
// slides, the best arrow (draw-on, then one width pulse) and faint engine alternatives, glyph badges, the frame-0 stamp, one zoom,
// one variation on a temporary board, and the top-left eval readout. Spec and numbers: chess-host-live2d/RICH.md.
import React from "react";
import { staticFile } from "remotion";
import { Board, C, MONO, SANS, scoreText } from "./Dashboard.jsx";

const FILES = "abcdefgh";
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const easeInOut = (x) => { const c = clamp(x); return c < 0.5 ? 4 * c * c * c : 1 - (-2 * c + 2) ** 3 / 2; };
export const easeOut = (x) => 1 - (1 - clamp(x)) ** 3;
export const fade = (t, t0, t1, a = 0.2, b = 0.2) => clamp(Math.min((t - t0) / a, (t1 - t) / b));
const tone = (x) => ({ good: C.good, warn: C.warn, bad: "#e07a6b" })[x]; // read at render time: Dashboard.jsx (which defines C) imports this file
export const GLYPH = { "!!": "#3fb8af", "!": "#7fb88a", "!?": "#e6c75a", "?!": "#e6c75a", "?": "#e8893c", "??": "#e05a4f" };

export function Arrow({ p, q, sq, color, alpha, width, draw = 1, dash = null, outline = true }) {
  const d = Math.hypot(q.x - p.x, q.y - p.y), ux = (q.x - p.x) / d, uy = (q.y - p.y) / d;
  const head = sq * 0.36, wid = sq * 0.3 * (width / (sq * 0.15)) ** 0.5, s0x = p.x + ux * sq * 0.28, s0y = p.y + uy * sq * 0.28;
  const tipx = q.x - ux * sq * 0.1, tipy = q.y - uy * sq * 0.1, len = Math.hypot(tipx - s0x, tipy - s0y) * clamp(draw);
  const ex = s0x + ux * len, ey = s0y + uy * len, bx = ex - ux * head, by = ey - uy * head, headOn = clamp((draw - 0.55) / 0.45);
  const shaftEnd = len > head ? [bx + ux * 2, by + uy * 2] : [ex, ey];
  const pts = `${ex},${ey} ${bx - uy * wid},${by + ux * wid} ${bx + uy * wid},${by - ux * wid}`;
  return <g opacity={alpha}>
    {outline && <><line x1={s0x} y1={s0y} x2={shaftEnd[0]} y2={shaftEnd[1]} stroke={C.bg} strokeWidth={width + 6} strokeLinecap="round" strokeDasharray={dash || undefined} />
      {headOn > 0 && <polygon points={pts} fill={C.bg} stroke={C.bg} strokeWidth={6} strokeLinejoin="round" opacity={headOn} />}</>}
    <line x1={s0x} y1={s0y} x2={shaftEnd[0]} y2={shaftEnd[1]} stroke={color} strokeWidth={width} strokeLinecap="round" strokeDasharray={dash || undefined} />
    {headOn > 0 && <polygon points={pts} fill={color} opacity={headOn} />}
  </g>;
}

function Badge({ x, y, glyph, k }) { // k: 0..1 life (pop scale and fade applied by the caller)
  const r = 32;
  return <g transform={`translate(${x},${y}) scale(${k.s})`} opacity={k.o}>
    <circle r={r + 3} fill={C.bg} /><circle r={r} fill={GLYPH[glyph]} />
    <text textAnchor="middle" dominantBaseline="central" y={1} style={{ font: `800 ${glyph.length > 1 ? 34 : 42}px ${SANS}`, letterSpacing: "-0.04em" }} fill={C.bg}>{glyph}</text>
  </g>;
}
const pop = (t, t0, t1, fps = 30, still = false) => { // 0 -> 1.15 over 5 frames, -> 1.0 over 3, fade out over the last 6 frames
  if (t < t0 || t > t1) return null; const f = (t - t0) * fps;
  const s = still ? 1 : f < 5 ? 1.15 * easeOut(f / 5) : f < 8 ? 1.15 - 0.15 * ((f - 5) / 3) : 1;
  return { s, o: clamp(Math.min(still ? 1 : f / 3, (t1 - t) * fps / 6)) };
};

// The board for the rich Short: same Board, plus the overlays, inside a fixed window the zoom scales into.
export function RichBoard({ track, t, cur, size, flip, glow }) {
  const R = track.rich, sq = size / 8, fps = 30;
  const dc = (f) => (flip ? 7 - f : f), dr = (r) => (flip ? r - 1 : 8 - r);
  const at = (n) => ({ x: dc(FILES.indexOf(n[0])) * sq + sq / 2, y: dr(Number(n[1])) * sq + sq / 2 });
  const V = R.variation && t >= R.variation.t0 && t < R.variation.t1 ? R.variation : null, vk = V ? fade(t, V.t0, V.t1, 0.25, 0.2) : 0;
  const D = R.decoy && t >= R.decoy.t0 && t < R.decoy.t1 ? R.decoy : null, dk = D ? fade(t, D.t0, D.t1, 0.2, 0.15) : 0; // the tempting wrong line: dashed orange frame

  // the game board: a move in flight hides its piece at the target and draws it sliding
  const m = R.moves.find((x) => t >= x.t && t < x.t1 && cur.ply === x.ply);
  const hide = m ? [m.to, m.rook?.to] : [];
  const pieceImg = (code, x, y, extra = {}) => <img src={staticFile(`chess-host-live2d/pieces/${code}.svg`)} style={{ position: "absolute", left: x - sq / 2, top: y - sq / 2, width: sq, height: sq, filter: "drop-shadow(0 3px 3px rgba(0,0,0,0.35))", ...extra }} />;
  // one move in flight (game line, decoy or variation): the captured piece fades on its own square, a castling rook travels with the king
  const flight = (s) => {
    const u = easeInOut((t - s.t0) / (s.t1 - s.t0)), a = at(s.from), b = at(s.to), c = s.captured && at(s.capSq), r0 = s.rook && at(s.rook.from), r1 = s.rook && at(s.rook.to);
    return <>{c && pieceImg(s.captured, c.x, c.y, { opacity: 1 - clamp((u - 0.5) / 0.2) })}
      {s.rook && pieceImg(s.rook.piece, r0.x + (r1.x - r0.x) * u, r0.y)}
      {pieceImg(s.piece.color + s.piece.type.toUpperCase(), a.x + (b.x - a.x) * u, a.y + (b.y - a.y) * u, { transform: `scale(${1 + 0.05 * Math.sin(Math.PI * u)})` })}</>;
  };
  const fly = m ? flight(m) : null;
  const ring = m && m.ring && t < m.t0 + 0.15 ? (() => { const a = at(m.from); return <circle cx={a.x} cy={a.y} r={sq * 0.47} fill="none" stroke={C.mark} strokeWidth={sq * 0.06} opacity={fade(t, m.t, m.t0 + 0.15, 0.08, 0.15)} />; })() : null;

  // arrows: best (draw-on 0.3 s, then one width pulse over 0.6 s), faint alternatives, the stamp
  const arrows = [];
  if (R.stamp) for (const [w0, w1] of R.stamp.windows) if (t >= w0 && t < w1) arrows.push(<Arrow key="stamp" p={at(R.stamp.from)} q={at(R.stamp.to)} sq={sq} color="#e05a4f" alpha={0.6 * (w0 === 0 ? 1 : fade(t, w0, w1, 0.3, 0.01))} width={sq * 0.09} />);
  for (const [i, a] of R.arrows.entries()) {
    if (t < a.t0 || t >= a.t1) continue;
    const d = (t - a.t0) / 0.3, pu = clamp((t - a.t0 - 0.3) / 0.6), best = a.kind === "best";
    arrows.push(<Arrow key={i} p={at(a.from)} q={at(a.to)} sq={sq} color={best ? C.mark : C.good} alpha={best ? 0.95 : 0.55} width={sq * (best ? 0.15 : 0.09) * (best ? 1 + 0.35 * Math.sin(Math.PI * pu) : 1)} draw={d} />);
  }
  const badges = [];
  // in the top corner on the side away from the arrow, so the piece and the arrow both stay readable; on the top row it cannot sit above the
  // square, so it sits further out to the side instead
  const badgeAt = (n, from) => { const p = at(n), col = dc(FILES.indexOf(n[0])), top = p.y < sq, right = col === 0 || (col < 7 && !(from && at(from).x > p.x));
    return { x: p.x + (right ? 1 : -1) * (sq / 2 + (top ? 8 : -6)), y: Math.max(36, p.y - sq / 2 + 6) }; };
  if (R.stamp) for (const [w0, w1] of R.stamp.windows) { const k = pop(t, w0, w1, fps, w0 === 0); if (k) { const b = badgeAt(R.stamp.to, R.stamp.from); badges.push(<Badge key={`s${w0}`} {...b} glyph={R.stamp.glyph} k={k} />); } }
  for (const [i, g] of R.glyphs.entries()) { const k = pop(t, g.t0, g.t1, fps); if (k) { const b = badgeAt(g.sq, g.from); badges.push(<Badge key={i} {...b} glyph={g.glyph} k={k} />); } }

  // zoom: 1.0 -> s -> 1.0, centred on the arrow, clamped so no board edge enters the window
  let k = 1, tx = 0, ty = 0, zf = 0;
  if (R.zoom && t >= R.zoom.t0 && t < R.zoom.t1) {
    const Z = R.zoom; zf = t < Z.t0 + 0.5 ? easeInOut((t - Z.t0) / 0.5) : t > Z.t1 - 0.5 ? easeInOut((Z.t1 - t) / 0.5) : 1;
    k = 1 + (Z.s - 1) * zf;
    const cx = (flip ? 8 - Z.cf : Z.cf) * sq, cy = (flip ? Z.cr : 8 - Z.cr) * sq, h = size / 2;
    const Cx = clamp(h + (cx - h) * zf, h / k, size - h / k), Cy = clamp(h + (cy - h) * zf, h / k, size - h / k);
    tx = h - k * Cx; ty = h - k * Cy;
  }

  // the variation: a temporary board from the puzzle position, its moves sliding, dashed arrows behind them, a dashed frame
  let varLayer = null;
  if (V) {
    const done = V.steps.filter((s) => t >= s.t1), live = V.steps.find((s) => t >= s.t0 && t < s.t1);
    const fen = live ? (V.steps.indexOf(live) ? V.steps[V.steps.indexOf(live) - 1].fen : V.root) : done.length ? done[done.length - 1].fen : V.root;
    const hideV = live ? [live.from, live.to, live.capSq, live.rook?.from] : [];
    const last = done.length ? [done[done.length - 1].from, done[done.length - 1].to] : [];
    varLayer = <div style={{ position: "absolute", inset: 0, opacity: vk }}>
      <Board size={size} fen={fen} last={last} flip={flip} inCoords={false} hide={hideV} under={<svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0 }}>
        {[...done, ...(live ? [live] : [])].map((s, i) => <Arrow key={i} p={at(s.from)} q={at(s.to)} sq={sq} color="#e8ebf0" alpha={0.95} width={sq * 0.11} dash={`${sq * 0.24} ${sq * 0.12}`} draw={live === s ? (t - s.t0) / 0.3 : 1} />)}
      </svg>} />
      {live && flight(live)}
      <div style={{ position: "absolute", inset: 0, border: "7px dashed #e8ebf0", borderRadius: 10, boxSizing: "border-box", opacity: 0.9 }} />
    </div>;
  }

  return <div style={{ width: size, height: size, position: "relative", overflow: "hidden", borderRadius: 10 }}>
    <div style={{ position: "absolute", left: 0, top: 0, width: size, height: size, transformOrigin: "0 0", transform: `translate(${tx}px, ${ty}px) scale(${k})` }}>
      <Board size={size} fen={cur.fen} last={cur.last} marks={cur.marks} arrows={[]} flip={flip} inCoords={false} glow={glow} hide={hide}
        under={<svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>{arrows}</svg>} />
      {fly}
      <svg width={size} height={size} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>{ring}{badges}</svg>
      {varLayer}
    </div>
    {D && <div style={{ position: "absolute", inset: 0, border: "7px dashed #e8893c", borderRadius: 10, boxSizing: "border-box", opacity: 0.9 * dk, pointerEvents: "none" }} />}
  </div>;
}
export const zoomAt = (R, t) => { if (!R?.zoom || t < R.zoom.t0 || t >= R.zoom.t1) return 0; const Z = R.zoom; return t < Z.t0 + 0.5 ? easeInOut((t - Z.t0) / 0.5) : t > Z.t1 - 0.5 ? easeInOut((Z.t1 - t) / 0.5) : 1; };

// --rich: while the readout or the variation panel shows, the engine chip steps aside (it scores a different position).
export const richPanelOn = (R, t) => !!R && (R.readouts.some((r) => t >= r.t0 && t < r.t1) || (!!R.variation && t >= R.variation.t0 && t < R.variation.t1));

// Top-left readout: when a solver piece is selected, the engine's score if it moved to each of its 3 best squares (same sign
// convention as the engine chip: plus is good for White). During the variation it names the line instead.
export function RichReadout({ track, t }) {
  const R = track.rich, r = R.readouts.find((x) => t >= x.t0 && t < x.t1), V = R.variation && t >= R.variation.t0 && t < R.variation.t1 ? R.variation : null;
  if (!r && !V) return null;
  const o = r ? fade(t, r.t0, r.t1, 0.2, 0.25) : fade(t, V.t0, V.t1, 0.25, 0.2);
  const box = { position: "absolute", left: 48, top: 214, minWidth: 300, padding: "14px 20px 16px", background: "rgba(12,13,17,0.62)", border: `1px solid ${C.edge}`, borderRadius: 16, opacity: o };
  const title = { font: `600 26px ${SANS}`, color: C.mute, marginBottom: 8, whiteSpace: "nowrap" };
  if (V) return <div style={box}><div style={title}>{V.title}</div>
    <div style={{ display: "flex", gap: 18, alignItems: "baseline", font: `650 36px ${MONO}` }}><span style={{ color: C.ink }}>{V.line}</span><span style={{ color: tone(V.tone) }}>{scoreText(V.score, V.turn)}</span></div></div>;
  return <div style={box}><div style={title}>{r.title}</div>
    {r.rows.map((x, i) => <div key={i} style={{ display: "flex", justifyContent: "space-between", gap: 24, font: `650 36px ${MONO}`, lineHeight: "46px", opacity: i === 0 ? 1 : 0.78 }}>
      <span style={{ color: C.ink }}>{x.san}</span><span style={{ color: tone(x.tone) }}>{scoreText(x.score, x.turn)}</span></div>)}</div>;
}

// --rich end swap: 0..1, how far the headline has crossfaded into the site line (0 outside the close and on the last frame).
export const endSwapAt = (R, t) => { const E = R?.endChip; return E && t >= E.t0 && t <= E.t1 ? fade(t, E.t0, E.t1, E.fade ?? 0.3, E.fade ?? 0.3) : 0; };

// --rich, top right (clear of the host's head, the readout on the left and the board): the difficulty meter for the whole Short
// (word for the rating band, the Lichess rating, a green-to-red bar with a marker), and under it the "why" label after the key move.
export function RichCorner({ track, t }) {
  const R = track.rich, M = R.meter, W = R.why && t >= R.why.t0 && t < R.why.t1 ? R.why : null, W_ = 300;
  const wk = W ? fade(t, W.t0, W.t1, 0.25, 0.25) : 0;
  const hsl = (h, l = 58) => `hsl(${h}, 62%, ${l}%)`;
  return <>
    {M && <div style={{ position: "absolute", left: 1080 - 48 - W_, top: 206, width: W_, padding: "12px 18px 16px", boxSizing: "border-box", background: "rgba(12,13,17,0.62)", border: `1px solid ${C.edge}`, borderRadius: 16 }}>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between" }}>
        <span style={{ font: `700 28px ${SANS}`, color: hsl(M.hue, 62), letterSpacing: "-0.01em" }}>{M.word}</span>
        <span style={{ font: `600 24px ${MONO}`, color: C.mute }}>{M.rating}</span></div>
      <div style={{ position: "relative", height: 12, marginTop: 10, borderRadius: 6, background: `linear-gradient(90deg, ${hsl(130)}, ${hsl(60)}, ${hsl(0)})` }}>
        <div style={{ position: "absolute", left: `calc(${M.x * 100}% - 11px)`, top: -5, width: 22, height: 22, borderRadius: "50%", background: C.ink, border: `4px solid ${C.bg}`, boxSizing: "border-box" }} /></div>
    </div>}
    {W && <div style={{ position: "absolute", right: 48, top: M ? 318 : 206, maxWidth: 420, padding: "12px 20px 14px", background: "rgba(12,13,17,0.78)", border: `1px solid ${C.edge}`, borderRadius: 16, textAlign: "right", opacity: wk, transform: `translateY(${(1 - wk) * 10}px)` }}>
      <div style={{ font: `700 40px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", lineHeight: 1.1 }}>{W.title}</div>
      {W.sub && <div style={{ font: `500 26px ${SANS}`, color: C.mute, marginTop: 4 }}>{W.sub}</div>}
    </div>}
  </>;
}
