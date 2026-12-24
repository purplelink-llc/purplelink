// node --test chess-host-live2d/rich2.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { P2, outcome, lossText, wrongSquares, keyGlyph, decoyGlyph, endingLine, budget2, buildRich2, checkRich2, ghostSeconds } from "./rich2.mjs";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const { Chess } = await import(pathToFileURL(path.resolve(HERE, "../..", "site/assets/vendor/chessjs/chess-1.4.0.js")).href);

// The Dec 30 puzzle (Lichess vbolr), depth-18 scores as the engine gave them.
const root = "6k1/4brp1/p3p3/1pp1q3/4p3/2Pr2NP/PPQ2P2/4R1RK w - - 0 26";
const line = (g0, sans, score) => { const g = new Chess(g0); const m = g.move(sans[0]); return { uci: m.from + m.to, san: sans, score }; };
function plies() {
  const g = new Chess(root), out = [{ turn: "b", fen: "3r2k1/4brp1/p3p3/1pp1q3/4p3/2P3NP/PPQ2P2/4R1RK b - - 0 25", lines: [{ uci: "e5d5", san: ["Qd5"], score: { cp: 84 } }, { uci: "e4e3", san: ["e3"], score: { cp: 79 } }] }];
  const push = (move, lines) => out.push({ turn: g.turn(), fen: g.fen(), depth: 18, move, lines });
  push({ uci: "d8d3", from: "d8", to: "d3", color: "b" }, [line(root, ["Qxd3", "exd3", "Rxe5"], { cp: 556 }), line(root, ["Rg2"], { cp: -196 }), line(root, ["Qe2"], { cp: -236 })]);
  const mv = (san) => { const m = g.move(san); return { uci: m.from + m.to, from: m.from, to: m.to, color: m.color, san }; };
  let m = mv("Qxd3"); push(m, [line(g.fen(), ["exd3", "Rxe5"], { cp: -533 }), line(g.fen(), ["Rxf2", "Qxe4", "Qxe4+", "Rxe4"], { cp: -577 })]);
  m = mv("exd3"); push(m, [line(g.fen(), ["Rxe5"], { cp: 478 }), line(g.fen(), ["b3"], { cp: -785 })]);
  m = mv("Rxe5"); push(m, [line(g.fen(), ["Rxf2"], { cp: -486 })]);
  return out;
}
const squares = { 1: { from: "c2", rows: [["c2d3", "Qxd3", 532], ["c2e2", "Qe2", -223], ["c2b1", "Qb1", -607], ["c2c1", "Qc1", -832]].map(([uci, san, cp]) => ({ uci, san, score: { cp } })) }, 3: { from: "e1", rows: [["e1e5", "Rxe5", 536], ["e1e4", "Re4", -852]].map(([uci, san, cp]) => ({ uci, san, score: { cp } })) } };
function make(over = {}) {
  const p = plies(), try1 = new Chess(root); try1.move("Rxe4"); const f1 = try1.fen(); try1.move("Qd5"); const f2 = try1.fen();
  const board = [{ t: 0, ply: 1, fen: root }, { t: 13, ply: 1, fen: f1, last: ["e1", "e4"], varSan: "a" }, { t: 15, ply: 1, fen: f2, last: ["e5", "d5"], varSan: "a b" }, { t: 19, ply: 1, fen: root },
    { t: 27, ply: 2, fen: p[2].fen, arrows: [["c2", "d3"]] }, { t: 34, ply: 3, fen: p[3].fen, arrows: [["e4", "d3"]] }, { t: 39, ply: 4, fen: p[4].fen, arrows: [["e1", "e5"]] }, { t: 52, ply: 1, fen: root }];
  return { p, r: buildRich2({ analysis: { plies: p, rating: 1507 }, board, squares, also: { uci: "e1e4", score: { cp: -260 } }, revealAt: 22, ghostT1: 22 + ghostSeconds(2), slotS: 5.6, end: 57, Chess, scenes: { close: 52, hookUntil: 2.8 }, ...over }) };
}

test("words follow the win-chance bands and mates are never numbers", () => {
  assert.equal(outcome({ cp: -236 }, "w"), "Black better"); assert.equal(outcome({ cp: -607 }, "w"), "Black winning"); assert.equal(outcome({ cp: 20 }, "b"), "About equal"); assert.equal(outcome({ mate: 3 }, "b"), "Black mates");
  assert.equal(lossText({ cp: 556 }, { cp: -236 }), "7.9 worse"); assert.equal(lossText({ cp: 556 }, { mate: -8 }), "loses to mate"); assert.equal(lossText({ mate: 2 }, { cp: 300 }), "misses mate");
});
test("the ghost visits two real losers, best last, and skips the wrong try already shown", () => {
  const { r } = make(); assert.deepEqual(r.ghost.visits.map((v) => v.san), ["Qe2", "Qb1", "Qxd3"]); assert.ok(Math.abs(r.ghost.visits[2].t1 - r.ghost.t1) < 1e-9);
  assert.deepEqual(wrongSquares(squares[1].rows, { cp: 556 }, "c2d3", "c2e2").map((x) => x.san), ["Qb1", "Qc1"]);
  assert.equal(wrongSquares([{ uci: "a1a2", score: { cp: 500 } }], { cp: 556 }, "c2d3").length, 0, "a good move is never shown as losing");
});
test("a sacrifice won straight back is ! and not !!; the wrong try earns ?? only from its score", () => {
  assert.equal(keyGlyph(plies(), 2), "!"); assert.equal(decoyGlyph({ cp: 556 }, { cp: -260 }), "??"); assert.equal(decoyGlyph({ cp: 60 }, { cp: 10 }), null); assert.equal(decoyGlyph({ cp: 556 }, null), null);
});
test("the ending slot plays the other real defence, or the winning moves numbered", () => {
  const s = endingLine(plies(), Chess); assert.equal(s.kind, "side"); assert.deepEqual(s.steps.map((x) => x.san), ["Rxf2", "Qxe4", "Qxe4+", "Rxe4"]); assert.equal(s.tag, "White winning");
  const p = plies(); p[2].lines.length = 1; const q = endingLine(p, Chess); assert.equal(q.kind, "replay"); assert.deepEqual(q.steps.map((x) => x.n), [1, null, 2]);
});
test("nothing leaks before the reveal, and the gate catches it when it does", () => {
  const { p, r } = make(), ctx = { revealAt: 22, plies: p }; assert.deepEqual(checkRich2(r, ctx), []);
  const hit = (f) => { const x = structuredClone(r); f(x); return checkRich2(x, ctx).length > 0; };
  assert.ok(hit((x) => (x.ghost.t0 = 20))); assert.ok(hit((x) => (x.arrows[0].t0 = 21))); assert.ok(hit((x) => (x.marks.find((m) => m.decoy).glyph = "!"))); assert.ok(hit((x) => (x.marks.find((m) => m.decoy).sq = "d3")));
  assert.ok(hit((x) => (x.panels[0].rows[0].text = "7.9 worse"))); assert.ok(hit((x) => (x.sounds.push({ t: 5, kind: "best" })))); assert.ok(hit((x) => (x.zoom.t0 = 3)));
});
test("gold arrows are the solver's only, markers never overlap, the slot ends before the close", () => {
  const { r } = make(); assert.ok(r.arrows.every((a) => a.from + a.to !== "e4d3")); assert.equal(r.arrows.filter((a) => a.kind === "also").length, 0);
  const m = [...r.marks].sort((a, b) => a.t0 - b.t0); m.slice(1).forEach((x, i) => assert.ok(x.t0 >= m[i].t1)); assert.ok(r.slot.t1 <= 52 && r.slot.t0 > 40);
});
test("the added silence never breaks the cap, and the slot shrinks before it goes", () => {
  for (let base = 20; base < 60; base += 0.7) { const b = budget2(base, [5, 6, 7], 2); if (!b) { assert.ok(base + ghostSeconds(2) > P2.capS - 0.2); continue; }
    assert.ok(base + b.ghost + Object.values(b.holds).reduce((x, y) => x + y, 0) <= P2.capS); }
  const b = budget2(45.56, [4, 6], 2); assert.ok(b.slot >= 4.2 && b.holds[4] > 1.4, "a tight Short keeps a shorter slot"); assert.equal(budget2(51.6, [4, 6], 2).slot, 0);
});
