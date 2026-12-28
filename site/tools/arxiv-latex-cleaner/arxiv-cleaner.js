/* arXiv LaTeX Cleaner page. External file so the strict CSP permits it. The zip is opened with the copy of JSZip
   hosted on this site; nothing is uploaded. The only network call is the anonymous count that the tool was used. */
(function () {
  "use strict";
  var AC = window.ArxivCleaner;
  var $ = function (id) { return document.getElementById(id); };
  var drop = $("ac-drop"), fileIn = $("ac-file"), status = $("ac-status"), results = $("ac-results");
  var pasteIn = $("ac-paste"), pasteOut = $("ac-paste-out"), pasteBox = $("ac-paste-result");
  var counted = false, current = null;
  var MAX_ZIP = 200 * 1024 * 1024, MAX_TEXT = 5 * 1024 * 1024;
  var TEXT_EXT = [".tex", ".sty", ".cls", ".bib", ".bbx", ".cbx", ".def", ".cfg", ".clo"];

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function countUse() { if (!counted) { counted = true; track("tool_use", "arxiv-latex-cleaner"); } }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function setStatus(msg, busy) { status.textContent = msg; status.classList.toggle("is-busy", !!busy); }

  function options() {
    return {
      comments: $("ac-opt-comments").checked,
      commentEnv: $("ac-opt-env").checked,
      iffalse: $("ac-opt-iffalse").checked,
      commands: $("ac-opt-commands").value.split(/[\s,]+/).filter(Boolean),
      verbatim: $("ac-opt-verbatim").value.split(/[\s,]+/).filter(Boolean)
    };
  }

  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  function countLine(c) {
    var parts = [];
    if (c.comments) parts.push(plural(c.comments, "comment", "comments"));
    if (c.commentEnvs) parts.push(plural(c.commentEnvs, "comment block", "comment blocks"));
    if (c.iffalse) parts.push(plural(c.iffalse, "\\iffalse block", "\\iffalse blocks"));
    if (c.commands) parts.push(plural(c.commands, "command", "commands"));
    return parts.length ? "Removed " + parts.join(", ") : "No changes";
  }
  function size(n) {
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / 1024 / 1024).toFixed(1) + " MB";
  }

  function download(blob, name) {
    var url = URL.createObjectURL(blob), a = document.createElement("a");
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
  }

  function copyButton(get, label) {
    var b = el("button", "btn btn-ghost ac-small", label);
    b.type = "button";
    b.addEventListener("click", function () {
      var done = function () { b.textContent = "Copied"; setTimeout(function () { b.textContent = label; }, 1600); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(get()).then(done, function () {});
    });
    return b;
  }

  // ---------- a project zip, or several files ----------

  // Strict UTF-8: a file that is not UTF-8 is not read or changed, so no character is ever replaced.
  var UTF8 = typeof TextDecoder === "function" ? new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }) : null;
  function decode(bytes, rec) {
    try { rec.text = UTF8.decode(bytes); } catch (e) { rec.unreadable = true; }
  }

  async function readZip(file) {
    var zip = await window.JSZip.loadAsync(file);
    var files = {}, entries = [];
    zip.forEach(function (path, entry) { if (!entry.dir) entries.push([path, entry]); });
    for (var i = 0; i < entries.length; i++) {
      var p = entries[i][0], entry = entries[i][1];
      var rec = { size: entry._data && entry._data.uncompressedSize || 0, entry: entry };
      if (TEXT_EXT.indexOf(AC.ext(p)) >= 0 && rec.size <= MAX_TEXT && !/(^|\/)__MACOSX\//.test(p)) {
        var bytes = await entry.async("uint8array");
        if (!rec.size) rec.size = bytes.length;
        decode(bytes, rec);
      }
      files[p] = rec;
    }
    return files;
  }

  async function readLoose(list) {
    var files = {};
    for (var i = 0; i < list.length; i++) {
      var f = list[i], rec = { size: f.size, blob: f };
      if (TEXT_EXT.indexOf(AC.ext(f.name)) >= 0 && f.size <= MAX_TEXT) decode(new Uint8Array(await f.arrayBuffer()), rec);
      files[f.name] = rec;
    }
    return files;
  }

  async function run(list) {
    if (!list || !list.length) return;
    countUse();
    results.hidden = true;
    pasteBox.hidden = true;
    var zipFile = null;
    for (var i = 0; i < list.length; i++) if (/\.zip$/i.test(list[i].name)) zipFile = list[i];
    try {
      var files, name;
      if (zipFile) {
        if (!window.JSZip || !UTF8) { setStatus("The zip reader did not load. Reload the page and try again."); return; }
        if (zipFile.size > MAX_ZIP) { setStatus("That zip is over 200 MB. arXiv projects are usually far smaller: check for a stray dataset or video."); track("tool_outcome", "limit"); return; }
        setStatus("Reading " + zipFile.name + "...", true);
        files = await readZip(zipFile);
        name = zipFile.name.replace(/\.zip$/i, "");
      } else {
        setStatus("Reading " + plural(list.length, "file", "files") + "...", true);
        files = await readLoose(list);
        name = list.length === 1 ? list[0].name.replace(/\.[^.]+$/, "") : "paper";
      }
      current = { files: files, name: name, isZip: !!zipFile, plan: AC.plan(files, options()) };
      render();
      setStatus("");
      track("tool_outcome", "ok");
    } catch (err) {
      setStatus("Could not read that file. If it is a zip, check that it opens on your computer.");
      track("tool_outcome", "error");
    }
  }

  function render() {
    var plan = current.plan, rows = plan.rows;
    results.textContent = "";
    var removed = rows.filter(function (r) { return r.action === "remove"; });
    var tex = rows.filter(function (r) { return r.cleaned; });
    var totals = { comments: 0, commentEnvs: 0, iffalse: 0, commands: 0 };
    tex.forEach(function (r) { Object.keys(totals).forEach(function (k) { totals[k] += r.cleaned.counts[k]; }); });

    results.appendChild(el("h2", null, "What changes"));
    var sum = el("p", "ac-summary");
    sum.textContent = countLine(totals).replace(/^No changes$/, "No comments or commands to remove") +
      " across " + plural(tex.length, ".tex file", ".tex files") + ". " +
      (removed.length ? plural(removed.length, "file is", "files are") + " marked to leave out of the zip." : "No files are marked to leave out.");
    results.appendChild(sum);
    if (plan.roots.length) {
      results.appendChild(el("p", "ac-note", "Main file: " + plan.roots.map(function (r) { return r.slice(plan.prefix.length); }).join(", ") +
        (plan.prefix ? ". The zip's top folder, " + plan.prefix.replace(/\/$/, "") + ", is dropped, so the main file sits at the top level of the cleaned zip." : ".")));
    }
    var notes = plan.notes.slice();
    tex.forEach(function (r) { r.cleaned.kept.forEach(function (k) { notes.push(r.path.slice(plan.prefix.length) + ": " + k); }); });
    if (notes.length) {
      var ul = el("ul", "ac-notes");
      notes.forEach(function (n) { ul.appendChild(el("li", null, n)); });
      results.appendChild(ul);
    }

    var wrap = el("div", "ac-table-wrap");
    var table = el("table", "ac-table");
    table.setAttribute("aria-label", "Files in the project and whether each goes into the cleaned zip");
    var thead = el("thead"), hr = el("tr");
    ["Include", "File", "Size", "Why"].forEach(function (h) { var th = el("th", null, h); th.scope = "col"; hr.appendChild(th); });
    thead.appendChild(hr); table.appendChild(thead);
    var tbody = el("tbody");
    rows.forEach(function (r, i) {
      var tr = el("tr", r.action === "remove" ? "is-removed" : "");
      var td0 = el("td"), box = el("input");
      box.type = "checkbox"; box.checked = r.action === "keep"; box.id = "ac-row-" + i;
      box.addEventListener("change", function () { r.include = box.checked; tr.classList.toggle("is-removed", !box.checked); });
      r.include = box.checked;
      td0.appendChild(box);
      var td1 = el("td", "ac-path"), lab = el("label", null, r.path.slice(plan.prefix.length) || r.path);
      lab.htmlFor = box.id; td1.appendChild(lab);
      var rec = current.files[r.path];
      var td2 = el("td", "ac-size", size(rec && rec.size || 0));
      var why = r.reason;
      if (r.cleaned && AC.total(r.cleaned.counts)) why = (why ? why + ". " : "") + countLine(r.cleaned.counts) + ".";
      var td3 = el("td", "ac-why", why);
      [td0, td1, td2, td3].forEach(function (t) { tr.appendChild(t); });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody); wrap.appendChild(table); results.appendChild(wrap);

    var actions = el("div", "ac-actions");
    var dl = el("button", "btn btn-primary ac-small", "Download the cleaned zip");
    dl.type = "button";
    dl.addEventListener("click", buildZip);
    actions.appendChild(dl);
    if (tex.length === 1) {
      var one = el("button", "btn btn-ghost ac-small", "Download only the cleaned .tex");
      one.type = "button";
      one.addEventListener("click", function () {
        download(new Blob([tex[0].cleaned.text], { type: "text/plain" }), tex[0].path.split("/").pop());
      });
      actions.appendChild(one);
    }
    results.appendChild(actions);
    results.appendChild(el("p", "ac-note", "Compile the cleaned zip once before you upload it. The cleaner keeps anything it cannot read for certain, but a package or macro it does not know can still need a file it marked."));
    results.hidden = false;
    results.focus();
  }

  async function buildZip() {
    if (!window.JSZip) { setStatus("The zip writer did not load. Reload the page and try again."); return; }
    setStatus("Building the zip...", true);
    try {
      var out = new window.JSZip(), plan = current.plan, n = 0;
      for (var i = 0; i < plan.rows.length; i++) {
        var r = plan.rows[i];
        if (!r.include) continue;
        var rel = r.path.slice(plan.prefix.length), rec = current.files[r.path];
        if (r.cleaned) out.file(rel, r.cleaned.text);
        else if (rec.unreadable && rec.entry) out.file(rel, await rec.entry.async("uint8array"));
        else if (rec.entry) out.file(rel, await rec.entry.async("uint8array"));
        else if (rec.blob) out.file(rel, rec.blob);
        else if (typeof rec.text === "string") out.file(rel, rec.text);
        n++;
      }
      var blob = await out.generateAsync({ type: "blob", compression: "DEFLATE" });
      download(blob, current.name + "-arxiv.zip");
      setStatus("Saved " + current.name + "-arxiv.zip: " + plural(n, "file", "files") + ", " + size(blob.size) + ".");
    } catch (err) {
      setStatus("Could not build the zip. Try again, or download the cleaned .tex alone.");
    }
  }

  // ---------- pasted text ----------

  function runPaste() {
    var text = pasteIn.value;
    if (!text.trim()) { setStatus("Paste some LaTeX first."); return; }
    countUse();
    results.hidden = true;
    var o = options();
    var found = AC.detectVerbatim(text).filter(function (v) { return o.verbatim.indexOf(v) < 0; });
    o.verbatim = o.verbatim.concat(found);
    var r = AC.cleanTex(text, o);
    pasteOut.value = r.text;
    var line = countLine(r.counts) + "." + (found.length ? " Treated as verbatim: " + found.join(", ") + "." : "") +
      (r.kept.length ? " " + r.kept.join(" ") : "");
    $("ac-paste-summary").textContent = line;
    pasteBox.hidden = false;
    setStatus("");
    track("tool_outcome", "ok");
  }

  // ---------- wiring ----------

  fileIn.addEventListener("change", function () { run(Array.prototype.slice.call(fileIn.files)); fileIn.value = ""; });
  ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-over"); }); });
  ["dragleave", "drop"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("is-over"); }); });
  drop.addEventListener("drop", function (e) { run(Array.prototype.slice.call(e.dataTransfer.files)); });
  $("ac-clean-paste").addEventListener("click", runPaste);
  $("ac-paste-copy").appendChild(copyButton(function () { return pasteOut.value; }, "Copy cleaned text"));
  $("ac-sample").addEventListener("click", function () {
    pasteIn.value = [
      "\\documentclass{article}",
      "\\usepackage{todonotes}",
      "\\begin{document}",
      "% Reviewer 2 will hate this paragraph. Rewrite before the deadline.",
      "We reach 94\\% accuracy on the test set. % was 91% before the bug fix",
      "\\todo{Add the ablation table}",
      "\\iffalse",
      "An older draft of the results.",
      "\\fi",
      "See \\url{https://example.org/data%20set} for the data.",
      "\\end{document}"
    ].join("\n");
    runPaste();
  });
  // Changing an option re-runs whatever was cleaned last.
  ["ac-opt-comments", "ac-opt-env", "ac-opt-iffalse", "ac-opt-commands", "ac-opt-verbatim"].forEach(function (id) {
    $(id).addEventListener("change", function () {
      if (current && !results.hidden) { current.plan = AC.plan(current.files, options()); render(); }
      else if (!pasteBox.hidden) runPaste();
    });
  });
})();
