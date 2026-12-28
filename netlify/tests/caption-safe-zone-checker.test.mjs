// Caption Safe-Zone Checker (site/tools/caption-safe-zone-checker/): the zone table, the overlap maths, the warning
// logic, the edge-density estimate and the page around them. The page itself was also run in a browser (2026-12-09).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const read = (p) => readFileSync(join(SITE, p), "utf8");
const DIR = "tools/caption-safe-zone-checker/";
const html = read(DIR + "index.html");
const Z = (() => {
  const mod = { exports: {} };
  new Function("module", "exports", read(DIR + "safe-zone-core.js")).call(mod.exports, mod, mod.exports);
  return mod.exports;
})();
const close = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} vs ${b}`);

test("zone table: three platforms, every share between 0 and 0.5, conservative against the sources", () => {
  assert.deepEqual(Z.ORDER, ["tiktok", "reels", "shorts"]);
  for (const id of Z.ORDER) {
    const z = Z.ZONES[id];
    for (const k of ["top", "bottom", "left", "right"]) assert.ok(z[k] >= 0 && z[k] <= 0.5, `${id}.${k}`);
    assert.ok(z.top + z.bottom < 0.6, id);
  }
  // 1080 x 1920 pixel figures from the published guide, as shares: the table must be at least this large.
  assert.ok(Z.ZONES.tiktok.bottom >= 320 / 1920 && Z.ZONES.tiktok.right >= 120 / 1080 && Z.ZONES.tiktok.top >= 108 / 1920);
  assert.ok(Z.ZONES.reels.bottom >= 310 / 1920 && Z.ZONES.reels.top >= 210 / 1920 && Z.ZONES.reels.right >= 84 / 1080);
  assert.ok(Z.ZONES.shorts.bottom >= 300 / 1920 && Z.ZONES.shorts.top >= 120 / 1920 && Z.ZONES.shorts.right >= 96 / 1080);
  // Meta's Reels ad margins: 14% top, 35% bottom, 6% sides.
  assert.ok(Z.ZONES.reels.top >= 0.14 && Z.ZONES.reels.bottom >= 0.35 && Z.ZONES.reels.left >= 0.06);
});

test("the numbers table on the page matches the data table", () => {
  for (const id of Z.ORDER) {
    const row = html.match(new RegExp(`<tr data-platform="${id}">(.*?)</tr>`, "s"));
    assert.ok(row, id);
    const cells = [...row[1].matchAll(/<td>(\d+)%<\/td>/g)].map((m) => Number(m[1]));
    const z = Z.ZONES[id];
    assert.deepEqual(cells, [z.top, z.bottom, z.right, z.left].map((v) => Math.round(v * 100)), id);
  }
});

test("rects: top and bottom span the width, the right column sits between them, empty zones are dropped", () => {
  const r = Z.rects("tiktok");
  assert.deepEqual(r.map((x) => x.zone), ["top", "bottom", "right", "left"]);
  const bottom = r.find((x) => x.zone === "bottom");
  close(bottom.y + bottom.h, 1); close(bottom.w, 1);
  const right = r.find((x) => x.zone === "right");
  close(right.y, Z.ZONES.tiktok.top); close(right.y + right.h, bottom.y); close(right.x + right.w, 1);
  assert.deepEqual(Z.rects("shorts").map((x) => x.zone), ["top", "bottom", "right"]);
  assert.deepEqual(Z.rects("nope"), []);
});

test("overlapFraction: share of the box inside the rectangle", () => {
  const rect = { x: 0, y: 0.8, w: 1, h: 0.2 };
  close(Z.overlapFraction({ x: 0.2, y: 0.8, w: 0.2, h: 0.1 }, rect), 1);
  close(Z.overlapFraction({ x: 0.2, y: 0.75, w: 0.2, h: 0.1 }, rect), 0.5);
  close(Z.overlapFraction({ x: 0.2, y: 0.1, w: 0.2, h: 0.1 }, rect), 0);
  close(Z.overlapFraction({ x: 0.2, y: 0.9, w: 0, h: 0.1 }, rect), 0);
  close(Z.overlapFraction({ x: 0.2, y: 0.7, w: 0.2, h: 0.1 }, rect), 0);   // touching edge only
});

test("normBox clamps to the frame and rejects empty boxes", () => {
  const b = Z.normBox({ x: -10, y: 50, width: 120, height: 100 }, 100, 200);
  close(b.x, 0); close(b.y, 0.25); close(b.w, 1 - 0); close(b.h, 0.5);
  assert.equal(Z.normBox({ x: 10, y: 10, width: 0, height: 5 }, 100, 100), null);
  assert.equal(Z.normBox(null, 100, 100), null);
  assert.equal(Z.normBox({ x: 1, y: 1, width: 5, height: 5 }, 0, 100), null);
});

test("assess: a face under the bottom zone warns, a face in the middle does not, a check not run says nothing", () => {
  const low = { x: 0.3, y: 0.85, w: 0.2, h: 0.1 };
  const mid = { x: 0.3, y: 0.4, w: 0.2, h: 0.2 };
  const f = Z.assess({ faces: [low, mid], texts: null, marked: null }, "tiktok");
  assert.equal(f.length, 1);
  assert.equal(f[0].kind, "face"); assert.equal(f[0].zone, "bottom");
  assert.equal(f[0].count, 1); assert.equal(f[0].total, 2); assert.equal(f[0].severity, "mostly");
  assert.deepEqual(Z.assess({ faces: [mid], texts: [mid], marked: mid }, "tiktok"), []);
  assert.deepEqual(Z.assess({ faces: null, texts: null, marked: null }, "reels"), []);
  // The same low face is clear of Shorts' smaller bottom zone only when it sits above it.
  const above = { x: 0.3, y: 0.7, w: 0.2, h: 0.08 };
  assert.deepEqual(Z.assess({ faces: [above], texts: null, marked: null }, "tiktok"), []);
  assert.equal(Z.assess({ faces: [above], texts: null, marked: null }, "reels").length, 1);   // Reels' bottom zone starts at 65%
});

test("assess: marked caption box, severity bands, right-hand buttons", () => {
  const part = { x: 0.1, y: 0.72, w: 0.5, h: 0.2 };   // 60% of its height under TikTok's bottom zone (from 80%)
  const f = Z.assess({ faces: null, texts: null, marked: part }, "tiktok").find((x) => x.zone === "bottom");
  assert.equal(f.kind, "marked"); assert.equal(f.severity, "mostly");
  const edge = { x: 0.1, y: 0.7, w: 0.5, h: 0.105 };
  const e = Z.assess({ faces: null, texts: null, marked: edge }, "tiktok").find((x) => x.zone === "bottom");
  assert.equal(e.severity, "edge");
  const nearRight = { x: 0.85, y: 0.4, w: 0.1, h: 0.1 };
  const r = Z.assess({ faces: null, texts: [nearRight], marked: null }, "tiktok");
  assert.ok(r.some((x) => x.kind === "text" && x.zone === "right"));
});

test("sentence reads as plain text, with the count and the zone", () => {
  assert.equal(Z.sentence({ kind: "face", label: "button column", count: 1, severity: "partly" }), "1 face is partly under the button column.");
  assert.equal(Z.sentence({ kind: "text", label: "top bar", count: 3, severity: "mostly" }), "3 text blocks are mostly under the top bar.");
  assert.equal(Z.sentence({ kind: "marked", label: "bottom caption and channel area", count: 1, severity: "partly" }), "Your marked caption area is partly under the bottom caption and channel area.");
});

test("edge density: text-like stripes under the bottom zone are busy, a flat frame is not", () => {
  const w = 108, h = 192;
  const flat = new Uint8Array(w * h).fill(120);
  let rep = Z.densityReport(flat, w, h, Z.ORDER);
  assert.equal(rep.average, 0);
  for (const id of Z.ORDER) rep.platforms[id].forEach((d) => assert.equal(d.busy, false));
  // Vertical black and white stripes, 2 px wide, only in the bottom 20% of the frame.
  const striped = new Uint8Array(w * h).fill(120);
  for (let y = Math.floor(h * 0.8); y < h - 1; y++) for (let x = 0; x < w; x++) striped[y * w + x] = (Math.floor(x / 2) % 2) ? 0 : 255;
  rep = Z.densityReport(striped, w, h, Z.ORDER);
  const tt = rep.platforms.tiktok.find((d) => d.zone === "bottom");
  assert.ok(tt.busy, JSON.stringify(tt));
  assert.ok(tt.density > rep.average * 1.5);
  assert.equal(rep.platforms.tiktok.find((d) => d.zone === "top").busy, false);
  // The same stripes over the whole frame are not "busier than the frame".
  const all = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) all[y * w + x] = (Math.floor(x / 2) % 2) ? 0 : 255;
  rep = Z.densityReport(all, w, h, Z.ORDER);
  rep.platforms.reels.forEach((d) => assert.equal(d.busy, false));
});

test("isVertical and analysisSize", () => {
  assert.equal(Z.isVertical(1080, 1920), true);
  assert.equal(Z.isVertical(1920, 1080), false);
  assert.equal(Z.isVertical(1080, 1080), false);
  assert.deepEqual(Z.analysisSize(1080, 1920, 960), { w: 540, h: 960 });
  assert.deepEqual(Z.analysisSize(300, 400, 960), { w: 300, h: 400 });
});

test("page: registered, no inline styles or emojis, says what it does not check, CSP allows the video blob", () => {
  assert.ok(!/ style="/.test(html), "inline style");
  assert.ok(!/[\u{1F300}-\u{1FAFF}☀-➿]/u.test(html), "emoji");
  assert.ok(!/<script(?![^>]*\bsrc=)(?![^>]*ld\+json)[^>]*>/.test(html), "inline script");
  assert.ok(html.includes('id="sz-results"') && html.includes('aria-live="polite"'));
  assert.ok(html.includes("never uploaded"));
  assert.ok(html.includes("Last checked December 9, 2026"));
  const tc = readFileSync(join(SITE, "..", "netlify", "lib", "tool-counts.mjs"), "utf8");
  assert.ok(tc.includes('"caption-safe-zone-checker"'));
  const toml = readFileSync(join(SITE, "..", "netlify.toml"), "utf8");
  assert.ok(/media-src 'self' blob:/.test(toml));
  assert.ok(read("sitemap.xml").includes("/tools/caption-safe-zone-checker/"));
  assert.ok(read("llms.txt").includes("/tools/caption-safe-zone-checker/"));
  assert.ok(read("buddy-chat/links.json").includes("/tools/caption-safe-zone-checker/"));
  const js = read(DIR + "safe-zone.js");
  assert.ok(js.includes("FaceDetector") && js.includes("TextDetector"));
  assert.ok(!/fetch\(|XMLHttpRequest|sendBeacon/.test(js), "the page script makes no network request of its own");
});
