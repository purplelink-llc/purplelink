// node chess-host-live2d/carousel.mjs <positions.json> <set> <outdir> [--logo <png>]
// Renders a "save this" carousel (L2dSlide, 1080x1350 PNGs): a title slide, then per item a question slide and an answer slide,
// then a channel slide. positions.json is checked by the engine first (~/.purplelink/chess-host/carousels/check.mjs); this script
// only plays the moves with chess.js to get positions, last-move squares, numbered answer moves and the mated king.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2), opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const [posPath, set, outDir] = args;
const { Chess } = await import(pathToFileURL(path.join(ROOT, "..", "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const spec = JSON.parse(fs.readFileSync(posPath, "utf8"))[set];
const pub = path.join(ROOT, ".cache", "public-carousel"), stage = path.join(pub, "chess-host-live2d");
try { execFileSync("git", ["check-ignore", "-q", path.join(pub, "x")], { cwd: ROOT }); } catch { console.error("refusing: staging folder is not git-ignored"); process.exit(2); }
fs.rmSync(pub, { recursive: true, force: true }); fs.mkdirSync(stage, { recursive: true });
fs.cpSync(path.join(ROOT, "..", "site/games/chess/pieces/purplelink"), path.join(stage, "pieces"), { recursive: true });
fs.copyFileSync(opt("logo", path.join(process.env.HOME, ".purplelink/chess-host/brand/logo-800.png")), path.join(stage, "brand-logo.png"));

const kingSq = (g, color) => { for (const row of g.board()) for (const c of row) if (c && c.type === "k" && c.color === color) return c.square; return null; };
function play(it) {
  const g = it.fen ? new Chess(it.fen) : new Chess(); let last = [];
  if (!it.fen) for (const s of it.line.split(/\s+/)) { const m = g.move(s); last = [m.from, m.to]; }
  const q = { fen: g.fen(), last, toMove: g.turn() };
  const parts = [], arrows = []; let a = [];
  it.answer.split(/\s+/).forEach((s, i) => {
    const n = g.moveNumber(), w = g.turn() === "w", m = g.move(s);
    parts.push(w ? `${n}.${m.san}` : i === 0 ? `${n}...${m.san}` : m.san);
    if (m.color === q.toMove) arrows.push([m.from, m.to]);
    a = [m.from, m.to];
  });
  return { q, a: { fen: g.fen(), last: a, arrows: arrows.slice(-2), marks: g.isCheckmate() ? [kingSq(g, g.turn())] : [], moves: parts.join(" ") } };
}

const played = spec.items.map(play), total = 2 + 2 * spec.items.length, slides = [];
const first = played[0];
slides.push({ kind: "title", title: spec.title, sub: `${spec.sub} Save it for your next game.`, fen: first.a.fen, marks: first.a.marks, last: first.a.last });
spec.items.forEach((it, i) => {
  const p = played[i], flip = p.q.toMove === "b", tag = it.opening || it.name.replace(/ mate$/, "");
  slides.push({ kind: "q", title: `${i + 1}. ${it.name}`, tag: it.opening || "", fen: p.q.fen, last: p.q.last, flip, text: it.ask });
  slides.push({ kind: "a", title: `${i + 1}. ${it.name}`, tag: "Answer", fen: p.a.fen, last: p.a.last, arrows: p.a.arrows, marks: p.a.marks, flip, moves: p.a.moves, text: it.result });
});
slides.push({ kind: "end", title: "One puzzle a day", sub: "A new chess puzzle every day and an opening explained every Saturday, with Ines. Every move is checked with Stockfish.", cta: "YouTube: @LongDiagonalChess" });
slides.forEach((s, i) => Object.assign(s, { n: i + 1, total }));

fs.mkdirSync(outDir, { recursive: true });
const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "chesshost-live2d", "index.jsx"), publicDir: pub });
for (const s of slides) {
  const inputProps = { slide: s }, comp = await selectComposition({ serveUrl, id: "L2dSlide", inputProps });
  const out = path.join(outDir, `${set}-${String(s.n).padStart(2, "0")}.png`);
  await renderStill({ composition: comp, serveUrl, output: out, inputProps, frame: 0, logLevel: "error" });
  console.log(out);
}
fs.writeFileSync(path.join(outDir, `${set}-slides.json`), JSON.stringify(slides, null, 1));
