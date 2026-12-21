/* Stock Keyword Checker page. Runs in the page: nothing you paste is sent, stored or logged. Uses StockKeywordChecker (the core file). */
(function () {
  "use strict";
  var C = window.StockKeywordChecker;
  var $ = function (id) { return document.getElementById(id); };
  var title = $("kc-title"), words = $("kc-words"), strict = $("kc-strict");
  if (!title || !C) return;
  var SAMPLE_TITLE = "Rowing boats on the Serpentine lake in Hyde Park at autumn sunrise";
  var SAMPLE_WORDS = "rowing boat, serpentine, hyde park, london, lake, autumn, sunrise, rowing boats, boats, Park Hyde, fall, trees, water, reflection, england, uk, calm, morning, morning, nobody, outdoor, ☀";
  var timer = null, used = false;

  function agency() { return document.querySelector('input[name="kc-agency"]:checked').value; }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  var LEVEL = { error: "Fix", warn: "Check", info: "Note" };
  var SOURCE = { rule: "Agency rule", guidance: "Agency guidance", check: "This tool's check" };

  function render() {
    var r = C.check(title.value, words.value, agency());
    var a = r.agency;
    $("kc-results").hidden = !(r.keywords.length || r.title);
    if ($("kc-results").hidden) return;

    var count = $("kc-count");
    var over = r.keywords.length > a.maxKeywords || (a.minKeywords && r.keywords.length < a.minKeywords);
    count.textContent = r.keywords.length + " of " + (a.minKeywords ? a.minKeywords + " to " : "up to ") + a.maxKeywords + " keywords";
    count.className = "kc-stat" + (over ? " is-warn" : "");
    $("kc-title-count").textContent = r.titleLength + " characters" + (a.titleWarn ? " (ideally under " + a.titleWarn + ")" : " (up to " + a.titleMax + ")");

    var fl = $("kc-findings");
    fl.textContent = "";
    if (!r.findings.length) fl.appendChild(el("li", "kc-ok", "No problems found against the rules and checks on this page."));
    r.findings.forEach(function (f) {
      var li = el("li", "kc-f kc-" + f.level);
      li.appendChild(el("span", "kc-tag", LEVEL[f.level]));
      li.appendChild(el("span", "kc-src", SOURCE[f.source]));
      li.appendChild(el("span", "kc-text", f.text));
      fl.appendChild(li);
    });

    var kw = $("kc-order");
    kw.textContent = "";
    r.keywords.forEach(function (k, i) {
      var li = el("li", null, k);
      if (r.firstN && i < r.firstN) li.className = "is-first";
      if (i >= a.maxKeywords) li.className = "is-cut";
      kw.appendChild(li);
    });
    $("kc-order-note").textContent = r.firstN
      ? "Your keywords in order. The first " + r.firstN + " (marked) have the greatest influence on Adobe Stock search. Keywords past " + a.maxKeywords + " are struck through."
      : "Your keywords in order. Keywords past " + a.maxKeywords + " are struck through.";

    var c = strict.checked ? r.cleanStrict : r.clean;
    $("kc-cleaned").value = c.kept.join(", ");
    $("kc-clean-note").textContent = plural(c.kept.length, "keyword", "keywords") + " kept" +
      (c.cut.length ? ", " + plural(c.cut.length, "keyword", "keywords") + " cut from the end to fit the limit" : "") +
      (strict.checked ? "." : ". Plural and word-order repeats are kept, since they only warn. Tick the box to drop them too.");
    if (!used && (title.value || words.value)) {
      used = true;
      if (window.plTrack) window.plTrack("tool_use", "stock-keyword-checker");
    }
  }

  function schedule() { clearTimeout(timer); timer = setTimeout(render, 200); }
  title.addEventListener("input", schedule);
  words.addEventListener("input", schedule);
  strict.addEventListener("change", render);
  Array.prototype.forEach.call(document.querySelectorAll('input[name="kc-agency"]'), function (r) { r.addEventListener("change", render); });
  $("kc-sample").addEventListener("click", function () { title.value = SAMPLE_TITLE; words.value = SAMPLE_WORDS; render(); words.focus(); });
  $("kc-clear").addEventListener("click", function () { title.value = ""; words.value = ""; render(); title.focus(); });

  var copy = $("kc-copy"), status = $("kc-copy-status");
  copy.addEventListener("click", function () {
    var v = $("kc-cleaned").value;
    var done = function () { status.textContent = "Copied."; };
    var fallback = function () { $("kc-cleaned").select(); try { document.execCommand("copy"); done(); } catch (e) { status.textContent = "Press Command C to copy the selected text."; } };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(v).then(done, fallback); else fallback();
  });
  render();
})();
