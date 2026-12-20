// node --test chess-host-live2d/rich.test.mjs  (from video/). Fixtures: Lichess puzzles (CC0) with the repo's Stockfish 19 lite, depth 18.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { glyphFor, extraHolds, buildRich, checkRich, P } from "./rich.mjs";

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
