// Build the opening book behind the analysis board from lichess-org/chess-openings (CC0).
//
//   node scripts/build_chess_openings.mjs path/to/dir-with-a..e.tsv
//
// Writes site/games/chess/data/openings.json:
//   { "p": [epd, ...],                      every position on a named line (index = id)
//     "n": { id: [eco, name] },             the named positions
//     "c": { id: [[san, childId], ...] },   the book moves from a position, most-travelled first
//     "w": { id: count } }                  how many named lines pass through a position
// EPD is the first four FEN fields, so move counters never split a position.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { Chess } from "../site/assets/vendor/chessjs/chess-1.4.0.js";

const dir = process.argv[2];
if (!dir) { console.error("usage: node scripts/build_chess_openings.mjs DIR"); process.exit(2); }
const epd = (fen) => fen.split(" ").slice(0, 4).join(" ");
const ids = new Map(), P = [], N = {}, C = {}, W = {};
const id = (e) => { if (!ids.has(e)) { ids.set(e, P.length); P.push(e); } return ids.get(e); };

let lines = 0;
for (const f of ["a", "b", "c", "d", "e"]) {
  for (const row of readFileSync(`${dir}/${f}.tsv`, "utf8").trim().split("\n").slice(1)) {
    const [eco, name, pgn] = row.split("\t");
    const g = new Chess();
    let prev = id(epd(g.fen()));
    W[prev] = (W[prev] || 0) + 1;
    for (const san of pgn.replace(/\d+\.\s*/g, "").trim().split(/\s+/)) {
      const m = g.move(san);
      const next = id(epd(g.fen()));
      C[prev] = C[prev] || [];
      if (!C[prev].some((x) => x[1] === next)) C[prev].push([m.san, next]);
      W[next] = (W[next] || 0) + 1;
      prev = next;
    }
    // where several names share a position, keep the shortest (the family name)
    if (!N[prev] || name.length < N[prev][1].length) N[prev] = [eco, name];
    lines++;
  }
}
for (const k of Object.keys(C)) C[k].sort((a, b) => (W[b[1]] || 0) - (W[a[1]] || 0));
const out = new URL("../site/games/chess/data/", import.meta.url);
mkdirSync(out, { recursive: true });
writeFileSync(new URL("openings.json", out), JSON.stringify({ p: P, n: N, c: C, w: W }));
console.log(`${lines} named lines, ${P.length} positions`);
