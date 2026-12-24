// Rich puzzle presentation, second version (build flag --rich2). Spec: chess-host-live2d/RICH2.md. Pure, like rich.mjs, and every
// number, word, marker and line comes from the same engine files. v1 (--rich) is untouched: this file only borrows its helpers.
import { P as P1, winPct, cpOf, material, motion, glyphFor, whyLabel, difficulty, PIECE_NAME } from "./rich.mjs";

export const P2 = {
  capS: 58, keyHold: 2.6, stillHold: 2.0, slot: 5.6, slotMin: 4.2, holdMin: 3,                     // hard cap; stillness after the key move and on the final position; the ending slot
  select: 0.35, visit: 0.4, look: 0.95, bestLook: 1.2,                    // ghost: pick the piece, slide to a square, stay there, stay on the best
  slideKey: 1.1, slideSolver: 0.9, slideDefender: 0.7, slideDecoy: 0.8, ring: 0.3,
  draw: 0.4, alsoGood: 5, alsoMax: 2, wrong: 2,                           // also-good arrows: within 5 win% and the same outcome; two losing squares
  markHold: 1.8, zoom: 1.35, zoomMin: 1.15, zoomIn: 0.6, zoomHold: 1.3,
  slotIn: 0.3, slotEnd: 0.9, slotRewind: 0.6, sideMin: 3, sideMax: 4, altDefender: 10,
};
export const ghostSeconds = (nWrong) => P2.select + nWrong * (P2.visit + P2.look) + P2.visit + P2.bestLook;

// Word for a score, from the side to move there. 36-64 win% is about equal, 65-79 better, 80 and up winning; mates in words.
export function outcome(score, turn) {
  const me = turn === "w" ? "White" : "Black", them = turn === "w" ? "Black" : "White";
  if (score.mate !== undefined) return score.mate > 0 ? `${me} mates` : `${them} mates`;
  const w = Math.round(winPct(score.cp));
  return w >= 80 ? `${me} winning` : w >= 65 ? `${me} better` : w > 35 ? "About equal" : w > 20 ? `${them} better` : `${them} winning`;
}
// How much worse than the best move, in pawns. Mates are never subtracted: no number then.
export const lossText = (best, s) => (best.mate !== undefined || s.mate !== undefined ? (s.mate < 0 ? "loses to mate" : best.mate > 0 ? "misses mate" : "") : `${((best.cp - s.cp) / 100).toFixed(1)} worse`);

// The two losing squares the ghost visits: the piece's best-scoring moves that lose at least a "?" (20 win%) against the best one.
// The tempting move already shown is not repeated.
export function wrongSquares(rows, bestScore, playedUci, decoyUci) {
  const best = winPct(cpOf(bestScore));
  return rows.filter((r) => r.uci !== playedUci && r.uci !== decoyUci && best - winPct(cpOf(r.score)) >= P1.mistake).slice(0, P2.wrong);
}
// Scores for the selected piece's moves; a move in the MultiPV lines keeps that score, so every place on screen agrees.
export function rowsAt(plies, squares, k) {
  const ml = plies[k].lines;
  return (squares?.[k]?.rows || []).map((r) => ({ ...r, score: ml.find((l) => l.uci === r.uci)?.score ?? r.score })).sort((a, b) => cpOf(b.score) - cpOf(a.score));
}
// The key move's marker: !! stands only when the material given up is not won straight back, or the line mates; otherwise !.
export function keyGlyph(plies, k) {
  const g = glyphFor(plies, k);
  if (g !== "!!") return g;
  if (plies[plies.length - 1].over === "checkmate") return g;
  const me = plies[k - 1].turn, back = plies[k + 2];
  return back && material(back.fen, me) >= material(plies[k - 1].fen, me) ? "!" : g;
}
// The refuted wrong try: ? or ?? from its own score against the best move, null when the loss does not support one.
export function decoyGlyph(best, score) {
  if (!score) return null;
  const w = winPct(cpOf(score)), loss = winPct(cpOf(best)) - w;
  return w >= P1.stillWon ? null : loss >= P1.blunder ? "??" : loss >= P1.mistake ? "?" : null;
}

// The ending slot: the opponent's other real defence (their engine line within 10 win% of the best one, 3 plies or more), first one
// along the game line; otherwise the winning moves again, numbered. Steps carry positions, times are added by buildRich2.
export function endingLine(plies, Chess) {
  for (let k = 2; k < plies.length; k += 2) {
    const p = plies[k]; if (p.over || !p.lines?.length) continue;
    const best = winPct(cpOf(p.lines[0].score));
    const alt = p.lines.slice(1).find((l) => l.uci !== plies[k + 1]?.move?.uci && l.san.length >= P2.sideMin && best - winPct(cpOf(l.score)) <= P2.altDefender);
    if (!alt) continue;
    const g = new Chess(p.fen), steps = [];
    for (const san of alt.san.slice(0, P2.sideMax)) { const mv = g.move(san); steps.push({ from: mv.from, to: mv.to, san: mv.san, color: mv.color, ...motion(mv), fen: g.fen() }); }
    return { kind: "side", ply: k, root: p.fen, steps, title: `If ${p.turn === "w" ? "White" : "Black"} plays ${steps[0].san}`, tag: outcome(alt.score, p.turn) };
  }
  const g = new Chess(plies[1].fen), steps = []; let n = 0;
  for (const p of plies.slice(2)) { const mv = g.move({ from: p.move.from, to: p.move.to, promotion: p.move.uci[4] }), mine = mv.color === plies[1].turn;
    steps.push({ from: mv.from, to: mv.to, san: mv.san, color: mv.color, ...motion(mv), fen: g.fen(), n: mine ? ++n : null }); }
  return { kind: "replay", ply: 1, root: plies[1].fen, steps, title: "The winning moves", tag: null };
}

// Silence added by the build: { ghost: seconds before the key scene, holds: { scene: seconds } }, inside the cap. When time is short the holds shrink to holdMin and the slot to slotMin; below that the slot goes.
export function budget2(base, solveScenes, nWrong) {
  const ghost = ghostSeconds(nWrong), last = solveScenes[solveScenes.length - 1]; let room = P2.capS - 0.2 - base - ghost;
  if (room < 0) return null;
  const fit = Math.min(P2.slot, room - P2.holdMin), slot = fit >= P2.slotMin ? fit : 0; room -= slot;
  const f = Math.min(1, room / (P2.keyHold + P2.stillHold)), holds = { [solveScenes[0]]: P2.keyHold * f };
  holds[last] = (holds[last] || 0) + P2.stillHold * f + slot;
  return { ghost, slot, holds };
}

export function buildRich2({ analysis, board, squares, also, revealAt, ghostT1, slotS, end, scenes, Chess, themes = [], headline = "", rating = null }) {
  const plies = analysis.plies, me = plies[1].turn, km = plies[2].move, bestScore = plies[1].lines[0].score;
  const out = { version: 3, stamp: null, moves: [], arrows: [], marks: [], panels: [], ghost: null, slot: null, zoom: null, decoy: null, why: null, sounds: [], ring: true, notes: [],
    meter: difficulty(rating ?? analysis.rating), endChip: end - scenes.close >= P1.chipMin ? { text: P1.chipText, t0: scenes.close, t1: end } : null };

  const sg = glyphFor(plies, 1);
  if (sg?.startsWith("?")) out.stamp = { from: plies[1].move.from, to: plies[1].move.to, glyph: sg, windows: [[0, scenes.hookUntil], [scenes.close, end + 1]] };

  // the tempting wrong move and its refutation, before the reveal
  const nVar = (e) => (e.varSan ? e.varSan.split(" ").length : 0);
  for (let i = 1; i < board.length; i++) {
    const e = board[i], prev = board[i - 1];
    if (e.t >= revealAt - 1e-6 || e.ply !== 1 || prev.ply !== 1 || nVar(e) !== nVar(prev) + 1 || !e.last?.length) continue;
    const mv = new Chess(prev.fen).moves({ square: e.last[0], verbose: true }).find((m) => m.to === e.last[1] && m.after === e.fen);
    if (!mv) continue;
    out.moves.push({ t: e.t, ply: 1, decoy: true, ring: false, from: mv.from, to: mv.to, uci: mv.from + mv.to + (mv.promotion || ""), san: mv.san, ...motion(mv), t0: e.t, t1: e.t + P2.slideDecoy });
    if (!out.decoy) out.decoy = { t0: e.t, t1: (board.slice(i).find((x) => !x.varSan) || { t: revealAt }).t };
  }
  const dm = out.moves.filter((m) => m.decoy);
  if (dm.length && also?.uci === dm[0].uci) {
    const g = decoyGlyph(bestScore, also.score), last = dm[dm.length - 1]; // the marker waits for the refutation, so it is earned on screen
    out.panels.push({ t0: last.t1, t1: out.decoy.t1, title: "Not the move", rows: [{ san: dm[0].san, text: outcome(also.score, me), tone: "bad", t: last.t1 }] });
    if (g) out.marks.push({ glyph: g, sq: dm[0].to, from: dm[0].from, decoy: true, t0: last.t1, t1: Math.min(last.t1 + P2.markHold + 0.6, out.decoy.t1) });
  } else if (dm.length) out.notes.push("wrong try has no engine score, so no marker");

  // the game line, slower than v1
  for (let i = 1; i < board.length; i++) {
    const e = board[i], prev = board[i - 1];
    if (e.ply !== prev.ply + 1 || e.varSan || prev.varSan || e.t < revealAt - 1e-6) continue;
    const mv = plies[e.ply].move, solver = mv.color === me, key = e.ply === 2, t0 = e.t + (solver && !key ? P2.ring : 0);
    out.moves.push({ t: e.t, ply: e.ply, ring: solver && !key, from: mv.from, to: mv.to, ...motion(new Chess(prev.fen).move({ from: mv.from, to: mv.to, promotion: mv.uci[4] })), t0, t1: t0 + (key ? P2.slideKey : solver ? P2.slideSolver : P2.slideDefender) });
  }
  const at = (ply) => out.moves.find((m) => m.ply === ply && !m.decoy), key = at(2);

  // the ghost: the selected piece tries two losing squares, then the best one, before anything is played
  const rows = rowsAt(plies, squares, 1), wrong = wrongSquares(rows, bestScore, km.uci, dm[0]?.uci), name = PIECE_NAME[new Chess(plies[1].fen).get(km.from).type];
  let t = revealAt + P2.select; const visits = [];
  for (const r of [...wrong, { uci: km.uci, san: plies[1].lines[0].uci === km.uci ? plies[1].lines[0].san[0] : km.san, score: bestScore, best: true }]) {
    const t1 = r.best ? ghostT1 : t + P2.visit + P2.look;
    visits.push({ to: r.uci.slice(2, 4), san: r.san, best: !!r.best, t0: t, land: t + P2.visit, t1, word: r.best ? "Best" : outcome(r.score, me), loss: r.best ? "best" : lossText(bestScore, r.score) }); t = t1;
  }
  out.ghost = { t0: revealAt, t1: ghostT1, from: km.from, visits };
  out.panels.push({ t0: revealAt, t1: key ? key.t0 : ghostT1, title: `If the ${name} moves`, rows: visits.map((v) => ({ san: v.san, text: v.loss, tone: v.best ? "good" : "bad", t: v.land })) });
  visits.forEach((v) => out.sounds.push({ t: v.land, kind: v.best ? "best" : "tick" }));

  // arrows: gold for the solver's best move only; faint "also good" ones only when the engine all but agrees and the outcome is the same
  const bestV = visits[visits.length - 1];
  out.arrows.push({ kind: "best", from: km.from, to: km.to, t0: bestV.t0, t1: board.find((e) => e.ply === 3)?.t ?? end, ply: 2 });
  for (const [i, e] of board.entries()) {
    if (e.t < revealAt || e.varSan || e.ply < 3) continue;
    const t1 = board[i + 1]?.t ?? end + 1;
    for (const [a, b] of e.arrows || []) if (new Chess(plies[e.ply].fen).get(a)?.color === me || plies[e.ply].move.color === me) out.arrows.push({ kind: "best", from: a, to: b, t0: at(e.ply)?.t === e.t ? at(e.ply).t0 : e.t, t1, ply: e.ply });
  }
  for (const m of out.moves.filter((x) => !x.decoy && plies[x.ply].move.color === me)) {
    const L = plies[m.ply - 1].lines, b = L[0].score;
    L.slice(1).filter((l) => l.uci !== plies[m.ply].move.uci && winPct(cpOf(b)) - winPct(cpOf(l.score)) <= P2.alsoGood && outcome(l.score, me) === outcome(b, me)).slice(0, P2.alsoMax)
      .forEach((l) => out.arrows.push({ kind: "also", from: l.uci.slice(0, 2), to: l.uci.slice(2, 4), t0: m.ply === 2 ? bestV.land + 0.3 : m.t0 + 0.3, t1: m.t1 + 1, ply: m.ply }));
    if (m.ply > 2) { // later solver moves: the panel alone, no ghost, so the pace holds
      const rs = rowsAt(plies, squares, m.ply - 1), w = wrongSquares(rs, b, plies[m.ply].move.uci).slice(0, 1);
      if (w.length) out.panels.push({ t0: m.t, t1: m.t1 + 1.2, title: `If the ${PIECE_NAME[m.piece.type]} moves`, rows: [{ san: L.find((l) => l.uci === plies[m.ply].move.uci)?.san[0] ?? m.to, text: "best", tone: "good", t: m.t }, { san: w[0].san, text: lossText(b, w[0].score), tone: "bad", t: m.t }] });
    }
  }

  // one reward marker, on the key move
  const kg = keyGlyph(plies, 2);
  if (key && kg) out.marks.push({ glyph: kg, sq: km.to, from: km.from, t0: key.t1, t1: key.t1 + P2.markHold });
  out.marks.forEach((m) => out.sounds.push({ t: m.t0, kind: m.glyph }));

  // zoom on the key move while the board is still, only when both arrow ends and the piece that takes back all fit
  if (key) {
    const reply = plies[3]?.move, sqs = [km.from, km.to, ...(reply?.to === km.to ? [reply.from] : [])], xs = sqs.map((s) => "abcdefgh".indexOf(s[0]) + 0.5), ys = sqs.map((s) => Number(s[1]) - 0.5);
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) + 2, s = Math.min(P2.zoom, 8 / span), z0 = key.t1 + 0.35, z1 = z0 + 2 * P2.zoomIn + P2.zoomHold, stop = board.find((e) => e.ply === 3)?.t ?? scenes.close;
    if (s >= P2.zoomMin && z1 <= stop - 0.1) out.zoom = { t0: z0, t1: z1, s, cf: (Math.max(...xs) + Math.min(...xs)) / 2, cr: (Math.max(...ys) + Math.min(...ys)) / 2 };
    else out.notes.push("no zoom: the move and its reply do not fit, or no time");
    const why = whyLabel(plies, themes, Chess, headline);
    if (why) out.why = { ...why, t0: key.t1 + 0.3, t1: Math.min(key.t1 + 3.2, stop) };
  }

  // the ending slot, after the final position has been still for a moment
  if (slotS > 0) {
    const L = endingLine(plies, Chess), t1 = scenes.close - 0.15, t0 = t1 - slotS + 0.15, n = L.steps.length, per = (t1 - t0 - P2.slotIn - P2.slotEnd - P2.slotRewind) / n;
    L.steps.forEach((s, j) => { s.t0 = t0 + P2.slotIn + j * per; s.t1 = s.t0 + Math.min(0.6, per * 0.75); out.sounds.push({ t: s.t1, kind: s.captured ? "capture" : "click" }); });
    out.slot = { ...L, t0, t1, rewind: t1 - P2.slotRewind };
    out.panels = out.panels.map((p) => ({ ...p, t1: Math.min(p.t1, p.t0 < t0 ? t0 : p.t1) }));
  }
  out.sounds.sort((a, b) => a.t - b.t);
  return out;
}

// Spoiler gate. Before the reveal only three things may show: the setup move's stamp, the wrong try, and a ? or ?? on that wrong try
// (with a panel naming it and no number, since a number would say how good the answer is).
export function checkRich2(r, { revealAt, plies }) {
  const bad = [], ans = plies[2].move, early = (t) => t < revealAt - 1 / 60, d = r.moves.filter((m) => m.decoy);
  for (const m of r.moves) if (!m.decoy && early(m.t)) bad.push(`slide ${m.from}${m.to} before the reveal`);
  if (d.length && d[0].from === ans.from && d[0].to === ans.to) bad.push("the wrong try plays the answer");
  if (d.some((m) => [m.from, m.to].some((x) => x === ans.from || x === ans.to))) bad.push(`the wrong try touches the answer's squares ${ans.from} ${ans.to}`);
  if (r.decoy && r.decoy.t1 > revealAt + 1 / 60) bad.push("wrong try still on the board at the reveal");
  for (const m of r.marks) if (early(m.t0) && !(m.decoy && /^\?\??$/.test(m.glyph) && d.length && m.sq === d[0].to && m.t1 <= revealAt)) bad.push(`marker ${m.glyph} before the reveal`);
  for (const p of r.panels) if (early(p.t0) && !(d.length && p.t1 <= revealAt && p.rows.every((x) => x.san === d[0].san && !/\d/.test(x.text)))) bad.push(`panel "${p.title}" before the reveal`);
  for (const [n, x] of [["ghost", r.ghost], ["why label", r.why], ["zoom", r.zoom], ["ending slot", r.slot], ...r.arrows.map((a) => [`arrow ${a.from}${a.to}`, a])]) if (x && early(x.t0)) bad.push(`${n} before the reveal`);
  for (const s of r.sounds) if (early(s.t) && !r.marks.some((m) => m.decoy && m.t0 === s.t)) bad.push(`sound ${s.kind} before the reveal`);
  if (r.stamp && (r.stamp.from !== plies[1].move.from || r.stamp.to !== plies[1].move.to)) bad.push("stamp is not the setup move");
  if (r.slot && r.why && r.why.t1 > r.slot.t0) bad.push("why label over the ending slot");
  return bad;
}
