/* Wording Review core. Pure functions: no DOM, no network, no storage. The same file runs in the page and under
   node --test, and backend/latextools/prose_tells.py is a line-for-line port (a test holds the two to the same counts).

   How a text is scored:
   1. Everything after the reference list is ignored, and citations, math, LaTeX commands, URLs and quoted text are
      blanked: each character is replaced by a space, so every position in the blanked text is the same position in
      the original and a highlight lands on the words the person wrote.
   2. Each rule's patterns run over the blanked text. A hit that overlaps an earlier hit is dropped, tells before
      notes, so one phrase is counted once.
   3. The score is tells per 1,000 words of the remaining text, rounded to one decimal. Notes are listed, not counted.
   The rules are data (prose-rules.json), not code, so the browser and the backend can never disagree about them. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ProseCore = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var REFS = /(^[ \t]*(?:\\section\*?\{[ \t]*)?(?:references|bibliography|works cited|literature cited|reference list)[ \t]*\}?[ \t:]*$)|\\bibliography\{|\\begin\{thebibliography\}|\\printbibliography/im;

  // Spans that are never the author's prose to judge. Order matters: environments before inline math.
  var BLANK = [
    /\\[$&#_%]/g,
    /\\begin\{(equation|align|gather|multline|eqnarray|displaymath|math|verbatim|lstlisting|minted|tabular|tabularx|longtable)\*?\}[\s\S]*?\\end\{\1\*?\}/g,
    /\$\$[\s\S]*?\$\$/g,
    /\\\[[\s\S]*?\\\]/g,
    /\\\([\s\S]*?\\\)/g,
    /\$[^$\n]*\$/g,
    /\\(?:cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|label|url|href|includegraphics|input|include|bibliographystyle|usepackage|documentclass)\*?(?:\[[^\]\n]*\])*\{[^}\n]*\}/g,
    /https?:\/\/[^\s)\]}>]+/g,
    /\[\d+(?:\s*[,–-]\s*\d+)*\]/g,
    /``[^'\n]{1,400}''/g,
    /"[^"\n]{1,400}"/g,
    /“[^”\n]{1,400}”/g,
    /\\[a-zA-Z]+\*?/g,
    /[{}~]/g
  ];

  var TEX = /\\(?:documentclass|usepackage|begin\{|section|subsection|paragraph\{|cite[a-zA-Z]*\{|emph\{|textbf\{|label\{|ref\{|item\b)/;

  function spaces(s) { return s.replace(/[^\n]/g, " "); }

  // The text the rules see: same length as the input, protected spans blanked, curly apostrophes made straight.
  // Unicode spaces become plain spaces (one character each, so positions hold). JavaScript's \s matches them and
  // Python's ASCII mode does not; without this the two ports would count words differently.
  var USPACE = /[\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]/g;

  function normalize(text) { return String(text == null ? "" : text).replace(/\r\n?/g, "\n").replace(USPACE, " "); }

  function blank(text) {
    var t = normalize(text);
    var m = REFS.exec(t);
    if (m) t = t.slice(0, m.index) + spaces(t.slice(m.index));
    // % starts a comment only in LaTeX. In plain text or Word, "94% of the labels" is a percentage.
    if (TEX.test(t)) t = t.replace(/(^|[^\\])(%.*)$/gm, function (all, pre, c) { return pre + spaces(c); });
    for (var i = 0; i < BLANK.length; i++) t = t.replace(BLANK[i], spaces);
    return t.replace(/’/g, "'");
  }

  function countWords(blanked) {
    var n = 0, parts = blanked.split(/\s+/);
    for (var i = 0; i < parts.length; i++) if (/[A-Za-z0-9]/.test(parts[i])) n++;
    return n;
  }

  function round1(x) { return Math.floor(x * 10 + 0.5) / 10; }

  function compile(rules) {
    var out = [];
    for (var i = 0; i < rules.length; i++) {
      var r = rules[i], pats = [];
      for (var j = 0; j < r.patterns.length; j++) pats.push(new RegExp(r.patterns[j], "gi"));
      out.push({ rule: r, index: i, res: pats });
    }
    return out;
  }

  function overlaps(a, list) {
    for (var i = 0; i < list.length; i++) if (a.start < list[i].end && list[i].start < a.end) return true;
    return false;
  }

  function collect(compiled, blanked, level) {
    var hits = [];
    for (var i = 0; i < compiled.length; i++) {
      var c = compiled[i];
      if (c.rule.level !== level) continue;
      for (var j = 0; j < c.res.length; j++) {
        var re = c.res[j], m;
        re.lastIndex = 0;
        while ((m = re.exec(blanked)) !== null) {
          if (m[0].length === 0) { re.lastIndex++; continue; }
          var start = m.index, end = m.index + m[0].length;
          // Patterns anchored on the end of the previous sentence start the hit at the word itself.
          while (start < end && /[.!?\s]/.test(blanked.charAt(start))) start++;
          hits.push({ id: c.rule.id, level: level, ruleIndex: c.index, start: start, end: end });
        }
      }
    }
    hits.sort(function (a, b) {
      return (a.start - b.start) || ((b.end - b.start) - (a.end - a.start)) || (a.ruleIndex - b.ruleIndex);
    });
    return hits;
  }

  function analyze(text, ruleset) {
    var src = normalize(text);
    var blanked = blank(src), compiled = compile(ruleset.rules), kept = [];
    var levels = ["tell", "note"];
    for (var l = 0; l < levels.length; l++) {
      var hits = collect(compiled, blanked, levels[l]);
      for (var h = 0; h < hits.length; h++) if (!overlaps(hits[h], kept)) kept.push(hits[h]);
    }
    kept.sort(function (a, b) { return a.start - b.start; });
    var words = countWords(blanked), tells = 0, notes = 0, byRule = {};
    for (var k = 0; k < kept.length; k++) {
      var x = kept[k];
      x.text = src.slice(x.start, x.end);
      if (x.level === "tell") tells++; else notes++;
      byRule[x.id] = (byRule[x.id] || 0) + 1;
      delete x.ruleIndex;
    }
    return {
      words: words, tells: tells, notes: notes, byRule: byRule, hits: kept,
      per1000: words ? round1(tells * 1000 / words) : 0
    };
  }

  // Plain bands for the result line. Set from a calibration run on published human-written papers (see the test).
  function band(per1000, words) {
    if (words < 150) return "short";
    if (per1000 < 1) return "low";
    if (per1000 < 3) return "some";
    return "high";
  }

  return { blank: blank, countWords: countWords, analyze: analyze, band: band, round1: round1 };
});
