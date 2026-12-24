// node chess-host-live2d/rich-squares.mjs <analysis.json> <out.json> [depth]
// For the rich Shorts (--rich): at every position where the solver moves, ask the repo's Stockfish 19 lite (the same build and depth
// as analysis.json, so the readout agrees with the engine chip) for the score of each legal move of the piece the solver moves,
// one `go depth N searchmoves <uci>` per destination. Writes { depth, plies: { [ply]: { from, rows: [{ uci, san, score }] } } },
// rows best first, score from the side to move (cp or mate), exactly as analyze.mjs stores it. Nothing is estimated.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url)), ROOT = path.resolve(HERE, "..", "..");
const { Chess } = await import(pathToFileURL(path.join(ROOT, "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const [anPath, outPath, depthArg] = process.argv.slice(2).filter((a, i, all) => a !== "--also" && all[i - 1] !== "--also");
if (!anPath || !outPath) { console.error("usage: rich-squares.mjs <analysis.json> <out.json> [depth]"); process.exit(2); }
const an = JSON.parse(fs.readFileSync(anPath, "utf8")), depth = Number(depthArg || an.plies[1]?.depth || 18);
const dir = path.join(HERE, "..", ".cache", "chess-host-live2d"); fs.mkdirSync(dir, { recursive: true });
const vend = path.join(ROOT, "site/assets/vendor/stockfish");
fs.copyFileSync(path.join(vend, "stockfish-19-lite-single.js"), path.join(dir, "stockfish.cjs"));
fs.copyFileSync(path.join(vend, "stockfish-19-lite-single.wasm"), path.join(dir, "stockfish.wasm"));
const sf = spawn("node", [path.join(dir, "stockfish.cjs")]);
let buf = "", waiter = null;
sf.stdout.on("data", (d) => { buf += d; if (waiter && waiter.test(buf)) { const w = waiter; waiter = null; w.resolve(); } });
const until = (re) => new Promise((resolve) => { if (re.test(buf)) return resolve(); waiter = Object.assign(re, { resolve }); });
const send = (c) => sf.stdin.write(c + "\n");
send("uci"); await until(/uciok/); send("setoption name MultiPV value 1"); send("isready"); await until(/readyok/);

async function scoreOf(fen, uci) {
  buf = ""; send("ucinewgame"); send(`position fen ${fen}`); send(`go depth ${depth} searchmoves ${uci}`); await until(/bestmove/);
  let s = null;
  for (const l of buf.split("\n")) { const m = l.match(/^info depth (\d+) seldepth \d+ multipv 1 score (cp -?\d+|mate -?\d+)/); if (m && Number(m[1]) === depth) s = m[2]; }
  if (!s) { // the move ends the game at once (mate or stalemate): the engine reports no line, so score it from the board itself
    const g = new Chess(fen); g.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    return g.isCheckmate() ? { mate: 1 } : { cp: 0 };
  }
  const [k, v] = s.split(" "); return k === "mate" ? { mate: Number(v) } : { cp: Number(v) };
}
const key = (s) => (s.mate !== undefined ? (s.mate > 0 ? 100000 - s.mate : -100000 - s.mate) : s.cp);

const out = { depth, engine: "Stockfish 19 lite (repo build)", source: path.basename(anPath), plies: {} };
const solver = an.plies[1]?.turn;
for (let k = 1; k + 1 < an.plies.length; k++) {
  const p = an.plies[k], mv = an.plies[k + 1].move;
  if (!mv || p.turn !== solver) continue;
  const g = new Chess(p.fen), rows = [];
  for (const m of g.moves({ square: mv.from, verbose: true })) {
    if (m.promotion && m.promotion !== "q" && m.from + m.to + m.promotion !== mv.uci) continue; // queen promotions, plus the piece actually chosen
    const uci = m.from + m.to + (m.promotion || "");
    rows.push({ uci, san: m.san, score: await scoreOf(p.fen, uci) });
  }
  rows.sort((a, b) => key(b.score) - key(a.score));
  out.plies[k] = { from: mv.from, rows };
  console.log(`ply ${k} ${mv.from}: ${rows.map((r) => `${r.san} ${r.score.mate !== undefined ? "#" + r.score.mate : r.score.cp}`).join(", ")}`);
}
// --also uci (rich2): one more move at the puzzle position, the tempting wrong try, scored the same way.
const also = process.argv.includes("--also") ? process.argv[process.argv.indexOf("--also") + 1] : null;
if (also) out.also = { uci: also, score: await scoreOf(an.plies[1].fen, also) };
sf.stdin.end(); sf.kill();
fs.writeFileSync(outPath, JSON.stringify(out, null, 1));
