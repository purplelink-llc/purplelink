/* AR glasses text test. Draws test patterns and nothing else: no network, no storage, nothing typed or uploaded.
   State lives in data attributes on the stage (CSS reads them), so no inline style is ever set. */
(function () {
  "use strict";
  var wrap = document.getElementById("at-wrap");
  if (!wrap) return;
  var stage = document.getElementById("at-stage");
  var bar = document.getElementById("at-bar");
  var readout = document.getElementById("at-readout");
  var fsBtn = document.getElementById("at-full");
  var hideBtn = document.getElementById("at-hide");
  var used = false;
  var panes = ["text", "contrast", "lines", "edges"];

  function used1() {
    if (used) return;
    used = true;
    if (window.plTrack) window.plTrack("tool_use", "ar-glasses-text-test");
  }

  function radio(name, value) {
    var r = document.querySelector('input[name="' + name + '"][value="' + value + '"]');
    if (r) { r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true })); }
  }
  function checked(name) {
    var r = document.querySelector('input[name="' + name + '"]:checked');
    return r ? r.value : "";
  }

  function apply() {
    stage.setAttribute("data-bg", checked("at-bg"));
    stage.setAttribute("data-scale", checked("at-scale"));
    stage.setAttribute("data-face", checked("at-face"));
    stage.setAttribute("data-margin", checked("at-margin"));
    var pane = checked("at-pane");
    Array.prototype.forEach.call(document.querySelectorAll(".at-pane"), function (p) { p.hidden = p.id !== "at-pane-" + pane; });
  }

  function measure() {
    var dpr = window.devicePixelRatio || 1;
    var w = stage.clientWidth, h = stage.clientHeight;
    var kind = dpr >= 2 ? "HiDPI: text is drawn at twice the size, then scaled down" : dpr > 1 ? "scaled" : "1x: text is drawn at the size you see";
    readout.textContent = "Stage " + w + " by " + h + " CSS px. Pixel ratio " + (Math.round(dpr * 100) / 100) + " (" + kind + "). Screen " + screen.width + " by " + screen.height + ".";
  }

  Array.prototype.forEach.call(wrap.querySelectorAll('input[type="radio"]'), function (r) {
    r.addEventListener("change", function () { apply(); measure(); used1(); });
  });

  function inFullscreen() { return document.fullscreenElement === wrap || document.webkitFullscreenElement === wrap; }
  function toggleFull() {
    used1();
    if (inFullscreen()) { (document.exitFullscreen || document.webkitExitFullscreen).call(document); return; }
    var req = wrap.requestFullscreen || wrap.webkitRequestFullscreen;
    if (!req) { document.getElementById("at-fs-note").textContent = "This browser does not allow full screen for a page. Make the window as large as you can instead."; return; }
    var p = req.call(wrap);
    if (p && p.catch) p.catch(function () { document.getElementById("at-fs-note").textContent = "The browser refused full screen. Make the window as large as you can instead."; });
  }
  fsBtn.addEventListener("click", toggleFull);
  document.addEventListener("fullscreenchange", function () {
    fsBtn.textContent = inFullscreen() ? "Exit full screen" : "Full screen";
    setTimeout(measure, 100);
  });

  function toggleBar() {
    bar.hidden = !bar.hidden;
    hideBtn.setAttribute("aria-pressed", bar.hidden ? "true" : "false");
    measure();
  }
  hideBtn.addEventListener("click", toggleBar);

  var BG = ["black", "gray", "light", "white"], MARGIN = ["100", "95", "90", "85"];
  function cycle(name, list) {
    var i = list.indexOf(checked(name));
    radio(name, list[(i + 1) % list.length]);
  }
  document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var k = e.key.toLowerCase();
    if (k === "f") { e.preventDefault(); toggleFull(); }
    else if (k === "b") cycle("at-bg", BG);
    else if (k === "m") cycle("at-margin", MARGIN);
    else if (k === "h") toggleBar();
    else if (k >= "1" && k <= "4") radio("at-pane", panes[+k - 1]);
  });

  window.addEventListener("resize", measure);
  apply();
  measure();
  /* The bar shows controls even in full screen; Esc leaves full screen (the browser handles that key). */
})();
