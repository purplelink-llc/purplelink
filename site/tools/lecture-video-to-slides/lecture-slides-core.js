/* Lecture Video to Slides core. Pure functions: no DOM, no network, no storage.
   The same file runs in the page and under node --test.

   It holds the parts that can be tested without a video: the frame difference, the rule that turns a run of samples
   into slide changes, the region that is ignored (a webcam corner), the crop that removes it, time parsing, and a small
   PDF writer that puts JPEG frames in a file one per page. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.LectureSlides = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  /* ---------- frames ---------- */

  /* RGBA bytes (a canvas ImageData) to one grey byte per pixel. */
  function toGray(rgba, w, h) {
    var out = new Uint8Array(w * h);
    for (var i = 0, j = 0; i < out.length; i++, j += 4) {
      out[i] = (rgba[j] * 77 + rgba[j + 1] * 150 + rgba[j + 2] * 29) >> 8;
    }
    return out;
  }

  /* Keep a rectangle given as fractions of the frame (x, y, w, h each 0..1) inside the frame. Returns null when empty. */
  function normRect(r) {
    if (!r) return null;
    var x = Math.max(0, Math.min(1, Number(r.x))), y = Math.max(0, Math.min(1, Number(r.y)));
    var w = Math.max(0, Math.min(1 - x, Number(r.w))), h = Math.max(0, Math.min(1 - y, Number(r.h)));
    if (!(w > 0) || !(h > 0) || isNaN(x) || isNaN(y)) return null;
    return { x: x, y: y, w: w, h: h };
  }

  /* One byte per grey pixel: 1 where the pixel lies inside the ignored rectangle. null when nothing is ignored. */
  function makeSkip(w, h, rect) {
    var r = normRect(rect);
    if (!r) return null;
    var skip = new Uint8Array(w * h);
    var x0 = Math.floor(r.x * w), x1 = Math.ceil((r.x + r.w) * w);
    var y0 = Math.floor(r.y * h), y1 = Math.ceil((r.y + r.h) * h);
    for (var y = y0; y < Math.min(h, y1); y++) for (var x = x0; x < Math.min(w, x1); x++) skip[y * w + x] = 1;
    return skip;
  }

  var NOISE = 24; // grey levels. Video compression moves pixels by a few levels; a real change moves them by far more.

  /* The share (0..1) of compared pixels whose grey value moved by more than the noise floor. Pixels under the skip
     mask are left out of the top and the bottom of the fraction. */
  function diffFraction(a, b, skip, noise) {
    var n = a.length;
    if (b.length !== n) throw new Error("frames differ in size");
    var floor = noise == null ? NOISE : noise, moved = 0, used = 0;
    for (var i = 0; i < n; i++) {
      if (skip && skip[i]) continue;
      used++;
      var d = a[i] - b[i];
      if (d > floor || d < -floor) moved++;
    }
    return used ? moved / used : 0;
  }

  /* ---------- the part of the picture that always moves ---------- */

  var TILE = 10; // grey pixels along one side of a tile

  /* pairs: [[earlier, later], ...], grey frames taken a moment apart at points spread over the video. A slide rarely
     changes inside such a pair, so a tile that moved in a quarter of them or more is a webcam, a speaker or a ticker.
     Returns { skip, share }: a mask like makeSkip's (those tiles and their neighbours) and the share of the frame it
     covers, or null when nothing keeps moving. base is a mask of what is left out already; the share is of the rest. Over 35 percent it is more than a webcam, and ignoring that much would hide real slides, so skip is null. */
  function busyMask(pairs, w, h, base) {
    var cols = Math.ceil(w / TILE), rows = Math.ceil(h / TILE), hits = new Uint16Array(cols * rows);
    if (pairs.length < 4) return null;
    pairs.forEach(function (p) {
      var n = new Uint16Array(cols * rows);
      for (var i = 0; i < p[0].length; i++) {
        if (!(base && base[i]) && Math.abs(p[0][i] - p[1][i]) > NOISE) n[Math.floor(Math.floor(i / w) / TILE) * cols + Math.floor((i % w) / TILE)]++;
      }
      for (var k = 0; k < n.length; k++) if (n[k] >= 3) hits[k]++;
    });
    var need = Math.max(2, Math.ceil(pairs.length / 4)), skip = new Uint8Array(w * h), covered = 0, usable = 0;
    for (var u = 0; u < skip.length; u++) if (!base || !base[u]) usable++;
    for (var r = 0; r < rows; r++) for (var c = 0; c < cols; c++) {
      if (hits[r * cols + c] < need) continue;
      for (var y = Math.max(0, (r - 1) * TILE); y < Math.min(h, (r + 2) * TILE); y++) {
        for (var x = Math.max(0, (c - 1) * TILE); x < Math.min(w, (c + 2) * TILE); x++) {
          var at = y * w + x;
          if (!skip[at] && !(base && base[at])) { skip[at] = 1; covered++; }
        }
      }
    }
    if (!covered) return null;
    var share = covered / usable;
    return { skip: share > 0.35 ? null : skip, share: share };
  }

  /* Two masks as one. Either may be null. */
  function joinSkip(a, b) {
    if (!a || !b) return a || b || null;
    var out = new Uint8Array(a.length);
    for (var i = 0; i < a.length; i++) out[i] = a[i] || b[i];
    return out;
  }

  /* ---------- deciding which samples are slides ---------- */

  /* True when b shows everything a shows plus something more, as when a slide builds up a line at a time. "Ink" is any
     pixel that is not plain background in a. Two tests, because either alone is fooled: little of a's ink may be lost
     (a new slide loses it), and little of what changed may be lost ink (a new slide under a big template header keeps
     most of its ink but swaps the rest). */
  function isBuild(a, b, skip) {
    var hist = new Uint32Array(256), i;
    for (i = 0; i < a.length; i++) if (!skip || !skip[i]) hist[a[i]]++;
    var bg = 0;
    for (i = 1; i < 256; i++) if (hist[i] > hist[bg]) bg = i;
    var changed = 0, ink = 0, lost = 0;
    for (i = 0; i < a.length; i++) {
      if (skip && skip[i]) continue;
      var isInk = Math.abs(a[i] - bg) > NOISE, moved = Math.abs(a[i] - b[i]) > NOISE;
      if (isInk) ink++;
      if (moved) { changed++; if (isInk) lost++; }
    }
    return ink > 0 && changed > 0 && lost / ink <= 0.12 && lost / changed <= 0.2;
  }

  /* Feed it one sample per call, in time order. push() and finish() return null, or what to do with this sample:
       { at, replace: false }  a new slide; at is when it was first seen, one sample before it is known to have settled
       { at, replace: true }   the last slide with more on it: this picture takes its place (only with builds: "last")
     A sample is a new slide when
       1. it has settled: it matches the sample before it, so a fade or a wipe in progress is skipped;
       2. it differs from the last slide by at least the threshold;
       3. it is not a slide already kept, shown again (counted in repeats).
     A stretch that never settles, such as a film clip inside a slide, gives one picture, not one every few seconds. It
     gives another only when the picture differs from the last one by three times the movement going on, which is a slide
     changing behind a moving pointer. */
  function Detector(opts) {
    opts = opts || {};
    this.threshold = opts.threshold == null ? 0.0025 : opts.threshold;
    this.settle = opts.settle == null ? Math.min(this.threshold * 0.8, 0.01) : opts.settle;
    this.skip = opts.skip || null;
    this.mergeBuilds = opts.builds === "last";
    this.last = null; this.prev = null; this.prevT = null; this.move = null;
    this.kept = []; this.seen = []; // seen also holds the build steps that kept has dropped
    this.merged = 0; this.fallback = false;
    this.moving = 0; this.took = false; // samples in the present unsettled stretch, and whether it gave a picture
    this.repeats = 0;
  }
  Detector.prototype.consider = function (gray, at) {
    if (this.last && diffFraction(this.last, gray, this.skip) < this.threshold) return null;
    var same = Math.min(this.threshold / 4, 0.0005);
    for (var i = 0; i < this.seen.length; i++) {
      if (diffFraction(this.seen[i], gray, this.skip) <= same) { this.last = gray; this.repeats++; return null; }
    }
    var replace = !!(this.mergeBuilds && this.last && this.last === this.kept[this.kept.length - 1] && isBuild(this.last, gray, this.skip));
    if (replace) { this.kept[this.kept.length - 1] = gray; this.merged++; } else this.kept.push(gray);
    this.seen.push(gray);
    this.last = gray;
    return { at: at, replace: replace };
  };
  Detector.prototype.push = function (t, gray) {
    var before = this.prev, beforeT = this.prevT;
    this.prev = gray; this.prevT = t;
    if (!before) return null;
    this.move = diffFraction(before, gray, this.skip);
    if (this.move <= this.settle) { this.moving = 0; this.took = false; return this.consider(gray, beforeT); }
    this.moving++;
    if (this.moving >= 4 && (!this.took || (this.last && diffFraction(this.last, gray, this.skip) >= 3 * this.move))) {
      this.took = true;
      var hit = this.consider(gray, t);
      if (hit) hit.loose = true; // never stood still
      return hit;
    }
    return null;
  };
  /* True after the first sample and just after the picture changes. A sample taken a moment later settles a slide that is only shown briefly,
     instead of waiting for the next regular sample, when it may be gone. */
  Detector.prototype.wantsCloser = function () { return this.moving === 1 || (this.prev !== null && this.move === null); };
  /* After the last sample. Only a video that gave nothing at all still gets its last frame. */
  Detector.prototype.finish = function () {
    if (!this.prev || this.kept.length) return null;
    this.fallback = this.move !== null; // nothing ever settled
    return this.consider(this.prev, this.prevT);
  };

  /* ---------- sample times ---------- */

  /* Times to look at, from..to every interval seconds, never more than maxSamples. If the range would need more,
     the interval is stretched and capped is set so the page can say so. */
  function planSamples(from, to, interval, maxSamples) {
    var span = Math.max(0, to - from), step = Math.max(0.25, interval), capped = false;
    var count = Math.floor(span / step + 1e-9) + 1;
    if (span - (count - 1) * step > 0.25) count++; // the last look is always at the end, however long the step
    var needed = count;
    if (maxSamples && count > maxSamples) { step = span / (maxSamples - 1); count = maxSamples; capped = true; }
    var times = [];
    for (var i = 0; i < count; i++) times.push(Math.min(to, from + i * step));
    return { times: times, interval: step, capped: capped, needed: needed };
  }

  /* "90", "1:30", "01:02:03", "1:30.5" to seconds. NaN for anything else. */
  function parseTime(s) {
    s = String(s == null ? "" : s).trim();
    if (!/^\d+(\.\d+)?$|^\d+(:\d{1,2}){1,2}(\.\d+)?$/.test(s)) return NaN;
    var parts = s.split(":").map(Number), v = 0;
    for (var k = 1; k < parts.length; k++) if (parts[k] >= 60) return NaN; // 1:90 is a slip, not 2:30
    for (var i = 0; i < parts.length; i++) v = v * 60 + parts[i];
    return v;
  }
  function fmtTime(sec) {
    sec = Math.max(0, Math.floor(sec + 1e-6)); // like a video player: 0:49 until 0:50 is reached
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    var pad = function (n) { return n < 10 ? "0" + n : String(n); };
    return h ? h + ":" + pad(m) + ":" + pad(s) : m + ":" + pad(s);
  }

  /* ---------- cropping out the ignored region ---------- */

  /* The largest rectangle of the frame that does not overlap the ignored one, in pixels. With a webcam in a corner this
     is the strip left of it or the strip above it, whichever is bigger. An ignored box in the middle of the frame
     leaves a strip on one side only. */
  function largestClearRect(w, h, rect) {
    var r = normRect(rect), full = { x: 0, y: 0, w: w, h: h };
    if (!r) return full;
    var x0 = Math.round(r.x * w), x1 = Math.round((r.x + r.w) * w), y0 = Math.round(r.y * h), y1 = Math.round((r.y + r.h) * h);
    var options = [
      { x: 0, y: 0, w: x0, h: h }, { x: x1, y: 0, w: w - x1, h: h },
      { x: 0, y: 0, w: w, h: y0 }, { x: 0, y: y1, w: w, h: h - y1 },
    ];
    var best = null;
    options.forEach(function (o) { if (o.w > 0 && o.h > 0 && (!best || o.w * o.h > best.w * best.h)) best = o; });
    return best || full;
  }

  /* A mask that ignores everything outside rect (in pixels of a W by H frame), for comparing only what the PDF will show. */
  function skipOutside(w, h, rect, W, H) {
    var out = new Uint8Array(w * h), n = 0;
    for (var y = 0; y < h; y++) for (var x = 0; x < w; x++) {
      var px = (x + 0.5) * W / w, py = (y + 0.5) * H / h;
      if (px < rect.x || px >= rect.x + rect.w || py < rect.y || py >= rect.y + rect.h) { out[y * w + x] = 1; n++; }
    }
    return n ? out : null;
  }

  /* ---------- PDF ---------- */

  /* Width, height and colour components of a baseline or progressive JPEG, or null when the bytes are not a JPEG. */
  function jpegInfo(b) {
    if (!b || b.length < 4 || b[0] !== 0xff || b[1] !== 0xd8) return null;
    var i = 2;
    while (i + 3 < b.length) {
      if (b[i] !== 0xff) { i++; continue; }
      var m = b[i + 1];
      if (m === 0xff) { i++; continue; }
      if (m === 0xd8 || (m >= 0xd0 && m <= 0xd7) || m === 0x01) { i += 2; continue; }
      var len = (b[i + 2] << 8) | b[i + 3];
      if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) {
        return { height: (b[i + 5] << 8) | b[i + 6], width: (b[i + 7] << 8) | b[i + 8], components: b[i + 9] };
      }
      i += 2 + len;
    }
    return null;
  }

  var enc = typeof TextEncoder === "function" ? new TextEncoder() : null;
  function ascii(s) {
    if (enc) return enc.encode(s);
    var out = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i) & 255;
    return out;
  }
  function num(n) { return String(Math.round(n * 100) / 100); }
  /* A PDF text string: plain ASCII in parentheses, anything else as UTF-16 in hex. */
  function pdfString(s) {
    s = String(s == null ? "" : s);
    if (/^[\x20-\x7e]*$/.test(s)) return "(" + s.replace(/[\\()]/g, "\\$&") + ")";
    var hex = "FEFF";
    for (var i = 0; i < s.length; i++) hex += ("0000" + s.charCodeAt(i).toString(16)).slice(-4);
    return "<" + hex.toUpperCase() + ">";
  }

  /* pages: [{jpeg: Uint8Array}] (width and height are read from the JPEG). maxSide caps the page size in points, so a
     1280 by 720 frame becomes 960 by 540. Returns an array of Uint8Array parts to give to new Blob(parts); the JPEG
     bytes are passed through, never copied or re-encoded. */
  function buildPdf(pages, opts) {
    opts = opts || {};
    var maxSide = opts.maxSide || 960, parts = [], offset = 0, offsets = {};
    function add(x) { var u = typeof x === "string" ? ascii(x) : x; parts.push(u); offset += u.length; }
    var n = pages.length;
    // Objects: 1 catalog, 2 page tree, 3 info, then for page i (0-based): 4+3i page, 5+3i content, 6+3i image.
    var total = 3 + 3 * n;
    function obj(id, body) { offsets[id] = offset; add(id + " 0 obj\n" + body + "\nendobj\n"); }
    add("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n");
    var kids = [];
    for (var i = 0; i < n; i++) kids.push((4 + 3 * i) + " 0 R");
    obj(1, "<< /Type /Catalog /Pages 2 0 R >>");
    obj(2, "<< /Type /Pages /Count " + n + " /Kids [" + kids.join(" ") + "] >>");
    var info = "<< /Producer " + pdfString("Purplelink Lecture Video to Slides");
    if (opts.title) info += " /Title " + pdfString(opts.title);
    obj(3, info + " >>");
    for (var p = 0; p < n; p++) {
      var jp = pages[p].jpeg, inf = jpegInfo(jp);
      if (!inf) throw new Error("page " + (p + 1) + " is not a JPEG");
      var scale = Math.min(1, maxSide / Math.max(inf.width, inf.height));
      var pw = inf.width * scale, ph = inf.height * scale;
      var pageId = 4 + 3 * p, contentId = pageId + 1, imageId = pageId + 2;
      obj(pageId, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 " + num(pw) + " " + num(ph) + "] /Resources << /XObject << /Im0 " +
        imageId + " 0 R >> >> /Contents " + contentId + " 0 R >>");
      var content = "q " + num(pw) + " 0 0 " + num(ph) + " 0 0 cm /Im0 Do Q";
      obj(contentId, "<< /Length " + content.length + " >>\nstream\n" + content + "\nendstream");
      offsets[imageId] = offset;
      add(imageId + " 0 obj\n<< /Type /XObject /Subtype /Image /Width " + inf.width + " /Height " + inf.height +
        " /ColorSpace /" + (inf.components === 1 ? "DeviceGray" : "DeviceRGB") +
        " /BitsPerComponent 8 /Filter /DCTDecode /Length " + jp.length + " >>\nstream\n");
      add(jp);
      add("\nendstream\nendobj\n");
    }
    var xref = offset;
    var table = "xref\n0 " + (total + 1) + "\n0000000000 65535 f \n";
    for (var id = 1; id <= total; id++) table += ("0000000000" + offsets[id]).slice(-10) + " 00000 n \n";
    add(table + "trailer\n<< /Size " + (total + 1) + " /Root 1 0 R /Info 3 0 R >>\nstartxref\n" + xref + "\n%%EOF\n");
    return parts;
  }

  function concat(parts) {
    var len = 0, i;
    for (i = 0; i < parts.length; i++) len += parts[i].length;
    var out = new Uint8Array(len), at = 0;
    for (i = 0; i < parts.length; i++) { out.set(parts[i], at); at += parts[i].length; }
    return out;
  }

  return { toGray: toGray, busyMask: busyMask, joinSkip: joinSkip, isBuild: isBuild, skipOutside: skipOutside, normRect: normRect, makeSkip: makeSkip, diffFraction: diffFraction, Detector: Detector,
    planSamples: planSamples, parseTime: parseTime, fmtTime: fmtTime, largestClearRect: largestClearRect,
    jpegInfo: jpegInfo, buildPdf: buildPdf, concat: concat, pdfString: pdfString, NOISE: NOISE };
});
