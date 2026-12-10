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

  /* ---------- deciding which samples are slides ---------- */

  /* Feed it one sample per call, in time order. push() says whether this sample is a new slide.
     A sample is a new slide when
       1. it has settled: it differs from the sample before it by less than the settle level, so a fade or a wipe in
          progress is skipped;
       2. it differs from the last kept slide by at least the threshold;
       3. at least minGap seconds have passed since the last kept slide.
     The first settled sample is always kept. If a change never settles (something keeps moving that was not masked),
     the calmest sample out of the last maxWait is taken, so the result is not empty; the page tells people to mask it.
     finish() says whether the last sample, which has no sample after it to settle against, is a slide too. */
  function Detector(opts) {
    opts = opts || {};
    this.threshold = opts.threshold == null ? 0.02 : opts.threshold;
    this.settle = opts.settle == null ? Math.min(this.threshold / 2, 0.01) : opts.settle;
    this.minGap = opts.minGap == null ? 4 : opts.minGap;
    this.maxWait = opts.maxWait == null ? 4 : opts.maxWait;
    this.skip = opts.skip || null;
    this.noise = opts.noise;
    this.last = null; this.lastT = -Infinity;
    this.prev = null; this.prevT = null;
    this.window = []; // samples seen since the last settled one: {t, gray, move}
    this.lastPushed = null;
    this.unsettled = 0; // slides taken because nothing settled: something kept moving
  }
  Detector.prototype.differs = function (gray) {
    return diffFraction(this.last, gray, this.skip, this.noise) >= this.threshold;
  };
  Detector.prototype.take = function (t, gray) {
    this.last = gray; this.lastT = t; this.window = [];
    return true;
  };
  Detector.prototype.push = function (t, gray) {
    var move = this.prev ? diffFraction(this.prev, gray, this.skip, this.noise) : 1;
    var first = !this.prev;
    this.prev = gray; this.prevT = t; this.lastPushed = { t: t, gray: gray };
    this.window.push({ t: t, gray: gray, move: move });
    if (first) return false;
    if (this.window.length > this.maxWait) this.window.shift();
    if (this.last && t - this.lastT < this.minGap) return false;
    if (move <= this.settle) return (!this.last || this.differs(gray)) ? this.take(t, gray) : false;
    if (this.window.length >= this.maxWait && (!this.last || this.differs(gray))) {
      var best = this.window[0];
      for (var i = 1; i < this.window.length; i++) if (this.window[i].move <= best.move) best = this.window[i];
      if (best.t === t) { this.unsettled++; return this.take(t, gray); }
    }
    return false;
  };
  /* The last sample is a slide when it differs from the last kept one (or when nothing was kept) and it is not
     mid-change. Returns true or false; the page still holds that frame. */
  Detector.prototype.finish = function () {
    var p = this.lastPushed;
    if (!p) return false;
    if (!this.last) return this.take(p.t, p.gray);
    if (p.t === this.lastT) return false;
    return this.differs(p.gray) ? this.take(p.t, p.gray) : false;
  };

  /* ---------- sample times ---------- */

  /* Times to look at, from..to every interval seconds, never more than maxSamples. If the range would need more,
     the interval is stretched and capped is set so the page can say so. */
  function planSamples(from, to, interval, maxSamples) {
    var span = Math.max(0, to - from), step = Math.max(0.25, interval), capped = false;
    var count = Math.floor(span / step) + 1;
    if (maxSamples && count > maxSamples) { step = span / (maxSamples - 1); count = maxSamples; capped = true; }
    var times = [];
    for (var i = 0; i < count; i++) times.push(Math.min(to, from + i * step));
    return { times: times, interval: step, capped: capped };
  }

  /* "90", "1:30", "01:02:03", "1:30.5" to seconds. NaN for anything else. */
  function parseTime(s) {
    s = String(s == null ? "" : s).trim();
    if (!/^\d+(\.\d+)?$|^\d+(:\d{1,2}){1,2}(\.\d+)?$/.test(s)) return NaN;
    var parts = s.split(":").map(Number), v = 0;
    for (var i = 0; i < parts.length; i++) v = v * 60 + parts[i];
    return v;
  }
  function fmtTime(sec) {
    sec = Math.max(0, Math.round(sec));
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

  return { toGray: toGray, normRect: normRect, makeSkip: makeSkip, diffFraction: diffFraction, Detector: Detector,
    planSamples: planSamples, parseTime: parseTime, fmtTime: fmtTime, largestClearRect: largestClearRect,
    jpegInfo: jpegInfo, buildPdf: buildPdf, concat: concat, pdfString: pdfString, NOISE: NOISE };
});
