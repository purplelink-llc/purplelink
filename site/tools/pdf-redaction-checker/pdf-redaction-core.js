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

  /* A word whose box lies mostly outside the drawn page cannot be seen, but it is still in the file. This is how a
     page cropped to hide part of it (the CropBox) leaks: the cropped-off text can be selected, copied and searched.
     Text placed past the page edge is the same case. rect is in canvas pixels. */
  function isOffPage(rect, width, height) {
    var w = rect.x1 - rect.x0, h = rect.y1 - rect.y0;
    if (!(w > 0) || !(h > 0)) return false;
    var iw = Math.max(0, Math.min(width, rect.x1) - Math.max(0, rect.x0));
    var ih = Math.max(0, Math.min(height, rect.y1) - Math.max(0, rect.y0));
    return (iw * ih) / (w * h) < 0.5;
  }

  /* The text a page draws outside its visible area. pdf.js leaves such text out of getTextContent, but the operator
     list still draws it (clipped), so a run of drawn text whose letters never appear in the page's visible text was
     drawn off the page: cropped off, or placed past the edge. Letters only, lower case and NFKC, so spacing,
     ligatures and line breaks do not matter. Runs of fewer than 6 letters are left out. runs: strings from the
     operator list; visible: the getTextContent strings. Returns the runs, trimmed. */
  function letterKey(s) {
    return String(s).normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
  }
  /* A place made of fewer than 6 letters and digits is left out: journals and PDF tools put tiny markers such as
     "10B" on their pages, and an SSN or a name is longer. */
  function longEnough(text) {
    return letterKey(text).length >= 6;
  }
  function outsideRuns(runs, visible) {
    var seen = letterKey(visible.join(""));
    var out = [];
    runs.forEach(function (r) {
      var k = letterKey(r);
      if (k.length >= 6 && seen.indexOf(k) === -1) out.push(String(r).replace(/\s+/g, " ").trim());
    });
    return out;
  }

  /* Text under 2 points (about 0.7 mm) cannot be read on the page or in print but copies like any other text. Words
     of three or more letters or digits only, as in isUnseen. sizePt is the font size in PDF points. */
  var TINY_PT = 2;
  function isTiny(sizePt, text) {
    var letters = (String(text).match(/[\p{L}\p{N}]/gu) || []).length;
    return sizePt > 0 && sizePt < TINY_PT && letters >= 3;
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
    isOffPage: isOffPage,
    isTiny: isTiny,
    outsideRuns: outsideRuns,
    longEnough: longEnough,
    classifyPage: classifyPage
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PLRedactCore = api;
})(typeof window !== "undefined" ? window : this);
