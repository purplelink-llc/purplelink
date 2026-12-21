/* Caption Safe-Zone Checker core. Pure functions: no DOM, no network, no storage.
   The same file runs in the page and under node --test.

   Everything is in fractions of the frame (0 to 1, origin top left), so it does not depend on the pixel size of the
   picture. The platform numbers live in one table, ZONES, below. They are published or widely repeated figures, rounded
   up so the zones err on the large side. They drift: the apps change their buttons and captions. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.SafeZone = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  /* top and bottom are shares of the frame height, left and right shares of its width.
     "right" is the column of buttons (like, comment, share). It runs from the top zone down to the bottom zone.
     Pixel figures on a 1080 x 1920 frame, from Adaptly's guide (not official; it says they are conservative):
       TikTok: 108 top, 320 bottom (370 for ads), 60 left, 120 right.   Reels: 210 top, 310 bottom, 84 right.
       Shorts: 120 top, 300 bottom (360 with the description open), 96 right.
     Meta's own ad specs for Reels and Stories (via Billo, 2026): 14% top, 20 to 35% bottom, 6% sides. Reels takes the
     larger Meta numbers. Every value is rounded up. Left and right are only drawn where a source gives one. */
  var ZONES = {
    tiktok: { id: "tiktok", name: "TikTok", top: 0.06, bottom: 0.20, left: 0.06, right: 0.12 },
    reels: { id: "reels", name: "Instagram Reels", top: 0.14, bottom: 0.35, left: 0.06, right: 0.08 },
    shorts: { id: "shorts", name: "YouTube Shorts", top: 0.07, bottom: 0.19, left: 0, right: 0.09 }
  };
  var ORDER = ["tiktok", "reels", "shorts"];

  var ZONE_LABEL = { top: "top bar", bottom: "bottom caption and channel area", right: "button column", left: "left margin" };

  function clamp01(n) { return n < 0 ? 0 : n > 1 ? 1 : n; }

  /* The rectangles a platform's interface covers, as {zone, label, x, y, w, h}. Empty zones are left out. */
  function rects(id) {
    var z = ZONES[id];
    if (!z) return [];
    var out = [];
    if (z.top > 0) out.push({ zone: "top", label: ZONE_LABEL.top, x: 0, y: 0, w: 1, h: z.top });
    if (z.bottom > 0) out.push({ zone: "bottom", label: ZONE_LABEL.bottom, x: 0, y: 1 - z.bottom, w: 1, h: z.bottom });
    if (z.right > 0) out.push({ zone: "right", label: ZONE_LABEL.right, x: 1 - z.right, y: z.top, w: z.right, h: Math.max(0, 1 - z.top - z.bottom) });
    if (z.left > 0) out.push({ zone: "left", label: ZONE_LABEL.left, x: 0, y: z.top, w: z.left, h: Math.max(0, 1 - z.top - z.bottom) });
    return out;
  }

  /* The share of box a that lies inside rectangle b (0 to 1). A box with no area scores 0. */
  function overlapFraction(a, b) {
    var area = a.w * a.h;
    if (!(area > 0)) return 0;
    var x1 = Math.max(a.x, b.x), y1 = Math.max(a.y, b.y);
    var x2 = Math.min(a.x + a.w, b.x + b.w), y2 = Math.min(a.y + a.h, b.y + b.h);
    if (x2 <= x1 || y2 <= y1) return 0;
    return ((x2 - x1) * (y2 - y1)) / area;
  }

  /* A detector box in pixels ({x, y, width, height}) as a clamped fraction-of-frame box. */
  function normBox(bb, w, h) {
    if (!bb || !(w > 0) || !(h > 0)) return null;
    var x = clamp01(bb.x / w), y = clamp01(bb.y / h);
    var x2 = clamp01((bb.x + bb.width) / w), y2 = clamp01((bb.y + bb.height) / h);
    if (!(x2 > x) || !(y2 > y)) return null;
    return { x: x, y: y, w: x2 - x, h: y2 - y };
  }

  var MIN_COVER = 0.02;   // less than this much of a box inside a zone is not reported
  var PARTLY = 0.1, MOSTLY = 0.5;

  function severity(cover) { return cover >= MOSTLY ? "mostly" : cover >= PARTLY ? "partly" : "edge"; }

  /* Check boxes against one platform. inputs: { faces: [box] | null, texts: [box] | null, marked: box | null }.
     null means that check was not run, so nothing is said about it. Returns [{kind, zone, label, count, total, max, severity}]. */
  function assess(inputs, id) {
    var found = [];
    var zs = rects(id);
    [["face", inputs.faces], ["text", inputs.texts], ["marked", inputs.marked ? [inputs.marked] : null]].forEach(function (pair) {
      var kind = pair[0], list = pair[1];
      if (!list) return;
      zs.forEach(function (z) {
        var hit = 0, max = 0;
        list.forEach(function (b) {
          var c = overlapFraction(b, z);
          if (c >= MIN_COVER) { hit++; if (c > max) max = c; }
        });
        if (hit) found.push({ kind: kind, zone: z.zone, label: z.label, count: hit, total: list.length, max: max, severity: severity(max) });
      });
    });
    return found;
  }

  /* ---- Edge-density estimate (no model). It only measures how much high-contrast detail sits under a zone. ---- */

  /* Grey values (0 to 255, w * h) to a map of strong edges: 1 where the Sobel gradient is steep (more than about 40 grey levels per pixel). */
  function edgeMap(gray, w, h, threshold) {
    var t = threshold == null ? 40 : threshold;
    var out = new Uint8Array(w * h);
    for (var y = 1; y < h - 1; y++) {
      for (var x = 1; x < w - 1; x++) {
        var i = y * w + x;
        var gx = -gray[i - w - 1] - 2 * gray[i - 1] - gray[i + w - 1] + gray[i - w + 1] + 2 * gray[i + 1] + gray[i + w + 1];
        var gy = -gray[i - w - 1] - 2 * gray[i - w] - gray[i - w + 1] + gray[i + w - 1] + 2 * gray[i + w] + gray[i + w + 1];
        // Sobel sums four weights per side, so divide by 4 to get a value on the 0 to 255 scale.
        if ((Math.abs(gx) + Math.abs(gy)) / 4 > t) out[i] = 1;
      }
    }
    return out;
  }

  /* The share of pixels in rect (fractions) that are strong edges. */
  function density(map, w, h, r) {
    var x0 = Math.max(1, Math.floor(r.x * w)), x1 = Math.min(w - 1, Math.ceil((r.x + r.w) * w));
    var y0 = Math.max(1, Math.floor(r.y * h)), y1 = Math.min(h - 1, Math.ceil((r.y + r.h) * h));
    var n = 0, on = 0;
    for (var y = y0; y < y1; y++) for (var x = x0; x < x1; x++) { n++; on += map[y * w + x]; }
    return n ? on / n : 0;
  }

  var BUSY_MIN = 0.06;     // absolute floor: below this a zone is quiet whatever the rest of the frame is like
  var BUSY_RATIO = 1.5;    // and it must be this many times busier than the frame as a whole

  /* Per platform and zone: how much detail sits under the zone, and whether it stands out from the frame.
     Returns { average, platforms: { id: [{zone, label, density, busy}] } }. An estimate only. */
  function densityReport(gray, w, h, ids) {
    var map = edgeMap(gray, w, h);
    var avg = density(map, w, h, { x: 0, y: 0, w: 1, h: 1 });
    var platforms = {};
    ids.forEach(function (id) {
      platforms[id] = rects(id).map(function (z) {
        var d = density(map, w, h, z);
        return { zone: z.zone, label: z.label, density: d, busy: d >= BUSY_MIN && d >= avg * BUSY_RATIO };
      });
    });
    return { average: avg, platforms: platforms };
  }

  /* ---- Words for the results ---- */

  var KIND = { face: ["face", "faces"], text: ["text block", "text blocks"], marked: ["caption area", "caption area"] };

  function sentence(f) {
    var k = KIND[f.kind];
    var what = f.kind === "marked" ? "Your marked caption area" : f.count + " " + (f.count === 1 ? k[0] : k[1]);
    var how = f.severity === "mostly" ? "mostly under" : f.severity === "partly" ? "partly under" : "touches";
    return what + (f.count === 1 || f.kind === "marked" ? " is " : " are ") + (f.severity === "edge" ? "at the edge of" : how) + " the " + f.label + ".";
  }

  function pct(n) { return Math.round(n * 100) + "%"; }

  function isVertical(w, h) {
    if (!(w > 0) || !(h > 0)) return false;
    var r = w / h;
    return Math.abs(r - 9 / 16) <= 0.03;
  }

  /* Smallest size to analyse at: height capped, aspect kept. */
  function analysisSize(w, h, maxH) {
    var m = maxH || 720;
    if (h <= m) return { w: Math.max(1, Math.round(w)), h: Math.max(1, Math.round(h)) };
    var s = m / h;
    return { w: Math.max(1, Math.round(w * s)), h: m };
  }

  return { ZONES: ZONES, ORDER: ORDER, rects: rects, overlapFraction: overlapFraction, normBox: normBox, assess: assess,
    edgeMap: edgeMap, density: density, densityReport: densityReport, sentence: sentence, pct: pct, isVertical: isVertical,
    analysisSize: analysisSize, MIN_COVER: MIN_COVER, PARTLY: PARTLY, MOSTLY: MOSTLY, BUSY_MIN: BUSY_MIN, BUSY_RATIO: BUSY_RATIO };
});
