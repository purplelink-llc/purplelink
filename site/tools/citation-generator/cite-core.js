/* Citation formatting and lookups shared by the Citation Generator and the PDF Citation Generator.
   Moved out of the Citation Generator's inline script unchanged (2026-12-09), so both pages format the same way.
   Formatters return HTML with names and titles already escaped; <em> marks italics. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.CiteCore = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  var MAILTO = "ben@purplelink.llc";

  // ---- helpers ----------------------------------------------------
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function clean(s) { return (s == null ? "" : String(s)).trim(); }
  // In a browser this decodes every HTML entity, as the page always did. Under Node (tests) it decodes the common ones.
  var _decoderEl = typeof document !== "undefined" ? document.createElement("textarea") : null;
  function decodeEntities(s) {
    if (s == null) return "";
    if (_decoderEl) { _decoderEl.innerHTML = String(s); return _decoderEl.value; }
    return String(s).replace(/&#x([0-9a-f]+);/gi, function (_, h) { return String.fromCharCode(parseInt(h, 16)); })
      .replace(/&#(\d+);/g, function (_, d) { return String.fromCharCode(+d); })
      .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  }
  // Crossref titles can carry JATS/HTML markup and line breaks ("...patterning in\n   <i>Escherichia coli</i>").
  // Tags are dropped (the formatters escape everything, so they would print as literal <i>) and whitespace collapsed.
  function plainTitle(s) {
    var t = decodeEntities(s), prev;
    do { prev = t; t = t.replace(/<\/?[A-Za-z][^<>]*>/g, ""); } while (t !== prev);
    return t.replace(/\s+/g, " ").trim();
  }
  // The author list ends with one period: "King, M. L., Jr." already has it, "Smith, J., III" and an organization
  // name ("World Health Organization") need it.
  function endDot(s) { return /\.$/.test(s) ? s : s + "."; }
  function joinNonEmpty(parts, sep) {
    return parts.filter(function (p) { return clean(p) !== ""; }).join(sep);
  }

  // Author objects: { family, given, suffix } (suffix: Jr., Sr., II, III, IV; optional).
  // Name fields are HTML-escaped here because every formatter renders
  // its output via innerHTML; initials() is already alpha-only.
  function lastFirst(a) {
    var fam = esc(clean(a.family)), giv = esc(clean(a.given)), suf = esc(clean(a.suffix));
    if (fam && giv) return fam + ", " + giv + (suf ? ", " + suf : "");   // King, Martin Luther, Jr. (MLA, Chicago)
    return fam || giv || "";
  }
  function initials(given) {
    given = clean(given);
    if (!given) return "";
    return given.split(/\s+/).map(function (p) {
      var m = p.match(/[A-Za-zÀ-ÿ]/);
      return m ? m[0].toUpperCase() + "." : "";
    }).join(" ");
  }
  function famInit(a) {
    var fam = esc(clean(a.family)), ini = initials(a.given);
    return joinNonEmpty([fam, ini, esc(clean(a.suffix))], ", ");   // King, M. L., Jr. (APA)
  }
  // First Last (for MLA after first author, and IEEE: F. Last)
  function givenFamily(a) {
    return joinNonEmpty([esc(clean(a.given)), esc(clean(a.family)), esc(clean(a.suffix))], " ");
  }
  function ieeeName(a) {
    var ini = initials(a.given);
    return joinNonEmpty([ini, esc(clean(a.family)), esc(clean(a.suffix))], " ");
  }

  // ---- formatters -------------------------------------------------
  // data = { type, authors:[{family,given}], title, container, volume,
  //          issue, pages, year, publisher, doi, url,
  //          editors:[{family,given}] (chapters), articleNumber (when there are no pages) }
  // type "chapter" (a chapter in an edited book) comes only from a DOI lookup: container is the book.
  // Until 2026-12-09 a chapter was cited as a whole book (its own title in italics, the book left out).

  // Editors as each style prints them, first name first: "M. Tubaro & P. Vranckx" (APA), "Marco Tubaro and Pascal Vranckx".
  function eds(list, name, amp) {
    var n = (list || []).map(name).filter(Boolean);
    if (n.length <= 2) return n.join(amp ? " & " : " and ");
    return n.slice(0, -1).join(", ") + (amp ? ", & " : ", and ") + n[n.length - 1];
  }
  function apaEd(a) { return joinNonEmpty([initials(a.given), esc(clean(a.family))], " "); }
  function pagesOrArticle(d, pp, art) {
    if (d.pages) return pp + pageRange(d.pages);
    return d.articleNumber ? art + esc(d.articleNumber) : "";
  }

  function apaAuthors(authors) {
    var list = authors.map(famInit).filter(Boolean);
    if (list.length === 0) return "";
    if (list.length === 1) return list[0];
    if (list.length <= 20) {
      return list.slice(0, -1).join(", ") + ", & " + list[list.length - 1];
    }
    return list.slice(0, 19).join(", ") + ", ... " + list[list.length - 1];
  }

  // APA 7, Chicago, IEEE and ACM print page ranges with an en dash ("436–444"); Crossref and hand entry give a
  // hyphen. MLA keeps what was entered.
  function pageRange(p) { return esc(String(p).replace(/\s*-+\s*/g, "\u2013")); }

  function formatAPA(d) {
    var parts = [];
    var auth = apaAuthors(d.authors);
    if (auth) parts.push(endDot(auth));
    if (d.year) parts.push("(" + esc(d.year) + ").");
    else parts.push("(n.d.).");
    if (d.title) {
      if (d.type === "book") parts.push("<em>" + esc(d.title) + "</em>.");
      else parts.push(esc(d.title) + ".");
    }
    if (d.type === "chapter") {
      var e = eds(d.editors, apaEd, true), n = (d.editors || []).length;
      var inBook = "In " + (e ? e + " (" + (n === 1 ? "Ed." : "Eds.") + "), " : "") + "<em>" + esc(d.container) + "</em>";
      var pp = d.pages ? " (" + (/[-\u2013]/.test(d.pages) ? "pp. " : "p. ") + pageRange(d.pages) + ")" : "";
      if (d.container) parts.push(inBook + pp + ".");
      if (d.publisher) parts.push(esc(d.publisher) + ".");
    } else if (d.type === "book") {
      if (d.publisher) parts.push(esc(d.publisher) + ".");
    } else if (d.type === "website") {
      if (d.container) parts.push("<em>" + esc(d.container) + "</em>.");
    } else {
      if (d.container) {
        var jp = "<em>" + esc(d.container) + "</em>";
        if (d.volume) {
          jp += ", <em>" + esc(d.volume) + "</em>";
          if (d.issue) jp += "(" + esc(d.issue) + ")";
        }
        var loc = pagesOrArticle(d, "", "Article ");
        if (loc) jp += ", " + loc;
        parts.push(jp + ".");
      }
    }
    if (d.doi) parts.push("https://doi.org/" + esc(d.doi));
    else if (d.url) parts.push(esc(d.url));
    return joinNonEmpty(parts, " ");
  }

  function mlaAuthors(authors) {
    if (authors.length === 0) return "";
    var first = lastFirst(authors[0]);
    if (authors.length === 1) return first;
    if (authors.length === 2) return first + ", and " + givenFamily(authors[1]);
    return first + ", et al";
  }

  // MLA and Chicago print titles in title case; Crossref often gives sentence case ("Deep learning"). Only words that are
  // all lowercase letters change, so acronyms and mixed-case names (DNA, iPhone, mRNA, p53) stay as entered. Articles,
  // prepositions and coordinating conjunctions stay lowercase unless they start or end the title or follow a colon.
  var MINOR = {};
  ("a an the and but or nor for so yet as at by in of on to up via per vs about above across after against along among " +
   "around before behind below beneath beside between beyond despite down during except from inside into like near off " +
   "onto out outside over past since through throughout toward towards under until upon with within without").split(" ")
    .forEach(function (w) { MINOR[w] = true; });
  function titleCase(title) {
    var words = String(title).split(/(\s+)/);
    var idx = [];
    words.forEach(function (w, i) { if (/\S/.test(w)) idx.push(i); });
    var afterBreak = true;
    idx.forEach(function (i, k) {
      var edge = afterBreak || k === idx.length - 1;
      var segs = words[i].split("-");
      words[i] = segs.map(function (seg, j) {
        var m = /^([^A-Za-z0-9]*)([a-z][a-z']*)([^A-Za-z0-9]*)$/.exec(seg);
        if (!m) return seg;
        if (MINOR[m[2]] && !(edge && j === 0)) return seg;
        if (j > 0 && /^[A-Za-z]$/.test(segs[0])) return seg;   // e-mail, x-ray: only the prefix letter is capitalized
        return m[1] + m[2].charAt(0).toUpperCase() + m[2].slice(1) + m[3];
      }).join("-");
      afterBreak = /[:?!—]$/.test(words[i]);
    });
    return words.join("");
  }

  function formatMLA(d) {
    var parts = [];
    var auth = mlaAuthors(d.authors);
    if (auth) parts.push(endDot(auth));
    if (d.title) {
      if (d.type === "book") parts.push("<em>" + esc(titleCase(d.title)) + "</em>.");
      else parts.push("“" + esc(titleCase(d.title)) + ".”");
    }
    if (d.type === "chapter") {
      var ml = [];
      if (d.container) ml.push("<em>" + esc(titleCase(d.container)) + "</em>");
      var ed = d.editors || [];
      if (ed.length) ml.push("edited by " + (ed.length > 2 ? givenFamily(ed[0]) + " et al." : eds(ed, givenFamily)));
      if (d.publisher) ml.push(esc(d.publisher));
      if (d.year) ml.push(esc(d.year));
      if (d.pages) ml.push((/[-\u2013]/.test(d.pages) ? "pp. " : "p. ") + esc(d.pages));
      if (ml.length) parts.push(ml.join(", ").replace(/\.$/, "") + ".");
      if (d.doi) parts.push("https://doi.org/" + esc(d.doi) + ".");
    } else if (d.type === "book") {
      parts.push(joinNonEmpty([d.publisher ? esc(d.publisher) + "," : "", d.year ? esc(d.year) + "." : ""], " "));
    } else if (d.type === "website") {
      if (d.container) parts.push("<em>" + esc(d.container) + "</em>,");
      if (d.year) parts.push(esc(d.year) + ",");
      if (d.url) parts.push(esc(d.url) + ".");
    } else {
      if (d.container) parts.push("<em>" + esc(d.container) + "</em>,");
      var bits = [];
      if (d.volume) bits.push("vol. " + esc(d.volume));
      if (d.issue) bits.push("no. " + esc(d.issue));
      if (d.year) bits.push(esc(d.year));
      if (d.pages) bits.push("pp. " + esc(d.pages));
      else if (d.articleNumber) bits.push("article " + esc(d.articleNumber));
      if (bits.length) parts.push(bits.join(", ") + ".");
      if (d.doi) parts.push("https://doi.org/" + esc(d.doi) + ".");
      else if (d.url) parts.push(esc(d.url) + ".");
    }
    return joinNonEmpty(parts, " ");
  }

  function chicagoAuthors(authors) {
    if (authors.length === 0) return "";
    var list = [lastFirst(authors[0])];
    for (var i = 1; i < authors.length; i++) list.push(givenFamily(authors[i]));
    if (list.length === 1) return list[0];
    if (list.length === 2) return list[0] + ", and " + list[1];
    return list.slice(0, -1).join(", ") + ", and " + list[list.length - 1];
  }

  function formatChicago(d) {
    var parts = [];
    var auth = chicagoAuthors(d.authors);
    if (auth) parts.push(endDot(auth));
    if (d.year) parts.push(esc(d.year) + ".");
    if (d.title) {
      if (d.type === "book") parts.push("<em>" + esc(titleCase(d.title)) + "</em>.");
      else parts.push("“" + esc(titleCase(d.title)) + ".”");
    }
    if (d.type === "chapter") {
      var ce = eds(d.editors, givenFamily);
      if (d.container) parts.push("In <em>" + esc(titleCase(d.container)) + "</em>" + (ce ? ", edited by " + ce : "") +
        (d.pages ? ", " + pageRange(d.pages) : "") + ".");
      if (d.publisher) parts.push(esc(d.publisher) + ".");
      if (d.doi) parts.push("https://doi.org/" + esc(d.doi) + ".");
    } else if (d.type === "book") {
      if (d.publisher) parts.push(esc(d.publisher) + ".");
    } else if (d.type === "website") {
      if (d.container) parts.push("<em>" + esc(d.container) + "</em>.");
      if (d.url) parts.push(esc(d.url) + ".");
    } else {
      if (d.container) {
        var jp = "<em>" + esc(d.container) + "</em>";
        if (d.volume) jp += " " + esc(d.volume);
        if (d.issue) jp += ", no. " + esc(d.issue);
        var cl = pagesOrArticle(d, "", "");
        if (cl) jp += ": " + cl;
        parts.push(jp + ".");
      }
      if (d.doi) parts.push("https://doi.org/" + esc(d.doi) + ".");
      else if (d.url) parts.push(esc(d.url) + ".");
    }
    return joinNonEmpty(parts, " ");
  }

  function ieeeAuthors(authors) {
    var list = authors.map(ieeeName).filter(Boolean);
    if (list.length === 0) return "";
    if (list.length === 1) return list[0];
    if (list.length === 2) return list[0] + " and " + list[1];
    if (list.length <= 6) {
      return list.slice(0, -1).join(", ") + ", and " + list[list.length - 1];
    }
    return list.slice(0, 3).join(", ") + ", et al.";
  }

  function formatIEEE(d) {
    var parts = [];
    var auth = ieeeAuthors(d.authors);
    if (auth) parts.push(auth + ",");
    if (d.title) {
      if (d.type === "book") parts.push("<em>" + esc(d.title) + "</em>.");
      else parts.push("“" + esc(d.title) + ",”");
    }
    if (d.type === "chapter") {
      var ie = eds(d.editors, ieeeName), ien = (d.editors || []).length;
      var tail = joinNonEmpty([d.publisher ? esc(d.publisher) : "", d.year ? esc(d.year) : "", d.pages ? "pp. " + pageRange(d.pages) : ""], ", ");
      if (d.container) parts.push("in <em>" + esc(d.container) + "</em>" + (ie ? ", " + ie + ", " + (ien === 1 ? "Ed." : "Eds.") : ",") );
      if (tail) parts.push(tail + (d.doi ? "," : "."));
      if (d.doi) parts.push("doi: " + esc(d.doi) + ".");
    } else if (d.type === "book") {
      parts.push(joinNonEmpty([d.publisher ? esc(d.publisher) + "," : "", d.year ? esc(d.year) + "." : ""], " "));
    } else if (d.type === "website") {
      if (d.container) parts.push("<em>" + esc(d.container) + "</em>.");
      if (d.year) parts.push("(" + esc(d.year) + ").");
      if (d.url) parts.push("[Online]. Available: " + esc(d.url));
    } else {
      if (d.container) parts.push("<em>" + esc(d.container) + "</em>,");
      var bits = [];
      if (d.volume) bits.push("vol. " + esc(d.volume));
      if (d.issue) bits.push("no. " + esc(d.issue));
      if (d.pages) bits.push("pp. " + pageRange(d.pages));
      else if (d.articleNumber) bits.push("Art. no. " + esc(d.articleNumber));
      if (d.year) bits.push(esc(d.year));
      if (bits.length) parts.push(bits.join(", ") + ".");
      if (d.doi) parts.push("doi: " + esc(d.doi) + ".");
    }
    return joinNonEmpty(parts, " ");
  }

  // ACM Reference Format, as acmart's bibliography style prints it:
  // full names, year after the authors, "Vol, Issue (Year), pages".
  function acmAuthors(authors) {
    var list = authors.map(givenFamily).filter(Boolean);
    if (list.length === 0) return "";
    if (list.length === 1) return list[0];
    if (list.length === 2) return list[0] + " and " + list[1];
    return list.slice(0, -1).join(", ") + ", and " + list[list.length - 1];
  }

  function formatACM(d) {
    var parts = [];
    var auth = acmAuthors(d.authors);
    if (auth) parts.push(endDot(auth));
    if (d.year) parts.push(esc(d.year) + ".");
    var pages = d.pages ? pageRange(d.pages) : d.articleNumber && d.type !== "chapter" ? "Article " + esc(d.articleNumber) : "";
    if (d.type === "chapter") {
      if (d.title) parts.push(esc(d.title) + ".");
      var ae = eds(d.editors, givenFamily);
      if (d.container) parts.push("In <em>" + esc(d.container) + "</em>" + (ae ? ", " + ae + " (" + ((d.editors || []).length === 1 ? "Ed." : "Eds.") + ")" : "") + ".");
      var ap = joinNonEmpty([d.publisher ? esc(d.publisher) : "", pages], ", ");
      if (ap) parts.push(ap + ".");
      if (d.doi) parts.push("https://doi.org/" + esc(d.doi));
    } else if (d.type === "book") {
      if (d.title) parts.push("<em>" + esc(d.title) + "</em>.");
      if (d.publisher) parts.push(esc(d.publisher) + ".");
    } else if (d.type === "website") {
      if (d.title) parts.push(esc(d.title) + ".");
      if (d.container) parts.push(esc(d.container) + ".");
      if (d.url) parts.push(esc(d.url));
    } else {
      if (d.title) parts.push(esc(d.title) + ".");
      var src = d.container ? "<em>" + esc(d.container) + "</em>" : "";
      if (d.volume) src = joinNonEmpty([src, esc(d.volume) + (d.issue ? ", " + esc(d.issue) : "")], " ");
      if (d.year && (d.volume || d.issue)) src = joinNonEmpty([src, "(" + esc(d.year) + ")"], " ");
      if (pages) src = src ? src + ", " + pages : pages;
      if (src) parts.push(src + ".");
      if (d.doi) parts.push("https://doi.org/" + esc(d.doi));
      else if (d.url) parts.push(esc(d.url));
    }
    return joinNonEmpty(parts, " ");
  }

  // ---- identifier detection & lookups -----------------------------
  function detectType(raw) {
    var s = clean(raw);
    if (!s) return null;
    // DOI URL
    var doiUrl = s.match(/(?:doi\.org\/|dx\.doi\.org\/)(10\.\d{4,9}\/\S+)/i);
    if (doiUrl) return { type: "doi", value: doiUrl[1] };
    if (/^10\.\d{4,9}\/\S+$/.test(s)) return { type: "doi", value: s };
    // arXiv URL (new-style 1706.03762, or old-style hep-th/9901001 for
    // papers from before 2007)
    var axUrl = s.match(/arxiv\.org\/(?:abs|pdf)\/([a-z-]+(?:\.[A-Z]{2})?\/\d{7}(?:v\d+)?|\d{4}\.\d{4,5}(?:v\d+)?)/i);
    if (axUrl) return { type: "arxiv", value: axUrl[1] };
    if (/^\d{4}\.\d{4,5}(v\d+)?$/.test(s)) return { type: "arxiv", value: s };
    if (/^[a-z-]+(\.[A-Z]{2})?\/\d{7}(v\d+)?$/i.test(s)) return { type: "arxiv", value: s };
    // ISBN: strip hyphens/spaces, then 10 or 13 digits (last may be X)
    var compact = s.replace(/[\s-]/g, "").replace(/^isbn:?/i, "");
    if (/^\d{9}[\dXx]$/.test(compact) || /^\d{13}$/.test(compact)) {
      return { type: "isbn", value: compact };
    }
    return null;
  }

  function yearFromIssued(msg) {
    try {
      var dp = (msg.issued && msg.issued["date-parts"] && msg.issued["date-parts"][0]) ||
               (msg.published && msg.published["date-parts"] && msg.published["date-parts"][0]);
      if (dp && dp[0]) return String(dp[0]);
    } catch (e) {}
    return "";
  }

  function fetchDOI(doi) {
    var url = "https://api.crossref.org/works/" + encodeURIComponent(doi) + "?mailto=" + encodeURIComponent(MAILTO);
    return fetch(url).then(function (r) {
      if (r.status === 404) throw { kind: "notfound" };
      if (!r.ok) throw { kind: "http", status: r.status };
      return r.json();
    }).then(function (json) {
      var m = json.message;
      if (!m) throw { kind: "notfound" };
      var authors = (m.author || []).map(function (a) {
        return { family: a.family || a.name || "", given: a.given || "", suffix: a.suffix || "" };
      });
      // Crossref types: book-chapter, book-section, book-part and reference-entry sit inside a book; book, edited-book,
      // monograph and reference-book are the whole book.
      var ty = m.type || "";
      var kind = /^(book-chapter|book-section|book-part|book-track|reference-entry)$/.test(ty) ? "chapter"
        : /^(book|edited-book|monograph|reference-book|book-set|book-series)$/.test(ty) ? "book" : "article";
      // Crossref keeps a subtitle apart from the title ("Acute intermittent porphyria" + "More than just abdominal pain").
      var title = plainTitle((m.title && m.title[0]) || ""), sub = plainTitle((m.subtitle && m.subtitle[0]) || "");
      if (sub && title.toLowerCase().indexOf(sub.toLowerCase()) === -1) title = title ? title + (/[:?!.]$/.test(title) ? " " : ": ") + sub : sub;
      return {
        type: kind,
        crType: ty,   // Crossref's own work type, for the BibTeX entry type
        authors: authors,
        editors: (m.editor || []).map(function (a) { return { family: a.family || a.name || "", given: a.given || "", suffix: a.suffix || "" }; }),
        articleNumber: m.page ? "" : (m["article-number"] || ""),
        title: title,
        container: decodeEntities((m["container-title"] && m["container-title"][0]) || ""),
        volume: m.volume || "",
        issue: m.issue || "",
        pages: m.page || "",
        year: yearFromIssued(m),
        publisher: m.publisher || "",
        doi: m.DOI || doi,
        url: m.URL || ""
      };
    });
  }

  function fetchISBN(isbn) {
    var url = "https://openlibrary.org/api/books?bibkeys=ISBN:" + encodeURIComponent(isbn) + "&format=json&jscmd=data";
    return fetch(url).then(function (r) {
      if (!r.ok) throw { kind: "http", status: r.status };
      return r.json();
    }).then(function (json) {
      var rec = json["ISBN:" + isbn];
      if (!rec) throw { kind: "notfound" };
      var authors = (rec.authors || []).map(function (a) {
        var name = clean(a.name), suffix = "";
        // A generational suffix ("Martin Luther King, Jr.") is not "family, given": take it off first.
        var sm = /,?\s+(Jr\.?|Sr\.?|II|III|IV)$/.exec(name);
        if (sm) { suffix = sm[1]; name = clean(name.slice(0, sm.index)); }
        // "Jane Smith" -> family Smith, given Jane (best-effort). "Smith, Jane" is taken as written. Lowercase particles
        // before the surname stay with it: "Bessel van der Kolk" -> family "van der Kolk" (APA: van der Kolk, B.).
        var comma = name.indexOf(",");
        if (comma > 0) return { family: clean(name.slice(0, comma)), given: clean(name.slice(comma + 1)), suffix: suffix };
        var parts = name.split(/\s+/);
        if (parts.length >= 2) {
          var k = parts.length - 1;
          while (k > 1 && /^(van|von|der|den|de|del|della|di|da|das|dos|du|la|le|ten|ter|bin|ibn|al)$/.test(parts[k - 1])) k--;
          return { family: parts.slice(k).join(" "), given: parts.slice(0, k).join(" "), suffix: suffix };
        }
        return { family: name, given: "", suffix: suffix };
      });
      var pub = rec.publishers && rec.publishers[0] && rec.publishers[0].name;
      var year = "";
      if (rec.publish_date) {
        var ym = String(rec.publish_date).match(/\d{4}/);
        if (ym) year = ym[0];
      }
      return {
        type: "book",
        authors: authors,
        title: rec.title || "",
        container: "",
        volume: "", issue: "", pages: "",
        year: year,
        publisher: pub || "",
        doi: "",
        // rec.url is Open Library's catalogue page, not where the book is published: APA 7, MLA and Chicago give a print
        // book no URL, so it is left out. A user citing an ebook can still type its URL in the form.
        url: ""
      };
    });
  }

  function fetchArxiv(id) {
    // export.arxiv.org sends no Access-Control-Allow-Origin header, so it can
    // never be fetched directly from a browser (confirmed 2026-09-21) — this
    // goes through arxiv-lookup.mjs, which fetches arXiv server-side and
    // returns the same Atom XML unchanged.
    var url = "/.netlify/functions/arxiv-lookup?id=" + encodeURIComponent(id);
    return fetch(url).then(function (r) {
      // 503 = arxiv-lookup's arxiv_unavailable: arXiv is throttling or slow.
      if (r.status === 503) throw { kind: "busy" };
      if (!r.ok) throw { kind: "http", status: r.status };
      return r.text();
    }).then(function (xml) {
      var doc = new DOMParser().parseFromString(xml, "text/xml");
      var entry = doc.querySelector("entry");
      if (!entry) throw { kind: "notfound" };
      function tx(sel) { var e = entry.querySelector(sel); return e ? clean(e.textContent) : ""; }
      var authors = [].slice.call(entry.querySelectorAll("author > name")).map(function (n) {
        var name = clean(n.textContent);
        var parts = name.split(/\s+/);
        if (parts.length >= 2) {
          return { family: parts[parts.length - 1], given: parts.slice(0, -1).join(" ") };
        }
        return { family: name, given: "" };
      });
      var published = tx("published");
      var year = published ? (published.match(/\d{4}/) || [""])[0] : "";
      var arxId = (tx("id").match(/abs\/(\S+)$/) || [null, id])[1];
      // DOI element if present
      var doiEl = entry.getElementsByTagName("arxiv:doi")[0] || entry.querySelector("doi");
      return {
        type: "article",
        authors: authors,
        title: tx("title").replace(/\s+/g, " "),
        container: "arXiv preprint arXiv:" + arxId,
        volume: "", issue: "", pages: "",
        year: year,
        publisher: "",
        doi: doiEl ? clean(doiEl.textContent) : "",
        url: "https://arxiv.org/abs/" + arxId,
        arxivId: arxId.replace(/v\d+$/, "")   // bare ID, for BibTeX's eprint
      };
    });
  }

  return {
    esc: esc, clean: clean, decodeEntities: decodeEntities, initials: initials,
    titleCase: titleCase, plainTitle: plainTitle, formatAPA: formatAPA, formatMLA: formatMLA, formatChicago: formatChicago, formatIEEE: formatIEEE, formatACM: formatACM,
    detectType: detectType, yearFromIssued: yearFromIssued, fetchDOI: fetchDOI, fetchISBN: fetchISBN, fetchArxiv: fetchArxiv
  };
});
