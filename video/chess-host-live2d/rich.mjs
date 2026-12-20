// Rich puzzle presentation for the daily Shorts (build flag --rich). Spec: chess-host-live2d/RICH.md.
// Pure: turns the resolved board events, the depth-18 analysis (the same file the on-screen engine chip reads) and the per-square
// search file (rich-squares.mjs) into a timeline the renderer only draws. Every eval, glyph, arrow and line comes from those engine
// files; nothing is typed in. Nothing except the frame-0 stamp (the opponent's setup move, ply 1) starts before the reveal.

export const P = {
  capS: 52, addMax: 4, margin: 0.3, keyHold: 2.4, otherHold: 0.8,        // length: hard cap, added seconds, hold after the key scene, after others
  ring: 0.25, slideKey: 0.9, slideSolver: 0.6, slideDefender: 0.45,       // slides (s); the ring marks the selected piece before it moves
  draw: 0.3, altDelay: 0.15, pulse: 0.6,                                  // arrow draw-on, faint arrows after the best one, width pulse
  altDefender: 10, altSolver: 30, altSolverMinCp: 100, altMax: 2,         // faint arrows: win% window and floor
  glyphMax: 3, glyphGap: 6, glyphHold: 1.5, glyphHoldMax: 3,              // glyph caps and timing
  inaccuracy: 10, mistake: 20, blunder: 30, stillWon: 90,                 // ?! ? ?? by win% loss; none while the mover keeps >= 90%
  onlyGap: 30, alreadyWon: 95, sacPoints: 3, brilliantMaxSecond: 75,                      // ! needs the 2nd line >= 30 win% worse; !! adds a sacrifice
  readout: 2.8, readoutRows: 3,                                           // per-move eval readout (s, rows)
  zoomMax: 1.2, zoomMin: 1.1, zoomIn: 0.5, zoomHold: 1.2, zoomOut: 0.5, zoomHoldMin: 0.8,
  varPly: 0.6, varGap: 0.35, varIn: 0.25, varOut: 0.2, varMinWindow: 2.4,
};

export const winPct = (cp) => 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * cp)) - 1); // Lichess's published curve
const cpOf = (s) => (s.mate !== undefined ? (s.mate > 0 ? 10000 : -10000) : s.cp);   // side-to-move view; a mate is +-10000
const VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const material = (fen, color) => { let m = 0; for (const ch of fen.split(" ")[0]) { const l = ch.toLowerCase(); if (VAL[l] !== undefined) m += (ch === l ? (color === "b" ? 1 : -1) : (color === "w" ? 1 : -1)) * VAL[l]; } return m; };
const PIECE_NAME = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };
const FILES = "abcdefgh";
const sqXY = (s) => [FILES.indexOf(s[0]), Number(s[1])];

// Glyph for the move from plies[k-1] to plies[k], judged at plies[k-1] (mover = side to move there). null if none.
export function glyphFor(plies, k) {
  const before = plies[k - 1], after = plies[k];
  if (!before?.lines?.length || !after?.move) return null;
  const best = cpOf(before.lines[0].score), played = after.over === "checkmate" ? 10000 : after.lines?.length ? -cpOf(after.lines[0].score) : 0;
  const wBest = winPct(best), wPlayed = winPct(played), loss = wBest - wPlayed;
  const isBest = before.lines[0].uci === after.move.uci;
  if (!isBest) {
    if (wPlayed >= P.stillWon) return null;
    return loss >= P.blunder ? "??" : loss >= P.mistake ? "?" : loss >= P.inaccuracy ? "?!" : null;
  }
  if (after.over === "checkmate" && k >= 2 && before.lines[0].score.mate === 1) return null;              // mate in one: no reward glyph
  const reply = plies[k + 1]?.fen || after.fen;                                                           // material after the opponent's answer
  const sac = material(before.fen, before.turn) - material(reply, before.turn) >= P.sacPoints;
  if (!sac && plies[k - 1].move && plies[k - 1].move.to === after.move.to) return null;                   // a plain recapture
  const second = before.lines[1] ? winPct(cpOf(before.lines[1].score)) : 0, gap = wBest - second;
  if (gap < P.onlyGap) return null;
  if (before.lines[0].score.mate === undefined && wBest >= P.alreadyWon) return null;                     // already winning by a mile: no reward glyph
  return sac && second < P.brilliantMaxSecond ? "!!" : "!";
}

const RANK = { "!!": 5, "??": 4, "!": 3, "?": 2, "?!": 1 };

// Extra silent seconds after solve scenes: { sceneIndex: seconds }. base = length without them.
export function extraHolds(base, solveScenes) {
  let budget = Math.max(0, Math.min(P.addMax, P.capS - P.margin - base));
  const out = {};
  for (const [i, s] of solveScenes.entries()) { const want = i === 0 ? P.keyHold : P.otherHold, g = Math.min(want, budget); if (g > 0.05) { out[s] = Math.round(g * 1000) / 1000; budget -= g; } }
  return out;
}

// board: resolved events (t, ply, fen, last, arrows); squares: { [ply]: { from, rows: [{ uci, san, score }] } } at the position before
// the solver's move to ply+1; scenes: { starts, wordsEnd: [last word end per scene], solve: [indices], close, hookUntil };
// Chess: the chess.js class. Returns the timeline.
export function buildRich({ analysis, board, squares, revealAt, end, scenes, Chess }) {
  const plies = analysis.plies, flipSide = plies[1]?.turn; // the solver's colour
  const out = { version: 1, depth: plies[1]?.depth ?? null, stamp: null, moves: [], arrows: [], glyphs: [], readouts: [], variation: null, zoom: null };
  const pieceAt = (fen, sq) => new Chess(fen).get(sq);

  // 1. frame-0 stamp: the opponent's setup move (ply 0 -> 1), shown with the hook card (start and close), so the loop frames match.
  const sg = glyphFor(plies, 1);
  if (sg && sg.startsWith("?")) out.stamp = { from: plies[1].move.from, to: plies[1].move.to, glyph: sg, windows: [[0, scenes.hookUntil], [scenes.close, end + 1]] };

  // 2. slides and their arrows, one per forward step of the game line
  for (let i = 1; i < board.length; i++) {
    const e = board[i], prev = board[i - 1];
    if (e.ply !== prev.ply + 1 || e.varSan || prev.varSan || e.t < revealAt - 1e-6) continue;
    const mv = plies[e.ply].move, solver = mv.color === flipSide, key = e.ply === 2;
    const t0 = e.t + (solver ? P.ring : 0), dur = key ? P.slideKey : solver ? P.slideSolver : P.slideDefender;
    const cap = pieceAt(prev.fen, mv.to);
    out.moves.push({ t: e.t, ply: e.ply, ring: solver, from: mv.from, to: mv.to, piece: pieceAt(e.fen, mv.to), captured: cap ? cap.color + cap.type.toUpperCase() : null, t0, t1: t0 + dur });
  }
  const moveAt = (ply) => out.moves.find((m) => m.ply === ply);

  // 3. arrows: the script's arrows become the best arrow (draw-on, pulse); engine alternatives become faint arrows (defender replies
  // within 10 win% of the best defence, solver moves within 30 and still >= +1.00), never more than 2, none while a glyph sits on the board.
  for (let i = 0; i < board.length; i++) {
    const e = board[i], next = board[i + 1], t1 = next ? next.t : end + 1;
    if (e.t < revealAt - 1e-6 || !e.arrows?.length) continue;
    const m = moveAt(e.ply) && board[i - 1]?.ply === e.ply - 1 ? moveAt(e.ply) : null, ta = m ? m.t0 : e.t;
    e.arrows.forEach(([a, b], j) => out.arrows.push({ kind: "best", from: a, to: b, t0: ta + j * P.altDelay, t1, ply: e.ply, solver: plies[e.ply]?.move?.color === flipSide }));
    if (!m) continue;
    const before = plies[e.ply - 1], solver = m.ring, best = cpOf(before.lines[0].score);
    const alts = before.lines.slice(1).filter((l) => l.uci !== plies[e.ply].move.uci && winPct(best) - winPct(cpOf(l.score)) <= (solver ? P.altSolver : P.altDefender) && (!solver || cpOf(l.score) >= P.altSolverMinCp));
    alts.slice(0, P.altMax).forEach((l, j) => out.arrows.push({ kind: "alt", from: l.uci.slice(0, 2), to: l.uci.slice(2, 4), t0: ta + P.draw + P.altDelay * (j + 1), t1, ply: e.ply }));
  }

  // 4. glyphs: the stamp counts; then by strength; caps 3 total, one ! and one !!, 6 s apart.
  const cands = [];
  for (const m of out.moves) { const g = glyphFor(plies, m.ply); if (g) cands.push({ g, sq: m.to, t0: m.t1, ply: m.ply }); }
  cands.sort((a, b) => RANK[b.g] - RANK[a.g] || a.t0 - b.t0);
  const taken = out.stamp ? [{ g: out.stamp.glyph, t0: 0 }, { g: out.stamp.glyph, t0: scenes.close }] : [];
  let n = out.stamp ? 1 : 0;
  for (const c of cands) {
    if (n >= P.glyphMax) break;
    if ((c.g === "!" || c.g === "!!") && taken.some((x) => x.g === c.g)) continue;
    if (taken.some((x) => Math.abs(x.t0 - c.t0) < P.glyphGap)) continue;
    const nextT = board.find((b) => b.t > c.t0 + 0.01)?.t ?? end;
    out.glyphs.push({ glyph: c.g, sq: c.sq, ply: c.ply, t0: c.t0, t1: Math.max(c.t0 + P.glyphHold, Math.min(nextT, c.t0 + P.glyphHoldMax)) });
    taken.push(c); n++;
  }
  // a faint arrow never shares the board with a glyph beyond the first one
  for (const g of out.glyphs) { let alts = out.arrows.filter((a) => a.kind === "alt" && a.t0 < g.t1 && a.t1 > g.t0); alts.slice(1).forEach((a) => { a.t1 = Math.min(a.t1, g.t0); }); }
  out.arrows = out.arrows.filter((a) => a.t1 - a.t0 > 0.2);

  // 5. per-move eval readout: when the solver's piece is selected (the ring), its best destinations by the engine's own search.
  for (const m of out.moves.filter((x) => x.ring)) {
    const sq = squares?.[m.ply - 1]; if (!sq?.rows?.length) continue;
    const turn = plies[m.ply - 1].turn, ml = plies[m.ply - 1].lines;  // a move the MultiPV lines hold keeps that score, so the readout matches the chip
    const all = sq.rows.map((r) => ({ ...r, score: ml.find((l) => l.uci === r.uci)?.score ?? r.score })).sort((a, b) => cpOf(b.score) - cpOf(a.score) || (b.score.mate ?? 0) - (a.score.mate ?? 0));
    const rows = all.slice(0, P.readoutRows), bestW = winPct(cpOf(rows[0].score));
    const loss = (r) => bestW - winPct(cpOf(r.score));
    if (!rows.some((r) => r.uci === plies[m.ply].move.uci)) rows[rows.length - 1] = all.find((r) => r.uci === plies[m.ply].move.uci) || rows[rows.length - 1];
    out.readouts.push({ ply: m.ply, t0: m.t, t1: m.t + P.readout, title: `If the ${PIECE_NAME[pieceAt(plies[m.ply - 1].fen, m.from).type]} moves`,
      rows: rows.map((r) => ({ san: r.san, score: r.score, turn, tone: loss(r) <= 3 ? "good" : loss(r) <= 15 ? "warn" : "bad", played: r.uci === plies[m.ply].move.uci })) });
  }

  // 6. one variation: the solver's second engine line at the puzzle position, played on a temporary board in the silent beat after
  // the key scene's narration (the extra hold), then back to the game line.
  const key = scenes.solve[0], winS = scenes.wordsEnd[key] + 0.15, winE = (scenes.starts[key + 1] ?? end) - 0.15;
  const l2 = plies[1].lines[1];
  if (l2 && l2.san.length >= 2 && winE - winS >= P.varMinWindow) {
    const g = new Chess(plies[1].fen), steps = [];
    for (const san of l2.san.slice(0, 2)) { const mv = g.move(san); steps.push({ from: mv.from, to: mv.to, san: mv.san, color: mv.color, piece: mv.color + mv.piece.toUpperCase(), captured: mv.captured ? (mv.color === "w" ? "b" : "w") + mv.captured.toUpperCase() : null, fen: g.fen() }); }
    const t0 = winS;
    steps.forEach((s, j) => { s.t0 = t0 + P.varIn + j * (P.varPly + P.varGap); s.t1 = s.t0 + P.varPly; });
    const lossW = winPct(cpOf(plies[1].lines[0].score)) - winPct(cpOf(l2.score));
    out.variation = { t0, t1: winE, root: plies[1].fen, steps, score: l2.score, turn: plies[1].turn, title: "If instead", line: steps.map((s, j) => s.san + (j === 0 && winPct(cpOf(l2.score)) < P.stillWon ? (lossW >= P.blunder ? "??" : lossW >= P.mistake ? "?" : lossW >= P.inaccuracy ? "?!" : "") : "")).join(" "), // same thresholds as the badges
      tone: lossW <= 3 ? "good" : lossW <= 15 ? "warn" : "bad" };
  }

  // 7. one zoom (1.2x at most) on a best arrow that is on screen alone for long enough: not with a readout or the variation.
  const busy = [...out.readouts.map((r) => [r.t0, r.t1]), ...(out.variation ? [[out.variation.t0, out.variation.t1]] : [])];
  const rank = (a) => (a.ply === 2 && a.solver ? 0 : a.solver ? 2 : 1); // the key move's arrow first, then defender arrows, then later solver arrows
  const order = out.arrows.filter((a) => a.kind === "best").sort((x, y) => rank(x) - rank(y) || x.t0 - y.t0);
  for (const a of order) {
    const after = busy.filter(([b0, b1]) => b0 <= a.t0 + P.draw + 0.05 && b1 > a.t0).reduce((m, [, b1]) => Math.max(m, b1 + 0.05), 0); // wait out a readout already on screen
    const z0 = Math.max(a.t0 + P.draw + 0.05, after), room = Math.min(a.t1, scenes.close) - 0.1 - z0, hold = Math.min(P.zoomHold, room - P.zoomIn - P.zoomOut);
    if (hold < P.zoomHoldMin) continue;
    const z1 = z0 + P.zoomIn + hold + P.zoomOut, stop = Math.min(a.t1, scenes.close, ...busy.map(([b0]) => b0).filter((b0) => b0 >= z0)) - 0.1;
    if (z1 > stop) continue;
    if (busy.some(([b0, b1]) => b0 < z1 && b1 > z0)) continue;
    const [fa, ra] = sqXY(a.from), [fb, rb] = sqXY(a.to), span = Math.max(Math.abs(fa - fb), Math.abs(ra - rb)) + 1 + 2; // squares, plus one on each side
    const s = Math.min(P.zoomMax, 8 / span);
    if (s < P.zoomMin) continue;
    out.zoom = { t0: z0, t1: z1, hold, s, cf: (fa + fb) / 2 + 0.5, cr: (ra + rb) / 2 - 0.5 }; // centre in board units (file, rank from a1 corner)
    break;
  }
  return out;
}

// Spoiler gate: nothing but the stamp may start before the reveal, and the stamp must sit on the opponent's setup move.
export function checkRich(rich, { revealAt, plies }) {
  const bad = [], early = (x, name) => { if (x.t0 < revealAt - 1 / 60) bad.push(`${name} starts at ${x.t0.toFixed(2)} before the reveal ${revealAt.toFixed(2)}`); };
  rich.moves.forEach((m) => early({ t0: m.t }, `slide ${m.from}${m.to}`));
  rich.arrows.forEach((a) => early(a, `arrow ${a.from}${a.to}`));
  rich.glyphs.forEach((g) => early(g, `glyph ${g.glyph}`));
  rich.readouts.forEach((r) => early(r, "readout"));
  if (rich.variation) early(rich.variation, "variation");
  if (rich.zoom) early(rich.zoom, "zoom");
  if (rich.stamp && (rich.stamp.from !== plies[1].move.from || rich.stamp.to !== plies[1].move.to)) bad.push("stamp is not the setup move");
  return bad;
}
