/* Alt Text Generator page. External file so the strict CSP permits it. The image you choose is read in the browser
   only to show it here. It is never uploaded, and nothing on this page describes it for you. */
(function () {
  "use strict";
  var A = window.AltText;
  var $ = function (id) { return document.getElementById(id); };
  var drop = $("at-drop");
  if (!A || !drop) return;
  var fileIn = $("at-file"), status = $("at-status"), preview = $("at-preview"), previewImg = $("at-preview-img"), previewCap = $("at-preview-cap");
  var types = $("at-types"), guide = $("at-guide"), alt = $("at-alt"), nearby = $("at-nearby"), imageText = $("at-imagetext"), textField = $("at-text-field");
  var count = $("at-count"), checks = $("at-checks"), outBox = $("at-outputs");
  var MAX_PREVIEW = 25 * 1024 * 1024;
  var fileName = "", used = false, copied = false, timer = null;

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function touch() { if (!used) { used = true; track("tool_use", "alt-text-generator"); } }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function currentType() {
    var r = types.querySelector("input:checked");
    return A.typeById(r ? r.value : "informative");
  }

  function drawGuide(t) {
    guide.textContent = "";
    guide.appendChild(el("h3", null, t.label + ": what to write"));
    var ul = el("ul");
    t.steps.forEach(function (s) { ul.appendChild(el("li", null, s)); });
    guide.appendChild(ul);
  }

  function drawCount() {
    var t = currentType();
    count.className = "at-count";
    count.textContent = "";
    if (t.id === "decorative") { count.textContent = "Decorative images use an empty alt, so there is nothing to count."; return; }
    var m = A.measure(alt.value);
    count.classList.add("is-" + m.status);
    count.appendChild(el("strong", null, m.chars + (m.chars === 1 ? " character" : " characters") + ", " + m.words + (m.words === 1 ? " word" : " words")));
    count.appendChild(document.createTextNode(". Around " + A.GUIDE_LENGTH + " or fewer suits most images. That is a guideline, not a rule: WCAG sets no limit."));
  }

  function drawChecks() {
    var t = currentType();
    checks.textContent = "";
    var list = A.check(alt.value, { type: t.id, nearby: nearby.value, imageText: imageText.value });
    if (!list.length) {
      if (t.id !== "decorative" && A.normalize(alt.value)) checks.appendChild(el("li", "at-clear", "No common problems found. Read it aloud once, as a person who cannot see the image would hear it."));
      return;
    }
    list.forEach(function (c) {
      var li = el("li", c.level === "fix" ? "is-fix" : "is-tip");
      li.appendChild(el("span", "at-check-tag", c.level === "fix" ? "Worth fixing: " : "Optional: "));
      li.appendChild(document.createTextNode(c.text));
      checks.appendChild(li);
    });
  }

  function copyButton(getText) {
    var b = el("button", "btn btn-ghost at-small", "Copy");
    b.type = "button";
    b.addEventListener("click", function () {
      var done = function () {
        b.textContent = "Copied"; setTimeout(function () { b.textContent = "Copy"; }, 1600);
        if (!copied) { copied = true; track("tool_outcome", "ok"); }
      };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(getText()).then(done, function () {});
    });
    return b;
  }

  var LATEX_NOTE = "Put \\DocumentMetadata{lang=en-US,tagging=on} on the first line of your file, before \\documentclass. Change en-US to your document's language. " +
    "Without this line the file still compiles, but the alt text is not saved in the PDF. You need the graphicx package and a current LaTeX, such as TeX Live 2026.";

  function drawOutputs() {
    var t = currentType(), dec = t.id === "decorative";
    outBox.textContent = "";
    if (!dec && !A.normalize(alt.value)) { outBox.hidden = true; return; }
    outBox.hidden = false;
    var o = A.outputs(alt.value, { decorative: dec, src: fileName });
    outBox.appendChild(el("h2", null, "Copy it"));
    [["HTML", o.html], ["Markdown", o.markdown], ["LaTeX", o.latex], ["Plain text", dec ? "(empty: use alt=\"\")" : o.plain]].forEach(function (p) {
      var wrap = el("div", "at-out");
      wrap.appendChild(el("h3", null, p[0]));
      var pre = el("pre"), code = el("code", null, p[1]);
      pre.appendChild(code);
      wrap.appendChild(pre);
      if (p[0] === "LaTeX") wrap.appendChild(el("p", "at-note", LATEX_NOTE));
      wrap.appendChild(copyButton(function () { return p[0] === "Plain text" ? o.plain : p[1]; }));
      outBox.appendChild(wrap);
    });
  }

  function refresh() {
    var t = currentType(), dec = t.id === "decorative";
    alt.disabled = dec;
    textField.hidden = t.id !== "text";
    drawGuide(t);
    drawCount();
    drawChecks();
    drawOutputs();
  }
  // The counter and the snippets follow every keystroke; the checks wait for a pause so a screen reader is not interrupted mid-word.
  function onInput() {
    touch();
    drawCount();
    drawOutputs();
    clearTimeout(timer);
    timer = setTimeout(drawChecks, 700);
  }

  function setStatus(m) { status.textContent = m; }
  function showFile(file) {
    touch();
    if (!file) return;
    if (!/^image\//.test(file.type)) { setStatus("That is not an image file. You can still write the alt text without a preview."); return; }
    fileName = file.name;
    if (file.size > MAX_PREVIEW) { setStatus("That file is over 25 MB, so it is not previewed. You can still write the alt text."); drawOutputs(); return; }
    var r = new FileReader();
    r.onload = function () {
      previewImg.onerror = function () {
        preview.hidden = true;
        setStatus("Your browser cannot show this kind of image. You can still write the alt text. HEIC photos show after converting them to JPG.");
      };
      previewImg.onload = function () { preview.hidden = false; setStatus(""); };
      previewImg.alt = "The image you chose, shown so you can describe it: " + file.name;
      previewImg.src = String(r.result);
      previewCap.textContent = file.name;
      drawOutputs();
    };
    r.onerror = function () { setStatus("The file could not be read. You can still write the alt text."); };
    r.readAsDataURL(file);
  }

  fileIn.addEventListener("change", function () { showFile(fileIn.files && fileIn.files[0]); });
  ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-over"); }); });
  ["dragleave", "drop"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("is-over"); }); });
  drop.addEventListener("drop", function (e) { var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; if (f) showFile(f); });
  types.addEventListener("change", function () { touch(); refresh(); });
  alt.addEventListener("input", onInput);
  nearby.addEventListener("input", onInput);
  imageText.addEventListener("input", onInput);
  refresh();
})();
