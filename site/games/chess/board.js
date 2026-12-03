/* The chess board shared by every chess page: squares, pieces (CSS background images from pieces.css),
   click and drag moves, keyboard play, and the look the player picked. It holds no game state of its own;
   the page passes a snapshot to paint() and answers questions through the hooks given to attach(). */
(function () {
  "use strict";
  var FILES = "abcdefgh";
  var NAMES = { k: "king", q: "queen", r: "rook", b: "bishop", n: "knight", p: "pawn" };
  var SETS = [["purplelink", "Purplelink"], ["purplelink-duo", "Purplelink Duo"], ["cburnett", "Classic"], ["chessnut", "Chessnut"], ["fantasy", "Fantasy"], ["bold", "High visibility"]];
  var THEMES = [["purple", "Default"], ["walnut", "Walnut"], ["slate", "Slate"], ["green", "Green"], ["contrast", "High contrast"], ["custom", "Your colours"]];
  var SPEEDS = { slow: 1700, normal: 1000, fast: 550 };
  var VIEWS = [["2d", "Flat"], ["3d", "3D"]];
  var KEY = "pl-chess-prefs";
  // Every setting the chess pages share. Accessibility ones: big pieces, strong (shape-heavy) marks, square names on
  // every square, no piece motion, spoken moves, and a box to type moves in.
  var DEFAULTS = { set: "purplelink", theme: "purple", light: "#ece3f3", dark: "#8a6aa6", coords: true, dests: true, autoQueen: false,
    speed: "normal", view: "2d", big: false, marks: "soft", allCoords: false, still: false, announce: true, typeMove: false, blind: false };
  var HEX = /^#[0-9a-f]{6}$/i;

  function prefs() {
    var p = {}; try { p = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { /* ignore */ }
    var out = {}; Object.keys(DEFAULTS).forEach(function (k) { out[k] = p[k] === undefined ? DEFAULTS[k] : p[k]; });
    if (!SETS.some(function (s) { return s[0] === out.set; })) out.set = DEFAULTS.set;
    if (!THEMES.some(function (s) { return s[0] === out.theme; })) out.theme = DEFAULTS.theme;
    if (!SPEEDS[out.speed]) out.speed = DEFAULTS.speed;
    if (!HEX.test(out.light)) out.light = DEFAULTS.light;
    if (!HEX.test(out.dark)) out.dark = DEFAULTS.dark;
    if (out.marks !== "strong") out.marks = "soft";
    if (out.view !== "3d") out.view = "2d";
    return out;
  }
  var listeners = [];
  function setPref(k, v) {
    var p = {}; try { p = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { /* ignore */ }
    p[k] = v; try { localStorage.setItem(KEY, JSON.stringify(p)); } catch (e) { /* ignore */ }
    listeners.forEach(function (fn) { fn(prefs(), k); });
  }
  function onPrefs(fn) { listeners.push(fn); }

  function sq(f, r) { return FILES[f] + (r + 1); }

  function build(el, orient) {
    el.textContent = "";
    for (var row = 0; row < 8; row++) {
      var rank = orient === "w" ? 7 - row : row;
      for (var col = 0; col < 8; col++) {
        var file = orient === "w" ? col : 7 - col, cell = document.createElement("button");
        cell.type = "button";
        cell.className = "cb-sq";
        cell.setAttribute("data-sq", sq(file, rank));
        cell.setAttribute("data-shade", (file + rank) % 2 ? "light" : "dark");
        cell.tabIndex = -1;
        if (col === 0) cell.setAttribute("data-rank", String(rank + 1));
        if (row === 7) cell.setAttribute("data-file", FILES[file]);
        var piece = document.createElement("span");
        piece.className = "cb-piece";
        piece.setAttribute("aria-hidden", "true");
        cell.appendChild(piece);
        el.appendChild(cell);
      }
    }
    el.setAttribute("data-orient", orient);
    liveFor(el);
    look(el);
  }

  // The look follows the saved preferences; every board on the page updates when they change.
  function look(el, p) {
    p = p || prefs();
    el.setAttribute("data-set", p.set);
    el.setAttribute("data-bt", p.theme);
    el.toggleAttribute("data-nocoords", !p.coords);
    el.toggleAttribute("data-nodests", !p.dests);
    el.toggleAttribute("data-big", !!p.big);
    el.toggleAttribute("data-allcoords", !!p.allCoords);
    el.toggleAttribute("data-nomotion", !!p.still);
    el.setAttribute("data-marks", p.marks);
    el.toggleAttribute("data-blind", !!p.blind);
    // custom colours are two CSS variables on the board (CSSOM, allowed under the site's style-src)
    if (p.theme === "custom") { el.style.setProperty("--cb-light", p.light); el.style.setProperty("--cb-dark", p.dark); }
    else { el.style.removeProperty("--cb-light"); el.style.removeProperty("--cb-dark"); }
    // the promotion picker lives beside the board in .cb-wrap and draws the same pieces
    var wrap = el.parentElement;
    if (wrap && wrap.classList.contains("cb-wrap")) wrap.setAttribute("data-set", p.set);
    // blindfold is remembered between visits, so an empty board always says why
    if (wrap && wrap.classList.contains("cb-wrap")) {
      var bn = wrap.parentElement.querySelector(":scope > .cb-blindnote");
      if (p.blind && !bn) {
        bn = document.createElement("p"); bn.className = "cb-blindnote";
        bn.textContent = "Blindfold practice is on, so the pieces are hidden. Press D on the board to hear the position, or turn it off in Board and settings.";
        wrap.after(bn);
      } else if (!p.blind && bn) bn.remove();
    }
    view3d(el, p);
  }

  /* The 3D view. board3d.js (and three.js through it) loads on the first board that asks for it. The view lives in
     the board's .cb-wrap, draws each paint() snapshot, and sends canvas clicks to the same click hook. If the browser
     has no WebGL, the flat board stays and a short note says why. */
  var loading3d = null;
  function load3d() {
    if (!loading3d) loading3d = new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      // the page names the file in a prefetch link, so the build's ?v= stamp reaches it (games JS is cached for a year)
      var link = document.querySelector("link[data-board3d]");
      s.src = (link && link.getAttribute("href")) || "/games/chess/board3d.js";
      s.onload = function () { if (window.PLBoard3D) resolve(window.PLBoard3D); else reject(new Error("3d")); };
      s.onerror = function () { loading3d = null; reject(new Error("3d")); };
      document.head.appendChild(s);
    });
    return loading3d;
  }
  function note3d(wrap, text) {
    var n = wrap.nextElementSibling && wrap.nextElementSibling.classList.contains("cb-3dnote") ? wrap.nextElementSibling : null;
    if (!text) { if (n) n.remove(); return; }
    if (!n) { n = document.createElement("p"); n.className = "cb-3dnote"; n.setAttribute("role", "status"); wrap.after(n); }
    n.textContent = text;
  }
  function view3d(el, p) {
    var wrap = el.parentElement;
    if (!wrap || !wrap.classList.contains("cb-wrap")) return;
    var want = p.view === "3d";
    if (!want) {
      el._cb3dWant = false;
      if (el._cb3d) { el._cb3d.destroy(); el._cb3d = null; }
      note3d(wrap, "");
      return;
    }
    el._cb3dWant = true;
    if (el._cb3d) { el._cb3d.look(p); return; }
    if (el._cb3dBusy) return;
    el._cb3dBusy = true;
    load3d().then(function (B) {
      return B.mount(el, wrap, function () { return el._cbHooks; }, prefs());
    }).then(function (v) {
      el._cb3dBusy = false;
      if (!el._cb3dWant) { v.destroy(); return; }   // the player switched back while it loaded
      el._cb3d = v;
      v.onLost = function () { v.destroy(); el._cb3d = null; note3d(wrap, "The 3D view stopped, so the flat board is back."); };
      note3d(wrap, "");
      if (el._cbState) v.update(el._cbState);
    }).catch(function (e) {
      el._cb3dBusy = false;
      note3d(wrap, e && e.message === "webgl" ? "The 3D view needs WebGL, which this browser has turned off. The flat board works the same."
        : "The 3D view could not load. The flat board works the same.");
    });
  }

  function cellOf(el, name) { return el.querySelector('[data-sq="' + name + '"]'); }

  // s: { board: chess.board(), sel, targets: {sq: 1}, last: {from, to}, hint, wrong, check, focus, mover: "w"|"b"|null }
  function paint(el, s) {
    el._cbState = s;
    var cells = el.children, mark = function (o, name) { return !!o && (o.from === name || o.to === name); };
    for (var i = 0; i < cells.length; i++) {
      var c = cells[i], name = c.getAttribute("data-sq");
      if (!name) continue;
      var f = name.charCodeAt(0) - 97, r = Number(name[1]) - 1, p = s.board[7 - r][f], span = c.firstChild;
      if (p) span.setAttribute("data-p", p.color + p.type.toUpperCase()); else span.removeAttribute("data-p");
      if (p) span.setAttribute("data-c", p.color); else span.removeAttribute("data-c");
      c.toggleAttribute("data-mine", !!p && p.color === s.mover);
      var target = !!(s.targets && s.targets[name]);
      c.toggleAttribute("data-sel", s.sel === name);
      c.toggleAttribute("data-target", target);
      c.toggleAttribute("data-last", mark(s.last, name));
      c.toggleAttribute("data-hint", mark(s.hint, name));
      c.toggleAttribute("data-wrong", mark(s.wrong, name));
      c.toggleAttribute("data-check", s.check === name);
      c.setAttribute("aria-label", name + (p ? ", " + (p.color === "w" ? "white " : "black ") + NAMES[p.type] : ", empty") +
        (target ? ", legal move" : "") + (s.sel === name ? ", selected" : "") + (s.check === name ? ", in check" : ""));
      c.tabIndex = name === s.focus ? 0 : -1;
    }
    if (el._cb3d) el._cb3d.update(s);
  }

  /* Input. hooks: click(sq) for a click or Enter/Space; canDrag(sq) and dests(sq) for a drag; drop(from, to)
     when a dragged piece lands on one of its squares; focus(sq) when the keyboard moves the focus ring.
     A drag starts after the pointer moves a few pixels, so a plain click still selects as before. */
  function attach(el, hooks) {
    el._cbHooks = hooks;
    var drag = null, suppress = false;
    el.addEventListener("click", function (e) {
      if (suppress) { suppress = false; return; }
      var c = e.target.closest(".cb-sq"); if (c) hooks.click(c.getAttribute("data-sq"));
    });
    el.addEventListener("keydown", function (e) {
      var c = e.target.closest(".cb-sq"); if (!c) return;
      var name = c.getAttribute("data-sq"), f = name.charCodeAt(0) - 97, r = Number(name[1]) - 1, flip = el.getAttribute("data-orient") === "b", df = 0, dr = 0;
      if (e.key === "ArrowRight") df = flip ? -1 : 1; else if (e.key === "ArrowLeft") df = flip ? 1 : -1;
      else if (e.key === "ArrowUp") dr = flip ? -1 : 1; else if (e.key === "ArrowDown") dr = flip ? 1 : -1;
      else if ((e.key === "d" || e.key === "D") && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); say(el, describe(el)); return; }
      else return;
      e.preventDefault();
      var next = sq(Math.min(7, Math.max(0, f + df)), Math.min(7, Math.max(0, r + dr)));
      if (hooks.focus) hooks.focus(next);
      var n = cellOf(el, next); if (n) n.focus();
    });
    el.addEventListener("pointerdown", function (e) {
      if (e.button !== 0 || !hooks.canDrag) return;
      var c = e.target.closest(".cb-sq"); if (!c) return;
      var name = c.getAttribute("data-sq");
      if (!hooks.canDrag(name)) return;
      drag = { from: name, cell: c, x: e.clientX, y: e.clientY, id: e.pointerId, ghost: null, over: null };
    });
    window.addEventListener("pointermove", function (e) {
      if (!drag || e.pointerId !== drag.id) return;
      if (!drag.ghost) {
        if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) < 6) return;
        var size = drag.cell.getBoundingClientRect().width;
        var g = document.createElement("span");
        g.className = "cb-piece cb-ghost";
        g.setAttribute("aria-hidden", "true");
        g.setAttribute("data-p", drag.cell.firstChild.getAttribute("data-p"));
        el.appendChild(g);
        g.style.width = g.style.height = size + "px";   // CSSOM sizing, allowed under the site's style-src
        drag.ghost = g; drag.half = size / 2;
        drag.cell.setAttribute("data-dragging", "");
        if (hooks.dragStart) hooks.dragStart(drag.from);
      }
      e.preventDefault();
      var box = el.getBoundingClientRect();
      drag.ghost.style.transform = "translate(" + (e.clientX - box.left - drag.half) + "px," + (e.clientY - box.top - drag.half) + "px)";
      var under = document.elementFromPoint(e.clientX, e.clientY), cell = under && under.closest && under.closest(".cb-sq");
      var over = cell && el.contains(cell) ? cell : null;
      if (over !== drag.over) { if (drag.over) drag.over.removeAttribute("data-over"); if (over) over.setAttribute("data-over", ""); drag.over = over; }
    }, { passive: false });
    function end(e) {
      if (!drag || e.pointerId !== drag.id) return;
      var d = drag; drag = null;
      if (!d.ghost) return;
      suppress = true; window.setTimeout(function () { suppress = false; }, 0);
      d.ghost.remove(); d.cell.removeAttribute("data-dragging");
      if (d.over) d.over.removeAttribute("data-over");
      var to = d.over && d.over.getAttribute("data-sq");
      if (e.type === "pointerup" && to && to !== d.from && hooks.dests(d.from).indexOf(to) >= 0) hooks.drop(d.from, to);
      else if (hooks.dragCancel) hooks.dragCancel(d.from);
    }
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  }

  // "Nxe5+" -> "knight takes e5, check", for screen readers.
  function spoken(san) {
    return san.replace("O-O-O", "castles long").replace("O-O", "castles short").replace(/x/g, " takes ")
      .replace(/=([QRBN])/, function (_, p) { return " promotes to " + NAMES[p.toLowerCase()]; })
      .replace(/^([KQRBN])/, function (_, p) { return NAMES[p.toLowerCase()] + " "; })
      .replace("#", ", checkmate").replace("+", ", check").replace(/\s+/g, " ").trim();
  }

  /* A spoken description of the position, for screen readers and for blindfold practice: whose move it is when the
     page knows, each side's pieces in order of value, and a check. D on the board or the Describe button reads it. */
  var PLURAL = { k: "king", q: "queens", r: "rooks", b: "bishops", n: "knights", p: "pawns" };
  function listing(squares) {
    return squares.length < 3 ? squares.join(" and ") : squares.slice(0, -1).join(", ") + " and " + squares[squares.length - 1];
  }
  function describe(el) {
    var s = el._cbState;
    if (!s || !s.board) return "The board is empty.";
    var out = [];
    var turn = s.turn || s.mover;   // turn is the side to move; mover (the side the player may move) is the fallback
    if (turn === "w" || turn === "b") out.push((turn === "w" ? "White" : "Black") + " to move.");
    ["w", "b"].forEach(function (c) {
      var parts = [];
      "kqrbnp".split("").forEach(function (t) {
        var at = [];
        for (var f = 0; f < 8; f++) for (var r = 0; r < 8; r++) {
          var p = s.board[7 - r][f];
          if (p && p.color === c && p.type === t) at.push(FILES[f] + (r + 1));
        }
        if (at.length) parts.push((at.length > 1 ? PLURAL[t] : NAMES[t]) + " " + listing(at));
      });
      out.push((c === "w" ? "White: " : "Black: ") + (parts.length ? parts.join("; ") : "no pieces") + ".");
    });
    if (s.check) out.push("The king on " + s.check + " is in check.");
    return out.join(" ");
  }
  /* One polite live region per board, made with the board so a screen reader is already watching it when the first
     description arrives. The Describe button also shows the text in a visible line beside it (data-describe-out),
     for blindfold practice without a screen reader. */
  function liveFor(el) {
    var wrap = el.parentElement && el.parentElement.classList.contains("cb-wrap") ? el.parentElement : el;
    var live = wrap.querySelector(":scope > .cb-say");
    if (!live) { live = document.createElement("div"); live.className = "cb-say visually-hidden"; live.setAttribute("role", "status"); wrap.appendChild(live); }
    return live;
  }
  function say(el, text) {
    var live = liveFor(el);
    live.textContent = "";
    window.setTimeout(function () { live.textContent = text; }, 30);
  }

  // The settings controls on a page: any element with data-pref="<key>" (select or checkbox) is kept in sync.
  function wireSettings(root) {
    var p = prefs();
    root.querySelectorAll("[data-pref]").forEach(function (input) {
      var k = input.getAttribute("data-pref");
      if (input.tagName === "SELECT" && !input.options.length) {
        var list = k === "set" ? SETS : k === "theme" ? THEMES : k === "view" ? VIEWS : null;
        if (list) list.forEach(function (o) { var opt = document.createElement("option"); opt.value = o[0]; opt.textContent = o[1]; input.appendChild(opt); });
      }
      if (input.type === "checkbox") input.checked = !!p[k]; else input.value = p[k];
      if (input.closest(".ch-set-colors")) input.closest(".ch-set-colors").hidden = p.theme !== "custom";
      input.addEventListener(input.type === "color" ? "input" : "change", function () { setPref(k, input.type === "checkbox" ? input.checked : input.value); });
    });
    root.querySelectorAll("[data-describe]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var b = document.querySelector(".cb-board"), out = btn.parentElement.querySelector("[data-describe-out]");
        if (!b) return;
        var text = describe(b);
        if (out) { out.textContent = text; out.hidden = false; }   // the visible copy; the live region speaks it
        say(b, text);
      });
    });
  }
  onPrefs(function (p) {
    document.querySelectorAll(".cb-board").forEach(function (b) { look(b, p); });
    document.querySelectorAll(".ch-set-colors").forEach(function (b) { b.hidden = p.theme !== "custom"; });
  });

  window.PLChessBoard = { build: build, paint: paint, attach: attach, look: look, cellOf: cellOf, prefs: prefs, setPref: setPref, onPrefs: onPrefs,
    wireSettings: wireSettings, spoken: spoken, describe: describe, SETS: SETS, THEMES: THEMES, SPEEDS: SPEEDS, NAMES: NAMES };
})();
