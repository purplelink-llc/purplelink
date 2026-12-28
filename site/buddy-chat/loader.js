/* Buddy chat launcher (docs/designs/buddy-chat.md, section 1).
   Adds chat.css and, once it has loaded, draws only the round button; chat.js loads on the first click.
   The stylesheet is added from here, not from <head>, so it never holds up the page. */
(function () {
  "use strict";
  if (window.__buddyChat) return;
  window.__buddyChat = true;

  // Holdout (docs/designs/buddy-chat.md, "Conversion pass", section 3; Ben, 2026-11-04: "start the holdout on 12-28").
  // Paired-day switchback over 56 UTC days from 2026-12-28 to 2027-02-21, drawn by scripts/draw_buddy_schedule.py:
  // seed 20261228, the first seed tried; B days per weekday Mon..Sun 3, 5, 3, 5, 5, 3, 4. On A days the launcher is
  // not drawn. On B days, outside the window, with a malformed schedule, or on any error here, it is drawn as before.
  // The arm is read from the UTC date when the page loads and kept for the page's life; nothing is sent or stored.
  // <html data-exp-buddy-chat> says "A", "B" or "off". To stop early, or to keep the chat every day afterwards, set
  // SCHEDULE to all "B".
  var START = "2026-12-28";
  var SCHEDULE = "BAABBABABAABBAABBABABAABBAABBABABAABBABABAABABBABABABABA";
  var arm = "off";
  try {
    var day = Math.floor((Date.now() - Date.parse(START + "T00:00:00Z")) / 86400000);
    if (/^[AB]+$/.test(SCHEDULE) && day >= 0 && day < SCHEDULE.length) arm = SCHEDULE.charAt(day);
  } catch (e) { arm = "off"; }
  try { document.documentElement.dataset.expBuddyChat = arm; } catch (e) {}
  if (arm === "A") return;

  var BASE = "/buddy-chat/";
  var FACE =
    '<svg class="bc-face" viewBox="0 0 100 100" aria-hidden="true" focusable="false">' +
    '<path class="bc-ear" d="M10 40 L20 6 L42 28 Z"/><path class="bc-ear" d="M90 40 L80 6 L58 28 Z"/>' +
    '<path class="bc-ear-in" d="M17 33 L22 15 L34 28 Z"/><path class="bc-ear-in" d="M83 33 L78 15 L66 28 Z"/>' +
    '<rect class="bc-head" x="3" y="22" width="94" height="72" rx="34"/>' +
    '<ellipse class="bc-muzzle" cx="50" cy="72" rx="22" ry="15"/>' +
    '<g class="bc-eyes"><g class="bc-eye-open"><circle class="bc-ink" cx="32" cy="50" r="6.5"/><circle class="bc-ink" cx="68" cy="50" r="6.5"/>' +
    '<circle class="bc-glint" cx="34.2" cy="47.8" r="2"/><circle class="bc-glint" cx="70.2" cy="47.8" r="2"/></g>' +
    '<g class="bc-eye-happy"><path class="bc-ink-line" d="M25 52 Q32 42 39 52"/><path class="bc-ink-line" d="M61 52 Q68 42 75 52"/></g></g>' +
    '<ellipse class="bc-ink" cx="50" cy="65" rx="7" ry="5"/>' +
    '<rect class="bc-tongue" x="45" y="76" width="10" height="13" rx="5"/>' +
    "</svg>";
  window.__buddyFace = FACE;

  // Words on the button (2026-12-22): a face alone does not say what it opens. An app's own page names the app; pages
  // in other languages get the short form, since only the English is written.
  var APPS = {
    "moderntex": "ModernTex", "penpause": "Penpause", "legroom": "Legroom", "keyfeel": "Keyfeel",
    "tapefolio": "Tapefolio", "panely": "Panely", "summonly": "Summonly", "lenscrib": "Lenscrib", "nee": "Née",
    "modernpaper": "ModernPaper", "suite": "the Mac Suite", "lenses": "Lenses", "vitae": "Vitae"
  };
  function words() {
    try { // chat.js keeps this tab's conversation for an hour, so the button says it is still there
      var kept = JSON.parse(sessionStorage.getItem("buddy-chat-tab") || "null");
      if (kept && Date.now() - kept.at < 3600000 && /^en\b/i.test(document.documentElement.lang || "en")) return "Continue chat (AI)";
    } catch (e) {}
    if (!/^en\b/i.test(document.documentElement.lang || "en")) return "Buddy (AI)";
    if (window.matchMedia && window.matchMedia("(max-width: 760px)").matches) return "Ask Buddy (AI)"; // room for one line
    var m = /^\/([a-z-]+)\/(?:index\.html)?$/.exec(location.pathname);
    return m && APPS.hasOwnProperty(m[1]) ? "Ask about " + APPS[m[1]] + " (AI)" : "Ask Buddy (AI)";
  }

  function start() {
    var css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = BASE + "chat.css";
    css.onload = draw;  // an unstyled button would flash in the page; with no stylesheet there is no button
    document.head.appendChild(css);
  }

  // One event per page on which the button was really drawn, so opens have a true base to be read against. It says
  // nothing about who saw it. analytics.js may still be loading, and a page loaded ahead of a click is not a visit yet.
  function countShown() {
    try {
      if (document.prerendering) { document.addEventListener("prerenderingchange", countShown, { once: true }); return; }
      if (window.plTrack) { window.plTrack("chat_shown", "launcher"); return; }
      window.addEventListener("load", function () { if (window.plTrack) window.plTrack("chat_shown", "launcher"); }, { once: true });
    } catch (e) {}
  }

  function draw() {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "bc-launcher";
    btn.setAttribute("aria-label", "Ask Buddy (AI)");
    btn.setAttribute("aria-haspopup", "dialog");
    btn.innerHTML = FACE;
    if (document.body.classList.contains("has-sticky-cta")) btn.classList.add("bc-above-cta");
    document.body.appendChild(btn);
    countShown();

    // Pages mark a tap-to-play area with data-buddy-avoid (Ball Lab's canvas). While a quarter of it is on screen the
    // launcher steps aside, so taps meant for the toy do not open the chat (2026-12-08: half of all opens were there).
    // Any error here leaves the launcher drawn as before.
    try {
      var avoid = document.querySelectorAll("[data-buddy-avoid]");
      if (avoid.length && "IntersectionObserver" in window) {
        var seen = new Set();
        var io = new IntersectionObserver(function (entries) {
          entries.forEach(function (en) { if (en.isIntersecting) seen.add(en.target); else seen.delete(en.target); });
          btn.classList.toggle("bc-tucked", seen.size > 0);
        }, { threshold: 0.25 });
        avoid.forEach(function (n) { io.observe(n); });
      }
    } catch (e) {}

    // The words, and the same words as the accessible name. On a phone they would cover the text being read, so once
    // the reader scrolls only the face stays (chat.css). Any error here leaves the face, which still opens the chat.
    try {
      var label = document.createElement("span");
      label.className = "bc-words";
      label.textContent = words();
      btn.appendChild(label);
      btn.setAttribute("aria-label", label.textContent);
      var onScroll = function () { btn.classList.toggle("bc-scrolled", window.scrollY > 240); };
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
    } catch (e) {}

    // Fetch the panel's script as soon as someone reaches for the button, so the first click opens it at once. This is
    // only our own static file: no session starts and nothing is counted until the click.
    var warm = function () {
      if (warm.done || window.BuddyChat) return;
      warm.done = true;
      var l = document.createElement("link");
      l.rel = "preload"; l.as = "script"; l.href = BASE + "chat.js";
      document.head.appendChild(l);
    };
    ["pointerenter", "focus", "touchstart"].forEach(function (t) { btn.addEventListener(t, warm, { passive: true }); });

    var loading = false;
    btn.addEventListener("click", function () {
      if (window.BuddyChat) { window.BuddyChat.toggle(btn); return; }
      if (loading) return;
      loading = true;
      var s = document.createElement("script");
      s.src = BASE + "chat.js";
      s.onload = function () { window.BuddyChat.toggle(btn); };
      s.onerror = function () { loading = false; s.remove(); }; // the next click tries again
      document.head.appendChild(s);
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
