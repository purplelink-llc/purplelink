// node chess-host-live2d/analyze-lines.mjs <lines.json> <out.json> [depth]
// lines.json: { "name": "e4 e5 Nf3 ..." }  (SAN from the start position). Runs the repo's Stockfish 19 lite on every position along every line,
// so "every move I show is checked by a chess engine" is true of this file: legality (chess.js) plus the engine's view before and after each move.
// Scores are from White's side. A move is flagged when it drops the mover's score by 150 centipawns or more (a mate counts as 10000).
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url)), ROOT = path.resolve(HERE, "..", "..");
const { Chess } = await import(pathToFileURL(path.join(ROOT, "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const [linesPath, outPath, depthArg] = process.argv.slice(2), depth = Number(depthArg || 14);
const lines = JSON.parse(fs.readFileSync(linesPath, "utf8"));
const dir = path.join(HERE, "..", ".cache", "chess-host-live2d"); fs.mkdirSync(dir, { recursive: true });
const vend = path.join(ROOT, "site/assets/vendor/stockfish");
fs.copyFileSync(path.join(vend, "stockfish-19-lite-single.js"), path.join(dir, "stockfish.cjs"));
fs.copyFileSync(path.join(vend, "stockfish-19-lite-single.wasm"), path.join(dir, "stockfish.wasm"));
const sf = spawn("node", [path.join(dir, "stockfish.cjs")]);
let buf = "", waiter = null;
sf.stdout.on("data", (d) => { buf += d; if (waiter && waiter.test(buf)) { const w = waiter; waiter = null; w.resolve(); } });
const until = (re) => new Promise((resolve) => { if (re.test(buf)) return resolve(); waiter = Object.assign(re, { resolve }); });
const send = (c) => sf.stdin.write(c + "\n");
send("uci"); await until(/uciok/); send("setoption name MultiPV value 3"); send("isready"); await until(/readyok/);
const cache = new Map();
async function look(fen) {
  if (cache.has(fen)) return cache.get(fen);
  const g = new Chess(fen);
  if (g.isGameOver()) { const r = { fen, turn: g.turn(), over: g.isCheckmate() ? "checkmate" : "draw", white: g.isCheckmate() ? (g.turn() === "w" ? -10000 : 10000) : 0, lines: [] }; cache.set(fen, r); return r; }
  buf = ""; send("ucinewgame"); send(`position fen ${fen}`); send(`go depth ${depth}`); await until(/bestmove/);
  const best = {};
  for (const l of buf.split("\n")) { const m = l.match(/^info depth (\d+) seldepth \d+ multipv (\d) score (cp -?\d+|mate -?\d+).* pv (.+)$/); if (m && Number(m[1]) === depth) best[m[2]] = { s: m[3], pv: m[4].trim().split(" ") }; }
  const sign = g.turn() === "w" ? 1 : -1, out = Object.keys(best).sort().map((k) => {
    const [kind, v] = best[k].s.split(" "), n = Number(v), side = kind === "mate" ? (n > 0 ? 10000 : -10000) * sign : n * sign;
    const h = new Chess(fen), san = []; for (const u of best[k].pv.slice(0, 5)) { const mv = h.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }); if (!mv) break; san.push(mv.san); }
    return { white: side, mate: kind === "mate" ? n * sign : null, uci: best[k].pv[0], san };
  });
  const r = { fen, turn: g.turn(), over: null, white: out[0].white, lines: out }; cache.set(fen, r); return r;
}
const result = { depth, engine: "Stockfish 19 lite (repo build)", lines: {} };
for (const [name, text] of Object.entries(lines)) {
  const g = new Chess(), steps = [{ ply: 0, san: null, fen: g.fen(), eval: (await look(g.fen())).white }];
  for (const san of text.split(/\s+/).filter(Boolean)) {
    const before = await look(g.fen()), mover = g.turn(); let mv;
    try { mv = g.move(san); } catch { mv = null; }
    if (!mv) { console.error(`${name}: illegal move ${san} at ply ${steps.length}`); process.exit(3); }
    const after = await look(g.fen()), drop = (mover === "w" ? 1 : -1) * (before.white - after.white);
    steps.push({ ply: steps.length, san: mv.san, uci: mv.from + mv.to + (mv.promotion || ""), fen: g.fen(), mover, eval: after.white, bestBefore: before.lines[0]?.uci || null,
      bestSan: before.lines[0]?.san[0] || null, isBest: before.lines[0]?.uci === mv.from + mv.to + (mv.promotion || ""), drop, flag: drop >= 150, over: after.over });
  }
  result.lines[name] = steps;
  console.log(name.padEnd(8), steps.slice(1).map((s) => `${s.san}${s.flag ? "?!" : ""}(${s.over ? "#" : (s.eval / 100).toFixed(2)})`).join(" "));
}
sf.stdin.end(); sf.kill();
fs.writeFileSync(outPath, JSON.stringify(result, null, 1));
