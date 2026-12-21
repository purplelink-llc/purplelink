// Every piece set the board offers has all twelve pieces, a licence on record, and a rule in pieces.css.
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

const site = new URL("../../site/games/chess/", import.meta.url);
const board = readFileSync(new URL("board.js", site), "utf8");
const sets = [...board.match(/var SETS = \[(.*?)\];/)[1].matchAll(/\["([a-z-]+)"/g)].map((m) => m[1]);
const css = readFileSync(new URL("pieces.css", site), "utf8");
const notice = readFileSync(new URL("pieces/NOTICE.md", site), "utf8");

test("the board offers the six sets", () => assert.deepEqual(sets, ["purplelink", "purplelink-duo", "cburnett", "chessnut", "fantasy", "bold"]));

for (const s of sets) {
  test(`piece set ${s}: twelve SVGs, a CSS rule each, and a licence line`, () => {
    for (const c of "wb") for (const p of "KQRBNP") {
      const file = new URL(`pieces/${s}/${c}${p}.svg`, site);
      assert.ok(existsSync(file), `${s}/${c}${p}.svg`);
      assert.match(readFileSync(file, "utf8").slice(0, 400), /<svg/);
      assert.ok(css.includes(`[data-set="${s}"] .cb-piece[data-p="${c}${p}"]`), `css rule for ${s} ${c}${p}`);
    }
    assert.ok(notice.includes("`" + s + "/`"), `NOTICE.md lists ${s}`);
  });
}
