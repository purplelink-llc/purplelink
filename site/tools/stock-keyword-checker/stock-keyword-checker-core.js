/* Stock Keyword Checker core. Pure functions: no DOM, no network, no storage. The same file runs in the page and under node --test.

   Agency facts, each read on the agency's own help page on 17 December 2026 (links on the page):
   - Adobe Stock: up to 49 keywords; the first 10 have the greatest influence on search ranking; each keyword once;
     titles "ideally under 70 characters" (a recommendation, not a limit); no trademarks, brand names or personal info.
   - Shutterstock: 7 to 50 keywords; a title or description up to 2048 characters; no emojis or spam; keywords are
     individual or compound words.
   Everything marked "check" below (plurals, word order, symbols, long phrases) is this tool's own heuristic, not an agency rule. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.StockKeywordChecker = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var AGENCIES = {
    adobe: { id: "adobe", name: "Adobe Stock", maxKeywords: 49, minKeywords: 0, firstN: 10, titleWarn: 70, titleMax: 0 },
    shutterstock: { id: "shutterstock", name: "Shutterstock", maxKeywords: 50, minKeywords: 7, firstN: 0, titleWarn: 0, titleMax: 2048 }
  };

  var IRREGULAR = { men: "man", women: "woman", children: "child", people: "person", feet: "foot", teeth: "tooth", mice: "mouse", geese: "goose", leaves: "leaf", knives: "knife", wives: "wife", lives: "life", shelves: "shelf" };

  // Emoji and pictographs, plus the symbols that carry no meaning in a keyword.
  var EMOJI = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}\u{200D}]/u;
  var SYMBOLS = /[#@$%^&*+=<>{}\[\]\\\/|~`_"“”‘’!?:()]/;
  var EMOJI_ALL = new RegExp(EMOJI.source, "gu");
  var SYMBOLS_ALL = new RegExp(SYMBOLS.source, "g");

  // Splits on commas, semicolons, pipes, tabs and line breaks. Spaces stay inside a keyword.
  function split(text) {
    return String(text || "").split(/[,;|\t\r\n]+/).map(function (k) { return k.replace(/\s+/g, " ").trim(); }).filter(Boolean);
  }

  function words(k) { return k.toLowerCase().replace(/[-‐-―]/g, " ").replace(/[.']/g, "").split(/\s+/).filter(Boolean); }

  function stemWord(w) {
    if (IRREGULAR[w]) return IRREGULAR[w];
    if (w.length > 4 && /ies$/.test(w)) return w.slice(0, -3) + "y";
    if (w.length > 4 && /(ses|xes|zes|ches|shes)$/.test(w)) return w.slice(0, -2);
    if (w.length > 3 && /s$/.test(w) && !/(ss|us|is)$/.test(w)) return w.slice(0, -1);
    return w;
  }

  function keys(k) {
    var w = words(k), s = w.map(stemWord);
    return { norm: w.join(" "), stem: s.join(" "), order: s.slice().sort().join(" ") };
  }

  /* Groups keywords that say the same thing. The first of a group is kept; the others are reported with why. */
  function duplicates(list) {
    var seen = Object.create(null), out = [];
    list.forEach(function (k, i) {
      var ky = keys(k);
      var hit = seen[ky.norm] || seen[ky.stem] || seen["o:" + ky.order];
      if (hit) {
        var kind = hit.norm === ky.norm ? (hit.raw === k ? "exact" : "case or hyphen")
          : hit.stem === ky.stem ? "plural"
          : "word order";
        out.push({ keyword: k, index: i, of: hit.raw, ofIndex: hit.index, kind: kind });
        return;
      }
      var rec = { raw: k, index: i, norm: ky.norm, stem: ky.stem };
      seen[ky.norm] = rec; seen[ky.stem] = rec; seen["o:" + ky.order] = rec;
    });
    return out;
  }

  function charProblems(k) {
    var p = [];
    if (EMOJI.test(k)) p.push("emoji");
    var m = k.replace(EMOJI_ALL, "").match(SYMBOLS);
    if (m) p.push("symbol " + m[0]);
    if (/\d{5,}/.test(k)) p.push("long number (case numbers are not allowed on Shutterstock)");
    return p;
  }

  /* check(): title, keywords text and agency id -> everything the page shows. */
  function check(title, keywordText, agencyId) {
    var a = AGENCIES[agencyId];
    if (!a) throw new Error("unknown agency " + agencyId);
    var t = String(title || "").replace(/\s+/g, " ").trim();
    var list = split(keywordText);
    var findings = [];
    function add(level, source, text) { findings.push({ level: level, source: source, text: text }); }

    // Counts.
    if (list.length > a.maxKeywords) add("error", "rule", a.name + " takes up to " + a.maxKeywords + " keywords. You have " + list.length + ", so " + (list.length - a.maxKeywords) + " must go.");
    if (a.minKeywords && list.length < a.minKeywords) add("error", "rule", a.name + " needs at least " + a.minKeywords + " keywords. You have " + list.length + ".");

    // Title.
    if (t) {
      if (a.titleMax && t.length > a.titleMax) add("error", "rule", "The title is " + t.length + " characters. " + a.name + " allows " + a.titleMax + ".");
      if (a.titleWarn && t.length > a.titleWarn) add("warn", "guidance", "The title is " + t.length + " characters. " + a.name + " says titles are ideally under " + a.titleWarn + ".");
      if (/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(t)) add("error", "rule", "The title has an emoji. " + a.name + " asks for titles free of emojis.");
      if (t.length > 8 && t === t.toUpperCase() && /[A-Z]/.test(t)) add("warn", "check", "The title is all capitals. A plain sentence reads better to buyers.");
    } else {
      add("warn", "check", "No title entered, so the title and first-keyword comparison is skipped.");
    }

    // Duplicates.
    var dups = duplicates(list);
    var exact = dups.filter(function (d) { return d.kind === "exact" || d.kind === "case or hyphen"; });
    var near = dups.filter(function (d) { return d.kind === "plural" || d.kind === "word order"; });
    if (exact.length) add("error", agencyId === "adobe" ? "rule" : "check", (agencyId === "adobe" ? "Adobe Stock says to use each keyword once. " : "") + exact.length + " repeated: " + exact.map(function (d) { return d.keyword; }).join(", ") + ".");
    near.forEach(function (d) {
      add("warn", "check", "\"" + d.keyword + "\" repeats \"" + d.of + "\" (" + d.kind + "). One of them is enough.");
    });

    // Characters.
    list.forEach(function (k) {
      var pr = charProblems(k);
      if (pr.length) add(pr[0] === "emoji" ? "error" : "warn", pr[0] === "emoji" ? "rule" : "check", "\"" + k + "\" has " + pr.join(" and ") + ".");
    });

    // Long phrases: Shutterstock describes keywords as individual or compound words.
    list.forEach(function (k) {
      if (words(k).length >= 4) add("warn", "check", "\"" + k + "\" is " + words(k).length + " words long. Keywords work best as one word or a short pair.");
    });

    // Order (Adobe weights the first 10).
    var firstNote = null;
    if (a.firstN && t) {
      var head = list.slice(0, a.firstN).map(function (k) { return keys(k).stem; });
      var headWords = {};
      head.forEach(function (s) { s.split(" ").forEach(function (w) { headWords[w] = 1; }); });
      var stop = { a: 1, an: 1, the: 1, of: 1, in: 1, on: 1, at: 1, and: 1, with: 1, for: 1, to: 1, by: 1, from: 1, her: 1, his: 1, their: 1, its: 1, is: 1, are: 1 };
      var titleWords = [];
      words(t.replace(/[^\p{L}\p{N}\s'-]/gu, " ")).forEach(function (w) {
        var s = stemWord(w);
        if (!stop[w] && w.length > 2 && titleWords.indexOf(s) === -1) titleWords.push(s);
      });
      var all = {};
      list.forEach(function (k) { keys(k).stem.split(" ").forEach(function (w) { all[w] = 1; }); });
      var late = titleWords.filter(function (w) { return !headWords[w] && all[w]; });
      var absent = titleWords.filter(function (w) { return !all[w]; });
      if (late.length) add("warn", "check", "Words from the title that appear only after keyword " + a.firstN + ": " + late.join(", ") + ". Adobe Stock says the first " + a.firstN + " have the greatest influence, so consider moving them up.");
      if (absent.length) add("info", "check", "Words in the title that are not in any keyword: " + absent.join(", ") + ". Add them if they describe the picture.");
      firstNote = a.firstN;
    }

    // Cleaned list: exact repeats, symbols and emoji out, kept in the buyer's order, cut to the limit.
    function clean(dropNear) {
      var drop = Object.create(null);
      dups.forEach(function (d) { if (d.kind === "exact" || d.kind === "case or hyphen" || dropNear) drop[d.index] = 1; });
      var out = [];
      list.forEach(function (k, i) {
        if (drop[i]) return;
        var c = k.replace(EMOJI_ALL, "").replace(SYMBOLS_ALL, " ").replace(/\s+/g, " ").trim().toLowerCase();
        if (c) out.push(c);
      });
      return { kept: out.slice(0, a.maxKeywords), cut: out.slice(a.maxKeywords) };
    }

    return {
      agency: a, title: t, keywords: list, titleLength: t.length, findings: findings, duplicates: dups, firstN: firstNote,
      clean: clean(false), cleanStrict: clean(true)
    };
  }

  return { AGENCIES: AGENCIES, split: split, stemWord: stemWord, duplicates: duplicates, check: check };
});
