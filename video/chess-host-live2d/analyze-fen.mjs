// node chess-host-live2d/analyze-fen.mjs <id> <depth> <out.json> <positions.json>   (positions.json: { id: { f: startFen, m: "uci uci ..." } })
// Same Stockfish pass as analyze.mjs, for a position that is not a Lichess puzzle (episode lines). Original header follows.
// node chess-host-live2d/analyze.mjs <puzzle-id> [depth]
// Walks a Lichess puzzle (CC0, scripts/games-data/chess-puzzles.json) and asks the repo's own Stockfish 19 lite (GPL-3, the
// build the site serves) for the top three lines at each position. Writes video/.cache/chess-host-live2d/analysis.json.
// Every number the dashboard shows comes from this file, so nothing on screen is invented.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url)), ROOT = path.resolve(HERE, "..", "..");
const { Chess } = await import(pathToFileURL(path.join(ROOT, "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const id = process.argv[2], depth = Number(process.argv[3] || 18);
const posFile = process.argv[5], pz0 = JSON.parse(fs.readFileSync(posFile, "utf8"))[id];
if (!pz0) { console.error(`no position ${id} in ${posFile}`); process.exit(2); }
const pz = { id, f: pz0.f, m: pz0.m, r: null, t: ["custom"] };

const dir = path.join(HERE, "..", ".cache", "chess-host-live2d"); fs.mkdirSync(dir, { recursive: true });
const vend = path.join(ROOT, "site/assets/vendor/stockfish");
fs.copyFileSync(path.join(vend, "stockfish-19-lite-single.js"), path.join(dir, "stockfish.cjs")); // .cjs: the repo package is ESM
fs.copyFileSync(path.join(vend, "stockfish-19-lite-single.wasm"), path.join(dir, "stockfish.wasm"));
const sf = spawn("node", [path.join(dir, "stockfish.cjs")]);
let buf = "", waiter = null;
sf.stdout.on("data", (d) => { buf += d; if (waiter && waiter.test(buf)) { const w = waiter; waiter = null; w.resolve(); } });
const until = (re) => new Promise((resolve) => { if (re.test(buf)) return resolve(); waiter = Object.assign(re, { resolve }); });
const send = (c) => sf.stdin.write(c + "\n");
send("uci"); await until(/uciok/); send("setoption name MultiPV value 3"); send("isready"); await until(/readyok/);

const score = (s) => (s.startsWith("mate") ? { mate: Number(s.split(" ")[1]) } : { cp: Number(s.split(" ")[1]) });
async function analyse(fen) {
  buf = ""; send("ucinewgame"); send(`position fen ${fen}`); send(`go depth ${depth}`); await until(/bestmove/);
  const best = {}; let nodes = 0, nps = 0;
  for (const l of buf.split("\n")) {
    const m = l.match(/^info depth (\d+) seldepth \d+ multipv (\d) score (cp -?\d+|mate -?\d+).* nodes (\d+) nps (\d+).* pv (.+)$/);
    if (m && Number(m[1]) === depth) { best[m[2]] = { score: score(m[3]), pv: m[6].trim().split(" ") }; nodes = Number(m[4]); nps = Number(m[5]); }
  }
  const board = new Chess(fen), lines = Object.keys(best).sort().map((k) => {
    const g = new Chess(fen), san = []; for (const u of best[k].pv.slice(0, 6)) { const mv = g.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }); if (!mv) break; san.push(mv.san); }
    return { score: best[k].score, uci: best[k].pv[0], san };
  });
  return { fen, turn: board.turn(), depth, nodes, nps, lines };
}

const game = new Chess(pz.f), plies = [{ move: null, ...(await analyse(game.fen())) }];
for (const u of pz.m.split(" ")) {
  const mv = game.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
  plies.push({ move: { san: mv.san, uci: u, color: mv.color, from: mv.from, to: mv.to }, ...(game.isGameOver() ? { fen: game.fen(), turn: game.turn(), depth, nodes: 0, nps: 0, lines: [], over: game.isCheckmate() ? "checkmate" : "draw" } : await analyse(game.fen())) });
}
sf.stdin.end(); sf.kill();
fs.writeFileSync(process.argv[4] || path.join(dir, "analysis.json"), JSON.stringify({ id: pz.id, rating: pz.r, themes: pz.t, source: "Purplelink episode lines, Stockfish 19 lite", startFen: pz.f, plies }, null, 1));
for (const p of plies) console.log(p.move ? `${p.move.color === "w" ? "" : "..."}${p.move.san}` : "start", "|", p.lines.map((l) => `${l.san.slice(0, 3).join(" ")} ${l.score.mate ? "#" + l.score.mate : (l.score.cp / 100).toFixed(2)}`).join(" ; "), p.over || "");
