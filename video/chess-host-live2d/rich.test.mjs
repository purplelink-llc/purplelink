// node --test chess-host-live2d/rich.test.mjs  (from video/). Fixtures: Lichess puzzles (CC0) with the repo's Stockfish 19 lite, depth 18.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { glyphFor, extraHolds, buildRich, checkRich, difficulty, whyLabel, P } from "./rich.mjs";
import { pickDecoys, sayMove } from "./decoys.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const { Chess } = await import(pathToFileURL(path.join(HERE, "..", "..", "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const fx = (id) => JSON.parse(fs.readFileSync(path.join(HERE, "fixtures", `analysis-${id}.json`), "utf8"));

test("glyphs: setup blunder ??, key capture !, rook sacrifice !!, no reward for the mate in one", () => {
  const r = fx("Rtjif").plies, q = fx("qSP7f").plies;
  assert.equal(glyphFor(r, 1), "??");   // ...Kf8 walks into Bxf6
  assert.equal(glyphFor(r, 2), "!");    // Bxf6 wins a rook: only move, no sacrifice
  assert.equal(glyphFor(q, 2), "!!");   // Rxg6+ gives the rook, mate in two, and the second line is not winning
  assert.equal(glyphFor(q, 4), null);   // Rh8# is mate in one
});

test("zoom centre is the middle of the arrow's squares (board units from the a1 corner)", () => {
  const an = fx("Rtjif"), b = (t, ply, arrows) => ({ t, ply, fen: an.plies[ply].fen, last: [an.plies[ply].move.from, an.plies[ply].move.to], arrows });
  const R = buildRich({ analysis: an, board: [b(0.5, 1, []), b(10, 2, []), b(20, 3, [["f7", "d6"]]), b(30, 1, [])], squares: {}, revealAt: 10, end: 33,
    scenes: { starts: [0.5, 10, 15, 30], wordsEnd: [9, 12, 28, 32], solve: [1, 2], close: 30, hookUntil: 5 }, Chess });
  assert.deepEqual([R.zoom.cf, R.zoom.cr], [4.5, 6]); // f7..d6: files d-f (3..6), ranks 6-7 (5..7)
});

test("extra holds stay inside the 52 s cap and the 4 s budget", () => {
  assert.deepEqual(extraHolds(41.2, [5, 6, 7]), { 5: 2.4, 6: 0.8, 7: 0.8 });
  const h = extraHolds(50, [5, 6]); assert.ok(Object.values(h).reduce((a, b) => a + b, 0) <= 52 - P.margin - 50 + 1e-9);
  assert.deepEqual(extraHolds(53, [5, 6]), {});
});

test("timeline: nothing but the stamp before the reveal; caps hold", () => {
  const an = fx("Rtjif"), fen = (k) => an.plies[k].fen, last = (k) => [an.plies[k].move.from, an.plies[k].move.to];
  const board = [{ t: 0.5, ply: 1, fen: fen(1), last: last(1), arrows: [] }, { t: 19.26, ply: 2, fen: fen(2), last: last(2), arrows: [["e5", "f6"]] },
    { t: 29.74, ply: 3, fen: fen(3), last: last(3), arrows: [["f7", "d6"]] }, { t: 32.14, ply: 4, fen: fen(4), last: last(4), arrows: [["e4", "e5"]] }, { t: 39.7, ply: 1, fen: fen(1), last: last(1), arrows: [] }];
  const scenes = { starts: [0.5, 4.3, 6.7, 8.7, 12.5, 19.26, 27.3, 29.7, 39.7], wordsEnd: [3.9, 6.2, 8.3, 12.1, 18.8, 23.1, 26.9, 33.4, 42], solve: [5, 6, 7], close: 39.7, hookUntil: 6.7 };
  const squares = { 1: { from: "e5", rows: [{ uci: "e5f6", san: "Bxf6", score: { cp: 447 } }, { uci: "e5c3", san: "Bc3", score: { cp: -822 } }] } };
  const R = buildRich({ analysis: an, board, squares, revealAt: 19.26, end: 44, scenes, Chess });
  assert.deepEqual(checkRich(R, { revealAt: 19.26, plies: an.plies }), []);
  assert.equal(R.stamp.glyph, "??");
  assert.ok(R.glyphs.length + 1 <= P.glyphMax && R.glyphs.filter((g) => g.glyph === "!").length <= 1);
  assert.ok(R.arrows.filter((a) => a.kind === "alt").every((a) => a.ply % 2 === 1)); // faint arrows only on the defender's reply here
  assert.ok(R.variation && R.variation.t0 >= scenes.wordsEnd[5] && R.variation.t1 <= scenes.starts[6]);
  assert.ok(!R.zoom || R.zoom.s <= P.zoomMax);
  if (R.zoom) assert.ok(!R.readouts.some((r) => r.t0 < R.zoom.t1 && r.t1 > R.zoom.t0) && (!R.variation || R.variation.t0 >= R.zoom.t1 || R.variation.t1 <= R.zoom.t0));
  const early = { ...R, glyphs: [...R.glyphs, { glyph: "!", t0: 10, t1: 12 }] };
  assert.equal(checkRich(early, { revealAt: 19.26, plies: an.plies }).length, 1);
});

test("difficulty: the calendar's weekday bands read Beginner on Monday to Expert on Sunday, green to red", () => {
  const words = [1165, 1326, 1545, 1735, 1945, 2124, 2348].map((r) => difficulty(r).word); // median rating per weekday in year.json
  assert.deepEqual(words, ["Beginner", "Easy", "Intermediate", "Advanced", "Hard", "Very hard", "Expert"]);
  assert.ok(difficulty(900).hue > difficulty(2500).hue && difficulty(2500).hue === 0 && difficulty(800).x === 0);
  assert.equal(difficulty(undefined), null);
});

test("why label: only a Lichess tag the board confirms", () => {
  const r = fx("Rtjif").plies, q = fx("qSP7f").plies;
  assert.deepEqual(whyLabel(r, ["hangingPiece"], Chess), { title: "Free rook", sub: "nothing can take back" }); // Bxf6 takes the rook
  assert.equal(whyLabel(r, ["fork"], Chess), null);                  // tagged, but Bxf6 forks nothing: no label
  assert.equal(whyLabel(r, ["advantage", "endgame", "short"], Chess), null); // no motif tag at all
  assert.deepEqual(whyLabel(q, ["killBoxMate", "mateIn2"], Chess), { title: "Kill box mate", sub: null });
  assert.equal(whyLabel(q, ["mateIn2"], Chess, "Black to move. Mate in two."), null); // the headline already says it
});

test("decoys: never the answer, its piece or its square; level material two moves deep beats a hung piece", () => {
  const fen = "6k1/5ppp/8/8/8/8/1q3PPP/R5K1 w - - 0 1"; // White: Ra1-a8 is mate; Black's queen sits on b2
  const rows = [
    { uci: "a1a8", score: { mate: 1 }, pv: ["a1a8"] },                 // the answer
    { uci: "a1b1", score: { cp: -900 }, pv: ["a1b1", "b2b1"] },        // hangs the rook to the queen
    { uci: "g2g3", score: { cp: -300 }, pv: ["g2g3", "b2a1"] },        // quiet, keeps nothing either
    { uci: "h2h3", score: { cp: -250 }, pv: ["h2h3", "g8f8"] },        // level two moves deep, fails deeper
    { uci: "a1a7", score: { cp: -200 }, pv: ["a1a7", "b2b1"] },        // the answer's piece: never shown
  ];
  const d = pickDecoys(fen, rows, "a1a8");
  assert.ok(d.length && d.every((x) => x.uci !== "a1a8" && !x.uci.startsWith("a1")));
  assert.equal(d[0].uci, "h2h3");
  assert.match(d[0].text, /^You might try h three\. But king to f eight, and Black is better\.$/);
  assert.equal(sayMove({ san: "Qxh7+", piece: "q", captured: "p", from: "d3", to: "h7" }), "queen takes h seven, check");
  // the answer mates at once, so the engine gives it no row: the baseline comes from the analysis (mate 1), not the best decoy
  const noAns = rows.filter((r) => r.uci !== "a1a8"), withBase = pickDecoys(fen, noAns, "a1a8", 2, { mate: 1 });
  assert.equal(withBase[0].wBest, 100);
  assert.equal(pickDecoys(fen, noAns, "a1a8").length, 0); // measured against the 2nd-best move nothing looks bad enough: the day lost its line
  // "takes back" only after a capture: a quiet decoy answered by a capture names the capture
  const q = pickDecoys("6k1/5ppp/8/8/8/8/1q3PPP/R5K1 w - - 0 1", [{ uci: "g2g3", score: { cp: -300 }, pv: ["g2g3", "b2f2"] }], "a1a8", 2, { mate: 1 });
  assert.match(q[0].text, /But queen takes f two, check/);
});

test("decoy timeline: plays before the reveal on top of the puzzle position; the gate refuses one that plays the answer", () => {
  const an = fx("Rtjif"), p1 = an.plies[1], ans = an.plies[2].move;
  const g = new Chess(p1.fen), m1 = g.move("Rd7"), f1 = g.fen(), m2 = g.move("Re8"), f2 = g.fen(); // decoys.mjs's pick at depth 18
  const ev = (t, ply, fen, last, varSan = null) => ({ t, ply, fen, last, arrows: [], varSan });
  const board = [ev(0.5, 1, p1.fen, []), ev(6, 1, f1, [m1.from, m1.to], "28.Rd7"), ev(7.5, 1, f2, [m2.from, m2.to], "28.Rd7 28...Re8"), ev(9, 1, p1.fen, []),
    ev(12, 2, an.plies[2].fen, [ans.from, ans.to]), ev(30, 1, p1.fen, [])];
  const R = buildRich({ analysis: an, board, squares: {}, revealAt: 12, end: 33, Chess, themes: ["hangingPiece"], rating: 1010,
    scenes: { starts: [0.5, 12, 30], wordsEnd: [11, 20, 32], solve: [1], close: 30, hookUntil: 5 } });
  const d = R.moves.filter((m) => m.decoy);
  assert.deepEqual(d.map((m) => m.from + m.to), ["e7d7", "d8e8"]);
  assert.deepEqual([R.decoy.t0, R.decoy.t1], [6, 9]);
  assert.ok(!R.glyphs.some((x) => x.ply === 1 && x.t0 > 1));            // the decoy earns no badge
  assert.equal(R.why.title, "Free rook"); assert.ok(R.why.t0 > 12);
  assert.equal(R.meter.word, "Beginner");
  assert.deepEqual(checkRich(R, { revealAt: 12, plies: an.plies }), []);
  const bad = structuredClone(R); bad.moves.find((m) => m.decoy).to = ans.to;
  assert.ok(checkRich(bad, { revealAt: 12, plies: an.plies }).some((x) => /answer's squares/.test(x)));
  const late = structuredClone(R); late.decoy.t1 = 12.5;
  assert.ok(checkRich(late, { revealAt: 12, plies: an.plies }).some((x) => /at the reveal/.test(x)));
  const off = buildRich({ analysis: an, board, squares: {}, revealAt: 12, end: 33, Chess, themes: ["hangingPiece"], rating: 1010,
    scenes: { starts: [0.5, 12, 30], wordsEnd: [11, 20, 32], solve: [1], close: 30, hookUntil: 5 }, opts: { why: false, sting: false, ring: false, meter: false, endchip: false } });
  assert.deepEqual([off.why, off.sting, off.ring, off.meter, off.endChip], [null, null, false, null, null]); // every follow-up has its own off switch
  assert.deepEqual(R.endChip, { text: "Free puzzles: purplelink.llc/chess", t0: 30, t1: 33 }); // on by default: from the close to the last frame (it fades back there)
  const short = buildRich({ analysis: an, board, squares: {}, revealAt: 12, end: 31, Chess, themes: ["hangingPiece"], rating: 1010,
    scenes: { starts: [0.5, 12, 30], wordsEnd: [11, 20, 30.5], solve: [1], close: 30, hookUntil: 5 } });
  assert.equal(short.endChip, null); // a close under 1.2 s skips the swap (no overlapping fades)
});

// Special moves. Plies in the shape analyze.mjs writes them: a move carries only { san, uci, color, from, to }.
const ply = (fen, move = null, lines = []) => { const g = new Chess(fen); return { fen, turn: g.turn(), move, lines, over: g.isCheckmate() ? "checkmate" : null }; };
const walk = (start, ucis, lines = {}) => { const g = new Chess(start), out = [ply(start, null, lines[0])];
  ucis.forEach((u, i) => { const m = g.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }); out.push(ply(g.fen(), { san: m.san, uci: u, color: m.color, from: m.from, to: m.to }, lines[i + 1])); });
  return out; };
const timeline = (plies, { squares = {}, extra = [], key = 12 } = {}) => {
  const ev = (t, k) => ({ t, ply: k, fen: plies[k].fen, last: [plies[k].move.from, plies[k].move.to], arrows: [] });
  const board = [ev(0.5, 1), ...extra, ...plies.slice(2).map((_, i) => ev(10 + 6 * i, i + 2)), ev(34, 1)];
  return buildRich({ analysis: { plies }, board, squares, revealAt: 10, end: 38, Chess, scenes: { starts: [0.5, 10, 16, 34], wordsEnd: [9, key, 30, 37], solve: [1, 2], close: 34, hookUntil: 5 } });
};
const L = (san, uci, cp) => ({ san, uci, score: { cp } });

test("promotion: a pawn slides and the new piece appears on landing", () => {
  const R = timeline(walk("6k1/P7/8/8/8/8/8/K6r w - - 0 1", ["a1b2", "h1h2", "b2b3", "h2h1", "a7a8q"]));
  const m = R.moves.find((x) => x.to === "a8");
  assert.deepEqual([m.piece, m.promo], [{ type: "p", color: "w" }, "wQ"]);
  assert.equal(R.moves[0].promo, null);
});

test("castling: the rook travels with the king, on both sides, in the game line and in the variation", () => {
  const start = "r3k2r/8/8/8/8/8/P7/R3K2R w KQkq - 0 1";
  const R = timeline(walk(start, ["a2a3", "e8c8", "e1g1"], { 1: [L(["O-O-O"], "e8c8", 0), L(["O-O", "O-O-O"], "e8g8", -200)] }), { key: 11 });
  assert.deepEqual(R.moves.map((m) => m.rook), [{ from: "a8", to: "d8", piece: "bR" }, { from: "h1", to: "f1", piece: "wR" }]);
  assert.deepEqual(R.variation.steps.map((s) => s.rook), [{ from: "h8", to: "f8", piece: "bR" }, { from: "a1", to: "d1", piece: "wR" }]);
});

test("en passant: the taken pawn is the one beside the target, and it is not a quiet move", () => {
  const plies = walk("6k1/3p4/8/4P3/8/8/8/4K3 b - - 0 1", ["d7d5", "e5d6", "g8f7"], { 1: [L(["exd6"], "e5d6", 0), L(["Kd2", "Kf7"], "e1d2", -200)] });
  const m = timeline(plies).moves[0];
  assert.deepEqual([m.captured, m.capSq], ["bP", "d5"]);
  assert.equal(whyLabel(plies, ["quietMove"], Chess), null);
  const q = walk("4k3/p7/8/3pP3/8/8/8/4K3 w - d6 0 2", ["e1d2", "a7a6"], {}); assert.equal(whyLabel(q, ["quietMove"], Chess).title, "Quiet move");
});

test("why label: Promotion is read from the move itself (the analysis has no promotion field)", () => {
  const plies = walk("6k1/P7/8/8/8/8/8/K6r w - - 0 1", ["a1b2", "h1h2", "b2b3", "h2h1"]);
  assert.equal(whyLabel(plies, ["promotion"], Chess), null);
  assert.equal(whyLabel(walk("7r/P5k1/8/8/8/8/8/K7 b - - 0 1", ["h8h1", "a1b2", "h1h2", "b2b3", "h2h1", "a7a8q"]), ["promotion"], Chess).title, "Promotion");
});

test("readout: the move that is played is always listed, or the readout is left out", () => {
  const plies = walk("7k/P5pp/8/8/8/8/8/K7 b - - 0 1", ["h7h6", "a7a8r"], { 1: [L(["a8=R#"], "a7a8r", 900)] });
  const rows = [{ uci: "a7a8q", san: "a8=Q#", score: { mate: 1 } }];
  const R = timeline(plies, { squares: { 1: { from: "a7", rows } } });
  assert.ok(R.readouts.every((r) => r.rows.some((x) => x.played)));
});
