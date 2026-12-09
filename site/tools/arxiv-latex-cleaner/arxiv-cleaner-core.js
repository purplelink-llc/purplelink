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
  var INLINE = /\\(?:verb\*?|lstinline|mintinline|url|href|path)(?![a-zA-Z@])/g;

  // Index just past the [..] group that opens at s[i] === "[", or -1. Braces inside (as in width=\textwidth) are skipped.
  function closeBracket(s, i) {
    var depth = 0;
    for (var j = i; j < s.length; j++) {
      var c = s.charAt(j);
      if (c === "\\") { j++; continue; }
      if (c === "{") { var e = closeBrace(s, j); if (e < 0) return -1; j = e - 1; continue; }
      if (c === "[") depth++;
      else if (c === "]") { depth--; if (!depth) return j + 1; }
    }
    return -1;
  }

  function protectInline(line, store) {
    var out = line, m;
    INLINE.lastIndex = 0;
    while ((m = INLINE.exec(out))) {
      var c = findComment(out);
      if (c >= 0 && c < m.index) break;
      var cmd = m[0], at = m.index + cmd.length, end = -1;
      var skipWs = function (i) { while (out.charAt(i) === " " || out.charAt(i) === "\t") i++; return i; };
      if (/^\\(?:url|href|path)$/.test(cmd)) {
        var o = skipWs(at);
        if (out.charAt(o) === "{") end = closeBrace(out, o);
      } else {
        var i = at;
        if (cmd !== "\\verb" && cmd !== "\\verb*") {
          i = skipWs(i);
          if (out.charAt(i) === "[") { i = closeBracket(out, i); if (i < 0) continue; i = skipWs(i); }
          if (cmd === "\\mintinline") {
            if (out.charAt(i) !== "{") continue;
            i = closeBrace(out, i); if (i < 0) continue;
            i = skipWs(i);
          }
        }
        var d = out.charAt(i);
        if (d === "{" && cmd !== "\\verb" && cmd !== "\\verb*") end = closeBrace(out, i);
        else if (d && !/[a-zA-Z\s*{]/.test(d)) {
          var close = out.indexOf(d, i + 1);
          if (close >= 0) end = close + 1;
        }
      }
      if (end < 0) continue;
      store.push(out.slice(m.index, end));
      var tok = "\u0000" + (store.length - 1) + "\u0000";
      out = out.slice(0, m.index) + tok + out.slice(end);
      INLINE.lastIndex = m.index + tok.length;
    }
    return out;
  }

  /* Environments a project defines as verbatim: \lstnewenvironment, \DefineVerbatimEnvironment, \newtcblisting,
     \NewTCBListing, \newminted (which names its environment <lang>code unless given a name), and a \newenvironment
     whose begin code starts \verbatim, \Verbatim or \lstlisting. */
  function detectVerbatim(text) {
    var found = [], add = function (n) { n = String(n).trim(); if (n && found.indexOf(n) < 0) found.push(n); }, m;
    var t = String(text || "");
    var res = [
      /\\lstnewenvironment\s*\{([^{}]+)\}/g,
      /\\(?:Define|Recustom|Custom)VerbatimEnvironment\s*\{([^{}]+)\}/g,
      /\\(?:new|renew)tcblisting\s*(?:\[[^\]]*\]\s*)?\{([^{}]+)\}/g,
      /\\(?:New|Renew|Declare|Provide)TCBListing\s*(?:\[[^\]]*\]\s*)?\{([^{}]+)\}/g,
      /\\newminted\s*\[([^\]]+)\]/g,
      /\\newenvironment\s*\{([^{}]+)\}\s*(?:\[[^\]]*\]\s*)*\{\s*\\(?:verbatim|Verbatim|lstlisting|minted)\b/g
    ];
    res.forEach(function (re) { while ((m = re.exec(t))) add(m[1]); });
    var nm = /\\newminted\s*\{([^{}]+)\}/g;
    while ((m = nm.exec(t))) add(m[1] + "code");
    return found;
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

  /* Remove an \iffalse ... \fi block. TeX skips the spaces and the line end after \fi (it is a control word), so
     those go too; when the block ends its line, a % takes its place, which keeps a following blank line a paragraph
     break and joins the next line on as TeX would. A block that fills whole lines goes with its lines. */
  function cutIf(text, start, end) {
    var ls = text.lastIndexOf("\n", start - 1) + 1;
    var j = end;
    while (text.charAt(j) === " " || text.charAt(j) === "\t") j++;
    var atEol = j >= text.length || text.charAt(j) === "\n" || text.slice(j, j + 2) === "\r\n";
    if (!text.slice(ls, start).trim() && atEol) return cutSpan(text, start, end);
    if (atEol) return text.slice(0, start) + (j >= text.length ? "" : "%") + text.slice(j);
    return text.slice(0, start) + text.slice(j);
  }

  /* Clean one .tex file. opts: { comments: true, commentEnv: true, iffalse: true, commands: ["todo"], verbatim: [] }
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
    var envs = VERBATIM.concat((opts.verbatim || []).map(function (v) { return String(v).trim(); })
      .filter(function (v) { return /^[a-zA-Z@*]+$/.test(v) && VERBATIM.indexOf(v) < 0; }));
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
      envs.forEach(function (env) {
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
        text = cutIf(text, m.index, m.index + m[0].length);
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

  function dirOf(p) { var i = p.lastIndexOf("/"); return i < 0 ? "" : p.slice(0, i + 1); }

  /* Every use of \cmd in text. Each is parsed as \cmd*[opts][opts]{arg} (or, when braceless is set, \cmd name as in
     \input intro). Braces inside a file name, as in {plot.v2}.png, are dropped. Returns { args, failed }. */
  function refs(text, cmd, braceless, count) {
    var re = new RegExp("\\\\" + cmd + "(?![a-zA-Z@])", "g"), m, out = [], failed = 0;
    count = count || 1;
    while ((m = re.exec(text))) {
      var i = m.index + m[0].length, got = [];
      if (text.charAt(i) === "*") i++;
      var ws = function () { while (/\s/.test(text.charAt(i))) i++; };
      ws();
      while (text.charAt(i) === "[") { var e = closeBracket(text, i); if (e < 0) break; i = e; ws(); }
      for (var k = 0; k < count; k++) {
        ws();
        if (text.charAt(i) === "{") {
          var end = closeBrace(text, i);
          if (end < 0) break;
          got.push(text.slice(i + 1, end - 1).replace(/[{}]/g, "").trim());
          i = end;
        } else if (braceless && k === 0) {
          var bm = /^[^\s{}\\%]+/.exec(text.slice(i));
          if (!bm) break;
          got.push(bm[0]);
          i += bm[0].length;
        } else break;
      }
      if (got.length === count) out.push(count === 1 ? got[0] : got);
      else failed++;
    }
    return { args: out, failed: failed };
  }

  var INPUTS = ["input", "include", "subfile", "includestandalone", "InputIfFileExists", "loadglsentries", "subfileinclude"];
  var GRAPHICS = ["includegraphics", "includesvg", "includepdf", "epsfig", "psfig", "epsfbox", "includemedia", "overpic"];
  var STYLE_EXT = [".sty", ".cls", ".bst", ".bbx", ".cbx", ".def", ".cfg", ".clo"];

  /* Plan the cleaned project. files: { path: { text?: string, size: number, unreadable?: bool } } where text is given
     for .tex, .sty, .cls and .bib files, and unreadable marks one of those that is not UTF-8.
     Returns { prefix, roots, rows: [{ path, action: "keep"|"remove", reason, cleaned? }], notes, verbatim }

     The rule: a file is marked to leave out only when the cleaner is sure nothing uses it. Any \input or figure it
     cannot parse, or a path that does not resolve while a file of that name is in the project, keeps every file of
     that kind, with a note saying why. */
  function plan(files, opts) {
    opts = opts || {};
    var paths = Object.keys(files).filter(function (p) { return !/\/$/.test(p); });
    var notes = [];
    var junk = function (p) { return /(^|\/)(__MACOSX|\.[^/]+)(\/|$)/.test(p); };
    var prefix = "";
    var visible = paths.filter(function (p) { return !junk(p); });
    var tops = {};
    visible.forEach(function (p) { tops[p.split("/")[0]] = true; });
    if (Object.keys(tops).length === 1 && visible.length && visible.every(function (p) { return p.indexOf("/") > 0; })) {
      prefix = Object.keys(tops)[0] + "/";
    }
    var rel = function (p) { return p.indexOf(prefix) === 0 ? p.slice(prefix.length) : p; };
    var byRel = {}, lower = {}, byBase = {};
    paths.forEach(function (p) {
      if (junk(p)) return;
      var r = rel(p);
      byRel[r] = p; lower[r.toLowerCase()] = p;
      var base = r.split("/").pop().toLowerCase();
      byBase[base] = true;
      byBase[base.replace(/\.[^.]+$/, "")] = true;
    });

    // Text files that can be read, and those that could not be decoded.
    var unreadable = paths.filter(function (p) { return files[p].unreadable && !junk(p); });
    var textOf = {};
    paths.forEach(function (p) { if (typeof files[p].text === "string" && !junk(p)) textOf[p] = files[p].text; });
    var verbatim = (opts.verbatim || []).slice();
    Object.keys(textOf).forEach(function (p) {
      detectVerbatim(textOf[p]).forEach(function (v) { if (verbatim.indexOf(v) < 0) verbatim.push(v); });
    });
    var copts = {};
    Object.keys(opts).forEach(function (k) { copts[k] = opts[k]; });
    copts.verbatim = verbatim;
    var cleaned = {};
    Object.keys(textOf).forEach(function (p) { if (ext(p) === ".tex") cleaned[p] = cleanTex(textOf[p], copts); });
    var texOf = function (p) { return cleaned[p] ? cleaned[p].text : textOf[p] || ""; };

    var roots = Object.keys(cleaned).filter(function (p) { return /\\documentclass(?![a-zA-Z@])/.test(texOf(p)); }).sort();
    var unsureTex = null, unsureImg = null;
    if (!roots.length) notes.push("No .tex file with \\documentclass was found, so no .tex file or figure is marked unused.");
    if (unreadable.length) {
      unsureTex = unsureImg = rel(unreadable[0]) + " is not UTF-8 text, so it was not read or changed";
      notes.push(plural(unreadable.length, "text file is", "text files are") + " not UTF-8 (" +
        unreadable.slice(0, 3).map(rel).join(", ") + "). " + (unreadable.length === 1 ? "It goes" : "They go") +
        " into the zip unchanged, and every .tex file and figure is kept.");
    }

    // \graphicspath from every readable text file, before any figure is resolved.
    var gpaths = [""];
    Object.keys(textOf).forEach(function (p) {
      var t = cleaned[p] ? cleaned[p].text : textOf[p], gm, gp = /\\graphicspath\s*\{((?:\s*\{[^{}]*\})+)\s*\}/g;
      while ((gm = gp.exec(t))) gm[1].replace(/\{([^{}]*)\}/g, function (_, d) {
        d = d.trim(); if (d) { d = d.replace(/\/?$/, "/"); if (gpaths.indexOf(d) < 0) gpaths.push(d); } return _;
      });
    });

    var find = function (name, tries, bases) {
      for (var b = 0; b < bases.length; b++) for (var t = 0; t < tries.length; t++) {
        var r = norm(bases[b] + name + tries[t]);
        if (byRel[r]) return byRel[r];
        if (lower[r.toLowerCase()]) return lower[r.toLowerCase()];
      }
      return null;
    };
    // An unresolved name only matters when a file with that name is somewhere in the project (else it comes from
    // the TeX installation, like glyphtounicode, or is missing in the original too).
    var inProject = function (name) {
      var base = name.split("/").pop().toLowerCase();
      return !!(byBase[base] || byBase[base.replace(/\.[^.]+$/, "")]);
    };

    var usedTex = {}, usedOther = {};
    var queue = roots.map(function (r) { return { p: r, base: dirOf(rel(r)) }; });
    roots.forEach(function (r) { usedTex[r] = true; });
    var figureScan = function (t, bases, from) {
      GRAPHICS.forEach(function (c) {
        var got = refs(t, c, false);
        if (got.failed && !unsureImg) unsureImg = "a \\" + c + " in " + from + " could not be read";
        got.args.forEach(function (a) {
          if (/[\\#]/.test(a)) { if (!unsureImg) unsureImg = "the figure path " + a + " in " + from + " is built with a macro"; return; }
          a = a.replace(/^file=/, "").split(",")[0].trim();
          var all = [];
          bases.forEach(function (b) { gpaths.forEach(function (g) { all.push(b + g); all.push(g); }); });
          var hit = find(a, GRAPHICS_TRY.concat([".svg"]), all);
          if (hit) usedOther[hit] = true;
          else if (inProject(a) && !unsureImg) unsureImg = "the figure " + a + " in " + from + " did not resolve to one file";
        });
      });
    };
    while (queue.length) {
      var cur = queue.shift(), t = texOf(cur.p), from = rel(cur.p);
      var bases = [cur.base, dirOf(rel(cur.p)), ""];
      INPUTS.forEach(function (c) {
        var got = refs(t, c, c === "input" || c === "include");
        if (got.failed && !unsureTex) unsureTex = "a \\" + c + " in " + from + " could not be read";
        got.args.forEach(function (a) {
          if (/[\\#]/.test(a)) { if (!unsureTex) unsureTex = "the path " + a + " in " + from + " is built with a macro"; return; }
          var hit = find(a, ["", ".tex"], bases);
          if (!hit) { if (inProject(a) && !unsureTex) unsureTex = a + " in " + from + " did not resolve to one file"; return; }
          if (cleaned[hit]) { if (!usedTex[hit]) { usedTex[hit] = true; queue.push({ p: hit, base: cur.base }); } }
          else usedOther[hit] = true;
        });
      });
      ["import", "subimport", "inputfrom", "subinputfrom", "includefrom", "subincludefrom"].forEach(function (c) {
        var got = refs(t, c, false, 2);
        if (got.failed && !unsureTex) unsureTex = "a \\" + c + " in " + from + " could not be read";
        got.args.forEach(function (pair) {
          var d = pair[0].replace(/\/?$/, "/"), f = pair[1];
          if (/[\\#]/.test(d + f)) { if (!unsureTex) unsureTex = "an \\" + c + " path in " + from + " is built with a macro"; return; }
          var sub = /^sub/.test(c) ? norm(cur.base + d) + "/" : norm(d) + "/";
          var hit = find(f, ["", ".tex"], [sub, cur.base + d, dirOf(rel(cur.p)) + d]);
          if (!hit) { if (inProject(f) && !unsureTex) unsureTex = f + " in " + from + " did not resolve to one file"; return; }
          if (cleaned[hit] && !usedTex[hit]) { usedTex[hit] = true; queue.push({ p: hit, base: sub }); }
        });
      });
      figureScan(t, bases.concat(roots.map(function (r) { return dirOf(rel(r)); })), from);
    }
    // Figures used by a class or style file in the project, such as a template's logo.
    Object.keys(textOf).forEach(function (p) {
      if (STYLE_EXT.indexOf(ext(p)) >= 0) figureScan(textOf[p], [dirOf(rel(p)), ""].concat(roots.map(function (r) { return dirOf(rel(r)); })), rel(p));
    });

    var rootPdf = roots.map(function (r) { return rel(r).replace(/\.tex$/i, "").toLowerCase(); });
    var rows = paths.slice().sort().map(function (p) {
      var r = rel(p), name = r.split("/").pop(), e = ext(p), row = { path: p, action: "keep", reason: "" };
      if (/(^|\/)__MACOSX\//.test(p)) { row.action = "remove"; row.reason = "Mac zip metadata"; }
      else if (/(^|\/)\.[^/]+/.test(r)) { row.action = "remove"; row.reason = "Hidden file"; }
      else if (/^anc\//.test(r)) { row.reason = "Ancillary file: arXiv keeps the anc folder"; }
      else if (/~$|\.bak$|\.backup$|\.swp$/i.test(name)) { row.action = "remove"; row.reason = "Backup file"; }
      else if (AUX_EXT.indexOf(e) >= 0) { row.action = "remove"; row.reason = "Build file (" + e + ")"; }
      else if (files[p].unreadable) { row.reason = "Not UTF-8: goes in unchanged"; }
      else if (usedOther[p]) { row.reason = IMAGE_EXT.indexOf(e) >= 0 ? "Used figure" : "Used by the paper"; }
      else if ((e === ".pdf" || e === ".ps") && rootPdf.indexOf(r.replace(/\.(pdf|ps)$/i, "").toLowerCase()) >= 0) {
        row.action = "remove"; row.reason = "Compiled output of " + r.replace(/\.(pdf|ps)$/i, ".tex");
      } else if (e === ".bbl" || e === ".ind") { row.reason = "arXiv uses this file"; }
      else if (e === ".bib") { row.reason = "Bibliography source"; }
      else if (STYLE_EXT.indexOf(e) >= 0) { row.reason = "Style file"; }
      else if (e === ".tex" && cleaned[p]) {
        row.cleaned = cleaned[p];
        if (roots.indexOf(p) >= 0) row.reason = "Main file";
        else if (usedTex[p]) row.reason = "Included";
        else if (!roots.length || unsureTex) row.reason = "Kept: the cleaner could not trace every \\input";
        else { row.action = "remove"; row.reason = "Not reached from the main .tex"; }
      } else if (e === ".tex") { row.reason = "Not read: kept as it is"; }
      else if (IMAGE_EXT.indexOf(e) >= 0) {
        if (!roots.length || unsureImg) row.reason = "Kept: the cleaner could not trace every figure";
        else { row.action = "remove"; row.reason = "Figure not used by any \\includegraphics"; }
      } else { row.reason = "Not used by LaTeX here: check that arXiv needs it"; }
      return row;
    });
    if (!unreadable.length) {
      if (unsureTex) notes.push("Every .tex file was kept, because " + unsureTex + ".");
      if (unsureImg) notes.push("Every figure was kept, because " + unsureImg + ".");
    }
    if (roots.length > 1) notes.push("Found " + roots.length + " .tex files with \\documentclass (a standalone figure counts). Each was treated as a main file.");
    if (verbatim.length) notes.push("Treated as verbatim, so their text was not changed: " + verbatim.join(", ") + ".");
    return { prefix: prefix, roots: roots, rows: rows, notes: notes, verbatim: verbatim };
  }

  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  function total(counts) { return counts.comments + counts.commentEnvs + counts.iffalse + counts.commands; }

  return { VERBATIM: VERBATIM, AUX_EXT: AUX_EXT, findComment: findComment, cleanTex: cleanTex, plan: plan,
    detectVerbatim: detectVerbatim, ext: ext, norm: norm, total: total };
});
