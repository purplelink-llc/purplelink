// Camera-Ready PDF Checker geometry: the box a text run takes on the page. The page itself runs pdf.js in the browser,
// which does not load in Node, so the test takes the marked geometry block out of the script and runs it alone.
// Transforms below are what pdf.js 6.4 reported (in page coordinates, y down) for reportlab test PDFs on 2026-12-09.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const src = readFileSync(join(HERE, "../../site/tools/camera-ready-checker/camera-ready-checker.js"), "utf8");
const block = src.slice(src.indexOf("// ---------- geometry"), src.indexOf("// ---------- end geometry"));
const textBox = new Function(block + "\nreturn textBox;")();
const near = (a, b) => Math.abs(a - b) < 0.01;

test("the geometry block is found in the script", () => {
  assert.ok(block.length > 200 && /function textBox/.test(block));
});

test("a horizontal run keeps the old box: baseline, 0.78 above, 0.22 below", () => {
  const b = textBox([12, 0, 0, -12, 72, 84], 542);
  assert.equal(b.rotated, false);
  assert.ok(near(b.left, 72) && near(b.right, 614));
  assert.ok(near(b.top, 84 - 12 * 0.78) && near(b.bottom, 84 + 12 * 0.22));
  assert.ok(near(b.size, 12) && b.base === 84);
});

test("a sideways table line is tall, not wide", () => {
  // rotating's sidewaystable: a 636 pt line read bottom to top from (120, 720) on a portrait Letter page.
  const b = textBox([0, -12, -12, 0, 120, 720], 636);
  assert.equal(b.rotated, true);
  assert.ok(near(b.top, 84) && near(b.bottom, 720));
  assert.ok(b.left > 110 && b.right < 123, `x ${b.left}..${b.right}`);
});

test("text turned the other way and upside down is boxed too", () => {
  const down = textBox([0, 12, 12, 0, 500, 100], 300); // read top to bottom
  assert.ok(near(down.top, 100) && near(down.bottom, 400) && down.rotated);
  const flip = textBox([-12, 0, 0, 12, 400, 300], 200); // upside down
  assert.ok(near(flip.left, 200) && near(flip.right, 400) && !flip.rotated);
});

test("the reader uses the shared box, not the old start-point branch", () => {
  assert.match(src, /const box = textBox\(pdfjs\.Util\.transform\(vp\.transform, it\.transform\), it\.width \* vp\.scale\)/);
  assert.doesNotMatch(src, /Math\.sign\(tx\[1\]\)/);
});
