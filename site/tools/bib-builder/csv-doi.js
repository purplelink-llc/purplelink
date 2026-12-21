/* BibTeX Builder: read the DOI column out of a CSV export, in the browser.
   Nothing here talks to the network; the DOIs go into the existing box and the existing lookup. */
(function (root) {
  "use strict";

  // Split CSV text into rows of cells. Handles a BOM, quoted fields, doubled quotes,
  // commas and line breaks inside quotes, CRLF, and comma, semicolon or tab delimiters.
  function parseCsv(text) {
    text = String(text || "").replace(/^\uFEFF/, "");
    var firstLine = text.split(/\r\n|\n|\r/, 1)[0] || "";
    var delim = ",", best = -1;
    [",", ";", "\t"].forEach(function (d) {
      var n = 0, q = false;
      for (var i = 0; i < firstLine.length; i++) {
        var c = firstLine[i];
        if (c === '"') q = !q; else if (c === d && !q) n++;
      }
      if (n > best) { best = n; delim = d; }
    });
    var rows = [], row = [], cell = "", q = false, i = 0, n = text.length;
    while (i < n) {
      var c = text[i];
      if (q) {
        if (c === '"') {
          if (text[i + 1] === '"') { cell += '"'; i += 2; continue; }
          q = false; i++; continue;
        }
        cell += c; i++; continue;
      }
      if (c === '"') { q = true; i++; continue; }
      if (c === delim) { row.push(cell); cell = ""; i++; continue; }
      if (c === "\r" || c === "\n") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(cell); rows.push(row); row = []; cell = ""; i++; continue;
      }
      cell += c; i++;
    }
    if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
    return rows.filter(function (r) { return r.some(function (x) { return x.trim() !== ""; }); });
  }

  function norm(h) { return String(h || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); }

  // Index of the DOI column, or -1. An exact match wins; then "digital object identifier";
  // then any header with "doi" as a word (for example "Item DOI").
  function findDoiColumn(headers) {
    var h = headers.map(norm), i;
    for (i = 0; i < h.length; i++) if (h[i] === "doi") return i;
    for (i = 0; i < h.length; i++) if (h[i] === "digital object identifier") return i;
    for (i = 0; i < h.length; i++) if (/(^| )doi( |$)/.test(h[i])) return i;
    return -1;
  }

  function findTitleColumn(headers) {
    var h = headers.map(norm), i;
    for (i = 0; i < h.length; i++) if (h[i] === "title") return i;
    for (i = 0; i < h.length; i++) if (/(^| )title( |$)/.test(h[i])) return i;
    return -1;
  }

  // Pull a bare DOI out of a cell: handles doi.org URLs and a "doi:" prefix.
  function cleanDoi(v) {
    var m = String(v || "").match(/10\.\d{4,9}\/[^\s"<>]+/);
    return m ? m[0].replace(/[.,;)\]]+$/, "") : "";
  }

  // text -> { headers, doiCol, dois, missing: [titles of rows without a DOI], rows }
  // Pass colIndex to force a column the user picked.
  function extract(text, colIndex) {
    var rows = parseCsv(text);
    if (!rows.length) return { headers: [], doiCol: -1, dois: [], missing: [], rows: 0 };
    var headers = rows[0];
    var col = typeof colIndex === "number" ? colIndex : findDoiColumn(headers);
    var out = { headers: headers, doiCol: col, dois: [], missing: [], rows: rows.length - 1 };
    if (col < 0) return out;
    var tcol = findTitleColumn(headers), seen = {};
    rows.slice(1).forEach(function (r, k) {
      var d = cleanDoi(r[col]);
      if (!d) { out.missing.push((tcol >= 0 && (r[tcol] || "").trim()) || "Row " + (k + 2)); return; }
      var key = d.toLowerCase();
      if (!seen[key]) { seen[key] = 1; out.dois.push(d); }
    });
    return out;
  }

  var api = { parseCsv: parseCsv, findDoiColumn: findDoiColumn, cleanDoi: cleanDoi, extract: extract };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.BibCsv = api;
})(typeof window !== "undefined" ? window : this);
