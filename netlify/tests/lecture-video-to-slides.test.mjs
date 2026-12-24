// Lecture Video to Slides (site/tools/lecture-video-to-slides/): the frame difference, the slide-change rule, the
// ignored region and crop, time parsing and the PDF writer. The page itself was also run in a browser on a generated
// lecture video (2026-12-24); video decoding does not run in Node.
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
// Run a list of [seconds, frame] through a detector and return the time of each slide it ends up with.
function run(samples, opts) {
  const d = new L.Detector(opts), kept = [];
  const take = (hit) => { if (hit) { if (hit.replace) kept.pop(); kept.push(hit.at); } };
  for (const [t, g] of samples) take(d.push(t, g));
  take(d.finish());
  return kept;
}
// Hold each frame for n one-second samples.
const hold = (frames, n) => frames.flatMap((g, i) => Array.from({ length: n }, (_, k) => [i * n + k, g]));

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
  const levels = [40, 200, 90, 240, 5, 150];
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
  assert.deepEqual(run(lecture(false)), [0, 6, 11, 16, 21, 26], "each slide is timed from its first settled sample");
});

test("busyMask: a moving webcam is found, ignored, and no longer makes extra slides", () => {
  const s = lecture(true, true, true, 0.5);
  const pairs = []; for (let i = 3; i + 2 < s.length; i += 5) pairs.push([s[i][1], s[i + 2][1]]);
  const m = L.busyMask(pairs, W, H);
  assert.ok(m, "the moving corner is found");
  assert.equal(L.busyMask([[s[0][1], s[0][1]], [s[0][1], s[0][1]], [s[0][1], s[0][1]], [s[0][1], s[0][1]]], W, H), null, "a still picture has no busy part");
  const skip = L.makeSkip(W, H, { x: 0.6, y: 0.55, w: 0.4, h: 0.45 });
  assert.equal(run(s, { skip }).length, 6);
  const all = Array.from({ length: 8 }, () => [frame(40), frame(200)]);
  assert.deepEqual([L.busyMask(all, W, H).skip, L.busyMask(all, W, H).share], [null, 1], "a picture that moves everywhere is not masked away");
});

test("joinSkip and skipOutside", () => {
  assert.equal(L.joinSkip(null, null), null);
  assert.deepEqual([...L.joinSkip(Uint8Array.of(1, 0, 0), Uint8Array.of(0, 0, 1))], [1, 0, 1]);
  assert.equal(L.skipOutside(4, 2, { x: 0, y: 0, w: 400, h: 200 }, 400, 200), null, "nothing outside, no mask");
  assert.deepEqual([...L.skipOutside(4, 2, { x: 0, y: 0, w: 300, h: 200 }, 400, 200)], [0, 0, 0, 1, 0, 0, 0, 1]);
});

test("Detector: one added line of text is a new slide, and a build ends as one finished slide", () => {
  const one = frame(250, [4, 4, 20, 2], 30), two = Uint8Array.from(one), other = frame(250, [30, 20, 25, 2], 30);
  for (let x = 4; x < 24; x++) two[12 * W + x] = 30; // 20 of 2,304 pixels, under one percent
  const s = hold([one, two, other], 4);
  assert.deepEqual(run(s, { builds: "all" }), [0, 4, 8]);
  assert.deepEqual(run(s, { builds: "last" }), [4, 8]);
  assert.deepEqual(run(s, { threshold: 0.02, builds: "all" }), [0, 8], "big changes only");
});

test("isBuild: added text is a build; a new slide, or a new slide under the same big header, is not", () => {
  const paint = (g, x, y, w, h) => { for (let j = y; j < y + h; j++) for (let i = x; i < x + w; i++) g[j * W + i] = 30; return g; };
  const base = () => frame(250, [4, 10, 20, 2], 30);
  assert.equal(L.isBuild(base(), paint(base(), 4, 16, 20, 2)), true);
  assert.equal(L.isBuild(base(), frame(250, [30, 20, 25, 6], 30)), false);
  const head = () => frame(250, [0, 0, W, 8], 30);
  assert.equal(L.isBuild(paint(head(), 4, 12, 20, 2), paint(head(), 30, 20, 25, 2)), false);
  assert.equal(L.isBuild(frame(250), frame(250, [4, 4, 20, 2], 30)), false, "a blank picture is not the start of a build");
});

test("Detector: an unfinished step shown again after its finished slide is not kept", () => {
  const a = frame(250, [4, 4, 20, 2], 30), b = Uint8Array.from(a), c = Uint8Array.from(a);
  for (let x = 4; x < 24; x++) { b[12 * W + x] = 30; c[12 * W + x] = 30; c[18 * W + x] = 30; }
  const d = new L.Detector({ builds: "last" }), kept = [];
  for (const [t, g] of hold([a, b, c, b], 3)) { const h = d.push(t, g); if (h) { if (h.replace) kept.pop(); kept.push(h.at); } }
  assert.deepEqual([kept, d.merged], [[6], 2]);
});

test("busyMask: measured against what a drawn box leaves over", () => {
  const base = L.makeSkip(W, H, { x: 0, y: 0, w: 0.8, h: 1 });
  const m = L.busyMask(Array.from({ length: 8 }, () => [frame(40), frame(200)]), W, H, base);
  assert.deepEqual([m.skip, m.share], [null, 1], "everything outside the box moves, so nothing more is ignored");
});

test("Detector: a slide shown again is not kept twice", () => {
  assert.deepEqual(run(hold([frame(40), frame(200), frame(40), frame(120)], 3)), [0, 3, 9]);
});

test("Detector: a slide changing behind a moving pointer is still found", () => {
  const s = [];
  for (let t = 0; t < 24; t++) {
    const g = t < 12 ? frame(250, [4, 4, 20, 2], 30) : frame(250, [30, 20, 25, 6], 30);
    g[30 * W + (t % 2 ? 5 : 40)] = 0; g[30 * W + (t % 2 ? 6 : 41)] = 0; // two pixels that never stand still
    s.push([t, g]);
  }
  const kept = run(s, { threshold: 0.0004 });
  assert.equal(kept.length, 2);
  assert.ok(kept[1] >= 12);
});

test("Detector: a film clip gives one picture, not one every few seconds", () => {
  const s = [];
  for (let t = 0; t < 40; t++) s.push([t, frame(t % 2 ? 40 : 200)]);
  assert.equal(run(s).length, 1);
  assert.deepEqual(run([[0, frame(40)], [1, frame(200)]]), [1], "a very short restless video still gives one picture");
});

test("Detector: one sample, none, and a change in the last sample, which may be a closing fade", () => {
  assert.deepEqual(run([[0, frame(50)]]), [0]);
  assert.deepEqual(run([]), []);
  assert.deepEqual(run([[0, frame(50)], [1, frame(50)], [2, frame(220)]]), [0]);
});

test("Detector: a closer look is asked for just after the picture changes, and settles a brief slide", () => {
  const d = new L.Detector();
  d.push(0, frame(50)); assert.equal(d.wantsCloser(), true, "the first picture may be gone by the next look");
  d.push(2, frame(50)); assert.equal(d.wantsCloser(), false);
  assert.equal(d.push(4, frame(200)), null); assert.equal(d.wantsCloser(), true);
  assert.deepEqual(d.push(4.5, frame(200)), { at: 4, replace: false });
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
  assert.equal(c.needed, 3601, "how many looks the range asked for");
  assert.deepEqual(L.planSamples(5, 5, 2, 10).times, [5]);
  assert.deepEqual(L.planSamples(0, 44, 15, 100).times, [0, 15, 30, 44], "the end is looked at too");
  assert.deepEqual(L.planSamples(0, 30, 15, 100).times, [0, 15, 30]);
  assert.deepEqual(L.planSamples(0, 30.1, 15, 100).times, [0, 15, 30], "a tenth of a second is not worth a look");
  const full = L.planSamples(0, 101, 2, 51);
  assert.deepEqual([full.capped, full.needed, full.times.length, full.times[50]], [true, 52, 51, 101]);
  assert.equal(L.planSamples(0, 10, 0, 100).interval, 0.25, "an interval under a quarter second is raised to it");
});

test("parseTime and fmtTime", () => {
  assert.equal(L.parseTime("90"), 90);
  assert.equal(L.parseTime("1:30"), 90);
  assert.equal(L.parseTime("1:02:03"), 3723);
  assert.equal(L.parseTime(" 0:05.5 "), 5.5);
  for (const bad of ["", "abc", "1:2:3:4", "-5", "1:", ":30", "1e3", "1:90", "1:75:00"]) assert.ok(Number.isNaN(L.parseTime(bad)), bad);
  assert.equal(L.fmtTime(65), "1:05");
  assert.equal(L.fmtTime(3723), "1:02:03");
  assert.equal(L.fmtTime(-3), "0:00");
  assert.equal(L.fmtTime(49.8), "0:49", "counts like a video player");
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
  assert.ok(html.includes('id="ls-status" role="status"'));
  assert.ok(/never uploaded|Nothing is uploaded/i.test(html));
  assert.ok(html.includes("up to 3 hours") && html.includes("up to 400 slides") && read(DIR + "lecture-slides.js").includes("MAX_SAMPLES = 5401, MAX_SLIDES = 400"), "the stated limits are the real ones");
  assert.ok(/H\.264/.test(html) && /convert/i.test(html), "the codec caveat names H.264 and conversion");
  assert.ok(!html.includes(String.fromCharCode(0x2014)), "no em dashes in the copy");
  assert.ok(/media-src 'self' blob:/.test(readFileSync(join(ROOT, "netlify.toml"), "utf8")), "the CSP lets the page play a local video");
});

test("a picture from a stretch that never settles is marked, a settled slide is not", () => {
  const L = load(DIR + "lecture-slides-core.js"), W = 32, H = 18;
  const noise = (k) => Uint8Array.from({ length: W * H }, (_, i) => ((i * 7919 + k * 104729) % 251));
  const still = new Uint8Array(W * H).fill(255), det = new L.Detector(), hits = [];
  for (let t = 0; t < 6; t++) { const h = det.push(t, noise(t)); if (h) hits.push(h); }
  for (let t = 6; t < 9; t++) { const h = det.push(t, still); if (h) hits.push(h); }
  assert.deepEqual(hits.map((h) => !!h.loose), [true, false]);
});
