// node chess-host-live2d/decoys.mjs <analysis.json> <out.json> [depth]
// The "you might try X, but..." beat of the daily Short: before the answer, Amy shows one tempting move that fails and the reply that
// refutes it. Every legal move of the puzzle position (ply 1) is scored with the repo's Stockfish 19 lite, one
// `go depth N searchmoves <uci>` each, so the claim "that line doesn't work" is a measured loss, not a guess.
//
// A decoy must lose >= 20 win% against the best move (Lichess's "mistake" line), must not be the answer, and neither it nor the
// reply may start or end on either of the answer's two squares (so it never moves, takes or rescues the piece the answer is about). Among those, the most tempting wins:
// a move that keeps the material level two moves deep (it fails deeper), then the biggest capture, a check, the biggest piece it attacks;
// a quiet king step never. Only when nothing keeps the material does a plainly losing move stand in. Writes
//   { depth, decoys: [{ uci, san, reply: { uci, san }, score, wBest, wAfter, loss, outcome, text, said, saidReply }] }
// best first (at most 2). `text` is the sentence Amy says; `said` and `saidReply` are the phrases the board events fire on.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url)), ROOT = path.resolve(HERE, "..", "..");
const { Chess } = await import(pathToFileURL(path.join(ROOT, "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const { winPct, P } = await import(pathToFileURL(path.join(HERE, "rich.mjs")).href);

const PIECE = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };
const VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const NUM = { 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight" };
const sq = (s) => `${s[0]} ${NUM[s[1]]}`;
// A move as Amy says it: "rook to c seven", "knight takes e five", "d takes e five", "queen to h seven, check".
export function sayMove(m) {
  if (m.san.startsWith("O-O-O")) return "castles long"; if (m.san.startsWith("O-O")) return "castles";
  const who = m.piece === "p" ? (m.captured ? m.from[0] : "") : PIECE[m.piece];
  let s = m.captured ? `${who} takes ${sq(m.to)}` : `${who ? who + " to " : ""}${sq(m.to)}`;
  if (m.promotion) s += `, promoting to a ${PIECE[m.promotion]}`;
  if (m.san.endsWith("#")) s += ", mate"; else if (m.san.endsWith("+")) s += ", check";
  return s.trim();
}
const cpOf = (s) => (s.mate !== undefined ? (s.mate > 0 ? 10000 : -10000) : s.cp);
const SIDE = { w: "White", b: "Black" };
// What the score after the decoy says, from the solver's side; worded only as strongly as the number allows.
export function outcome(score, me) {
  const opp = SIDE[me === "w" ? "b" : "w"];
  if (score.mate !== undefined && score.mate < 0) return score.mate === -1 ? "and that is mate" : `and ${opp} has a forced mate`;
  const w = winPct(cpOf(score));
  return w < 35 ? `and ${opp} is better` : w < 65 ? "and the edge is gone" : "and most of the edge is gone";
}
export const cap = (s) => s[0].toUpperCase() + s.slice(1);

// Pure selection, testable without the engine: rows = [{ uci, score, pv: [uci...] }] for every legal move at fen.
export function pickDecoys(fen, rows, answerUci, max = 2, bestScore = null) { // bestScore: the analysis's first line (the answer may mate at once and have no row)
  const g0 = new Chess(fen), me = g0.turn(), key = (s) => (s.mate !== undefined ? (s.mate > 0 ? 100000 - s.mate : -100000 - s.mate) : s.cp);
  const best = bestScore ? { score: bestScore } : rows.reduce((a, b) => (key(b.score) > key(a.score) ? b : a)), wBest = winPct(cpOf(best.score));
  const ans = { from: answerUci.slice(0, 2), to: answerUci.slice(2, 4) }, out = [];
  for (const r of rows) {
    const touches = (u) => [u.slice(0, 2), u.slice(2, 4)].some((x) => x === ans.from || x === ans.to); // the answer's two squares stay out of it
    if (r.uci === answerUci || touches(r.uci)) continue;
    const wAfter = winPct(cpOf(r.score)), loss = wBest - wAfter;
    if (loss < P.mistake || !r.pv?.[1]) continue;
    const g = new Chess(fen), m = g.move({ from: r.uci.slice(0, 2), to: r.uci.slice(2, 4), promotion: r.uci[4] });
    const rep = g.move({ from: r.pv[1].slice(0, 2), to: r.pv[1].slice(2, 4), promotion: r.pv[1][4] });
    if (!rep || touches(rep.from + rep.to)) continue;
    const g1 = new Chess(fen); g1.move({ from: m.from, to: m.to, promotion: m.promotion });
    if (m.piece === "k" && !m.captured) continue; // a quiet king step is nobody's first idea
    const hits = g1.board().flat().filter((x) => x && x.color !== me && g1.attackers(x.square, me).includes(m.to)).map((x) => (x.type === "k" ? 10 : VAL[x.type]));
    // looks fine two moves deep: the material after the decoy and the reply is level or better (a move that just hangs a piece is not tempting)
    const net = (m.captured ? VAL[m.captured] : 0) + (m.promotion ? VAL[m.promotion] - 1 : 0) - (rep.captured ? VAL[rep.captured] : 0);
    const tempt = (net >= 0 ? 100 : 10 * net) + 2 * (m.captured ? VAL[m.captured] : 0) + (m.san.includes("+") ? 3 : 0) + 0.5 * Math.max(0, ...hits);
    const said = sayMove(m), oc = outcome(r.score, me), short = `You might try ${said}. But ${"%R"}.`;
    const saidReply = m.captured && rep.captured && rep.to === m.to ? `the ${PIECE[rep.piece]} takes back${rep.san.endsWith("#") ? ", mate" : rep.san.endsWith("+") ? ", check" : ""}` : sayMove(rep); // "the rook takes back", not the square twice
    out.push({ uci: r.uci, san: m.san, reply: { uci: rep.from + rep.to + (rep.promotion || ""), san: rep.san }, score: r.score, wBest: +wBest.toFixed(1), wAfter: +wAfter.toFixed(1),
      loss: +loss.toFixed(1), net, tempt, outcome: oc, said, saidReply, text: `You might try ${said}. But ${saidReply}, ${oc}.`, short: short.replace("%R", saidReply) });
  }
  out.sort((a, b) => b.tempt - a.tempt || b.loss - a.loss);
  return out.slice(0, max);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [anPath, outPath, depthArg] = process.argv.slice(2);
  if (!anPath || !outPath) { console.error("usage: decoys.mjs <analysis.json> <out.json> [depth]"); process.exit(2); }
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
  const fen = an.plies[1].fen, answer = an.plies[2].move.uci, rows = [];
  for (const m of new Chess(fen).moves({ verbose: true })) {
    if (m.promotion && m.promotion !== "q") continue;
    const uci = m.from + m.to + (m.promotion || "");
    buf = ""; send("ucinewgame"); send(`position fen ${fen}`); send(`go depth ${depth} searchmoves ${uci}`); await until(/bestmove/);
    let s = null, pv = [uci];
    for (const l of buf.split("\n")) { const x = l.match(/^info depth (\d+) seldepth \d+ multipv 1 score (cp -?\d+|mate -?\d+).* pv (.+)$/); if (x && Number(x[1]) === depth) { s = x[2]; pv = x[3].trim().split(/\s+/); } }
    if (!s) continue; // the move ends the game at once: never a decoy
    const [k, v] = s.split(" "); rows.push({ uci, score: k === "mate" ? { mate: Number(v) } : { cp: Number(v) }, pv });
  }
  sf.stdin.end(); sf.kill();
  const decoys = pickDecoys(fen, rows, answer, 2, an.plies[1].lines?.[0]?.score || null);
  fs.writeFileSync(outPath, JSON.stringify({ depth, engine: "Stockfish 19 lite (repo build)", source: path.basename(anPath), moves: rows.length, decoys }, null, 1));
  console.log(decoys.length ? decoys.map((d) => `${d.san} (loss ${d.loss}) ${d.reply.san}: ${d.text}`).join("\n") : "no decoy");
}
