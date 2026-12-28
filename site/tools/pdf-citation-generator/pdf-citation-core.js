/* PDF Citation Generator core. Pure functions: no DOM, no network, no storage.
   The same file runs in the page and under node --test.

   It finds the identifier a paper carries about itself: a DOI in the PDF's XMP metadata (prism:doi, pdfx:doi,
   crossmark:DOI or dc:identifier), a DOI printed on the first pages, an arXiv stamp, or an ISBN. When none is found,
   the PDF's own title, author and date fields are offered as a starting point for a manual citation. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.PdfCite = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var DOI_RE = /\b(10\.\d{4,9}\/[^\s"<>{}|\\^`]+)/gi;
  var ARXIV_NEW = /\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)/gi;
  var ARXIV_OLD = /\barXiv:\s*([a-z-]+(?:\.[A-Z]{2})?\/\d{7}(?:v\d+)?)/gi;
  var ISBN_RE = /\bISBN(?:-1[03])?:?\s*((?:97[89][\s-]?)?(?:\d[\s-]?){9}[\dXx])\b/gi;

  // Trailing punctuation that ends a sentence, not the DOI. A ")" is kept only when the DOI opened one.
  function trimDoi(d) {
    var s = d;
    for (;;) {
      var last = s.charAt(s.length - 1);
      if (/[.,;:'"\]}>]/.test(last)) { s = s.slice(0, -1); continue; }
      if (last === ")" && (s.match(/\(/g) || []).length < (s.match(/\)/g) || []).length) { s = s.slice(0, -1); continue; }
      break;
    }
    return s;
  }

  function isbnOk(raw) {
    var d = raw.replace(/[\s-]/g, "").toUpperCase();
    if (/^\d{9}[\dX]$/.test(d)) {
      var s = 0;
      for (var i = 0; i < 10; i++) s += (d.charAt(i) === "X" ? 10 : +d.charAt(i)) * (10 - i);
      return s % 11 === 0 ? d : null;
    }
    if (/^\d{13}$/.test(d)) {
      var t = 0;
      for (var j = 0; j < 13; j++) t += +d.charAt(j) * (j % 2 ? 3 : 1);
      return t % 10 === 0 ? d : null;
    }
    return null;
  }

  /* A DOI printed at a line end is often broken onto the next line ("10.1016/j." / "cose.2020.101234"). Join the two
     lines only when the DOI ends in "." "-" "_" or "/" and the next line starts with a DOI-like piece: four or more
     characters holding a digit or a "." "/" "-" "_". So a heading ("Deep learning") or a page number ("1") after a
     DOI that ends a sentence stays apart. */
  function joinBroken(text) {
    return String(text || "").replace(/(10\.\d{4,9}\/\S*[.\-_/])[ \t]*\r?\n[ \t]*(?=(\S{4,}))/g, function (all, doi, next) {
      return /[0-9./\-_]/.test(next) ? doi : all;
    });
  }

  // arXiv DOIs (10.48550/arXiv.<id>) are registered with DataCite, not Crossref, so they are looked up as arXiv IDs.
  function arxivFromDoi(doi) {
    var m = /^10\.48550\/arxiv\.(.+)$/i.exec(doi);
    return m ? m[1] : null;
  }

  /* pages: text of the first pages, in order. xmp: the raw XMP packet string or "". info: the PDF Info dictionary.
     Returns candidates, best first: [{ type: "doi"|"arxiv"|"isbn", value, where, variant }] */
  function findIds(pages, xmp, info) {
    var out = [], seen = {};
    var add = function (type, value, where, score, variant) {
      var key = type + ":" + value.toLowerCase();
      if (seen[key]) { seen[key].score = Math.max(seen[key].score, score) + 1; if (!variant) seen[key].variant = false; return; }
      seen[key] = { type: type, value: value, where: where, score: score, variant: !!variant };
      out.push(seen[key]);
    };
    var addDoi = function (raw, where, score, variant) {
      var d = trimDoi(raw);
      if (!/^10\.\d{4,9}\/.+/.test(d)) return;
      var ax = arxivFromDoi(d);
      if (ax) add("arxiv", ax, where, score, variant);
      else add("doi", d, where, score, variant);
    };
    var x = String(xmp || ""), m;
    var xmpDoi = /<(?:prism:doi|pdfx:doi|crossmark:DOI|prism:DOI)>\s*(?:doi:)?\s*([^<\s]+)\s*</gi;
    while ((m = xmpDoi.exec(x))) addDoi(m[1], "in the PDF's metadata", 100);
    var dcId = /<(?:dc:identifier|rdf:li)[^>]*>\s*(?:doi:|https?:\/\/(?:dx\.)?doi\.org\/)(10\.[^<\s]+)\s*</gi;
    while ((m = dcId.exec(x))) addDoi(m[1], "in the PDF's metadata", 100);
    /* Elsevier and others also write the DOI into Subject ("... doi:10.1016/...") or Keywords. pdf.js 6.4 drops a
       non-standard Info key such as /doi (checked 2026-12-09), so a custom key counts only if it shows up in Custom. */
    var inf = info || {}, custom = inf.Custom || {};
    [inf.Subject, inf.Keywords].concat(Object.keys(custom).map(function (k) { return custom[k]; })).forEach(function (v) {
      var dm, t = typeof v === "string" ? v : "";
      DOI_RE.lastIndex = 0;
      while ((dm = DOI_RE.exec(t))) addDoi(dm[1], "in the PDF's metadata", 60);
    });
    (pages || []).forEach(function (raw, i) {
      var t = joinBroken(raw), where = "on page " + (i + 1);
      var base = i === 0 ? 50 : 20;
      var scanDois = function (text, minus) {
        DOI_RE.lastIndex = 0;
        while ((m = DOI_RE.exec(text))) {
          // A DOI right after "doi", "DOI:" or doi.org is the paper's own more often than one in running text.
          var before = text.slice(Math.max(0, m.index - 20), m.index);
          addDoi(m[1], where, base - minus + (/(doi\.org\/|doi:?\s*)$/i.test(before) ? 10 : 0), minus > 0);
        }
      };
      scanDois(t, 0);
      /* The lines as printed, unjoined, give variants: a join can glue a sentence-ending DOI to a year on the next
         line. A variant is not shown in the list; the page tries it when Crossref has no record for the joined DOI. */
      if (t !== String(raw || "")) scanDois(String(raw || ""), 15);
      ARXIV_NEW.lastIndex = 0;
      while ((m = ARXIV_NEW.exec(t))) add("arxiv", m[1], where, base + 5);
      ARXIV_OLD.lastIndex = 0;
      while ((m = ARXIV_OLD.exec(t))) add("arxiv", m[1], where, base + 5);
      ISBN_RE.lastIndex = 0;
      while ((m = ISBN_RE.exec(t))) { var ok = isbnOk(m[1]); if (ok) add("isbn", ok, where, base); }
    });
    out.sort(function (a, b) { return b.score - a.score; });
    return out.map(function (c) { return { type: c.type, value: c.value, where: c.where, variant: c.variant }; });
  }

  function xmpField(xmp, tag) {
    var re = new RegExp("<" + tag + "[^>]*>([\\s\\S]*?)</" + tag + ">", "i"), m = re.exec(String(xmp || ""));
    if (!m) return [];
    var items = [], li = /<rdf:li[^>]*>([\s\S]*?)<\/rdf:li>/gi, n;
    while ((n = li.exec(m[1]))) items.push(n[1]);
    if (!items.length) items.push(m[1]);
    return items.map(function (s) { return decodeXml(s).replace(/\s+/g, " ").trim(); }).filter(Boolean);
  }

  /* XMP text to plain text. Entities are decoded first and markup is stripped after, repeating until nothing changes,
     so "&lt;img&gt;" or a tag split around another tag cannot come back as a tag. A citation field never needs < or >,
     so any left over are dropped. The page only ever puts these strings into textContent and input values. */
  function decodeXml(s) {
    var t = String(s).replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&apos;/g, "'")
      .replace(/&#x([0-9a-f]+);/gi, function (_, h) { return String.fromCharCode(parseInt(h, 16)); })
      .replace(/&#(\d+);/g, function (_, d) { return String.fromCharCode(+d); }).replace(/&amp;/g, "&");
    var prev;
    do { prev = t; t = t.replace(/<[^<>]*>/g, ""); } while (t !== prev);
    return t.replace(/[<>]/g, "");
  }

  // "Ada Lovelace" or "Lovelace, Ada" -> { family, given }
  function person(name) {
    var s = String(name || "").replace(/\s+/g, " ").trim();
    if (!s) return null;
    if (s.indexOf(",") > 0) {
      var i = s.indexOf(",");
      return { family: s.slice(0, i).trim(), given: s.slice(i + 1).trim() };
    }
    var w = s.split(" ");
    if (w.length < 2) return { family: s, given: "" };
    // Lowercase particles belong to the family name: "Gert-Jan de Vreede", "Wil van der Aalst".
    var at = w.length - 1;
    while (at > 1 && /^(de|der|den|del|della|di|da|das|dos|du|la|le|van|von|ter|ten|zu|bin|al)$/.test(w[at - 1])) at--;
    return { family: w.slice(at).join(" "), given: w.slice(0, at).join(" ") };
  }

  // An Info Author field: "A; B", "A and B", "A, B and C" (when every part has a space, commas separate people).
  function splitAuthors(s) {
    s = String(s || "").replace(/\s+/g, " ").trim();
    if (!s) return [];
    var parts;
    if (/;/.test(s)) parts = s.split(/\s*;\s*/);
    else {
      parts = s.split(/\s*,?\s+(?:and|&)\s+/i);
      if (parts.length === 1 && /,/.test(s)) {
        var bits = s.split(/\s*,\s*/);
        if (bits.every(function (b) { return / /.test(b); })) parts = bits;
      } else if (parts.length > 1) {
        var head = parts[0].split(/\s*,\s*/);
        if (head.length > 1 && head.every(function (b) { return / /.test(b); })) parts = head.concat(parts.slice(1));
      }
    }
    return parts.map(person).filter(Boolean);
  }

  // PDF dates look like D:20150527093000+01'00'.
  function pdfYear(s) {
    var m = /^(?:D:)?(\d{4})/.exec(String(s || "").trim());
    return m && +m[1] > 1900 && +m[1] < 2200 ? m[1] : "";
  }

  // Generic producer and file names make poor titles: Microsoft Word - draft3.docx, untitled, a bare file name.
  function usableTitle(t) {
    t = String(t || "").replace(/\s+/g, " ").trim();
    if (!t) return "";
    if (/^(untitled|document\d*|microsoft word - .*|.*\.(docx?|tex|pdf|indd|dvi))$/i.test(t)) return "";
    return t;
  }

  /* What the PDF says about itself, for a manual citation when no identifier is found. Each field is a guess:
     the page tells the reader to check it. */
  function fromMetadata(info, xmp) {
    info = info || {};
    var title = usableTitle(xmpField(xmp, "dc:title")[0]) || usableTitle(info.Title);
    var creators = xmpField(xmp, "dc:creator");
    // Some tools put the whole list ("A, B, and C") in one dc:creator entry, so a single entry is split like Info Author.
    var authors = creators.length > 1 ? creators.map(person).filter(Boolean) : splitAuthors(creators[0] || info.Author);
    // Only a publication date counts. The file's creation date is often the day it was downloaded or re-saved.
    var year = pdfYear(xmpField(xmp, "prism:publicationDate")[0] || xmpField(xmp, "prism:coverDate")[0]);
    var container = xmpField(xmp, "prism:publicationName")[0] || "";
    return { title: title, authors: authors, year: year, container: container };
  }

  /* A BibTeX entry from the record the page already has. Text fields are escaped for LaTeX and keep their accents;
     doi, url and eprint are written as they are. */
  var TEX = { "\\": "\\textbackslash{}", "{": "\\textbraceleft{}", "}": "\\textbraceright{}", "~": "\\textasciitilde{}",
    "^": "\\textasciicircum{}", "&": "\\&", "%": "\\%", "$": "\\$", "#": "\\#", "_": "\\_" };
  function tex(s) {
    // Crossref sends some publisher names with "&amp;" still in them.
    return String(s == null ? "" : s).replace(/&amp;/g, "&").replace(/\s+/g, " ").trim().replace(/[\\{}~^&%$#_]/g, function (c) { return TEX[c]; });
  }

  /* Many styles lower-case titles. Braces keep a word that has a digit or a capital after its first letter (DNA, mRNA,
     p53), the words MLA and Chicago title-casing also leaves alone, and a lone capital ("vitamin C"). A group that
     opens with a backslash is read by BibTeX as one accented letter and re-cased, so it gets a second pair. */
  function texTitle(s) {
    var words = String(s || "").replace(/\s+/g, " ").trim().split(" ");
    return words.map(function (w, i) {
      var m = /^([("'\u201c\u2018\[]*)([\s\S]*?)([.,:;!?)"'\u201d\u2019\]]*)$/.exec(w), core = m[2];
      var starts = i === 0 || /[:.?!]$/.test(words[i - 1]);
      var keep = /\d/.test(core) || /^[\s\S]+\p{Lu}/u.test(core) || (/^\p{Lu}$/u.test(core) && !(core === "A" && starts));
      if (!keep) return tex(w);
      // A bracket split from its partner ("p(x)") stays inside the braces with the rest of the word.
      var lead = m[1], tail = m[3];
      if ((core.match(/\(/g) || []).length !== (core.match(/\)/g) || []).length) { core += tail; tail = ""; }
      var t = tex(core);
      return tex(lead) + (t.charAt(0) === "\\" ? "{{" + t + "}}" : "{" + t + "}") + tex(tail);
    }).join(" ");
  }

  // "Family, Given" or "Family, Jr., Given". A name with no given part is an organization or a single name: braces
  // keep BibTeX from splitting or abbreviating it.
  function texName(a) {
    var fam = tex(a.family), giv = tex(a.given), suf = tex(a.suffix);
    if (!giv) return fam ? "{" + fam + "}" + (suf ? ", " + suf + ", {}" : "") : "";
    // BibTeX does not see an accented first letter as a capital, and reads "\u00d8deg\u00e5rd-" as a particle like "von",
    // dropping the hyphen. Braces keep such a surname whole.
    var particle = fam.split(/[\s-]+/).slice(0, -1).some(function (w) { return /^[^\x00-\x7f]/.test(w); });
    if (particle || /,| and /i.test(fam)) fam = "{" + fam + "}";
    return fam + ", " + (suf ? suf + ", " : "") + giv;
  }
  function texNames(list) { return (list || []).map(texName).filter(Boolean).join(" and "); }

  // Letters that NFD leaves whole.
  var PLAIN = { "\u00f8": "o", "\u00d8": "O", "\u00df": "ss", "\u1e9e": "SS", "\u0142": "l", "\u0141": "L", "\u00e6": "ae", "\u00c6": "AE",
    "\u0153": "oe", "\u0152": "OE", "\u0111": "d", "\u0110": "D", "\u00f0": "d", "\u00d0": "D", "\u00fe": "th", "\u00de": "Th",
    "\u0131": "i", "\u0127": "h", "\u0126": "H" };
  function bibKey(d) {
    var first = (d.authors || []).filter(function (a) { return a.family || a.given; })[0];
    var name = first ? String(first.family || first.given) : "";
    name = name.replace(/[^\x00-\x7f]/g, function (c) { return PLAIN[c] || c; }).normalize("NFD")
      .replace(/[^A-Za-z0-9]/g, "").toLowerCase();
    // A name with no Latin letters (Chinese, Cyrillic) leaves nothing, so it is keyed like a missing author.
    return (name || "anon") + String(d.year || "").replace(/\D/g, "");
  }

  function bibType(d) {
    if (d.arxivId) return "misc";
    var t = d.crType;
    if (t) {
      if (t === "journal-article") return "article";
      if (t === "proceedings-article") return "inproceedings";
      if (/^(book-chapter|book-section|book-part)$/.test(t)) return "incollection";
      if (/^(book|monograph|edited-book)$/.test(t)) return "book";
      return "misc";
    }
    // No Crossref type: an Open Library book, or the typed form.
    if (d.type === "book") return "book";
    return d.type === "article" && d.container ? "article" : "misc";
  }

  function bibtex(d) {
    var type = bibType(d), fields = [];
    var add = function (name, value) { if (value) fields.push("  " + name + " = {" + value + "}"); };
    var pages = tex(String(d.pages || d.articleNumber || "").replace(/\s*[-\u2013\u2014]+\s*/g, "--"));
    var authors = texNames(d.authors);
    add("author", authors);
    if (type === "incollection" || (type === "book" && !authors)) add("editor", texNames(d.editors));
    add("title", texTitle(d.title));
    if (type === "article") {
      add("journal", tex(d.container));
      add("volume", tex(d.volume));
      add("number", tex(d.issue));
      add("pages", pages);
    } else if (type === "inproceedings" || type === "incollection") {
      add("booktitle", tex(d.container));
      add("volume", tex(d.volume));
      add("pages", pages);
      add("publisher", tex(d.publisher));
    } else if (type === "book") {
      add("publisher", tex(d.publisher));
      add("volume", tex(d.volume));
    } else if (!d.arxivId) {
      add("howpublished", tex(d.container || d.publisher));
    }
    add("year", tex(d.year));
    if (d.arxivId) {
      add("eprint", d.arxivId);
      add("archivePrefix", "arXiv");
    }
    add("doi", d.doi);
    // A doi.org link repeats the doi field.
    if (d.url && (d.arxivId || !d.doi || !/^https?:\/\/(dx\.)?doi\.org\//i.test(d.url))) add("url", String(d.url).replace(/\s/g, "%20").replace(/\{/g, "%7B").replace(/\}/g, "%7D"));
    return "@" + type + "{" + bibKey(d) + ",\n" + fields.join(",\n") + "\n}";
  }

  return { bibtex: bibtex, bibKey: bibKey, findIds: findIds, trimDoi: trimDoi, joinBroken: joinBroken, isbnOk: isbnOk, arxivFromDoi: arxivFromDoi,
    fromMetadata: fromMetadata, splitAuthors: splitAuthors, pdfYear: pdfYear, usableTitle: usableTitle, xmpField: xmpField };
});
