// The 3D chess board: self-hosted three.js, loaded only on request, and the 2D grid kept for keyboard and screen readers.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";

const site = new URL("../../site/", import.meta.url);
const read = (p) => readFileSync(new URL(p, site), "utf8");

test("three.js is vendored with its licence and source note, and needs no eval", () => {
  const js = read("assets/vendor/three/three-board-0.187.0.min.js");
  assert.ok(js.length > 100000);
  assert.ok(!/\beval\(|new Function\(/.test(js), "the bundle must run under a CSP without 'unsafe-eval'");
  assert.match(read("assets/vendor/three/LICENSE.txt"), /MIT License/);
  assert.match(read("assets/vendor/three/SOURCE.md"), /0\.187\.0/);
});

test("the 3D view loads only self-hosted files", () => {
  const b3 = read("games/chess/board3d.js");
  assert.match(b3, /"\/assets\/vendor\/three\/three-board-0\.187\.0\.min\.js"/);
  assert.ok(existsSync(new URL("assets/vendor/three/three-board-0.187.0.min.js", site)));
  assert.ok(!/https?:\/\//.test(b3.replace(/\/\*[\s\S]*?\*\//g, "")), "no external origins in board3d.js");
  const board = read("games/chess/board.js");
  assert.match(board, /"\/games\/chess\/board3d\.js"/);
});

test("every chess page offers the view setting", () => {
  for (const page of ["games/chess/index.html", "games/chess/analysis/index.html", "games/chess-puzzles/index.html"]) {
    assert.match(read(page), /<select data-pref="view"><\/select>/, page);
    // board.js takes the file name from this element, so the build's ?v= stamp reaches a file cached for a year
    assert.match(read(page), /<(link rel="prefetch"|a hidden) (data-board3d )?href="\/games\/chess\/board3d\.js(\?v=[^"]*)?"( as="script")?( data-board3d)?>/, page);
    assert.match(read(page), /data-board3d/, page);
  }
  // Chess Puzzles is played in 2D by nearly everyone, so it carries the stamped URL without prefetching it
  // (games review 2026-12-21).
  assert.ok(!/rel="prefetch"[^>]*board3d/.test(read("games/chess-puzzles/index.html")));
});

test("the 2D grid stays focusable under the 3D canvas", () => {
  const css = read("games/chess/chess.css");
  const rule = css.match(/\.cb-wrap\[data-3d\] \.cb-board \{([^}]*)\}/);
  assert.ok(rule, "a rule hides the grid in 3D");
  assert.match(rule[1], /opacity:\s*0/);
  assert.ok(!/display:\s*none|visibility:\s*hidden/.test(rule[1]), "display or visibility would drop it from the tab order");
  assert.match(read("games/chess/board3d.js"), /setAttribute\("aria-hidden", "true"\)/);
});

test("a stored view other than 3d falls back to the flat board", () => {
  const board = read("games/chess/board.js");
  assert.match(board, /if \(out\.view !== "3d"\) out\.view = "2d";/);
});
