// The play page and analysis board: the opening book is legal chess, the engine ships with its GPL notice and
// source pointers, and the old /games/daily-chess links land on the play page.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { Chess } from "../../site/assets/vendor/chessjs/chess-1.4.0.js";

const SITE = new URL("../../site/", import.meta.url);
const read = (p) => readFileSync(new URL(p, SITE), "utf8");
const epd = (fen) => fen.split(" ").slice(0, 4).join(" ");

test("every book move is legal and leads to the position it names", () => {
  const book = JSON.parse(read("games/chess/data/openings.json"));
  const start = new Chess();
  assert.equal(book.p[0], epd(start.fen()), "position 0 is the start position");
  // walk the book from the start; each position is reached at least once
  const seen = new Set([0]), queue = [[0, start.fen()]];
  while (queue.length) {
    const [id, fen] = queue.shift();
    for (const [san, child] of book.c[id] || []) {
      const g = new Chess(fen), m = g.move(san);
      assert.ok(m, `${san} is legal in ${fen}`);
      assert.equal(epd(g.fen()), book.p[child], `${san} from ${id} reaches ${child}`);
      if (!seen.has(child)) { seen.add(child); queue.push([child, g.fen()]); }
    }
  }
  assert.equal(seen.size, book.p.length, "every position is reachable from the start");
  const names = Object.values(book.n);
  assert.ok(names.length > 3000, `${names.length} named lines`);
  assert.ok(names.every(([eco, name]) => /^[A-E]\d\d$/.test(eco) && name.length > 2));
});

test("Stockfish is self-hosted with its licence and source pointers", () => {
  const dir = "assets/vendor/stockfish/";
  for (const f of ["stockfish-19-lite-single.js", "stockfish-19-lite-single.wasm", "COPYING.txt", "SOURCE.md"]) {
    assert.ok(existsSync(new URL(dir + f, SITE)), f);
  }
  assert.match(read(dir + "COPYING.txt"), /GNU GENERAL PUBLIC LICENSE\s+Version 3/);
  const src = read(dir + "SOURCE.md");
  assert.match(src, /github\.com\/nmrugg\/stockfish\.js/);
  assert.match(src, /github\.com\/official-stockfish\/Stockfish/);
  assert.match(read("games/chess/engine.js"), /"\/assets\/vendor\/stockfish\/stockfish-19-lite-single\.js"/);
  for (const page of ["games/chess/index.html", "games/chess/analysis/index.html"]) {
    const html = read(page);
    assert.match(html, /\/assets\/vendor\/stockfish\/SOURCE\.md/, `${page} credits the engine`);
    // the only outside script is the site-wide Cloudflare analytics beacon in the shared footer (already in the CSP)
    const outside = [...html.matchAll(/<script[^>]+src="(https?:[^"]+)"/g)].map((m) => new URL(m[1]).host);
    assert.deepEqual(outside.filter((h) => h !== "static.cloudflareinsights.com"), [], `${page} adds no new script origin`);
    assert.doesNotMatch(html, /\sstyle="/, `${page} has no inline styles`);
  }
});

test("the old daily-chess links go to the play page", () => {
  const toml = readFileSync(new URL("../../netlify.toml", import.meta.url), "utf8");
  // read each [[redirects]] block as plain text: from -> to
  const to = {};
  for (const block of toml.split("[[redirects]]").slice(1)) {
    const from = block.match(/from = "([^"]+)"/)?.[1], dest = block.match(/to = "([^"]+)"/)?.[1];
    if (from && !(from in to)) to[from] = dest;
  }
  for (const from of ["/games/daily-chess", "/games/daily-chess/*"]) assert.equal(to[from], "/games/chess/", from);
});
