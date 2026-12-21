// Rules audit for the chess engine the chess pages load (site/assets/vendor/chessjs/chess-1.4.0.js).
// Perft counts are from the chessprogramming wiki ("Perft Results"); a single wrong count means the
// move generator gets castling, en passant, promotion, pins or check evasion wrong somewhere.
import { test } from "node:test";
import assert from "node:assert/strict";
import { Chess } from "../../site/assets/vendor/chessjs/chess-1.4.0.js";

function perft(chess, depth) {
  const moves = chess.moves({ verbose: true });
  if (depth === 1) return moves.length;
  let n = 0;
  for (const m of moves) {
    chess.move({ from: m.from, to: m.to, promotion: m.promotion });
    n += perft(chess, depth - 1);
    chess.undo();
  }
  return n;
}

const PERFT = [
  ["start position", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [20, 400, 8902, 197281]],
  ["Kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039, 97862]],
  ["position 3 (en passant, pins)", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238]],
  ["position 4 (promotion, castling)", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]],
  ["position 5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486, 62379]],
  ["position 6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", [46, 2079, 89890]],
];

for (const [name, fen, counts] of PERFT) {
  test(`perft: ${name}`, () => {
    const chess = new Chess(fen);
    counts.forEach((want, i) => assert.equal(perft(chess, i + 1), want, `depth ${i + 1}`));
    assert.equal(chess.fen(), fen, "perft leaves the position as it found it");
  });
}

const sans = (fen, square) => new Chess(fen).moves({ square }).map((s) => s.replace(/[+#]/g, "")).sort();

test("castling: both sides when the path is clear and safe", () => {
  assert.deepEqual(sans("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1").filter((s) => s.startsWith("O")), ["O-O", "O-O-O"]);
  assert.deepEqual(sans("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8").filter((s) => s.startsWith("O")), ["O-O", "O-O-O"]);
});

test("castling: not out of check, not through an attacked square, not into check", () => {
  assert.deepEqual(sans("4r1k1/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1").filter((s) => s.startsWith("O")), [], "out of check");
  assert.deepEqual(sans("5rk1/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1").filter((s) => s.startsWith("O")), ["O-O-O"], "through f1");
  assert.deepEqual(sans("6rk/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1").filter((s) => s.startsWith("O")), ["O-O-O"], "into g1");
  assert.deepEqual(sans("1r4k1/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1").filter((s) => s.startsWith("O")), ["O-O", "O-O-O"], "b1 attacked is fine");
  assert.deepEqual(sans("r3k2r/8/8/8/8/8/8/RN2K1NR w KQkq - 0 1", "e1").filter((s) => s.startsWith("O")), [], "blocked");
});

test("castling rights are lost when the king or rook moves or the rook is captured", () => {
  const c = new Chess("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1");
  c.move("Rh2"); c.move("Rh7"); c.move("Rh1"); c.move("Rh8");
  assert.ok(!c.moves().includes("O-O"));
  assert.ok(c.moves().includes("O-O-O"));
  const d = new Chess("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1");
  d.move("Rxa8+");
  assert.ok(!d.moves({ square: "e8" }).includes("O-O-O"));
  assert.equal(d.fen().split(" ")[2], "Kk");
});

test("en passant: only right after the double step, and not when it exposes the king", () => {
  const c = new Chess("4k3/3p4/8/4P3/8/8/8/4K3 b - - 0 1");
  c.move("d5");
  assert.ok(c.moves().includes("exd6"));
  c.move("Kd2"); c.move("Kd7");
  assert.ok(!c.moves().includes("exd6"), "the chance passes after one move");
  // the classic horizontal pin: taking would leave the king on a5 in check from the rook on h5
  const pinned = new Chess("8/8/8/KPp4r/8/8/8/4k3 w - c6 0 1");
  assert.ok(!pinned.moves().includes("bxc6"));
});

test("promotion: four choices, underpromotion kept, SAN and FEN correct", () => {
  const c = new Chess("8/1P6/8/8/8/8/8/k6K w - - 0 1");
  assert.deepEqual(c.moves({ square: "b7" }).sort(), ["b8=B", "b8=N", "b8=Q", "b8=R"].sort());
  const m = c.move({ from: "b7", to: "b8", promotion: "n" });
  assert.equal(m.san, "b8=N");
  assert.equal(c.get("b8").type, "n");
  const capture = new Chess("2r5/1P6/8/8/8/8/8/k6K w - - 0 1");
  assert.ok(capture.moves().includes("bxc8=Q"));
});

test("check, checkmate and stalemate", () => {
  const mate = new Chess("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3");
  assert.ok(mate.isCheck() && mate.isCheckmate() && mate.isGameOver());
  const stale = new Chess("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1");
  assert.ok(stale.isStalemate() && !stale.isCheck() && stale.isDraw());
  const check = new Chess("4k3/8/8/8/8/8/4R3/4K3 b - - 0 1");
  assert.ok(check.isCheck() && !check.isCheckmate());
});

test("draws: threefold repetition, the 50-move rule and insufficient material", () => {
  const rep = new Chess();
  for (let i = 0; i < 2; i++) ["Nf3", "Nf6", "Ng1", "Ng8"].forEach((s) => rep.move(s));
  assert.ok(rep.isThreefoldRepetition() && rep.isDraw());
  assert.ok(new Chess("4k3/8/8/8/8/8/4R3/4K3 w - - 100 80").isDrawByFiftyMoves());
  assert.ok(!new Chess("4k3/8/8/8/8/8/4R3/4K3 w - - 99 80").isDrawByFiftyMoves());
  for (const fen of ["4k3/8/8/8/8/8/8/4K3 w - - 0 1", "4k3/8/8/8/8/8/8/4KB2 w - - 0 1", "4k3/8/8/8/8/8/8/4KN2 w - - 0 1", "2b1k3/8/8/8/8/8/8/4KB2 w - - 0 1"]) {
    assert.ok(new Chess(fen).isInsufficientMaterial(), fen);
  }
  for (const fen of ["4k3/8/8/8/8/8/8/3NKN2 w - - 0 1", "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", "3bk3/8/8/8/8/8/8/4KB2 w - - 0 1"]) {
    assert.ok(!new Chess(fen).isInsufficientMaterial(), fen);
  }
});

test("FEN and PGN round trips", () => {
  for (const [, fen] of PERFT) assert.equal(new Chess(fen).fen(), fen);
  const g = new Chess();
  ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7"].forEach((s) => g.move(s));
  g.setHeader("Event", "Test");
  const pgn = g.pgn();
  const back = new Chess();
  back.loadPgn(pgn);
  assert.equal(back.fen(), g.fen());
  assert.equal(back.history().join(" "), g.history().join(" "));
  const fromFen = new Chess("8/1P6/8/8/8/8/8/k6K w - - 0 1");
  fromFen.move("b8=N");
  const p2 = new Chess(); p2.loadPgn(fromFen.pgn());
  assert.equal(p2.fen(), fromFen.fen(), "a PGN that starts from a FEN carries its setup");
  assert.throws(() => new Chess("not a fen"));
});

test("every puzzle in the pool replays legally, and the player's promotions are offered", async () => {
  const { readFileSync, readdirSync } = await import("node:fs");
  const dir = new URL("../../site/games/data/chess-pool/", import.meta.url);
  let puzzles = 0, promos = 0;
  for (const f of readdirSync(dir)) {
    for (const p of JSON.parse(readFileSync(new URL(f, dir), "utf8")).p) {
      const c = new Chess(p.f), line = Buffer.from(p.m, "base64").toString().split(" ");
      line.forEach((uci, k) => {
        if (k % 2 === 1 && uci.length === 5) {
          promos++;
          const offered = c.moves({ square: uci.slice(0, 2), verbose: true }).filter((m) => m.to === uci.slice(2, 4)).map((m) => m.promotion).sort();
          assert.deepEqual(offered, ["b", "n", "q", "r"], `${p.i} offers all four pieces`);
        }
        assert.ok(c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }), `${p.i} move ${k}`);
      });
      puzzles++;
    }
  }
  assert.ok(puzzles > 1000 && promos > 100);
});
