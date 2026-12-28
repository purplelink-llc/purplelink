/* Wording Review page: paste or open a draft, count the AI tells with ProseCore, and show each one in place.
   Everything runs in this tab. The text is never sent anywhere; the page reports only an anonymous "tool used". */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var input = $("pr-text"), fileIn = $("pr-file"), status = $("pr-status"), result = $("pr-result");
  var summary = $("pr-summary"), rulesBox = $("pr-rules"), marked = $("pr-marked"), showNotes = $("pr-show-notes");
  var RULES = null, byId = {}, used = false, scored = false, timer = 0, last = null;

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function setStatus(msg, kind) { status.textContent = msg || ""; status.className = "pr-status" + (kind ? " is-" + kind : ""); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function fmt(n) { return n.toLocaleString("en-US"); }

  fetch("/tools/wording-review/prose-rules.json").then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (data) {
      RULES = data;
      data.rules.forEach(function (r) { byId[r.id] = r; });
      if (input.value.trim()) run();
    })
    .catch(function () { setStatus("The rule list did not load. Reload the page to try again.", "error"); });

  var BANDS = {
    short: "That is too short to judge. Paste at least a few paragraphs.",
    low: "Low. All 13 papers from before chatbots that we checked scored under 1.",
    some: "Some. Papers from before chatbots scored under 1. Look at each phrase below.",
    high: "High. This reads like a chatbot draft in places. The list below shows where."
  };

  function run() {
    if (!RULES) return;
    var text = input.value;
    if (!text.trim()) { result.hidden = true; setStatus(""); return; }
    if (!used) { used = true; track("tool_use", "wording-review"); }
    var a = window.ProseCore.analyze(text, RULES);
    last = { text: text.replace(/\r\n?/g, "\n"), a: a };
    renderSummary(a);
    renderRules(a);
    renderMarked();
    result.hidden = false;
    setStatus("");
    if (!scored && a.words >= 150) { scored = true; track("tool_outcome", "ok"); }
  }

  function renderSummary(a) {
    summary.textContent = "";
    var b = window.ProseCore.band(a.per1000, a.words);
    var big = el("p", "pr-score");
    big.appendChild(el("strong", null, String(a.per1000)));
    big.appendChild(document.createTextNode(" tells per 1,000 words"));
    summary.appendChild(big);
    summary.appendChild(el("p", "pr-band is-" + b, BANDS[b]));
    summary.appendChild(el("p", "pr-counts",
      fmt(a.tells) + (a.tells === 1 ? " tell" : " tells") + " and " + fmt(a.notes) + (a.notes === 1 ? " note" : " notes") +
      " in " + fmt(a.words) + " words. Citations, math, quotations and the reference list are not counted."));
  }

  function renderRules(a) {
    rulesBox.textContent = "";
    var order = RULES.rules.filter(function (r) { return a.byRule[r.id]; });
    if (!order.length) { rulesBox.appendChild(el("p", "pr-clear", "Nothing on the list was found.")); return; }
    order.forEach(function (r) {
      var box = el("div", "pr-rule is-" + r.level);
      var head = el("h3");
      head.appendChild(el("span", "pr-rule-name", r.label));
      head.appendChild(el("span", "pr-rule-count", (r.level === "tell" ? "Tell" : "Note") + " · " + a.byRule[r.id]));
      box.appendChild(head);
      box.appendChild(el("p", "pr-rule-why", r.why));
      var fix = el("p", "pr-rule-fix"); fix.appendChild(el("strong", null, "Fix: ")); fix.appendChild(document.createTextNode(r.fix));
      box.appendChild(fix);
      var ex = a.hits.filter(function (h) { return h.id === r.id; }).slice(0, 3);
      var ul = el("ul", "pr-examples");
      ex.forEach(function (h) { ul.appendChild(el("li", null, context(h))); });
      box.appendChild(ul);
      rulesBox.appendChild(box);
    });
  }

  // A short window of the sentence around a hit, so the example makes sense on its own.
  function context(h) {
    var t = last.text, s = Math.max(0, h.start - 50), e = Math.min(t.length, h.end + 50);
    return (s > 0 ? "…" : "") + t.slice(s, e).replace(/\s+/g, " ").trim() + (e < t.length ? "…" : "");
  }

  function renderMarked() {
    marked.textContent = "";
    if (!last) return;
    var t = last.text, pos = 0, notes = showNotes.checked, frag = document.createDocumentFragment();
    last.a.hits.forEach(function (h) {
      if (h.level === "note" && !notes) return;
      if (h.start > pos) frag.appendChild(document.createTextNode(t.slice(pos, h.start)));
      var m = el("mark", "pr-mark is-" + h.level, t.slice(h.start, h.end));
      m.title = byId[h.id] ? byId[h.id].label : h.id;
      frag.appendChild(m);
      pos = h.end;
    });
    frag.appendChild(document.createTextNode(t.slice(pos)));
    marked.appendChild(frag);
  }

  // .docx: the text of word/document.xml, one paragraph per line. JSZip is self-hosted and loaded only when needed.
  function loadJSZip() {
    if (window.JSZip) return Promise.resolve(window.JSZip);
    return new Promise(function (ok, fail) {
      var s = document.createElement("script");
      s.src = "/assets/vendor/jszip/jszip.min.js";
      s.onload = function () { ok(window.JSZip); };
      s.onerror = function () { fail(new Error("jszip")); };
      document.head.appendChild(s);
    });
  }

  function docxText(buf) {
    return loadJSZip().then(function (JSZip) { return JSZip.loadAsync(buf); }).then(function (zip) {
      var f = zip.file("word/document.xml");
      if (!f) throw new Error("not-docx");
      return f.async("string");
    }).then(function (xml) {
      var doc = new DOMParser().parseFromString(xml, "application/xml");
      var W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main", out = [];
      var ps = doc.getElementsByTagNameNS(W, "p");
      for (var i = 0; i < ps.length; i++) {
        var line = "", nodes = ps[i].getElementsByTagNameNS(W, "*");
        for (var j = 0; j < nodes.length; j++) {
          var n = nodes[j].localName;
          if (n === "t") line += nodes[j].textContent;
          else if (n === "tab") line += "\t";
          else if (n === "br") line += "\n";
        }
        out.push(line);
      }
      return out.join("\n");
    });
  }

  function openFile(file) {
    if (!file) return;
    var name = file.name.toLowerCase();
    if (file.size > 20 * 1024 * 1024) { setStatus("That file is over 20 MB. Paste the text instead.", "error"); return; }
    if (/\.pdf$/.test(name)) { setStatus("PDFs are not read here. Open the .docx or .tex, or paste the text.", "error"); return; }
    setStatus("Reading " + file.name + "…");
    var p = /\.docx$/.test(name)
      ? file.arrayBuffer().then(docxText)
      : /\.(tex|txt|md|markdown|text)$/.test(name) || !name.includes(".") ? file.text()
      : Promise.reject(new Error("type"));
    p.then(function (text) {
      if (/\u0000/.test(text)) throw new Error("binary");
      input.value = text;
      run();
    }).catch(function (e) {
      var m = e && e.message;
      setStatus(m === "type" ? "Open a .docx, .tex, .md or .txt file, or paste the text."
        : m === "jszip" ? "The Word reader did not load. Paste the text instead."
        : "That file could not be read as text. Open the .docx or .tex, or paste the text.", "error");
      track("tool_outcome", "error");
    });
  }

  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(run, 300); });
  fileIn.addEventListener("change", function () { openFile(fileIn.files && fileIn.files[0]); fileIn.value = ""; });
  showNotes.addEventListener("change", renderMarked);
  var drop = $("pr-drop");
  ["dragenter", "dragover"].forEach(function (t) { drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.add("is-over"); }); });
  ["dragleave", "drop"].forEach(function (t) { drop.addEventListener(t, function () { drop.classList.remove("is-over"); }); });
  drop.addEventListener("drop", function (e) { e.preventDefault(); openFile(e.dataTransfer && e.dataTransfer.files[0]); });
  $("pr-sample").addEventListener("click", function () { input.value = $("pr-sample-text").textContent.trim(); run(); input.focus(); });
  $("pr-clear").addEventListener("click", function () { input.value = ""; last = null; result.hidden = true; setStatus(""); input.focus(); });
})();
