// Chess accessibility: the spoken position, blindfold practice and the high-visibility piece set.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import vm from "node:vm";

const site = new URL("../../site/", import.meta.url);
const read = (p) => readFileSync(new URL(p, site), "utf8");
const PAGES = ["games/chess/index.html", "games/chess/analysis/index.html", "games/chess-puzzles/index.html"];

// board.js in a sandbox with just enough of a browser to define window.PLChessBoard
function loadBoard() {
  const store = {};
  const ctx = { window: {}, localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } },
    document: { querySelectorAll: () => [], querySelector: () => null } };
  ctx.window = ctx;
  vm.runInNewContext(read("games/chess/board.js"), ctx);
  return ctx.PLChessBoard;
}

// a chess.js-style board() from a FEN placement
function boardOf(placement) {
  return placement.split("/").map((row) => {
    const out = [];
    for (const ch of row) {
      if (/\d/.test(ch)) for (let i = 0; i < +ch; i++) out.push(null);
      else out.push({ type: ch.toLowerCase(), color: ch === ch.toUpperCase() ? "w" : "b" });
    }
    return out;
  });
}

test("describe reads each side's pieces by square, in order of value, with the move and a check", () => {
  const CB = loadBoard();
  const el = { _cbState: { board: boardOf("4k3/8/8/8/8/8/PP6/R3K2R"), mover: "w", check: null } };
  assert.equal(CB.describe(el), "White to move. White: king e1; rooks a1 and h1; pawns a2 and b2. Black: king e8.");
  el._cbState = { board: boardOf("4k3/4Q3/8/8/8/8/8/4K3"), mover: "b", check: "e8" };
  assert.equal(CB.describe(el), "Black to move. White: king e1; queen e7. Black: king e8. The king on e8 is in check.");
  // the side to move comes from turn, even while the player may not move (the bot thinking, a replay)
  el._cbState = { board: boardOf("4k3/8/8/8/8/8/8/4K3"), mover: null, turn: "b" };
  assert.match(CB.describe(el), /^Black to move\./);
  el._cbState = { board: boardOf("8/8/8/8/8/8/PPP5/4K3"), mover: null };
  assert.match(CB.describe(el), /^White: king e1; pawns a2, b2 and c2\. Black: no pieces\.$/);
});

test("the high-visibility set exists for both sides and is offered", () => {
  for (const c of "wb") for (const p of "KQRBNP") assert.ok(existsSync(new URL(`games/chess/pieces/bold/${c}${p}.svg`, site)), c + p);
  assert.match(read("games/chess/pieces.css"), /\[data-set="bold"\] \.cb-piece\[data-p="wK"\]/);
  assert.ok(loadBoard().SETS.some((s) => s[0] === "bold"));
  // white pieces outlined in black, black pieces in white
  assert.match(read("games/chess/pieces/bold/wK.svg"), /stroke="#000000"/);
  assert.match(read("games/chess/pieces/bold/bK.svg"), /stroke="#ffffff"/);
});

test("every chess page has the blindfold setting and the describe button", () => {
  for (const page of PAGES) {
    const html = read(page);
    assert.match(html, /<input type="checkbox" data-pref="blind">/, page);
    assert.match(html, /<button type="button" class="gbtn gbtn--ghost" data-describe>Describe the position<\/button>/, page);
    assert.match(html, /D reads out where every piece stands/, page);
    assert.match(html, /<p class="ch-set-note cb-describe-out" data-describe-out hidden><\/p>/, page);
  }
});

test("blindfold hides only the piece images, so square labels still read", () => {
  const css = read("games/chess/chess.css");
  assert.match(css, /\.cb-board\[data-blind\] \.cb-piece \{ visibility: hidden; \}/);
  assert.ok(!/\[data-blind\][^{]*\.cb-sq[^{]*\{[^}]*(display: none|visibility: hidden)/.test(css));
  assert.match(read("games/chess/board3d.js"), /pieces\.visible = !np\.blind/);
  assert.match(read("games/chess/board3d.js"), /prefs\.blind \? \[\] : ray\.intersectObjects/);
});
