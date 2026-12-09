/* arXiv LaTeX Cleaner core. Pure functions: no DOM, no network, no storage.
   The same file runs in the page and under node --test.

   What it removes follows two sources, read on 9 December 2026:
   - arXiv, "Considerations for TeX Submissions" (info.arxiv.org/help/submit_tex.html): do not include auxiliary or
     output files (.aux, .log, .toc, .lot, .lof, .dvi, .ps, .pdf of the paper), backup files or unused figures; .bbl and
     .ind files are the exception and should stay.
   - arXiv, "Why TeX?" (info.arxiv.org/help/faq/whytex.html): self-comments in the source should probably come out
     before you submit.
   The rule of thumb everywhere below: when the cleaner is not sure a change is safe, it leaves the text alone and
   says so. A comment left in is harmless; a deleted \fi or figure breaks the build. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ArxivCleaner = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Environments whose body is read verbatim, so a % inside them is text, not a comment.
  var VERBATIM = ["verbatim", "verbatim*", "Verbatim", "Verbatim*", "BVerbatim", "LVerbatim", "lstlisting", "minted",
    "alltt", "filecontents", "filecontents*", "comment"];
  var DEFINERS = /\\(?:(?:re)?newcommand|providecommand|DeclareRobustCommand|def|let|gdef|edef|xdef|NewDocumentCommand|RenewDocumentCommand|ProvideDocumentCommand|DeclareDocumentCommand|newenvironment|renewenvironment)\*?\s*\{?\s*$/;

  // Build and output files arXiv says not to include. The paper's own .pdf/.ps are matched by name in plan().
  var AUX_EXT = [".aux", ".log", ".out", ".toc", ".lof", ".lot", ".blg", ".bcf", ".run.xml", ".fls", ".fdb_latexmk",
    ".synctex.gz", ".synctex", ".synctex(busy)", ".dvi", ".xdv", ".nav", ".snm", ".vrb", ".idx", ".ilg", ".glo",
    ".glg", ".acn", ".acr", ".alg", ".lol", ".loa", ".thm", ".spl"];
  var IMAGE_EXT = [".pdf", ".png", ".jpg", ".jpeg", ".eps", ".ps", ".svg", ".gif", ".tif", ".tiff", ".mps"];
  var GRAPHICS_TRY = ["", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".mps", ".PDF", ".PNG", ".JPG", ".JPEG", ".EPS"];

  function ext(p) {
    var name = p.split("/").pop().toLowerCase();
    for (var i = 0; i < AUX_EXT.length; i++) if (name.slice(-AUX_EXT[i].length) === AUX_EXT[i]) return AUX_EXT[i];
    var dot = name.lastIndexOf(".");
    return dot > 0 ? name.slice(dot) : "";
  }

  // Index of the first unescaped % in s at or after `from`, or -1. A % after an odd run of backslashes is \%.
  function findComment(s, from) {
    for (var i = from || 0; i < s.length; i++) {
      if (s.charAt(i) !== "%") continue;
      var n = 0, j = i - 1;
      while (j >= 0 && s.charAt(j) === "\\") { n++; j--; }
      if (n % 2 === 0) return i;
    }
    return -1;
  }

  // Index just past the brace group that opens at s[open] === "{", or -1 when it does not close on this text.
  function closeBrace(s, open) {
    var depth = 0;
    for (var i = open; i < s.length; i++) {
      var c = s.charAt(i);
      if (c === "\\") { i++; continue; }
      if (c === "{") depth++;
      else if (c === "}") { depth--; if (depth === 0) return i + 1; }
    }
    return -1;
  }

  /* Protect inline verbatim spans on one line: \verb|..|, \lstinline|..|, \url{..}, \href{url}. One scan from left to
     right: each span is swapped for a sentinel as soon as it is found, so a % inside it can never be read as the start
     of a comment, and the scan stops at the first real comment. The original spans are pushed onto `store`. */
  var INLINE = /\\(?:verb\*?|lstinline|mintinline\{[^}]*\}|url|href|path)(?![a-zA-Z@])/g;
  function protectInline(line, store) {
    var out = line, m;
    INLINE.lastIndex = 0;
    while ((m = INLINE.exec(out))) {
      var c = findComment(out);
      if (c >= 0 && c < m.index) break;
      var at = m.index + m[0].length, end = -1;
      var ws = at;
      while (out.charAt(ws) === " " || out.charAt(ws) === "\t") ws++;
      var d = out.charAt(at);
      if (/^\\(?:url|href|path)/.test(m[0]) || (/^\\(?:lstinline|mintinline)/.test(m[0]) && out.charAt(ws) === "{")) {
        if (out.charAt(ws) === "{") end = closeBrace(out, ws);
      } else if (d && !/[a-zA-Z\s{*]/.test(d)) {
        var close = out.indexOf(d, at + 1);
        if (close >= 0) end = close + 1;
      }
      if (end < 0) continue;
      store.push(out.slice(m.index, end));
      var tok = "\u0000" + (store.length - 1) + "\u0000";
      out = out.slice(0, m.index) + tok + out.slice(end);
      INLINE.lastIndex = m.index + tok.length;
    }
    return out;
  }

  function restore(s, store) {
    var prev;
    do { prev = s; s = s.replace(/\u0000(\d+)\u0000/g, function (_, n) { return store[+n]; }); } while (s !== prev);
    return s;
  }

  function beginRe(env) { return "\\begin{" + env + "}"; }

  /* Remove text[start, end). When the span fills its whole line (only spaces around it), the line goes too, so no
     empty line is left behind: in TeX an empty line is a paragraph break. */
  function cutSpan(text, start, end) {
    var ls = text.lastIndexOf("\n", start - 1) + 1;
    var le = text.indexOf("\n", end);
    if (le < 0) le = text.length;
    if (!text.slice(ls, start).trim() && !text.slice(end, le).trim()) {
      if (le < text.length) return text.slice(0, ls) + text.slice(le + 1);
      return text.slice(0, ls > 0 ? ls - 1 : 0).replace(/\r$/, "");
    }
    return text.slice(0, start) + text.slice(end);
  }

  /* Clean one .tex file. opts: { comments: true, commentEnv: true, iffalse: true, commands: ["todo"] }
     Returns { text, counts: { comments, commentEnvs, iffalse, commands }, kept: [string] } */
  function cleanTex(src, opts) {
    opts = opts || {};
    var doComments = opts.comments !== false, doEnv = opts.commentEnv !== false, doIf = opts.iffalse !== false;
    var commands = (opts.commands || ["todo"]).map(function (c) { return String(c).replace(/^\\/, "").trim(); })
      .filter(function (c) { return /^[a-zA-Z@]+$/.test(c); });
    var counts = { comments: 0, commentEnvs: 0, iffalse: 0, commands: 0 }, kept = [];
    var store = [];
    var src2 = String(src == null ? "" : src);
    var nl = /\r\n/.test(src2) ? "\r\n" : "\n";
    var lines = src2.split(/\r?\n/);
    var out = [], inEnv = null, rawBuf = [];
    var token = function (s) { store.push(s); return "\u0000" + (store.length - 1) + "\u0000"; };

    for (var li = 0; li < lines.length; li++) {
      var line = lines[li];
      if (inEnv) {
        var endTag = "\\end{" + inEnv + "}", e = line.indexOf(endTag);
        if (e < 0) { rawBuf.push(line); continue; }
        var tail = protectInline(line.slice(e + endTag.length), store), head0 = out.pop();
        var tc = doComments ? findComment(tail) : -1;
        if (tc >= 0) { if (tail.length > tc + 1) counts.comments++; tail = tail.slice(0, tc) + "%"; }
        if (inEnv === "comment" && doEnv) {
          counts.commentEnvs++;
          var joined = head0.replace(/\s+$/, "") + tail;
          if (joined.trim()) out.push(joined);
        } else {
          rawBuf.push(line.slice(0, e + endTag.length));
          out.push(head0 + token(rawBuf.join(nl)) + tail);
        }
        inEnv = null; rawBuf = [];
        continue;
      }
      var p = protectInline(line, store);
      var cut = findComment(p), opened = null, at = -1;
      VERBATIM.forEach(function (env) {
        var k = p.indexOf("\\begin{" + env + "}");
        if (k >= 0 && (cut < 0 || k < cut) && (at < 0 || k < at)) { at = k; opened = env; }
      });
      if (opened) {
        var head = p.slice(0, at), rest = p.slice(at), endTag2 = "\\end{" + opened + "}", e2 = rest.indexOf(endTag2);
        if (e2 < 0) { out.push(head); rawBuf = [rest]; inEnv = opened; continue; }
        if (opened === "comment" && doEnv) { counts.commentEnvs++; p = head + rest.slice(e2 + endTag2.length); }
        else p = head + token(rest.slice(0, e2 + endTag2.length)) + rest.slice(e2 + endTag2.length);
        if (!p.trim()) continue;
        cut = findComment(p);
      }
      if (doComments && cut >= 0) {
        var before = p.slice(0, cut), after = p.slice(cut + 1);
        if (!before.trim()) { counts.comments++; continue; }
        if (after.length) counts.comments++;
        p = before + "%";
      }
      out.push(p);
    }
    if (inEnv) {
      kept.push("\\begin{" + inEnv + "} has no matching \\end{" + inEnv + "}, so the text from there on was left as is.");
      out.push(out.pop() + rawBuf.join(nl));
    }

    var text = out.join(nl);

    if (doIf) {
      var ifRe = /\\iffalse(?![a-zA-Z@])([\s\S]*?)\\fi(?![a-zA-Z@])/g, m, skipped = 0;
      while ((m = ifRe.exec(text))) {
        if (/\\(?:if[a-zA-Z@]*|else|or)(?![a-zA-Z@])/.test(m[1])) { skipped++; continue; }
        text = cutSpan(text, m.index, m.index + m[0].length);
        counts.iffalse++;
        ifRe.lastIndex = Math.max(0, m.index - 1);
      }
      if (skipped) kept.push(skipped + " \\iffalse block" + (skipped > 1 ? "s" : "") + " with another \\if or an \\else inside " + (skipped > 1 ? "were" : "was") + " left in place.");
    }

    commands.forEach(function (name) {
      var re = new RegExp("\\\\" + name + "(?![a-zA-Z@])\\*?", "g"), m;
      while ((m = re.exec(text))) {
        if (DEFINERS.test(text.slice(Math.max(0, m.index - 40), m.index))) continue;
        var i = m.index + m[0].length;
        while (/[ \t]/.test(text.charAt(i))) i++;
        if (text.charAt(i) === "[") {
          var depth = 0, j = i;
          for (; j < text.length; j++) {
            if (text.charAt(j) === "[") depth++;
            else if (text.charAt(j) === "]") { depth--; if (!depth) break; }
          }
          if (j >= text.length) continue;
          i = j + 1;
          while (/[ \t]/.test(text.charAt(i))) i++;
        }
        if (text.charAt(i) !== "{") continue;
        var end = closeBrace(text, i);
        if (end < 0) continue;
        text = cutSpan(text, m.index, end);
        counts.commands++;
        re.lastIndex = Math.max(0, m.index - 1);
      }
    });

    // Runs of blank lines become one: more than one blank line is still one paragraph break, so the output is the same.
    text = text.replace(new RegExp("(?:" + escRe(nl) + "[ \\t]*){3,}", "g"), nl + nl);
    text = restore(text, store);
    return { text: text, counts: counts, kept: kept };
  }

  function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

  function norm(p) {
    var parts = [];
    String(p).replace(/\\/g, "/").split("/").forEach(function (seg) {
      if (!seg || seg === ".") return;
      if (seg === "..") parts.pop(); else parts.push(seg);
    });
    return parts.join("/");
  }

  function args(text, cmd) {
    // Every brace argument of \cmd (with optional [..] and *), as raw strings.
    var re = new RegExp("\\\\" + cmd + "(?![a-zA-Z@])\\*?\\s*(?:\\[[^\\]]*\\]\\s*)*\\{([^{}]*)\\}", "g"), m, out = [];
    while ((m = re.exec(text))) out.push(m[1].trim());
    return out;
  }

  /* Plan the cleaned project. files: { path: { text?: string, size: number } } where text is given for .tex, .sty,
     .cls and .bib files. Returns { roots, rows: [{ path, action: "keep"|"remove", reason, cleaned? }], notes } */
  function plan(files, opts) {
    opts = opts || {};
    var paths = Object.keys(files);
    var notes = [];
    // A zip of one folder: treat that folder as the project root.
    var prefix = "";
    var visible = paths.filter(function (p) { return !/(^|\/)(__MACOSX|\.[^/]+)(\/|$)/.test(p); });
    var tops = {};
    visible.forEach(function (p) { tops[p.split("/")[0]] = true; });
    var topNames = Object.keys(tops);
    if (topNames.length === 1 && visible.every(function (p) { return p.indexOf("/") > 0; })) prefix = topNames[0] + "/";
    var rel = function (p) { return p.indexOf(prefix) === 0 ? p.slice(prefix.length) : p; };
    var byRel = {};
    paths.forEach(function (p) { byRel[rel(p)] = p; });
    var lower = {};
    Object.keys(byRel).forEach(function (r) { lower[r.toLowerCase()] = r; });

    var cleaned = {};
    paths.forEach(function (p) {
      if (ext(p) === ".tex" && typeof files[p].text === "string") cleaned[p] = cleanTex(files[p].text, opts);
    });
    var texOf = function (p) { return cleaned[p] ? cleaned[p].text : (files[p] && files[p].text) || ""; };

    var roots = paths.filter(function (p) {
      return cleaned[p] && /\\documentclass/.test(texOf(p)) && !/(^|\/)(__MACOSX|\.[^/]+)\//.test(p);
    });
    if (!roots.length) notes.push("No .tex file with \\documentclass was found, so no files were marked unused.");

    var usedTex = {}, usedOther = {}, macroTex = false, macroImg = false, graphicspath = [""];
    var find = function (name, tries, base) {
      for (var b = 0; b < base.length; b++) for (var t = 0; t < tries.length; t++) {
        var r = norm(base[b] + name + tries[t]);
        if (byRel[r]) return byRel[r];
        if (lower[r.toLowerCase()]) return byRel[lower[r.toLowerCase()]];
      }
      return null;
    };
    var queue = roots.slice();
    roots.forEach(function (r) { usedTex[r] = true; });
    while (queue.length) {
      var cur = queue.shift(), t = texOf(cur);
      var gp = /\\graphicspath\s*\{((?:\s*\{[^{}]*\})+)\s*\}/g, gm;
      while ((gm = gp.exec(t))) gm[1].replace(/\{([^{}]*)\}/g, function (_, d) {
        d = d.trim(); if (d && graphicspath.indexOf(d) < 0) graphicspath.push(d.replace(/\/?$/, "/")); return _;
      });
      ["input", "include", "subfile", "includestandalone", "InputIfFileExists", "loadglsentries"].forEach(function (c) {
        args(t, c).forEach(function (a) {
          if (/[\\#]/.test(a)) { macroTex = true; return; }
          var hit = find(a, ["", ".tex"], [""]);
          if (hit && !usedTex[hit]) {
            if (cleaned[hit]) { usedTex[hit] = true; queue.push(hit); } else usedOther[hit] = true;
          }
        });
      });
      var im = /\\(?:sub)?import\*?\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, imm;
      while ((imm = im.exec(t))) {
        var hit2 = find(imm[1].trim().replace(/\/?$/, "/") + imm[2].trim(), ["", ".tex"], [""]);
        if (hit2 && cleaned[hit2] && !usedTex[hit2]) { usedTex[hit2] = true; queue.push(hit2); }
      }
      ["includegraphics", "includesvg", "includepdf", "epsfig", "psfig", "epsfbox"].forEach(function (c) {
        args(t, c).forEach(function (a) {
          if (/[\\#]/.test(a)) { macroImg = true; return; }
          a = a.replace(/^file=/, "").split(",")[0].trim();
          var hit = find(a, GRAPHICS_TRY.concat([".svg"]), graphicspath);
          if (hit) usedOther[hit] = true;
        });
      });
    }

    var rootNames = roots.map(function (r) { return rel(r).replace(/\.tex$/i, ""); });
    var rows = paths.filter(function (p) { return !/\/$/.test(p); }).sort().map(function (p) {
      var r = rel(p), name = r.split("/").pop(), e = ext(p), row = { path: p, action: "keep", reason: "" };
      if (/(^|\/)__MACOSX\//.test(p)) { row.action = "remove"; row.reason = "Mac zip metadata"; }
      else if (/(^|\/)\.[^/]+/.test(r)) { row.action = "remove"; row.reason = "Hidden file"; }
      else if (/~$|\.bak$|\.backup$|\.swp$/i.test(name)) { row.action = "remove"; row.reason = "Backup file"; }
      else if (AUX_EXT.indexOf(e) >= 0) { row.action = "remove"; row.reason = "Build file (" + e + ")"; }
      else if ((e === ".pdf" || e === ".ps") && rootNames.indexOf(r.replace(/\.(pdf|ps)$/i, "")) >= 0) {
        row.action = "remove"; row.reason = "Compiled output of " + r.replace(/\.(pdf|ps)$/i, ".tex");
      } else if (e === ".bbl" || e === ".ind") { row.reason = "arXiv uses this file"; }
      else if (e === ".bib") { row.reason = "Bibliography source"; }
      else if ([".sty", ".cls", ".bst", ".bbx", ".cbx", ".def", ".cfg", ".clo"].indexOf(e) >= 0) { row.reason = "Style file"; }
      else if (e === ".tex" && cleaned[p]) {
        row.cleaned = cleaned[p];
        if (roots.length && !usedTex[p] && !macroTex) { row.action = "remove"; row.reason = "Not reached from the main .tex"; }
        else row.reason = roots.indexOf(p) >= 0 ? "Main file" : "Included";
      } else if (IMAGE_EXT.indexOf(e) >= 0 && roots.length) {
        if (usedOther[p]) row.reason = "Used figure";
        else if (macroImg) row.reason = "Kept: some figure paths use macros";
        else { row.action = "remove"; row.reason = "Figure not used by any \\includegraphics"; }
      } else if (e !== ".tex") { row.reason = "Not used by LaTeX here: check that arXiv needs it"; }
      return row;
    });
    if (macroTex) notes.push("Some \\input paths are built with macros, so every .tex file was kept.");
    if (macroImg) notes.push("Some figure paths are built with macros, so every image was kept.");
    if (roots.length > 1) notes.push("Found " + roots.length + " files with \\documentclass. arXiv compiles each one, so check that only your paper has it.");
    return { prefix: prefix, roots: roots, rows: rows, notes: notes };
  }

  function total(counts) { return counts.comments + counts.commentEnvs + counts.iffalse + counts.commands; }

  return { VERBATIM: VERBATIM, AUX_EXT: AUX_EXT, findComment: findComment, cleanTex: cleanTex, plan: plan,
    ext: ext, norm: norm, total: total };
});
