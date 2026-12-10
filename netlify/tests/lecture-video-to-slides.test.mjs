// Lecture Video to Slides (site/tools/lecture-video-to-slides/): the frame difference, the slide-change rule, the
// ignored region and crop, time parsing and the PDF writer. The page itself was also run in a browser on a generated
// lecture video (2026-12-09); video decoding does not run in Node.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import vm from "node:vm";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const SITE = join(ROOT, "site");
const read = (p) => readFileSync(join(SITE, p), "utf8");
const DIR = "tools/lecture-video-to-slides/";
const load = (p) => {
  const mod = { exports: {} };
  new Function("module", "exports", read(p)).call(mod.exports, mod, mod.exports);
  return mod.exports;
};
const L = load(DIR + "lecture-slides-core.js");
const html = read(DIR + "index.html");

const W = 64, H = 36;
// A grey frame: a flat background level plus an optional filled block (x, y, w, h in pixels) at another level.
function frame(bg, block, level = 255) {
  const g = new Uint8Array(W * H).fill(bg);
  if (block) {
    const [bx, by, bw, bh] = block;
    for (let y = by; y < by + bh; y++) for (let x = bx; x < bx + bw; x++) g[y * W + x] = level;
  }
  return g;
}
// Run a list of [seconds, frame] through a detector and return the seconds that were kept.
function run(samples, opts) {
  const d = new L.Detector(opts);
  const kept = [];
  for (const [t, g] of samples) if (d.push(t, g)) kept.push(t);
  if (d.finish()) kept.push(samples[samples.length - 1][0]);
  return kept;
}

test("diffFraction: identical frames, noise and a real change", () => {
  const a = frame(100);
  assert.equal(L.diffFraction(a, a), 0);
  assert.equal(L.diffFraction(a, frame(110)), 0, "a shift under the noise floor is not a change");
  const half = L.diffFraction(a, frame(100, [0, 0, W / 2, H], 200));
  assert.ok(Math.abs(half - 0.5) < 1e-9);
  assert.throws(() => L.diffFraction(new Uint8Array(4), new Uint8Array(5)));
});

test("diffFraction: a skipped region counts in neither the top nor the bottom", () => {
  const a = frame(100), b = frame(100, [W - 16, H - 9, 16, 9], 250); // 1/16 of the frame moved
  assert.ok(Math.abs(L.diffFraction(a, b) - 1 / 16) < 1e-9);
  const skip = L.makeSkip(W, H, { x: 0.75, y: 0.75, w: 0.25, h: 0.25 });
  assert.equal(L.diffFraction(a, b, skip), 0);
  // The same moved block seen when the skip covers a different corner still counts, over the smaller base.
  const other = L.makeSkip(W, H, { x: 0, y: 0, w: 0.25, h: 0.25 });
  assert.ok(Math.abs(L.diffFraction(a, b, other) - (1 / 16) / (15 / 16)) < 1e-9);
  assert.equal(L.diffFraction(a, b, new Uint8Array(W * H).fill(1)), 0, "everything skipped is no change");
});

test("normRect and makeSkip: clamp, and ignore empty rectangles", () => {
  assert.equal(L.normRect(null), null);
  assert.equal(L.normRect({ x: 0.2, y: 0.2, w: 0, h: 0.3 }), null);
  assert.equal(L.normRect({ x: 0.2, y: 0.2, w: NaN, h: 0.3 }), null);
  const r = L.normRect({ x: 0.9, y: -1, w: 0.5, h: 2 });
  assert.deepEqual(r, { x: 0.9, y: 0, w: 1 - 0.9, h: 1 });
  assert.equal(L.makeSkip(W, H, null), null);
});

test("toGray: weights sum to white and black stays black", () => {
  const px = new Uint8ClampedArray([255, 255, 255, 255, 0, 0, 0, 255, 255, 0, 0, 255]);
  const g = L.toGray(px, 3, 1);
  assert.ok(g[0] >= 254 && g[1] === 0 && g[2] > 50 && g[2] < 100);
});

// Six slides of 5 seconds with a one-second fade between them, sampled every second, the shape of the test video.
function lecture(withWebcam, moving, big, dt = 1) {
  const samples = [];
  const levels = [40, 200, 90, 240, 20, 150];
  for (let i = 0; i < 30 / dt; i++) {
    const t = i * dt, slide = Math.floor(t / 5), into = t % 5;
    let bg = levels[slide];
    if (into === 0 && slide > 0) bg = Math.round((levels[slide - 1] + levels[slide]) / 2); // mid-fade sample
    const cam = withWebcam ? (big ? [W - 24, H - 14, 22, 12] : [W - 16, H - 9, 14, 8]) : null;
    const level = moving ? (t % 2 ? 255 : 0) : 255;
    samples.push([t, frame(bg, cam, level)]);
  }
  return samples;
}

test("Detector: six slides with fades give six slides, none taken mid-fade", () => {
  const kept = run(lecture(false), { threshold: 0.02, minGap: 3 });
  assert.equal(kept.length, 6);
  assert.deepEqual(kept.map((t) => Math.floor(t / 5)), [0, 1, 2, 3, 4, 5]);
  for (const t of kept) assert.notEqual(t % 5, 0, "the mid-fade sample must not be the one kept");
});

test("Detector: a moving webcam corner makes extra slides unless it is ignored", () => {
  const withCam = run(lecture(true, true, true, 0.5), { threshold: 0.02, minGap: 3 });
  assert.ok(withCam.length > 6, "unmasked, the moving box is read as change (" + withCam.length + ")");
  const skip = L.makeSkip(W, H, { x: 0.6, y: 0.55, w: 0.4, h: 0.45 });
  const masked = run(lecture(true, true, true, 0.5), { threshold: 0.02, minGap: 3, skip });
  assert.equal(masked.length, 6);
  assert.equal(run(lecture(true, true), { threshold: 0.02, minGap: 3, skip }).length, 6);
});

test("Detector: never returns nothing for a video that is always moving", () => {
  const samples = [];
  for (let t = 0; t < 12; t++) samples.push([t, frame(t % 2 ? 40 : 200)]);
  assert.ok(run(samples, { threshold: 0.02, minGap: 1 }).length >= 1);
});

test("Detector: min gap holds back a change, and the slide is taken once the gap has passed", () => {
  const s = [];
  for (let t = 0; t < 10; t++) s.push([t, t < 3 ? frame(40) : frame(200)]);
  const kept = run(s, { threshold: 0.02, minGap: 5 });
  assert.equal(kept.length, 2);
  assert.ok(kept[1] - kept[0] >= 5);
});

test("Detector: one sample, and a slide that appears in the last sample", () => {
  assert.deepEqual(run([[0, frame(50)]]), [0]);
  const s = [[0, frame(50)], [1, frame(50)], [2, frame(50)], [3, frame(220)]];
  assert.deepEqual(run(s, { minGap: 1 }), [1, 3]);
  assert.deepEqual(run([]), []);
});

test("Detector: a bullet appearing is a change at 1 percent and not at 5 percent", () => {
  const s = [];
  for (let t = 0; t < 8; t++) s.push([t, t < 4 ? frame(40) : frame(40, [4, 4, 20, 4], 230)]); // 80 of 2304 pixels, 3.5 percent
  assert.equal(run(s, { threshold: 0.01, minGap: 1 }).length, 2);
  assert.equal(run(s, { threshold: 0.05, minGap: 1 }).length, 1);
});

test("planSamples: the range, the interval and the cap", () => {
  const p = L.planSamples(10, 20, 2, 1000);
  assert.deepEqual(p.times, [10, 12, 14, 16, 18, 20]);
  assert.equal(p.capped, false);
  const c = L.planSamples(0, 3600, 1, 100);
  assert.equal(c.times.length, 100);
  assert.equal(c.capped, true);
  assert.equal(c.times[99], 3600);
  assert.ok(c.interval > 36);
  assert.deepEqual(L.planSamples(5, 5, 2, 10).times, [5]);
  assert.equal(L.planSamples(0, 10, 0, 100).interval, 0.25, "an interval under a quarter second is raised to it");
});

test("parseTime and fmtTime", () => {
  assert.equal(L.parseTime("90"), 90);
  assert.equal(L.parseTime("1:30"), 90);
  assert.equal(L.parseTime("1:02:03"), 3723);
  assert.equal(L.parseTime(" 0:05.5 "), 5.5);
  for (const bad of ["", "abc", "1:2:3:4", "-5", "1:", ":30", "1e3"]) assert.ok(Number.isNaN(L.parseTime(bad)), bad);
  assert.equal(L.fmtTime(65), "1:05");
  assert.equal(L.fmtTime(3723), "1:02:03");
  assert.equal(L.fmtTime(-3), "0:00");
});

test("largestClearRect: the bigger strip beside or above a corner box", () => {
  // Webcam bottom right, 30 percent wide and 20 percent tall: the strip above it is bigger than the strip left of it.
  assert.deepEqual(L.largestClearRect(1280, 720, { x: 0.7, y: 0.8, w: 0.3, h: 0.2 }), { x: 0, y: 0, w: 1280, h: 576 });
  // 20 percent wide and 30 percent tall: now the strip to the left wins.
  assert.deepEqual(L.largestClearRect(1280, 720, { x: 0.8, y: 0.7, w: 0.2, h: 0.3 }), { x: 0, y: 0, w: 1024, h: 720 });
  // A tall box on the right edge: the strip to its left is the biggest.
  assert.deepEqual(L.largestClearRect(1000, 500, { x: 0.8, y: 0, w: 0.2, h: 1 }), { x: 0, y: 0, w: 800, h: 500 });
  assert.deepEqual(L.largestClearRect(100, 50, null), { x: 0, y: 0, w: 100, h: 50 });
  // A box covering the whole frame leaves nothing, so the whole frame is returned rather than an empty crop.
  assert.deepEqual(L.largestClearRect(100, 50, { x: 0, y: 0, w: 1, h: 1 }), { x: 0, y: 0, w: 100, h: 50 });
});

const B64 = {
  rgb: "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAkAEADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDlbS1+07/n27cds1Y/sv8A6bf+O/8A16NJ/wCWv4f1rRrrzHMcTRxMoQlZK3Rdl5Ht5fl+GrYaM5xu3fq+78zO/sv/AKbf+O//AF6P7L/6bf8Ajv8A9etGiuL+1sZ/P+C/yO3+ycH/ACfi/wDMwJF2SMmc7SRmm1Jcf8fMv++f51HX2FJuUE32Pj6iUZtLuFFFFaEE1vcvb7tgU7sZzU39pTf3Y/yP+NU6K5amCw9WTnOKbZ1U8bXpxUISaSLn9pTf3Y/yP+NH9pTf3Y/yP+NU6Kj+zsL/ACIv+0cV/OxXYu7OerEk4pKKK7EklZHG227sKKKKYgooooAKKKKACiiigAooooA//9k=",
  gray: "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//wAALCAAoACgBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/AMXwl4W/4SX7X/pv2b7Ns/5Zb927d7jH3f1ro/8AhVv/AFGv/JX/AOzrF8VeDP8AhHdNjvP7Q+075hFs8nZjIY5zuP8AdrlKK9F+En/MW/7Y/wDs9ei1xfxU/wCRat/+vxf/AEB68porq/A3iay8O/bvtsVxJ9o8vb5Kqcbd2c5I/vCur/4WXon/AD66h/37T/4uuf8AGni/TvEGkRWlnDdJIk4kJlVQMBWHZjzyK4miiiiiiiiiiiv/2Q==",
};
const bytes = (s) => new Uint8Array(Buffer.from(s, "base64"));

test("jpegInfo reads size and components, and refuses other bytes", () => {
  assert.deepEqual(L.jpegInfo(bytes(B64.rgb)), { width: 64, height: 36, components: 3 });
  assert.deepEqual(L.jpegInfo(bytes(B64.gray)), { width: 40, height: 40, components: 1 });
  assert.equal(L.jpegInfo(new Uint8Array([1, 2, 3, 4, 5])), null);
  assert.equal(L.jpegInfo(null), null);
});

// Structural check that does not trust a lenient parser: every xref offset must land on "N 0 obj", and startxref on "xref".
function checkStructure(buf) {
  const text = Buffer.from(buf).toString("latin1");
  const sx = text.lastIndexOf("startxref");
  const xrefAt = Number(text.slice(sx + 9).trim().split(/\s+/)[0]);
  assert.equal(text.slice(xrefAt, xrefAt + 4), "xref");
  const lines = text.slice(xrefAt).split("\n");
  const [first, count] = lines[1].split(" ").map(Number);
  assert.equal(first, 0);
  for (let i = 1; i < count; i++) {
    const [off, gen, kind] = lines[2 + i].trim().split(" ");
    assert.equal(kind, "n");
    assert.equal(gen, "00000");
    assert.equal(text.slice(Number(off), Number(off) + String(i).length + 6), i + " 0 obj", "object " + i);
  }
  assert.ok(text.endsWith("%%EOF\n"));
  return text;
}

test("buildPdf: byte structure is exact and the JPEG bytes are passed through unchanged", () => {
  const a = bytes(B64.rgb), b = bytes(B64.gray);
  const parts = L.buildPdf([{ jpeg: a }, { jpeg: b }, { jpeg: a }], { title: "Week 3 (intro)" });
  const buf = L.concat(parts);
  const text = checkStructure(buf);
  assert.ok(text.startsWith("%PDF-1.4"));
  assert.equal((text.match(/\/Type \/Page /g) || []).length, 3);
  assert.ok(text.includes("/Count 3"));
  assert.ok(text.includes("/Title (Week 3 \\(intro\\))"));
  assert.ok(text.includes("/DeviceGray") && text.includes("/DeviceRGB"));
  assert.ok(Buffer.from(buf).includes(Buffer.from(a)), "the first JPEG is embedded byte for byte");
});

test("buildPdf: page size follows the frame, scaled to at most 960 points", () => {
  // 64 by 36 is under the cap, so the page is 64 by 36 points.
  const text = Buffer.from(L.concat(L.buildPdf([{ jpeg: bytes(B64.rgb) }]))).toString("latin1");
  assert.ok(text.includes("/MediaBox [0 0 64 36]"));
  const big = Uint8Array.from(bytes(B64.rgb));
  let sof = 0;
  while (!(big[sof] === 0xff && big[sof + 1] === 0xc0)) sof++;
  big[sof + 5] = 0x07; big[sof + 6] = 0x08; // fake SOF height 1800
  const j = L.jpegInfo(big);
  assert.ok(j.height > 960);
  const t2 = Buffer.from(L.concat(L.buildPdf([{ jpeg: big }]))).toString("latin1");
  assert.ok(new RegExp("/MediaBox \\[0 0 [\\d.]+ 960\\]").test(t2));
});

test("buildPdf: non-ASCII titles are written as UTF-16 hex, and a non-JPEG is refused", () => {
  assert.equal(L.pdfString("Café"), "<FEFF00430061006600E9>");
  assert.equal(L.pdfString("a\\b"), "(a\\\\b)");
  assert.throws(() => L.buildPdf([{ jpeg: new Uint8Array([1, 2, 3]) }]));
  checkStructure(L.concat(L.buildPdf([])));
});

test("buildPdf: a real PDF parser (pdf-lib) opens the file with one page per frame at the right size", async () => {
  const ctx = { self: {} };
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(readFileSync(join(SITE, "assets/vendor/pdf-lib.min.js"), "utf8"), ctx);
  const pdf = await ctx.PDFLib.PDFDocument.load(new (vm.runInContext("Uint8Array", ctx))(L.concat(L.buildPdf([{ jpeg: bytes(B64.rgb) }, { jpeg: bytes(B64.gray) }, { jpeg: bytes(B64.rgb) }]))), { updateMetadata: false });
  assert.equal(pdf.getPageCount(), 3);
  const sizes = pdf.getPages().map((p) => [Math.round(p.getWidth()), Math.round(p.getHeight())]);
  assert.equal(JSON.stringify(sizes), JSON.stringify([[64, 36], [40, 40], [64, 36]]));
});

test("the page: states the limits and the codec caveat, has no inline styles, and its live region exists", () => {
  assert.ok(!/\sstyle="/.test(html), "no inline style attributes");
  assert.ok(!/prefers-color-scheme/.test(read(DIR + "lecture-slides.css")));
  assert.ok(html.includes('aria-live="polite"'));
  assert.ok(/never uploaded|Nothing is uploaded/i.test(html));
  assert.ok(/H\.264/.test(html) && /convert/i.test(html), "the codec caveat names H.264 and conversion");
  assert.ok(!/—/.test(html.replace(/<script[\s\S]*?<\/script>/g, "")), "no em dashes in the copy");
  assert.ok(/media-src 'self' blob:/.test(readFileSync(join(ROOT, "netlify.toml"), "utf8")), "the CSP lets the page play a local video");
});
