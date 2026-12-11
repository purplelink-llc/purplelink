(function () {
  "use strict";

  var inputEl = document.getElementById("rc-input");
  var fromEl = document.getElementById("rc-from");
  var toEl = document.getElementById("rc-to");
  var runBtn = document.getElementById("rc-run");
  var copyBtn = document.getElementById("rc-copy");
  var statusEl = document.getElementById("rc-status");
  var resultEl = document.getElementById("rc-result");
  var outEl = document.getElementById("rc-out");
  var detectedEl = document.getElementById("rc-detected");
  var dlBtn = document.getElementById("rc-download");

  if (!inputEl || !fromEl || !toEl || !runBtn) return;

  // A host page (e.g. a /format/references-for-*/ venue page) can preset
  // which output format is selected on load via data-default-to on the
  // tool container, so the widget opens already pointed at what that
  // venue's submission system wants.
  var container = document.querySelector("[data-default-to]");
  if (container) {
    var defaultTo = container.getAttribute("data-default-to");
    if (defaultTo && toEl.querySelector('option[value="' + defaultTo + '"]')) {
      toEl.value = defaultTo;
    }
  }

  // ---- Neutral model ----------------------------------------------
  // { type, key, title, authors:[...], editors:[...], year, container, volume, issue,
  //   pages, publisher, doi, url, abstract, keywords:[...] }

  // ---- Type maps ---------------------------------------------------
  // canonical neutral types: article, book, inproceedings, incollection,
  // techreport, phdthesis, mastersthesis, webpage, misc

  var BIBTEX_TYPE = {
    article: "article", book: "book", inproceedings: "inproceedings",
    conference: "inproceedings", incollection: "incollection",
    inbook: "incollection", techreport: "techreport",
    phdthesis: "phdthesis", mastersthesis: "mastersthesis",
    misc: "misc", online: "webpage", electronic: "webpage",
    booklet: "misc", manual: "misc", unpublished: "misc",
    proceedings: "inproceedings"
  };
  var NEUTRAL_TO_BIBTEX = {
    article: "article", book: "book", inproceedings: "inproceedings",
    incollection: "incollection", techreport: "techreport",
    phdthesis: "phdthesis", mastersthesis: "mastersthesis",
    webpage: "online", misc: "misc"
  };

  var RIS_TO_NEUTRAL = {
    JOUR: "article", BOOK: "book", CONF: "inproceedings",
    CPAPER: "inproceedings", CHAP: "incollection", RPRT: "techreport",
    THES: "phdthesis", ELEC: "webpage", GEN: "misc", ADVS: "misc",
    MGZN: "article", NEWS: "article"
  };
  var NEUTRAL_TO_RIS = {
    article: "JOUR", book: "BOOK", inproceedings: "CONF",
    incollection: "CHAP", techreport: "RPRT", phdthesis: "THES",
    mastersthesis: "THES", webpage: "ELEC", misc: "GEN"
  };

  // EndNote %0 reference types
  var ENDNOTE_TO_NEUTRAL = {
    "Journal Article": "article", "Book": "book",
    "Conference Proceedings": "inproceedings", "Conference Paper": "inproceedings",
    "Book Section": "incollection", "Report": "techreport",
    "Thesis": "phdthesis", "Web Page": "webpage", "Generic": "misc"
  };
  var NEUTRAL_TO_ENDNOTE = {
    article: "Journal Article", book: "Book",
    inproceedings: "Conference Proceedings", incollection: "Book Section",
    techreport: "Report", phdthesis: "Thesis", mastersthesis: "Thesis",
    webpage: "Web Page", misc: "Generic"
  };

  // ---- Helpers -----------------------------------------------------
  function emptyEntry() {
    return { type: "misc", key: "", title: "", authors: [], editors: [], year: "", container: "",
      volume: "", issue: "", pages: "", publisher: "", doi: "",
      url: "", abstract: "", keywords: [] };
  }

  // Normalize a single author token to "Last, First".
  function normAuthor(raw) {
    var a = raw.trim().replace(/\s+/g, " ");
    if (!a) return "";
    if (a.indexOf(",") !== -1) return a; // already Last, First
    // A name wrapped whole in braces, {World Health Organization}, is a corporate author in BibTeX: keep it as one unit
    // (2026-12-11: it was flipped to "Organization, World Health", a person who does not exist).
    if (/^\{[^{}]+\}$/.test(a)) return a;
    // "First Middle Last" -> "Last, First Middle"
    var parts = a.split(" ");
    if (parts.length === 1) return parts[0];
    var last = parts.pop();
    return last + ", " + parts.join(" ");
  }

  // BibTeX separates names with " and " at brace depth 0 only: {Johnson and Johnson} is one corporate author.
  function splitNames(val) {
    var out = [], depth = 0, cur = "", i = 0;
    while (i < val.length) {
      var c = val[i];
      if (c === "{") depth++;
      else if (c === "}") depth = Math.max(0, depth - 1);
      var m = depth === 0 && /\s/.test(c) ? /^\s+and\s+/i.exec(val.slice(i)) : null;
      if (m) { out.push(cur); cur = ""; i += m[0].length; continue; }
      cur += c; i++;
    }
    out.push(cur);
    return out;
  }

  function makeKey(e) {
    var first = (e.authors[0] || "anon").replace(/,.*/, "").replace(/[^A-Za-z]/g, "").toLowerCase();
    if (!first) first = "anon";
    return first + (e.year || "");
  }

  // BibTeX's citation keys must be unique in one file: bibtex keeps only the first entry with a key and biber stops.
  // A key read from BibTeX input is kept (it is what the paper's \cite commands use); a made-up key gets a, b, c...
  // when the same first author and year come back (2026-12-09: two Chen 2020 papers both became chen2020).
  function assignKeys(entries) {
    var used = {};
    entries.forEach(function (e) { if (e.key) used[e.key] = true; });
    entries.forEach(function (e) {
      if (e.key) { e._key = e.key; return; }
      var base = makeKey(e), k = base, n = 0;
      while (used[k]) { k = base + String.fromCharCode(97 + (n % 26)) + (n >= 26 ? Math.floor(n / 26) : ""); n++; }
      used[k] = true;
      e._key = k;
    });
  }

  // LaTeX in BibTeX values as plain Unicode for RIS and EndNote, which reference managers read literally
  // (2026-12-09: {\"u} reached Zotero and EndNote as M{\"u}ller, and {BERT} kept its braces).
  var ACCENT = { '"': "\u0308", "'": "\u0301", "`": "\u0300", "^": "\u0302", "~": "\u0303", "=": "\u0304", ".": "\u0307",
    u: "\u0306", v: "\u030C", H: "\u030B", c: "\u0327", k: "\u0328", r: "\u030A", d: "\u0323", b: "\u0331" };
  var LETTER = { ss: "\u00DF", o: "\u00F8", O: "\u00D8", aa: "\u00E5", AA: "\u00C5", ae: "\u00E6", AE: "\u00C6",
    oe: "\u0153", OE: "\u0152", l: "\u0142", L: "\u0141", i: "i", j: "j" };
  function texToText(v) {
    var t = String(v);
    t = t.replace(/\\(ss|aa|AA|ae|AE|oe|OE|[oOlLij])(?![A-Za-z])\s*/g, function (m, c) { return LETTER[c]; });
    t = t.replace(/\\(["'`^~=.])\s*(?:\{\s*([A-Za-z])\s*\}|([A-Za-z]))/g, function (m, a, x, y) { return (x || y) + ACCENT[a]; });
    t = t.replace(/\\([uvHckrdb])(?:\s*\{\s*([A-Za-z])\s*\}|\s+([A-Za-z]))/g, function (m, a, x, y) { return (x || y) + ACCENT[a]; });
    t = t.replace(/\\(?:emph|textit|textbf|textsc|textrm|textsf|texttt|textup|mbox)\s*\{/g, "{");
    t = t.replace(/\\textendash\b\s*|---?/g, function (m) { return m.charAt(0) === "\\" || m === "--" ? "\u2013" : "\u2014"; });
    t = t.replace(/[{}]/g, "").replace(/~/g, " ").replace(/\s+/g, " ").trim();
    return t.normalize ? t.normalize("NFC") : t;
  }
  function plain(e, v) { return e._tex ? texToText(v) : v; }

  function stripBraces(s) {
    return s.replace(/^[{"]+/, "").replace(/[}"]+$/, "").trim();
  }

  // ---- Detection ---------------------------------------------------
  function detect(text) {
    var t = text.trim();
    if (/^@\s*[A-Za-z]+\s*[{(]/.test(t)) return "bibtex";
    if (/^TY\s{2}-\s/m.test(text) || /^ER\s{2}-/m.test(text)) return "ris";
    if (/^%[0ATDJVNPIUKXR]\b/m.test(text) || /^%0\s/m.test(text)) return "endnote";
    // looser fallbacks
    if (/\bTY\s{2}-/.test(text)) return "ris";
    if (/^@[A-Za-z]/.test(t)) return "bibtex";
    return null;
  }

  // ---- Parsers -----------------------------------------------------
  function parseBibtex(text) {
    var entries = [];
    var re = /@\s*([A-Za-z]+)\s*\{\s*([^,\s]*)\s*,/g;
    var m;
    while ((m = re.exec(text)) !== null) {
      var typeRaw = m[1].toLowerCase();
      // find matching closing brace from the opening one
      var start = text.indexOf("{", m.index);
      var depth = 0, i = start, end = -1;
      for (; i < text.length; i++) {
        var c = text[i];
        if (c === "{") depth++;
        else if (c === "}") { depth--; if (depth === 0) { end = i; break; } }
      }
      if (end === -1) end = text.length;
      var body = text.slice(re.lastIndex, end);
      var e = emptyEntry();
      e.type = BIBTEX_TYPE[typeRaw] || "misc";
      e.key = m[2];
      parseBibtexFields(body, e);
      entries.push(e);
      re.lastIndex = end + 1;
    }
    return entries;
  }

  function parseBibtexFields(body, e) {
    e._tex = true; // values are LaTeX: a $ is math, not a dollar sign
    // tokenize key = value pairs, respecting brace/quote balance
    var i = 0, n = body.length;
    while (i < n) {
      // read field name
      while (i < n && /[\s,]/.test(body[i])) i++;
      var ks = i;
      while (i < n && /[A-Za-z0-9_-]/.test(body[i])) i++;
      var key = body.slice(ks, i).trim().toLowerCase();
      while (i < n && /\s/.test(body[i])) i++;
      if (body[i] !== "=") { // skip stray content
        while (i < n && body[i] !== ",") i++;
        i++;
        continue;
      }
      i++; // skip =
      while (i < n && /\s/.test(body[i])) i++;
      var val = "";
      if (body[i] === "{") {
        var depth = 0;
        for (; i < n; i++) {
          var c = body[i];
          if (c === "{") { depth++; if (depth === 1) continue; }
          else if (c === "}") { depth--; if (depth === 0) { i++; break; } }
          val += c;
        }
      } else if (body[i] === '"') {
        i++;
        while (i < n && body[i] !== '"') { val += body[i]; i++; }
        i++;
      } else {
        while (i < n && body[i] !== "," ) { val += body[i]; i++; }
      }
      val = val.replace(/\s+/g, " ").trim();
      // LaTeX escapes are read as plain text (\& is "&"), so RIS and EndNote output get the real character; serBibtex
      // escapes them again. \$ stays as written (a bare $ in BibTeX is math). doi and url keep what was written.
      if (key !== "doi" && key !== "url") val = val.replace(/\\([&%#_])/g, "$1");
      assignBibtexField(key, val, e);
      while (i < n && body[i] !== ",") i++;
      i++; // skip comma
    }
  }

  function assignBibtexField(key, val, e) {
    switch (key) {
      case "title": e.title = val; break;
      case "author": e.authors = splitNames(val).map(normAuthor).filter(Boolean); break;
      case "editor": e.editors = splitNames(val).map(normAuthor).filter(Boolean); break;
      case "year": e.year = (val.match(/\d{4}/) || [val])[0]; break;
      case "date": e.year = e.year || (val.match(/\d{4}/) || [""])[0]; break;
      case "journal": case "journaltitle": case "booktitle":
        e.container = e.container || val; break;
      case "volume": e.volume = val; break;
      case "number": case "issue": e.issue = val; break;
      case "pages": e.pages = val.replace(/--/g, "-"); break;
      case "publisher": case "school": case "institution":
        e.publisher = e.publisher || val; break;
      case "doi": e.doi = val.replace(/^https?:\/\/(dx\.)?doi\.org\//i, ""); break;
      case "url": e.url = val; break;
      case "abstract": e.abstract = val; break;
      case "keywords": e.keywords = val.split(/[;,]/).map(function (k) { return k.trim(); }).filter(Boolean); break;
    }
  }

  function splitTagged(text, tagRe, startTag) {
    // generic splitter for RIS/EndNote line-tagged formats
    var lines = text.split(/\r?\n/);
    var blocks = [];
    var cur = null;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (startTag.test(line)) {
        if (cur && cur.length) blocks.push(cur);
        cur = [line];
      } else if (cur) {
        cur.push(line);
      }
    }
    if (cur && cur.length) blocks.push(cur);
    return blocks;
  }

  function parseRis(text) {
    var entries = [];
    // each entry starts at a TY line
    var blocks = splitTagged(text, null, /^TY\s{2}-/);
    blocks.forEach(function (block) {
      var e = emptyEntry();
      var lastTag = null;
      block.forEach(function (line) {
        var m = line.match(/^([A-Z][A-Z0-9])\s{2}-\s?(.*)$/);
        if (!m) {
          // continuation of previous value
          if (lastTag) appendRis(e, lastTag, line.trim());
          return;
        }
        var tag = m[1], val = m[2].trim();
        lastTag = tag;
        applyRis(e, tag, val);
      });
      entries.push(e);
    });
    return entries;
  }

  function applyRis(e, tag, val) {
    switch (tag) {
      case "TY": e.type = RIS_TO_NEUTRAL[val] || "misc"; break;
      case "TI": case "T1": e.title = val; break;
      case "AU": case "A1":
        if (val) e.authors.push(normAuthor(val)); break;
      case "A2": case "ED": // RIS secondary author: the editors of a chapter's book or a paper's proceedings
        if (val) e.editors.push(normAuthor(val)); break;
      case "PY": case "Y1": e.year = e.year || (val.match(/\d{4}/) || [""])[0]; break;
      case "DA": e.year = e.year || (val.match(/\d{4}/) || [""])[0]; break;
      case "JO": case "JF": case "J2": case "T2":
        e.container = e.container || val; break;
      case "VL": e.volume = val; break;
      case "IS": e.issue = val; break;
      case "SP": e.pages = e.pages ? e.pages : val; e._sp = val; break;
      case "EP": e._ep = val; break;
      case "PB": e.publisher = e.publisher || val; break;
      case "DO": e.doi = val.replace(/^https?:\/\/(dx\.)?doi\.org\//i, ""); break;
      case "UR": case "L1": case "L2": e.url = e.url || val; break;
      case "AB": case "N2": e.abstract = e.abstract ? e.abstract + " " + val : val; break;
      case "KW": if (val) e.keywords.push(val); break;
    }
  }
  function appendRis(e, tag, extra) {
    if (!extra) return;
    if (tag === "AB" || tag === "N2") e.abstract += " " + extra;
    else if (tag === "TI" || tag === "T1") e.title += " " + extra;
  }

  function parseEndnote(text) {
    var entries = [];
    var blocks = splitTagged(text, null, /^%0\s/);
    // fall back: if no %0, treat blank-line separated chunks
    if (!blocks.length) {
      text.split(/\n\s*\n/).forEach(function (chunk) {
        if (/%[A-Z0-9]/.test(chunk)) blocks.push(chunk.split(/\r?\n/));
      });
    }
    blocks.forEach(function (block) {
      var e = emptyEntry();
      block.forEach(function (line) {
        var m = line.match(/^%([A-Z0-9])\s?(.*)$/);
        if (!m) return;
        applyEndnote(e, m[1], m[2].trim());
      });
      entries.push(e);
    });
    return entries;
  }

  function applyEndnote(e, tag, val) {
    switch (tag) {
      case "0": e.type = ENDNOTE_TO_NEUTRAL[val] || "misc"; break;
      case "T": e.title = val; break;
      case "A": if (val) e.authors.push(normAuthor(val)); break;
      case "E": if (val) e.editors.push(normAuthor(val)); break;
      case "D": e.year = e.year || (val.match(/\d{4}/) || [val])[0]; break;
      case "J": case "B": e.container = e.container || val; break;
      case "V": e.volume = val; break;
      case "N": e.issue = val; break;
      case "P": e.pages = val.replace(/--/g, "-"); break;
      case "I": e.publisher = e.publisher || val; break;
      case "R": e.doi = val.replace(/^https?:\/\/(dx\.)?doi\.org\//i, ""); break;
      case "U": e.url = e.url || val; break;
      case "X": e.abstract = val; break;
      case "K": if (val) e.keywords.push(val); break;
    }
  }

  // resolve RIS SP/EP into a page range after parsing
  function finalizePages(e) {
    if (e._sp && e._ep) e.pages = e._sp + "-" + e._ep;
    else if (e._sp && !e.pages) e.pages = e._sp;
    delete e._sp; delete e._ep;
  }

  // ---- Serializers -------------------------------------------------
  function serBibtex(e, idx) {
    var t = NEUTRAL_TO_BIBTEX[e.type] || "misc";
    var lines = ["@" + t + "{" + (e._key || makeKey(e)) + "," ];
    // Values from RIS and EndNote are plain text: a bare & stops LaTeX ("Computers & Security") and a bare % comments
    // out the rest of the line, so & % # _ are escaped (2026-12-09). doi and url are written as given.
    var special = e._tex ? /(^|[^\\])([&%#_])/g : /(^|[^\\])([&%#_$])/g;
    function texEscape(v) { return String(v).replace(special, "$1\\$2").replace(special, "$1\\$2"); }
    function f(k, v) { if (v) lines.push("  " + k + " = {" + (k === "doi" || k === "url" ? v : texEscape(v)) + "},"); }
    f("title", e.title);
    if (e.authors.length) f("author", e.authors.join(" and "));
    if (e.editors.length) f("editor", e.editors.join(" and "));
    f("year", e.year);
    if (e.type === "article") f("journal", e.container);
    else if (e.type === "inproceedings" || e.type === "incollection") f("booktitle", e.container);
    else f("journal", e.container);
    f("volume", e.volume);
    f("number", e.issue);
    if (e.pages) lines.push("  pages = {" + e.pages.replace(/-/g, "--") + "},");
    f("publisher", e.publisher);
    f("doi", e.doi);
    f("url", e.url);
    f("abstract", e.abstract);
    if (e.keywords.length) f("keywords", e.keywords.join(", "));
    // drop trailing comma on last field
    var last = lines[lines.length - 1];
    lines[lines.length - 1] = last.replace(/,$/, "");
    lines.push("}");
    return lines.join("\n");
  }

  function serRis(e) {
    var lines = [];
    lines.push("TY  - " + (NEUTRAL_TO_RIS[e.type] || "GEN"));
    if (e.title) lines.push("TI  - " + plain(e, e.title));
    e.authors.forEach(function (a) { lines.push("AU  - " + plain(e, a)); });
    e.editors.forEach(function (a) { lines.push("A2  - " + plain(e, a)); });
    if (e.year) lines.push("PY  - " + e.year);
    if (e.container) lines.push("JO  - " + plain(e, e.container));
    if (e.volume) lines.push("VL  - " + e.volume);
    if (e.issue) lines.push("IS  - " + e.issue);
    if (e.pages) {
      var p = e.pages.split(/[-–]/);
      lines.push("SP  - " + p[0].trim());
      if (p[1]) lines.push("EP  - " + p[1].trim());
    }
    if (e.publisher) lines.push("PB  - " + plain(e, e.publisher));
    if (e.doi) lines.push("DO  - " + e.doi);
    if (e.url) lines.push("UR  - " + e.url);
    if (e.abstract) lines.push("AB  - " + plain(e, e.abstract));
    e.keywords.forEach(function (k) { lines.push("KW  - " + plain(e, k)); });
    lines.push("ER  - ");
    return lines.join("\n");
  }

  function serEndnote(e) {
    var lines = [];
    lines.push("%0 " + (NEUTRAL_TO_ENDNOTE[e.type] || "Generic"));
    e.authors.forEach(function (a) { lines.push("%A " + plain(e, a)); });
    e.editors.forEach(function (a) { lines.push("%E " + plain(e, a)); });
    if (e.title) lines.push("%T " + plain(e, e.title));
    if (e.year) lines.push("%D " + e.year);
    if (e.container) lines.push((e.type === "incollection" || e.type === "inproceedings" ? "%B " : "%J ") + plain(e, e.container));
    if (e.volume) lines.push("%V " + e.volume);
    if (e.issue) lines.push("%N " + e.issue);
    if (e.pages) lines.push("%P " + e.pages);
    if (e.publisher) lines.push("%I " + plain(e, e.publisher));
    if (e.doi) lines.push("%R " + e.doi);
    if (e.url) lines.push("%U " + e.url);
    if (e.abstract) lines.push("%X " + plain(e, e.abstract));
    e.keywords.forEach(function (k) { lines.push("%K " + plain(e, k)); });
    return lines.join("\n");
  }

  // ---- Word bibliography XML (Sources.xml) ---------------------------
  // Namespace and element names are from Microsoft Learn (Open XML SDK, DocumentFormat.OpenXml.Bibliography:
  // Sources, Source, DataSourceValues, Author, Editor, Person; DocumentFormat.OpenXml.Linq.B for the namespace).
  // The schema has no DOI element, so a DOI is written as a b:URL (https://doi.org/...) when the entry has no URL.
  var WORD_NS = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography";
  var NEUTRAL_TO_WORD = {
    article: "JournalArticle", book: "Book", inproceedings: "ConferenceProceedings",
    incollection: "BookSection", techreport: "Report", phdthesis: "Report",
    mastersthesis: "Report", webpage: "InternetSite", misc: "Misc"
  };
  var WORD_CONTAINER = {
    article: "JournalName", inproceedings: "ConferenceName", incollection: "BookTitle",
    webpage: "InternetSiteTitle"
  };

  function xmlEsc(v) {
    return String(v).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, "")
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&apos;");
  }
  function wordPerson(name) {
    var parts = name.split(",").map(function (x) { return x.trim(); });
    if (parts.length === 1) return null; // one word and no comma: an organisation, not a person
    var given = parts.slice(1).join(" ").split(/\s+/).filter(Boolean);
    var x = "<b:Person><b:Last>" + xmlEsc(parts[0]) + "</b:Last>";
    if (given.length) x += "<b:First>" + xmlEsc(given[0]) + "</b:First>";
    if (given.length > 1) x += "<b:Middle>" + xmlEsc(given.slice(1).join(" ")) + "</b:Middle>";
    return x + "</b:Person>";
  }
  function wordNames(e, names) {
    var items = [], orgs = 0;
    names.forEach(function (n) {
      var t = plain(e, n);
      if (!t) return;
      var p = wordPerson(t);
      if (p) items.push(p);
      else { orgs++; items.push({ org: t }); }
    });
    if (!items.length) return "";
    // A name list holds persons. A lone organisation is a b:Corporate author. Otherwise every name stays in its original
    // order, an organisation as a person whose last name is the organisation, so no author is dropped or moved.
    if (orgs === 1 && items.length === 1) return "<b:Corporate>" + xmlEsc(items[0].org) + "</b:Corporate>";
    return "<b:NameList>" + items.map(function (it) {
      return typeof it === "string" ? it : "<b:Person><b:Last>" + xmlEsc(it.org) + "</b:Last></b:Person>";
    }).join("") + "</b:NameList>";
  }
  function toWordXml(entries) {
    var used = {};
    var out = ['<?xml version="1.0" encoding="UTF-8"?>', '<b:Sources xmlns:b="' + WORD_NS + '">'];
    entries.forEach(function (e, i) {
      var tag = String(e._key || e.key || makeKey(e)).replace(/[^A-Za-z0-9]/g, "") || "Source";
      var base = tag, n = 1;
      while (used[tag]) { n++; tag = base + n; }
      used[tag] = true;
      var x = ["<b:Source>", "<b:Tag>" + xmlEsc(tag) + "</b:Tag>",
        "<b:SourceType>" + (NEUTRAL_TO_WORD[e.type] || "Misc") + "</b:SourceType>"];
      var au = wordNames(e, e.authors || []), ed = wordNames(e, e.editors || []);
      if (au || ed) {
        x.push("<b:Author>");
        if (au) x.push("<b:Author>" + au + "</b:Author>");
        if (ed && ed.indexOf("<b:NameList>") === 0) x.push("<b:Editor>" + ed + "</b:Editor>");
        x.push("</b:Author>");
      }
      function f(name, v) { if (v) x.push("<b:" + name + ">" + xmlEsc(v) + "</b:" + name + ">"); }
      f("Title", plain(e, e.title));
      f("Year", e.year);
      f(WORD_CONTAINER[e.type], plain(e, e.container));
      f("Volume", e.volume);
      f("Issue", e.issue);
      f("Pages", e.pages);
      f("Publisher", plain(e, e.publisher));
      f("URL", e.url || (e.doi ? "https://doi.org/" + e.doi : ""));
      x.push("</b:Source>");
      out.push(x.join(""));
    });
    out.push("</b:Sources>");
    return out.join("\n");
  }

  var PARSERS = { bibtex: parseBibtex, ris: parseRis, endnote: parseEndnote };
  var SERIALIZERS = { bibtex: serBibtex, ris: serRis, endnote: serEndnote };
  var LABELS = { bibtex: "BibTeX", ris: "RIS", endnote: "EndNote", wordxml: "Word (Sources.xml)" };

  // ---- Wiring ------------------------------------------------------
  function showError(msg) {
    resultEl.hidden = true;
    statusEl.textContent = msg;
    statusEl.classList.add("rc-error");
  }
  function clearError() {
    statusEl.textContent = "";
    statusEl.classList.remove("rc-error");
  }

  runBtn.addEventListener("click", function () {
    clearError();
    var text = inputEl.value;
    if (!text || !text.trim()) {
      showError("Paste one or more references first.");
      return;
    }
    var from = fromEl.value;
    var detectedNote = "";
    if (from === "auto") {
      var d = detect(text);
      if (!d) {
        showError("Couldn't auto-detect the format. Please pick the “From” format manually.");
        return;
      }
      from = d;
      detectedNote = "Detected input format: " + LABELS[from] + ".";
    }
    var to = toEl.value;

    var entries;
    try {
      entries = PARSERS[from](text);
    } catch (err) {
      showError("Sorry - that input couldn't be parsed as " + LABELS[from] + ".");
      return;
    }
    if (!entries || !entries.length) {
      showError("No " + LABELS[from] + " entries found in the input. Check the format and try again.");
      return;
    }
    entries.forEach(finalizePages);
    assignKeys(entries);

    var ser = SERIALIZERS[to];
    var out = to === "wordxml" ? toWordXml(entries) : entries.map(function (e, i) { return ser(e, i); }).join("\n\n");
    if (dlBtn) dlBtn.hidden = to !== "wordxml";

    outEl.textContent = out;
    detectedEl.textContent = (detectedNote ? detectedNote + " " : "") +
      "Converted " + entries.length + " " + (entries.length === 1 ? "entry" : "entries") +
      " to " + LABELS[to] + ".";
    resultEl.hidden = false;
    copyBtn.textContent = "Copy";
  });

  if (dlBtn) dlBtn.addEventListener("click", function () {
    var blob = new Blob([outEl.textContent], { type: "application/xml" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "Sources.xml";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  });

  copyBtn.addEventListener("click", function () {
    var text = outEl.textContent;
    if (!text) return;
    function done() { copyBtn.textContent = "Copied!"; setTimeout(function () { copyBtn.textContent = "Copy"; }, 1500); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () {
        copyBtn.textContent = "Press Ctrl+C";
      });
    } else {
      var r = document.createRange();
      r.selectNodeContents(outEl);
      var sel = window.getSelection();
      sel.removeAllRanges(); sel.addRange(r);
      try { document.execCommand("copy"); done(); } catch (e) { copyBtn.textContent = "Press Ctrl+C"; }
    }
  });
})();
