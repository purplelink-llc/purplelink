/* PDF Redaction Checker: pure helpers (no DOM, no pdf.js). Loaded as a classic script in the page and by node tests. */
(function (root) {
  "use strict";

  var DARK_LUMA = 70;
  var LIGHT_LUMA = 170;
  var MIN_DARK_FRACTION = 0.8;
  var MAX_LIGHT_FRACTION = 0.06;

  function splitWords(str) {
    var out = [];
    var re = /\S+/g;
    var m;
    while ((m = re.exec(str)) !== null) {
      out.push({ text: m[0], start: m.index, end: m.index + m[0].length });
    }
    return out;
  }

  /* Shows the first two words, hides the middle, never the whole text. */
  function maskSnippet(text) {
    var words = String(text).trim().split(/\s+/).filter(Boolean);
    if (!words.length) return "";
    if (words.length === 1) {
      var w = words[0];
      var keep = Math.min(3, Math.max(1, Math.floor(w.length / 3)));
      return w.slice(0, keep) + "•".repeat(Math.min(8, Math.max(3, w.length - keep)));
    }
    if (words.length === 2) {
      return words[0].slice(0, 6) + " " + words[1].slice(0, 1) + "••••";
    }
    var head = words.slice(0, 2).join(" ");
    if (head.length > 14) head = head.slice(0, 14);
    var hidden = words.slice(2).join(" ").length;
    return head + " " + "•".repeat(Math.min(12, Math.max(4, Math.round(hidden / 2))));
  }

  /* RGBA pixel data, canvas size, and a rect in canvas pixels. Returns fractions of dark and bright pixels. */
  function regionStats(data, width, height, rect) {
    var x0 = Math.max(0, Math.floor(rect.x0));
    var y0 = Math.max(0, Math.floor(rect.y0));
    var x1 = Math.min(width, Math.ceil(rect.x1));
    var y1 = Math.min(height, Math.ceil(rect.y1));
    var total = 0, dark = 0, light = 0;
    for (var y = y0; y < y1; y++) {
      for (var x = x0; x < x1; x++) {
        var i = (y * width + x) * 4;
        var luma = 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2];
        total++;
        if (luma < DARK_LUMA) dark++;
        else if (luma > LIGHT_LUMA) light++;
      }
    }
    if (!total) return { total: 0, dark: 0, light: 0 };
    return { total: total, dark: dark / total, light: light / total };
  }

  /* A word is covered when its body is almost all dark and no light pixels show through,
     which tells a black box over text apart from black text on white or white text on a dark band. */
  function isCovered(stats) {
    return stats.total >= 6 && stats.dark >= MIN_DARK_FRACTION && stats.light <= MAX_LIGHT_FRACTION;
  }

  /* A word drawn on the page leaves ink: pixels that differ from the colour around them. A word under a box of any
     colour, or drawn in the page colour, leaves none. Colour is compared in RGB, because yellow or blue ink on white
     has nearly the same luma as the paper. Returns the share of pixels that differ from the area's dominant colour. */
  var INK_DISTANCE = 60;
  var MAX_INK_FRACTION = 0.01;
  var MIN_INK_PIXELS = 30;
  function inkStats(data, width, height, rect) {
    var x0 = Math.max(0, Math.floor(rect.x0)), y0 = Math.max(0, Math.floor(rect.y0));
    var x1 = Math.min(width, Math.ceil(rect.x1)), y1 = Math.min(height, Math.ceil(rect.y1));
    var bins = {}, best = null, bestN = 0, total = 0, x, y, i, k;
    for (y = y0; y < y1; y++) {
      for (x = x0; x < x1; x++) {
        i = (y * width + x) * 4;
        k = (data[i] >> 3) * 1024 + (data[i + 1] >> 3) * 32 + (data[i + 2] >> 3);
        var b = bins[k] || (bins[k] = { n: 0, r: 0, g: 0, b: 0 });
        b.n++; b.r += data[i]; b.g += data[i + 1]; b.b += data[i + 2];
        if (b.n > bestN) { bestN = b.n; best = b; }
        total++;
      }
    }
    if (!total) return { total: 0, ink: 0 };
    var r = best.r / best.n, g = best.g / best.n, bl = best.b / best.n, ink = 0, lim = INK_DISTANCE * INK_DISTANCE;
    for (y = y0; y < y1; y++) {
      for (x = x0; x < x1; x++) {
        i = (y * width + x) * 4;
        var dr = data[i] - r, dg = data[i + 1] - g, db = data[i + 2] - bl;
        if (dr * dr + dg * dg + db * db > lim) ink++;
      }
    }
    return { total: total, ink: ink / total };
  }

  /* A word with no ink where it sits cannot be seen, though it can still be selected and copied. Only words with three
     or more letters or digits count: punctuation and one- or two-letter words can sit outside the sampled band. */
  function isUnseen(stats, text) {
    var letters = (String(text).match(/[\p{L}\p{N}]/gu) || []).length;
    return stats.total >= MIN_INK_PIXELS && letters >= 3 && stats.ink <= MAX_INK_FRACTION;
  }

  /* When most words on a page show no ink, the page probably did not draw (a font pdf.js could not load), so its
     findings are not trusted. */
  function pageUnverified(words, unseen) {
    return words >= 10 && unseen / words > 0.5;
  }

  /* words: in reading order, each { text, hidden, y, size }. Joins neighbouring hidden words on one line. */
  function groupPlaces(words) {
    var places = [];
    var cur = null;
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (!w.hidden) { cur = null; continue; }
      if (cur && Math.abs(w.y - cur.y) <= 0.5 * Math.max(w.size, cur.size)) {
        cur.parts.push(w.text);
      } else {
        cur = { parts: [w.text], y: w.y, size: w.size };
        places.push(cur);
      }
    }
    return places.map(function (p) {
      var text = p.parts.join(" ");
      return { text: text, words: p.parts.length, masked: maskSnippet(text) };
    });
  }

  function rectsOverlap(a, b) {
    return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  }

  function classifyPage(info) {
    /* info: { images: boolean, textItems: number, invisibleText: boolean } */
    if (info.images && info.textItems === 0) return "scan-no-text";
    if (info.images && info.invisibleText) return "scan-ocr";
    if (info.textItems === 0) return "empty";
    return "text";
  }

  var api = {
    splitWords: splitWords,
    maskSnippet: maskSnippet,
    regionStats: regionStats,
    isCovered: isCovered,
    inkStats: inkStats,
    isUnseen: isUnseen,
    pageUnverified: pageUnverified,
    groupPlaces: groupPlaces,
    rectsOverlap: rectsOverlap,
    classifyPage: classifyPage
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PLRedactCore = api;
})(typeof window !== "undefined" ? window : this);
