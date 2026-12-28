import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../site/tools/pdf-redaction-checker/pdf-redaction-core.js", import.meta.url), "utf8");
const mod = { exports: {} };
new Function("module", "exports", src)(mod, mod.exports);
const core = mod.exports;

function canvas(w, h, fn) {
  const d = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const v = fn(x, y), i = (y * w + x) * 4;
    d[i] = d[i + 1] = d[i + 2] = v; d[i + 3] = 255;
  }
  return d;
}
const rect = { x0: 2, y0: 2, x1: 18, y1: 10 };

test("a solid dark area is covered", () => {
  const d = canvas(20, 12, () => 0);
  assert.equal(core.isCovered(core.regionStats(d, 20, 12, rect)), true);
});

test("black text on white is not covered", () => {
  const d = canvas(20, 12, (x) => (x % 3 === 0 ? 0 : 255));
  assert.equal(core.isCovered(core.regionStats(d, 20, 12, rect)), false);
});

test("white text on a dark band is not covered", () => {
  const d = canvas(20, 12, (x) => (x % 3 === 0 ? 255 : 0));
  assert.equal(core.isCovered(core.regionStats(d, 20, 12, rect)), false);
});

test("a blank page is not covered", () => {
  const d = canvas(20, 12, () => 255);
  assert.equal(core.isCovered(core.regionStats(d, 20, 12, rect)), false);
});

test("a rect outside the canvas does not throw or count as covered", () => {
  const d = canvas(20, 12, () => 0);
  assert.equal(core.isCovered(core.regionStats(d, 20, 12, { x0: 50, y0: 50, x1: 60, y1: 60 })), false);
});

test("splitWords returns offsets", () => {
  assert.deepEqual(core.splitWords(" ab  cde"), [{ text: "ab", start: 1, end: 3 }, { text: "cde", start: 5, end: 8 }]);
});

test("maskSnippet keeps the start and hides the middle and end", () => {
  const m = core.maskSnippet("Account number 4417 1234 5678 9010");
  assert.ok(m.startsWith("Account number"));
  assert.ok(!m.includes("4417"));
  assert.ok(!core.maskSnippet("secretpassword").includes("secretpassword"));
  assert.equal(core.maskSnippet(""), "");
});

test("groupPlaces joins neighbouring hidden words on a line", () => {
  const w = (text, hidden, y) => ({ text, hidden, y, size: 12 });
  const places = core.groupPlaces([w("a", true, 100), w("b", true, 100), w("c", false, 100), w("d", true, 100), w("e", true, 130)]);
  assert.equal(places.length, 3);
  assert.equal(places[0].words, 2);
  assert.equal(places[1].words, 1);
});

test("classifyPage tells scans from text", () => {
  assert.equal(core.classifyPage({ images: true, textItems: 0, invisibleText: false }), "scan-no-text");
  assert.equal(core.classifyPage({ images: true, textItems: 5, invisibleText: true }), "scan-ocr");
  assert.equal(core.classifyPage({ images: true, textItems: 5, invisibleText: false }), "text");
  assert.equal(core.classifyPage({ images: false, textItems: 0, invisibleText: false }), "empty");
});

// Any-colour covers (2026-12-09): a white, grey or yellow box, or text in the page colour, leaves no ink.
function rgbCanvas(w, h, fn) {
  const d = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const [r, g, b] = fn(x, y), i = (y * w + x) * 4;
    d[i] = r; d[i + 1] = g; d[i + 2] = b; d[i + 3] = 255;
  }
  return d;
}

test("a flat area of any colour has no ink, so a word there is unseen", () => {
  for (const c of [[255, 255, 255], [128, 128, 128], [255, 217, 0]]) {
    const d = rgbCanvas(20, 12, () => c);
    assert.equal(core.isUnseen(core.inkStats(d, 20, 12, rect), "SECRET"), true, String(c));
  }
});

test("visible text of any colour has ink, light grey and yellow included", () => {
  for (const ink of [[0, 0, 0], [153, 153, 153], [255, 217, 0], [0, 80, 200]]) {
    const d = rgbCanvas(20, 12, (x) => (x % 4 === 0 ? ink : [255, 255, 255]));
    assert.equal(core.isUnseen(core.inkStats(d, 20, 12, rect), "SECRET"), false, String(ink));
  }
});

test("short tokens and tiny areas are never reported as unseen", () => {
  const d = rgbCanvas(20, 12, () => [255, 255, 255]);
  assert.equal(core.isUnseen(core.inkStats(d, 20, 12, rect), "a."), false);
  assert.equal(core.isUnseen(core.inkStats(d, 20, 12, { x0: 2, y0: 2, x1: 5, y1: 4 }), "SECRET"), false);
});

test("a page where most words show no ink is not trusted", () => {
  assert.equal(core.pageUnverified(40, 30), true);
  assert.equal(core.pageUnverified(40, 3), false);
  assert.equal(core.pageUnverified(4, 4), false);
});

// Cropped-off, off-page and tiny text (2026-12-09 audit). pdf.js 6 leaves text outside the page's visible area out of
// getTextContent, so a page cropped to hide a paragraph came back "No hidden text found" while the paragraph could
// still be copied. The checker now compares the text the page draws (operator list) with the visible text.
test("drawn text missing from the visible text is outside the page", () => {
  const runs = ["Visible paragraph line", "Confidential settlement amount 4500000", "ok", "ﬁnal ﬁgure"];
  const visible = ["Visible para", "graph line 1", "final figure"];
  assert.deepEqual(core.outsideRuns(runs, visible), ["Confidential settlement amount 4500000"]);
  assert.deepEqual(core.outsideRuns(["Visible paragraph line"], ["Visible", " paragraph\nline"]), []);
  assert.deepEqual(core.outsideRuns(["  Hidden   account\npassword "], []), ["Hidden account password"]);
});

test("a word box mostly past the canvas edge is off the page", () => {
  assert.equal(core.isOffPage({ x0: 700, y0: 10, x1: 760, y1: 20 }, 612, 792), true);
  assert.equal(core.isOffPage({ x0: 600, y0: 10, x1: 630, y1: 20 }, 612, 792), true);
  assert.equal(core.isOffPage({ x0: 590, y0: 10, x1: 620, y1: 20 }, 612, 792), false);
  assert.equal(core.isOffPage({ x0: 10, y0: 10, x1: 10, y1: 20 }, 612, 792), false);
});

test("text under 2 points with three letters or digits is too small to read", () => {
  assert.equal(core.isTiny(0.5, "diagnosis"), true);
  assert.equal(core.isTiny(1.9, "123"), true);
  assert.equal(core.isTiny(6, "footnote"), false);
  assert.equal(core.isTiny(0.5, "a."), false);
});

test("places shorter than 6 letters and digits are not reported (journal markers such as 10B)", () => {
  assert.equal(core.longEnough("10B"), false);
  assert.equal(core.longEnough("123-45-6789"), true);
  assert.equal(core.longEnough("Jane Doe"), true);
});
