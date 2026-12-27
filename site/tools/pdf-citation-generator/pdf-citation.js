/* PDF Citation Generator page. External file so the strict CSP permits it. The PDF is read in the browser with the
   self-hosted pdf.js and never sent anywhere. Only the identifier found in it goes out: a DOI to Crossref, an arXiv ID
   to this site's arXiv lookup, an ISBN to Open Library, the same lookups the Citation Generator makes. */
(function () {
  "use strict";
  var PC = window.PdfCite, C = window.CiteCore;
  var PDFJS = "/assets/vendor/pdfjs-6.4.299/pdf.min.mjs";
  var WORKER = "/assets/vendor/pdfjs-6.4.299/pdf.worker.min.mjs";
  var MAX_BYTES = 200 * 1024 * 1024, PAGES = 2;
  var $ = function (id) { return document.getElementById(id); };
  var drop = $("pc-drop"), fileIn = $("pc-file"), status = $("pc-status");
  var found = $("pc-found"), cites = $("pc-cites"), form = $("pc-form");
  if (!PC || !C || !drop) return;
  var counted = false, toggle = $("pc-manual-toggle");
  function showForm() { form.hidden = false; toggle.hidden = true; }

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function setStatus(msg, busy) { status.textContent = msg; status.classList.toggle("is-busy", !!busy); }

  var pdfjsPromise = null;
  function loadPdfjs() {
    if (!pdfjsPromise) pdfjsPromise = import(PDFJS).then(function (m) { m.GlobalWorkerOptions.workerSrc = WORKER; return m; });
    return pdfjsPromise;
  }

  /* The formatters return escaped HTML whose only tag is <em>. Build text and em nodes from it, so nothing is parsed as markup. */
  function decode(s) {
    return s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
  }
  function fill(p, html) {
    p.textContent = "";
    String(html).split(/(<\/?em>)/).forEach(function (part, i, all) {
      if (part === "<em>" || part === "</em>" || !part) return;
      var inEm = i > 0 && all[i - 1] === "<em>";
      p.appendChild(inEm ? el("em", null, decode(part)) : document.createTextNode(decode(part)));
    });
  }

  function copyButton(p) {
    var b = el("button", "btn btn-ghost pc-small", "Copy");
    b.type = "button";
    b.addEventListener("click", function () {
      var done = function () { b.textContent = "Copied"; setTimeout(function () { b.textContent = "Copy"; }, 1600); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(p.textContent).then(done, function () {});
    });
    return b;
  }

  function render(d, source) {
    cites.textContent = "";
    cites.appendChild(el("h2", null, "Citation"));
    cites.appendChild(el("p", "pc-note", source));
    [["APA 7th", C.formatAPA], ["MLA 9th", C.formatMLA], ["Chicago (author-date)", C.formatChicago], ["IEEE", C.formatIEEE],
      ["ACM Reference Format", C.formatACM]].forEach(function (s) {
      var card = el("div", "pc-cite"), p = el("p", "pc-cite-text");
      card.appendChild(el("h3", null, s[0]));
      var html = s[1](d);
      if (html) fill(p, html); else p.textContent = "Not enough details for this style.";
      card.appendChild(p);
      if (html) card.appendChild(copyButton(p));
      cites.appendChild(card);
    });
    var bib = el("div", "pc-cite"), pre = el("pre", "pc-bibtex", PC.bibtex(d));
    bib.appendChild(el("h3", null, "BibTeX"));
    bib.appendChild(pre);
    bib.appendChild(copyButton(pre));
    cites.appendChild(bib);
    cites.hidden = false;
  }

  function errorText(err, c) {
    if (err && err.kind === "busy") return "arXiv is busy. Try again in a minute, or fill in the details below.";
    if (err && err.kind === "notfound") {
      return c.type === "doi" ? "Crossref has no record for " + c.value + ". Some DOIs (Zenodo, figshare, many datasets) are registered elsewhere. Fill in the details below."
        : "No record was found for " + c.value + ". Fill in the details below.";
    }
    if (err && err.kind === "http") return "The lookup returned an error (HTTP " + err.status + "). Try again later, or fill in the details below.";
    return "The lookup could not finish. Check your connection, or fill in the details below.";
  }

  /* A DOI read across a line break and the same DOI read without the join are two candidates. When Crossref has
     no record for one, try the other before asking for details. */
  function variantOf(c, ids, tried) {
    if (c.type !== "doi") return null;
    var v = c.value.toLowerCase();
    return ids.filter(function (o) {
      var w = o.value.toLowerCase();
      return o.type === "doi" && !tried[w] && w !== v && (v.indexOf(w) === 0 || w.indexOf(v) === 0);
    })[0] || null;
  }

  async function lookup(c, ids, tried) {
    ids = ids || []; tried = tried || {};
    tried[c.value.toLowerCase()] = true;
    setStatus("Looking up " + (c.type === "doi" ? "DOI " : c.type === "arxiv" ? "arXiv " : "ISBN ") + c.value + "...", true);
    try {
      var d = c.type === "doi" ? await C.fetchDOI(c.value) : c.type === "arxiv" ? await C.fetchArxiv(c.value) : await C.fetchISBN(c.value);
      setStatus("");
      render(d, "From " + (c.type === "doi" ? "Crossref's record for DOI " : c.type === "arxiv" ? "arXiv's record for " : "Open Library's record for ISBN ") + c.value + ", found " + c.where + ".");
      track("tool_outcome", "ok");
    } catch (err) {
      var next = err && err.kind === "notfound" ? variantOf(c, ids, tried) : null;
      if (next) {
        // The listed DOI becomes the reading that is tried next, so the list matches the citation shown.
        [].forEach.call(found.querySelectorAll('input[name="pc-id"]'), function (r) {
          if (r.value !== c.type + ":" + c.value) return;
          r.value = next.type + ":" + next.value;
          var label = r.parentNode.querySelector("strong");
          if (label) label.textContent = "DOI " + next.value;
        });
        return lookup(next, ids, tried);
      }
      setStatus(errorText(err, c));
      cites.hidden = true;
      showForm();
      track("tool_outcome", "error");
    }
  }

  function showFound(all) {
    var ids = all.filter(function (c) { return !c.variant; });
    found.textContent = "";
    if (!ids.length) {
      found.appendChild(el("p", "pc-summary", "No DOI, arXiv ID or ISBN was found on the first pages or in the PDF's metadata."));
      found.appendChild(el("p", "pc-note", "The details below come from the PDF's own fields. Check each one before you use the citation."));
      found.hidden = false;
      return;
    }
    var fs = el("fieldset", "pc-ids"), lg = el("legend", null, ids.length === 1 ? "Identifier found" : "Identifiers found, best first");
    fs.appendChild(lg);
    ids.slice(0, 6).forEach(function (c, i) {
      var lab = el("label", "pc-check"), r = el("input");
      r.type = "radio"; r.name = "pc-id"; r.value = c.type + ":" + c.value; r.checked = i === 0;
      r.addEventListener("change", function () { if (r.checked) lookup(c, all); });
      lab.appendChild(r);
      var span = el("span");
      span.appendChild(el("strong", null, (c.type === "doi" ? "DOI " : c.type === "arxiv" ? "arXiv " : "ISBN ") + c.value));
      span.appendChild(document.createTextNode(", found " + c.where));
      lab.appendChild(span);
      fs.appendChild(lab);
    });
    found.appendChild(fs);
    if (ids.length > 1) found.appendChild(el("p", "pc-note", "A first page can also show the DOI of a cited paper. If the citation below is for another paper, pick the next one."));
    found.hidden = false;
  }

  function prefill(meta) {
    $("pc-title").value = meta.title || "";
    $("pc-authors").value = (meta.authors || []).map(function (a) { return a.given ? a.family + ", " + a.given : a.family; }).join("; ");
    $("pc-year").value = meta.year || "";
    $("pc-container").value = meta.container || "";
    $("pc-url").value = "";
  }

  async function pageText(pdf, n) {
    var page = await pdf.getPage(n), tc = await page.getTextContent();
    return tc.items.map(function (it) { return (it.str || "") + (it.hasEOL ? "\n" : ""); }).join("");
  }

  async function run(file) {
    if (!file) return;
    if (!counted) { counted = true; track("tool_use", "pdf-citation-generator"); }
    found.hidden = true; cites.hidden = true; form.hidden = true; toggle.hidden = false;
    if (file.size > MAX_BYTES) { setStatus("That file is over 200 MB. Choose a smaller PDF."); track("tool_outcome", "limit"); return; }
    setStatus("Reading " + file.name + "...", true);
    try {
      var pdfjs = await loadPdfjs();
      var pdf = await pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()), verbosity: 0 }).promise;
      var info = {}, xmp = "";
      try {
        var m = await pdf.getMetadata();
        info = m.info || {};
        xmp = m.metadata && m.metadata.getRaw ? String(m.metadata.getRaw() || "") : "";
      } catch (e) { /* no metadata */ }
      var pages = [];
      for (var n = 1; n <= Math.min(pdf.numPages, PAGES); n++) pages.push(await pageText(pdf, n));
      var ids = PC.findIds(pages, xmp, info);
      prefill(PC.fromMetadata(info, xmp));
      showFound(ids);
      var first = ids.filter(function (c) { return !c.variant; })[0];
      if (first) { await lookup(first, ids); }
      else { setStatus(""); showForm(); track("tool_outcome", "ok"); }
    } catch (err) {
      setStatus(err && err.name === "PasswordException" ? "That PDF is password-protected. Open it, save a copy without a password, and try again."
        : "Could not read that file as a PDF.");
      track("tool_outcome", "error");
    }
  }

  function manual(e) {
    e.preventDefault();
    var v = function (id) { return $(id).value.trim(); };
    // One person per semicolon, as "Family, Given" or "Given Family".
    var authors = v("pc-authors").split(/\s*;\s*/).filter(Boolean).map(function (s) {
      var i = s.indexOf(",");
      if (i > 0) return { family: s.slice(0, i).trim(), given: s.slice(i + 1).trim() };
      var w = s.split(/\s+/);
      return w.length > 1 ? { family: w.pop(), given: w.join(" ") } : { family: s, given: "" };
    });
    var d = { type: $("pc-type").value, authors: authors, title: v("pc-title"), container: v("pc-container"),
      publisher: v("pc-container"), volume: "", issue: "", pages: "", year: v("pc-year"), doi: "", url: v("pc-url") };
    if (!d.title && !authors.length) { setStatus("Add at least a title or an author."); return; }
    setStatus("");
    render(d, "From the details in the form. Check them against the PDF's first page.");
  }

  fileIn.addEventListener("change", function () { run(fileIn.files[0]); fileIn.value = ""; });
  ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-over"); }); });
  ["dragleave", "drop"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("is-over"); }); });
  drop.addEventListener("drop", function (e) { run(e.dataTransfer.files[0]); });
  form.addEventListener("submit", manual);
  toggle.addEventListener("click", function () { showForm(); $("pc-title").focus(); });
})();
