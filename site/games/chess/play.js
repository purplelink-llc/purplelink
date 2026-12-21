/* Play chess and the analysis board (/games/chess/ and /games/chess/analysis/).
   One game model for both: the moves from a start position and a cursor into them. Play mode adds an opponent
   (Stockfish at a chosen level, or a friend on the same device) and clocks. Analysis mode lets you move for both
   sides, runs the engine live, shows the opening book, and reviews a whole game move by move.
   Rules come from chess.js; the engine is Stockfish 19 lite in a Web Worker (engine.js); the board is board.js. */
(function () {
  "use strict";
  var CB = window.PLChessBoard, EN = window.PLEngine;
  if (!CB || !EN) return;
  var $ = function (id) { return document.getElementById(id); };
  var MODE = document.querySelector("[data-cx-mode]") ? document.querySelector("[data-cx-mode]").getAttribute("data-cx-mode") : "play";
  var Chess = null, book = null, bookParent = null;
  var START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
  var SAVE_KEY = "pl-chess-game", ANALYSIS_KEY = "pl-chess-analysis";
  var PIECE_VALUE = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
  var MARK = {
    blunder: { glyph: "??", word: "Blunder" }, mistake: { glyph: "?", word: "Mistake" }, inaccuracy: { glyph: "?!", word: "Inaccuracy" },
    brilliant: { glyph: "!!", word: "Brilliant" }, only: { glyph: "!", word: "Only move" }, best: { glyph: "", word: "Best move" }
  };
  var CLOCKS = { none: null, "1+0": [60, 0], "2+1": [120, 1], "3+2": [180, 2], "5+0": [300, 0], "10+0": [600, 0], "15+10": [900, 10], "30+0": [1800, 0] };

  var g = {
    start: START, moves: [], cursor: 0, orient: "w", sel: null, focus: "e2", hint: null,
    opp: "bot", level: 3, you: "w", clock: null, left: { w: 0, b: 0 }, inc: 0, tick: 0, lastTick: 0,
    over: null, live: false, thinking: false, hints: 0, drawOffer: null, review: null, evals: {}, engineOn: true, pendingPromo: null
  };

  // ---------- position helpers ----------
  function gameAt(i) { var c = new Chess(g.start); for (var k = 0; k < i; k++) c.move(g.moves[k].san); return c; }
  function view() { return gameAt(g.cursor); }
  function live() { return gameAt(g.moves.length); }   // the game as played, whatever move is being looked at
  function atEnd() { return g.cursor === g.moves.length; }
  function epd(fen) { return fen.split(" ").slice(0, 4).join(" "); }
  function uciOf(m) { return m.from + m.to + (m.promotion || ""); }
  function kingSquare(c) {
    if (!c.isCheck()) return null;
    var b = c.board(), t = c.turn();
    for (var r = 0; r < 8; r++) for (var f = 0; f < 8; f++) { var p = b[r][f]; if (p && p.type === "k" && p.color === t) return "abcdefgh"[f] + (8 - r); }
    return null;
  }
  function say(t) { $("cx-status").textContent = t || ""; }
  function announce(t) { if (CB.prefs().announce) { var el = $("cx-sr"); el.textContent = ""; window.setTimeout(function () { el.textContent = t; }, 30); } }
  function fx(m) {
    var F = window.PLFX; if (!F) return;
    F.play(m.captured ? "capture" : "place");
    if (/[+#]/.test(m.san)) window.setTimeout(function () { F.play("check"); }, 110);
  }

  // Who may move now: in analysis, anyone; in play, the side whose turn it is if that is a human.
  function humanToMove(c) {
    if (MODE === "analysis") return true;
    if (!g.live || g.over || g.thinking) return false;
    if (!atEnd()) return false;
    return g.opp === "friend" || c.turn() === g.you;
  }

  // ---------- painting ----------
  function paint() {
    var c = view(), last = g.cursor ? g.moves[g.cursor - 1] : null, mover = humanToMove(c) ? c.turn() : null, targets = {};
    if (g.sel) c.moves({ square: g.sel, verbose: true }).forEach(function (m) { targets[m.to] = 1; });
    $("ch-board").toggleAttribute("data-live", !!mover);
    CB.paint($("ch-board"), { board: c.board(), sel: g.sel, targets: targets, last: last && { from: last.from, to: last.to }, hint: g.hint,
      check: kingSquare(c), focus: g.focus, mover: mover, turn: c.turn(), wrong: null });
    paintMoves(); paintClocks(); paintOpening(c); paintSteps();
    $("cx-fen").textContent = c.fen();
    if (MODE === "analysis") analyse(c);
  }

  function paintMoves() {
    var ol = $("cx-moves"); ol.textContent = "";
    var startBlack = g.start.split(" ")[1] === "b", n0 = Number(g.start.split(" ")[5]) || 1;
    for (var i = 0; i < g.moves.length; i++) {
      var black = (i % 2 === 1) !== startBlack, num = n0 + Math.floor((i + (startBlack ? 1 : 0)) / 2);
      if (!black || i === 0) {
        var li = document.createElement("li"), lab = document.createElement("span");
        lab.className = "cx-num"; lab.textContent = num + (black ? "..." : "."); li.appendChild(lab); ol.appendChild(li);
      }
      var m = g.moves[i], b = document.createElement("button"), mk = g.review && g.review.marks[i];
      b.type = "button"; b.className = "cx-mv"; b.setAttribute("data-i", String(i + 1));
      b.textContent = m.san + (mk && MARK[mk.kind].glyph ? MARK[mk.kind].glyph : "");
      if (mk) b.setAttribute("data-mark", mk.kind);
      if (g.cursor === i + 1) b.setAttribute("aria-current", "step");
      b.setAttribute("aria-label", "Move " + num + (black ? ", black " : ", white ") + CB.spoken(m.san) + (mk ? ", " + MARK[mk.kind].word : ""));
      ol.lastChild.appendChild(b);
    }
    var cur = ol.querySelector("[aria-current]"); if (cur && cur.scrollIntoView && ol.scrollHeight > ol.clientHeight) cur.scrollIntoView({ block: "nearest" });
  }

  function paintSteps() {
    $("cx-first").disabled = $("cx-prev").disabled = g.cursor === 0;
    $("cx-last").disabled = $("cx-next").disabled = atEnd();
  }

  // ---------- the opening book ----------
  function loadBook() {
    if (book) return Promise.resolve(book);
    return fetch("/games/chess/data/openings.json").then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (d) {
      book = d; book.idx = new Map(); d.p.forEach(function (e, i) { book.idx.set(e, i); });
      return book;
    });
  }
  function bookId(c) { return book ? book.idx.get(epd(c.fen())) : undefined; }
  // the name of the deepest named position on the line so far
  function openingName(upto) {
    if (!book) return null;
    var c = new Chess(g.start), name = null, id = bookId(c);
    if (id !== undefined && book.n[id]) name = book.n[id];
    for (var k = 0; k < upto; k++) { c.move(g.moves[k].san); id = bookId(c); if (id === undefined) break; if (book.n[id]) name = book.n[id]; }
    return name;
  }
  function paintOpening(c) {
    var el = $("cx-opening"); if (!el) return;
    var n = openingName(g.cursor);
    el.textContent = n ? n[0] + " " + n[1] : (g.start === START ? "" : "Custom start position");
    if (MODE === "analysis") paintBook(c);
  }
  function paintBook(c) {
    var ul = $("cx-book"); if (!ul || !book) return;
    ul.textContent = "";
    var id = bookId(c), kids = id === undefined ? [] : (book.c[id] || []);
    $("cx-book-empty").hidden = kids.length > 0;
    kids.slice(0, 12).forEach(function (k) {
      var li = document.createElement("li"), b = document.createElement("button"), nm = book.n[k[1]], lines = book.w[k[1]] || 0;
      b.type = "button"; b.className = "cx-book-mv"; b.setAttribute("data-san", k[0]);
      var s = document.createElement("b"); s.textContent = k[0]; b.appendChild(s);
      var d = document.createElement("span"); d.textContent = nm ? nm[1] : lines + " named line" + (lines === 1 ? "" : "s"); b.appendChild(d);
      li.appendChild(b); ul.appendChild(li);
    });
  }
  // the moves that reach a named position, found by walking the book back to the start
  function pathTo(target) {
    if (!bookParent) { bookParent = {}; Object.keys(book.c).forEach(function (p) { book.c[p].forEach(function (k) { if (bookParent[k[1]] === undefined) bookParent[k[1]] = [Number(p), k[0]]; }); }); }
    var out = [], at = Number(target), guard = 0;
    while (bookParent[at] && guard++ < 60) { out.unshift(bookParent[at][1]); at = bookParent[at][0]; }
    return out;
  }
  function searchOpenings(q) {
    var res = [], ql = q.toLowerCase().trim();
    if (ql.length < 2) return res;
    // one entry per name: the shortest line that carries it (the main line, not a side branch with the same name)
    var best = {};
    Object.keys(book.n).forEach(function (id) {
      var n = book.n[id]; if ((n[1] + " " + n[0]).toLowerCase().indexOf(ql) < 0) return;
      var len = pathTo(id).length, cur = best[n[1]];
      if (!cur || len < cur[2]) best[n[1]] = [id, n, len];
    });
    Object.keys(best).forEach(function (k) { res.push(best[k]); });
    res.sort(function (a, b) { return a[1][1].length - b[1][1].length || a[2] - b[2]; });
    return res.slice(0, 20);
  }

  // ---------- making moves ----------
  function play(from, to, promo) {
    var c = view(), legal = c.moves({ square: from, verbose: true }).filter(function (m) { return m.to === to; });
    if (!legal.length) { g.sel = null; paint(); return false; }
    if (legal[0].promotion && !promo) {
      if (CB.prefs().autoQueen) promo = "q"; else { askPromotion(from, to, c.turn()); return false; }
    }
    if (g.review && g.review.running) { g.review = null; say("The review stopped because the moves changed."); }
    if (!atEnd()) {
      if (MODE !== "analysis") return false;
      g.moves = g.moves.slice(0, g.cursor);   // a new line from an earlier position replaces what followed
      if (g.review) { g.review = null; $("cx-review-out").hidden = true; say("A new line from here. The review was cleared."); }
    }
    var m = c.move({ from: from, to: to, promotion: promo });
    g.moves.push({ san: m.san, from: m.from, to: m.to, promotion: m.promotion, captured: m.captured });
    g.cursor = g.moves.length; g.sel = null; g.hint = null; g.focus = m.to;
    if (g.clock && g.live) { g.left[m.color] += g.inc * 1000; }
    fx(m); announce((MODE === "play" && g.opp === "bot" ? "You played " : "") + CB.spoken(m.san) + ".");
    afterMove(c);
    return true;
  }

  function afterMove(c) {
    save();
    if (MODE === "play" && g.live) {
      // an offer not taken lapses: once the side that offered is to move again, the other side moved instead
      if (g.drawOffer && c.turn() === g.drawOffer) { g.drawOffer = null; $("cx-draw").textContent = "Offer a draw"; }
      var end = result(c);
      if (end) { finish(end); return; }
      if (g.opp === "bot" && c.turn() !== g.you) { paint(); botTurn(); return; }
    }
    paint();
  }

  function result(c) {
    if (c.isCheckmate()) return { winner: c.turn() === "w" ? "b" : "w", why: "checkmate" };
    if (c.isStalemate()) return { winner: null, why: "stalemate" };
    if (c.isInsufficientMaterial()) return { winner: null, why: "insufficient material" };
    if (c.isThreefoldRepetition()) return { winner: null, why: "threefold repetition" };
    if (c.isDrawByFiftyMoves()) return { winner: null, why: "the 50-move rule" };
    return null;
  }

  function botTurn() {
    g.thinking = true; paint(); say("The computer is thinking.");
    var t0 = Date.now(), fen = live().fen(), id = g.gameId;
    EN.botMove(fen, g.level).then(function (uci) {
      var wait = Math.max(0, 350 - (Date.now() - t0));
      window.setTimeout(function () {
        if (id !== g.gameId || !g.live || g.over) return;
        g.thinking = false; say("");
        if (!uci || uci === "(none)") { paint(); return; }
        var c = live(), m = null;
        try { m = c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }); } catch (e) { m = null; }
        if (!m) { paint(); return; }
        g.sel = null;
        g.moves.push({ san: m.san, from: m.from, to: m.to, promotion: m.promotion, captured: m.captured });
        g.cursor = g.moves.length;
        if (g.clock) g.left[m.color] += g.inc * 1000;
        fx(m); announce("Computer played " + CB.spoken(m.san) + ".");
        afterMove(c);
      }, wait);
    }, function () { g.thinking = false; say("The engine could not start in this browser. Try a friend game, or reload the page."); paint(); });
  }

  // ---------- promotion picker (the same on-board piece box as the puzzles) ----------
  function askPromotion(from, to, color) {
    g.pendingPromo = { from: from, to: to };
    var box = $("ch-promo"), f = to.charCodeAt(0) - 97, col = g.orient === "w" ? f : 7 - f;
    var top = (to[1] === "8") === (g.orient === "w");
    box.setAttribute("data-col", String(col));
    box.toggleAttribute("data-bottom", !top);
    box.querySelectorAll(".cb-piece").forEach(function (s) { s.setAttribute("data-p", color + s.getAttribute("data-t")); });
    box.hidden = false; $("ch-wrap").setAttribute("data-promo", "");
    say("Choose a piece for the pawn on " + to + ".");
    box.querySelector("button").focus({ preventScroll: true });
    window.requestAnimationFrame(function () {
      var r = box.getBoundingClientRect();
      if (r.bottom > window.innerHeight - 8) window.scrollBy(0, r.bottom - window.innerHeight + 16);
      else if (r.top < 64) window.scrollBy(0, r.top - 72);
    });
  }
  function closePromotion() { var p = g.pendingPromo; g.pendingPromo = null; $("ch-promo").hidden = true; $("ch-wrap").removeAttribute("data-promo"); return p; }

  // ---------- clocks ----------
  function fmt(ms) {
    if (ms <= 0) return "0:00";
    if (ms < 10000) return "0:0" + (ms / 1000).toFixed(1);
    var s = Math.ceil(ms / 1000); return Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2);
  }
  function paintClocks() {
    var top = g.orient === "w" ? "b" : "w", bot = top === "w" ? "b" : "w";
    $("cx-top-name").textContent = sideName(top); $("cx-bot-name").textContent = sideName(bot);
    ["top", "bot"].forEach(function (k) {
      var side = k === "top" ? top : bot, el = $("cx-" + k + "-clock");
      el.hidden = !g.clock;
      if (!g.clock) return;
      el.textContent = fmt(g.left[side]);
      var running = g.live && !g.over && live().turn() === side;
      el.toggleAttribute("data-running", running);
      el.toggleAttribute("data-low", g.left[side] < 20000);
    });
  }
  function sideName(side) {
    if (MODE === "analysis") return side === "w" ? "White" : "Black";
    if (g.opp === "friend") return side === "w" ? "White" : "Black";
    if (side === g.you) return "You";
    var L = EN.LEVELS.filter(function (l) { return l.id === g.level; })[0];
    return "Stockfish, " + L.name + (L.elo ? " (about " + L.elo + ")" : "");
  }
  function startTicking() {
    window.clearInterval(g.tick);
    if (!g.clock) return;
    g.lastTick = Date.now();
    g.tick = window.setInterval(function () {
      var now = Date.now(), dt = now - g.lastTick; g.lastTick = now;
      if (!g.live || g.over) return;
      var lv = live(), side = lv.turn();
      if (g.moves.length < 2 && g.opp === "friend") return;   // a friend game starts the clocks after both first moves
      g.left[side] -= dt;
      if (g.left[side] <= 0) {
        g.left[side] = 0;
        var other = side === "w" ? "b" : "w", c = lv, mat = c.board().some(function (row) { return row.some(function (p) { return p && p.color === other && p.type !== "k"; }); });
        finish(mat ? { winner: other, why: "time" } : { winner: null, why: "time, with no mating material left" });
      }
      paintClocks();
    }, 100);
  }

  // ---------- starting and ending games ----------
  function newGame(opts) {
    g.start = opts.fen || START; g.moves = []; g.cursor = 0; g.sel = null; g.hint = null; g.over = null; g.hints = 0; g.drawOffer = null;
    g.opp = opts.opp; g.level = opts.level; g.clock = opts.clock;
    var turn = g.start.split(" ")[1];
    g.you = opts.color === "random" ? (Math.random() < 0.5 ? "w" : "b") : opts.color;
    g.orient = g.opp === "friend" ? "w" : g.you;
    var t = CLOCKS[g.clock]; g.left = { w: t ? t[0] * 1000 : 0, b: t ? t[0] * 1000 : 0 }; g.inc = t ? t[1] : 0;
    g.live = true; g.gameId = Date.now(); g.thinking = false;
    CB.build($("ch-board"), g.orient);
    $("cx-setup").hidden = true; $("cx-game").hidden = false; $("cx-over").hidden = true; $("cx-play-actions").hidden = false;
    $("cx-takeback").hidden = $("cx-hint").hidden = false;
    $("cx-draw").textContent = "Offer a draw";
    say(g.opp === "bot" ? (g.you === "w" ? "You play White. Your move." : "You play Black.") : "White to move.");
    startTicking(); save(); paint();
    if (g.opp === "bot" && turn !== g.you) botTurn();
    if (window.PLGames && window.PLGames.track) window.PLGames.track("game_start", "chess-" + g.opp);
  }

  function finish(end) {
    if (g.over) return;
    g.over = end; g.live = false; g.thinking = false; EN.stop(); window.clearInterval(g.tick);
    var head, youWon = end.winner && end.winner === g.you;
    if (!end.winner) head = "Draw";
    else if (g.opp === "friend") head = (end.winner === "w" ? "White" : "Black") + " wins";
    else head = youWon ? "You win" : "Stockfish wins";
    $("cx-over-head").textContent = head;
    $("cx-over-why").textContent = "By " + end.why + "." + (g.hints ? " Hints used: " + g.hints + "." : "");
    $("cx-over").hidden = false; $("cx-play-actions").hidden = true;
    say(head + " by " + end.why + ".");
    announce(head + " by " + end.why + ".");
    var F = window.PLFX; if (F) F.play(!end.winner ? "place" : (g.opp === "friend" || youWon) ? "win" : "lose");
    save(); paint();
    $("cx-review-game").focus({ preventScroll: true });
    if (window.PLGames && window.PLGames.track) window.PLGames.track("game_end", "chess-" + g.opp + ":" + (end.winner ? (youWon ? "win" : "loss") : "draw"));
  }

  // ---------- saving: a game in progress survives a reload ----------
  function save() {
    var key = MODE === "analysis" ? ANALYSIS_KEY : SAVE_KEY;
    var data = { start: g.start, moves: g.moves.map(function (m) { return m.san; }), cursor: g.cursor };
    if (MODE === "play") Object.assign(data, { opp: g.opp, level: g.level, you: g.you, clock: g.clock, left: g.left, inc: g.inc, over: g.over, hints: g.hints, live: g.live });
    try { localStorage.setItem(key, JSON.stringify(data)); } catch (e) { /* ignore */ }
  }
  function restore() {
    var key = MODE === "analysis" ? ANALYSIS_KEY : SAVE_KEY, d = null;
    try { d = JSON.parse(localStorage.getItem(key)); } catch (e) { /* ignore */ }
    if (!d || !d.moves) return false;
    try { loadLine(d.start || START, d.moves); } catch (e) { return false; }
    g.cursor = Math.min(d.cursor === undefined ? g.moves.length : d.cursor, g.moves.length);
    if (MODE === "play") {
      if (!d.live && !d.over) return false;
      Object.assign(g, { opp: d.opp, level: d.level, you: d.you, clock: d.clock, left: d.left, inc: d.inc, over: d.over, hints: d.hints || 0, live: !!d.live && !d.over });
      g.cursor = g.moves.length; g.orient = g.opp === "friend" ? "w" : g.you; g.gameId = Date.now();
    }
    return true;
  }
  function loadLine(start, sans) {
    var c = new Chess(start), out = [];
    sans.forEach(function (s) { var m = c.move(s); out.push({ san: m.san, from: m.from, to: m.to, promotion: m.promotion, captured: m.captured }); });
    g.start = start; g.moves = out; g.cursor = out.length; g.review = null;
  }

  // ---------- PGN and FEN ----------
  function pgn() {
    var c = new Chess(g.start), d = new Date(), tag = function (n) { return ("0" + n).slice(-2); };
    g.moves.forEach(function (m) { c.move(m.san); });
    c.setHeader("Event", MODE === "analysis" ? "Analysis" : g.opp === "bot" ? "Game against Stockfish" : "Game on one device");
    c.setHeader("Site", "purplelink.llc");
    c.setHeader("Date", d.getFullYear() + "." + tag(d.getMonth() + 1) + "." + tag(d.getDate()));
    if (MODE === "play") { c.setHeader("White", sideName("w")); c.setHeader("Black", sideName("b")); }
    var res = g.over ? (g.over.winner === "w" ? "1-0" : g.over.winner === "b" ? "0-1" : "1/2-1/2") : "*";
    c.setHeader("Result", res);
    if (g.clock) c.setHeader("TimeControl", CLOCKS[g.clock][0] + "+" + CLOCKS[g.clock][1]);
    var n = openingName(g.moves.length); if (n) { c.setHeader("ECO", n[0]); c.setHeader("Opening", n[1]); }
    return c.pgn() + (res !== "*" ? "" : "");
  }
  function download(text, name) {
    var a = document.createElement("a"), url = URL.createObjectURL(new Blob([text], { type: "application/x-chess-pgn" }));
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  function copy(text, note) {
    var done = function () { say(note); };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(done, function () { say("Copying did not work in this browser."); }); else say("Copying did not work in this browser.");
  }
  // A PGN or a FEN, pasted or typed. Returns an error message, or "" when it loaded.
  function importText(text) {
    text = (text || "").trim();
    if (!text) return "Paste a PGN or a FEN first.";
    var c = new Chess();
    if (/^[rnbqkpRNBQKP1-8]+(\/[rnbqkpRNBQKP1-8]+){7}\s+[wb]\b/.test(text)) {
      try { c.load(text); } catch (e) { return "That FEN is not a legal position."; }
      loadLine(c.fen(), []); g.cursor = 0; return "";
    }
    try { c.loadPgn(text); } catch (e) { return "That PGN could not be read. Check the moves and try again."; }
    var start = c.getHeaders ? (c.getHeaders().FEN || START) : (c.header().FEN || START);
    loadLine(start, c.history());
    g.cursor = 0; return "";
  }

  // ---------- the engine in analysis ----------
  var evalTimer = 0;
  function analyse(c) {
    window.clearTimeout(evalTimer);
    var lines = $("cx-lines");
    if (g.review && g.review.running) return;   // the review has the engine; it hands it back when it ends
    if (!g.engineOn) { EN.stop(); lines.textContent = ""; setBar(null); $("cx-depth").textContent = "Engine off"; return; }
    if (c.isGameOver()) { EN.stop(); lines.textContent = ""; setBar(c.isCheckmate() ? { kind: "mate", value: 0, turn: c.turn() } : { kind: "cp", value: 0, turn: c.turn() }); $("cx-depth").textContent = c.isCheckmate() ? "Checkmate" : "Draw"; return; }
    var fen = c.fen();
    evalTimer = window.setTimeout(function () {
      $("cx-depth").textContent = "Starting the engine.";
      EN.search(fen, { depth: 22, multipv: 3 }, function (info, all) {
        if (view().fen() !== fen) return;
        $("cx-depth").textContent = "Depth " + info.depth;
        if (info.multipv === 1) setBar({ kind: info.kind, value: info.value, turn: c.turn() });
        drawLines(fen, all);
      }).catch(function () { $("cx-depth").textContent = "The engine could not start in this browser. Reload the page to try again."; });
    }, 120);
  }
  function scoreText(kind, value, turn) {
    var v = turn === "w" ? value : -value;   // shown from White's side, like every chess site
    if (kind === "mate") return v === 0 ? "#" : (v > 0 ? "#" : "#-") + Math.abs(v);
    return (v > 0 ? "+" : v < 0 ? "−" : "") + (Math.abs(v) / 100).toFixed(2);
  }
  function setBar(s) {
    var bar = $("cx-evalbar"), fill = $("cx-evalfill"), lab = $("cx-evalnum");
    if (!s) { bar.hidden = true; return; }
    bar.hidden = false;
    var w = s.kind === "mate" ? (s.value === 0 ? (s.turn === "w" ? -1 : 1) : ((s.value > 0) === (s.turn === "w") ? 1 : -1)) : EN.winChance("cp", s.turn === "w" ? s.value : -s.value);
    var pct = Math.round((w + 1) * 50);
    fill.style.height = pct + "%";   // CSSOM, allowed under the site's style-src
    bar.toggleAttribute("data-flip", g.orient === "b");
    lab.textContent = s.kind === "mate" && s.value === 0 ? "#" : scoreText(s.kind, s.value, s.turn);
  }
  function drawLines(fen, all) {
    var ol = $("cx-lines"); ol.textContent = "";
    Object.keys(all).sort().forEach(function (k) {
      var info = all[k], c = new Chess(fen), sans = [];
      for (var i = 0; i < info.pv.length && i < 10; i++) { var u = info.pv[i]; try { sans.push(c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san); } catch (e) { break; } }
      var li = document.createElement("li"), b = document.createElement("button");
      b.type = "button"; b.className = "cx-line"; b.setAttribute("data-uci", info.pv[0]);
      var sc = document.createElement("b"); sc.textContent = scoreText(info.kind, info.value, fen.split(" ")[1]); b.appendChild(sc);
      var mv = document.createElement("span"); mv.textContent = sans.join(" "); b.appendChild(mv);
      b.setAttribute("aria-label", "Engine line " + k + ", " + sc.textContent + ": " + sans.slice(0, 4).join(" ") + ". Play " + sans[0] + ".");
      li.appendChild(b); ol.appendChild(li);
    });
  }

  // ---------- game review ----------
  // Every position gets a short search with two lines; then every move is graded by how much of the mover's
  // winning chances it gave away (the lichess scale on [-1, 1]: 0.1 inaccuracy, 0.2 mistake, 0.3 blunder, which is
  // 5, 10 and 15 points of winning percentage).
  function review() {
    if (!g.moves.length) { say("Play or load some moves to review first."); return; }
    if (g.review && g.review.running) return;
    var n = g.moves.length, evals = new Array(n + 1), i = 0, tries = 0;
    var rv = { running: true, marks: {}, evals: evals }, wasOn = g.engineOn;
    // the review owns the engine until it ends: the live analysis waits (see analyse) and nothing else searches
    window.clearTimeout(evalTimer); EN.stop();
    g.review = rv; g.engineOn = false;
    $("cx-review-run").disabled = true; $("cx-review-progress").hidden = false; $("cx-review-out").hidden = true;
    $("cx-depth").textContent = "Reviewing the game.";
    var c = new Chess(g.start), fens = [c.fen()];
    g.moves.forEach(function (m) { c.move(m.san); fens.push(c.fen()); });
    // every way out comes through here: done, or cancelled because the moves changed under it
    function end(done) {
      rv.running = false; g.engineOn = $("cx-engine-on") ? $("cx-engine-on").checked : wasOn;   // the switch wins if it moved meanwhile
      $("cx-review-run").disabled = false; $("cx-review-progress").hidden = true;
      if (done && g.review === rv) grade(fens); else paint();
    }
    (function next() {
      if (g.review !== rv) { end(false); return; }
      if (i > n) { end(true); return; }
      var pos = new Chess(fens[i]);
      if (pos.isGameOver()) { evals[i] = { over: true, mate: pos.isCheckmate(), turn: pos.turn() }; i++; progress(i, n); next(); return; }
      EN.search(fens[i], { depth: 14, multipv: 2 }).then(function (r) {
        if (g.review !== rv) { end(false); return; }
        // a search cut short (another caller stopped the engine) is run again, up to twice, before keeping what it found
        if (r.stopped && tries < 2) { tries++; next(); return; }
        tries = 0;
        evals[i] = { lines: r.lines, best: r.best, turn: pos.turn() };
        i++; progress(i, n); next();
      }, function () { end(false); say("The engine stopped during the review. Press Review this game to try again."); });
    })();
  }
  function progress(i, n) { var p = $("cx-review-bar"); p.value = i; p.max = n + 1; $("cx-review-progress-text").textContent = "Reviewing position " + Math.min(i, n + 1) + " of " + (n + 1) + "."; }
  // White's winning chances in [-1, 1] at position i
  function wcWhite(e) {
    if (!e) return 0;
    if (e.over) return e.mate ? (e.turn === "w" ? -1 : 1) : 0;
    var l = e.lines[0]; if (!l) return 0;
    var v = EN.winChance(l.kind, l.value);
    return e.turn === "w" ? v : -v;
  }
  function grade(fens) {
    var ev = g.review.evals, marks = {}, n = g.moves.length, acc = { w: [], b: [] }, counts = { w: {}, b: {} };
    for (var i = 0; i < n; i++) {
      var before = ev[i], after = ev[i + 1], mover = new Chess(fens[i]).turn(), sign = mover === "w" ? 1 : -1;
      var m = g.moves[i], uci = uciOf(m), isBest = !!(before && before.best === uci), kind = null;
      // the engine's own first choice is never an error: a drop there is the search horizon (the next position was
      // searched from one move further on and saw something new), not a fault in the move
      var wBefore = wcWhite(before) * sign, wAfter = wcWhite(after) * sign, loss = isBest ? 0 : Math.max(0, wBefore - wAfter);
      if (loss >= 0.3) kind = "blunder"; else if (loss >= 0.2) kind = "mistake"; else if (loss >= 0.1) kind = "inaccuracy";
      else if (isBest && before.lines[1]) {
        var top = EN.winChance(before.lines[0].kind, before.lines[0].value), second = EN.winChance(before.lines[1].kind, before.lines[1].value);
        if (sacrifice(fens[i], m, after) && wAfter > -0.2) kind = "brilliant";
        else if (top - second >= 0.25 && top > -0.5 && wBefore < 0.8) kind = "only";   // not for a position already won
      }
      if (kind) { marks[i] = { kind: kind, loss: loss, why: explain(kind, fens[i], fens[i + 1], before, after, m, mover) }; counts[mover][kind] = (counts[mover][kind] || 0) + 1; }
      // lichess accuracy: 103.1668 * exp(-0.04354 * win% lost) - 3.1669, per move, averaged
      acc[mover].push(Math.max(0, Math.min(100, 103.1668 * Math.exp(-0.04354 * (loss * 50)) - 3.1669)));
    }
    g.review = { marks: marks, evals: ev, acc: acc, counts: counts };
    paintReview(); paint();
    say("Review done. Marked moves carry a symbol in the move list.");
  }
  // A move that offers material and still holds: the engine's best reply takes at least a minor piece, or the move
  // itself left a piece where a cheaper one can take it, and the mover did not lose ground.
  function sacrifice(fenBefore, m, after) {
    if (!after || !after.lines || !after.lines[0]) return false;
    var c = new Chess(fenBefore); c.move(m.san);
    var reply = after.lines[0].pv[0]; if (!reply) return false;
    var r = c.move({ from: reply.slice(0, 2), to: reply.slice(2, 4), promotion: reply[4] });
    var gained = r && r.captured ? PIECE_VALUE[r.captured] : 0, given = m.captured ? PIECE_VALUE[m.captured] : 0;
    return gained - given >= 3;
  }
  function pvSan(fen, pv, k) {
    var c = new Chess(fen), out = [];
    for (var i = 0; i < pv.length && i < k; i++) { var u = pv[i]; try { out.push(c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san); } catch (e) { break; } }
    return out;
  }
  function explain(kind, fenBefore, fenAfter, before, after, m, mover) {
    var bestSan = before && before.best ? pvSan(fenBefore, [before.best], 1)[0] : null, parts = [];
    if (kind === "brilliant") return m.san + " gives up material on purpose, and the engine agrees it is the best move.";
    if (kind === "only") return m.san + " is the only move that keeps the position. Everything else is clearly worse.";
    var share = Math.round((after ? 1 : 0) * 100);
    parts.push(m.san + " is " + (kind === "inaccuracy" ? "an inaccuracy" : "a " + kind) + ".");
    if (after && after.lines && after.lines[0]) {
      var l = after.lines[0], reply = pvSan(fenAfter, l.pv, 4);
      if (l.kind === "mate" && l.value > 0) parts.push("It allows mate in " + l.value + ": " + reply.join(" ") + ".");
      else {
        var c = new Chess(fenAfter), u = l.pv[0], r = u && c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
        if (r && r.captured && PIECE_VALUE[r.captured] >= 3) parts.push("It lets " + reply[0] + " win your " + CB.NAMES[r.captured] + ".");
        else if (reply.length) parts.push("Best play after it: " + reply.slice(0, 3).join(" ") + ".");
      }
    }
    if (bestSan && bestSan !== m.san) parts.push("Better was " + bestSan + ".");
    return parts.join(" ");
  }
  function paintReview() {
    var r = g.review; if (!r || !r.acc) return;
    var out = $("cx-review-out"); out.hidden = false;
    ["w", "b"].forEach(function (side) {
      var a = r.acc[side], avg = a.length ? Math.round(a.reduce(function (s, x) { return s + x; }, 0) / a.length) : null, c = r.counts[side];
      $("cx-acc-" + side).textContent = avg === null ? "No moves" : avg + "% accuracy";
      $("cx-cnt-" + side).textContent = ["blunder", "mistake", "inaccuracy"].map(function (k) { var n = c[k] || 0, w = MARK[k].word.toLowerCase(); return n + " " + (n === 1 ? w : k === "inaccuracy" ? "inaccuracies" : w + "s"); }).join(", ") +
        ((c.brilliant || 0) + (c.only || 0) ? ". Strong finds: " + ((c.brilliant || 0) + (c.only || 0)) : "");
    });
    drawGraph();
  }
  // The evaluation over the game as a small chart; click a point to go there.
  function drawGraph() {
    var svg = $("cx-graph"), ev = g.review.evals, n = ev.length - 1, W = 300, H = 60, NS = "http://www.w3.org/2000/svg";
    svg.textContent = "";
    var pts = [];
    for (var i = 0; i <= n; i++) pts.push([n ? (i / n) * W : 0, H / 2 - wcWhite(ev[i]) * (H / 2 - 2)]);
    var area = document.createElementNS(NS, "path");
    area.setAttribute("d", "M0 " + H / 2 + " " + pts.map(function (p) { return "L" + p[0].toFixed(1) + " " + p[1].toFixed(1); }).join(" ") + " L" + W + " " + H / 2 + " Z");
    area.setAttribute("class", "cx-graph-area"); svg.appendChild(area);
    var mid = document.createElementNS(NS, "line"); mid.setAttribute("x1", "0"); mid.setAttribute("x2", String(W)); mid.setAttribute("y1", String(H / 2)); mid.setAttribute("y2", String(H / 2)); mid.setAttribute("class", "cx-graph-mid"); svg.appendChild(mid);
    Object.keys(g.review.marks).forEach(function (k) {
      var mk = g.review.marks[k]; if (["blunder", "mistake", "brilliant"].indexOf(mk.kind) < 0) return;
      var p = pts[Number(k) + 1], dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", p[0].toFixed(1)); dot.setAttribute("cy", p[1].toFixed(1)); dot.setAttribute("r", "3.2"); dot.setAttribute("class", "cx-graph-dot"); dot.setAttribute("data-mark", mk.kind);
      svg.appendChild(dot);
    });
    svg.onclick = function (e) { var box = svg.getBoundingClientRect(); goTo(Math.round(((e.clientX - box.left) / box.width) * n)); };
  }
  function paintMarkNote() {
    var el = $("cx-mark-note"); if (!el) return;
    var mk = g.review && g.review.marks && g.review.marks[g.cursor - 1];
    el.hidden = !mk;
    if (!mk) return;
    el.setAttribute("data-mark", mk.kind);
    $("cx-mark-word").textContent = MARK[mk.kind].word + (MARK[mk.kind].glyph ? " (" + MARK[mk.kind].glyph + ")" : "");
    $("cx-mark-why").textContent = mk.why;
    var bestUci = g.review.evals[g.cursor - 1] && g.review.evals[g.cursor - 1].best;
    g.hint = mk.kind === "blunder" || mk.kind === "mistake" || mk.kind === "inaccuracy" ? (bestUci ? { from: bestUci.slice(0, 2), to: bestUci.slice(2, 4) } : null) : null;
  }
  function nextMark(dir) {
    if (!g.review || !g.review.marks) return;
    var keys = Object.keys(g.review.marks).map(Number).filter(function (k) { return ["blunder", "mistake", "inaccuracy"].indexOf(g.review.marks[k].kind) >= 0; }).sort(function (a, b) { return a - b; });
    var cur = g.cursor - 1, k = dir > 0 ? keys.filter(function (x) { return x > cur; })[0] : keys.filter(function (x) { return x < cur; }).pop();
    if (k === undefined) { say(dir > 0 ? "No more mistakes after this move." : "No mistakes before this move."); return; }
    goTo(k + 1);
  }

  // ---------- navigation ----------
  function goTo(i) {
    g.cursor = Math.max(0, Math.min(g.moves.length, i)); g.sel = null; g.hint = null;
    if (MODE === "analysis") paintMarkNote();
    var m = g.moves[g.cursor - 1];
    if (m) announce("Move " + g.cursor + ": " + CB.spoken(m.san) + "."); else announce("The starting position.");
    save(); paint();
  }

  // ---------- input ----------
  function onSquare(name) {
    if (g.pendingPromo) { closePromotion(); g.sel = null; paint(); return; }
    var c = view();
    g.focus = name;
    if (g.sel && g.sel !== name && c.moves({ square: g.sel, verbose: true }).some(function (m) { return m.to === name; })) { play(g.sel, name); return; }
    var p = c.get(name);
    g.sel = p && p.color === c.turn() && humanToMove(c) && g.sel !== name ? name : null;
    paint();
    var el = CB.cellOf($("ch-board"), name); if (el) el.focus();
  }
  function typed(raw) {
    var c = view(), s = raw.replace(/[+#!?\s]/g, "").replace(/^0-0-0$/, "O-O-O").replace(/^0-0$/, "O-O"), legal = c.moves({ verbose: true }), i, m;
    var u = s.toLowerCase().replace(/[-x]/g, "");
    if (/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(u)) {
      for (i = 0; i < legal.length; i++) { m = legal[i]; if (m.from + m.to === u.slice(0, 4)) return { from: m.from, to: m.to, promotion: u[4] || undefined }; }
      return null;
    }
    var bare = function (x) { return x.replace(/[+#=]/g, ""); }, want = bare(s);
    for (i = 0; i < legal.length; i++) if (bare(legal[i].san) === want) return legal[i];
    if (/^[kqrn]/.test(want)) { want = want[0].toUpperCase() + want.slice(1); for (i = 0; i < legal.length; i++) if (bare(legal[i].san) === want) return legal[i]; }
    return null;
  }

  function wire() {
    var board = $("ch-board");
    CB.attach(board, {
      click: onSquare,
      focus: function (n) { g.focus = n; paint(); },
      canDrag: function (n) { var c = view(), p = c.get(n); return !g.pendingPromo && !!p && p.color === c.turn() && humanToMove(c); },
      dests: function (from) { return view().moves({ square: from, verbose: true }).map(function (m) { return m.to; }); },
      dragStart: function (from) { g.sel = from; paint(); },
      dragCancel: function () { paint(); },
      drop: function (from, to) { g.focus = to; play(from, to); }
    });
    var promo = $("ch-promo");
    promo.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b || !g.pendingPromo) return;
      var p = closePromotion(), piece = b.getAttribute("data-p");
      if (piece) play(p.from, p.to, piece); else { g.sel = null; paint(); }
    });
    promo.addEventListener("keydown", function (e) {
      var opts = Array.prototype.slice.call(promo.querySelectorAll("button")), k = opts.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); closePromotion(); g.sel = null; paint(); return; }
      var d = e.key === "ArrowDown" || e.key === "ArrowRight" || (e.key === "Tab" && !e.shiftKey) ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" || (e.key === "Tab" && e.shiftKey) ? -1 : 0;
      if (!d) return; e.preventDefault(); opts[(k + d + opts.length) % opts.length].focus();
    });
    $("ch-type").addEventListener("submit", function (e) {
      e.preventDefault();
      var input = $("ch-type-in"), raw = input.value.trim(); if (!raw) return;
      var c = view(), m = humanToMove(c) ? typed(raw) : null;
      if (!m) { input.setAttribute("aria-invalid", "true"); say(humanToMove(c) ? "That is not a legal move here. Try notation such as Nf3, or the two squares such as g1f3." : "It is not your move."); return; }
      input.removeAttribute("aria-invalid"); input.value = "";
      play(m.from, m.to, m.promotion);
    });
    $("ch-type-in").addEventListener("input", function () { this.removeAttribute("aria-invalid"); });
    $("cx-moves").addEventListener("click", function (e) { var b = e.target.closest(".cx-mv"); if (b) goTo(Number(b.getAttribute("data-i"))); });
    $("cx-first").addEventListener("click", function () { goTo(0); });
    $("cx-prev").addEventListener("click", function () { goTo(g.cursor - 1); });
    $("cx-next").addEventListener("click", function () { goTo(g.cursor + 1); });
    $("cx-last").addEventListener("click", function () { goTo(g.moves.length); });
    $("cx-flip").addEventListener("click", function () { g.orient = g.orient === "w" ? "b" : "w"; CB.build(board, g.orient); paint(); });
    document.addEventListener("keydown", function (e) {
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      var el = e.target, tag = el && el.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || (el && el.isContentEditable)) return;
      if (el && el.closest && (el.closest(".cb-sq") || el.closest(".ch-promo"))) return;
      var go = { ArrowLeft: g.cursor - 1, ArrowRight: g.cursor + 1, Home: 0, End: g.moves.length }[e.key];
      if (go !== undefined) { e.preventDefault(); goTo(go); }
    });
    $("cx-pgn-download").addEventListener("click", function () { download(pgn(), "purplelink-chess-" + new Date().toISOString().slice(0, 10) + ".pgn"); });
    $("cx-pgn-copy").addEventListener("click", function () { copy(pgn(), "PGN copied."); });
    $("cx-fen-copy").addEventListener("click", function () { copy(view().fen(), "FEN copied."); });
    CB.wireSettings($("ch-settings"));
    CB.onPrefs(function (p) { $("ch-type").hidden = !p.typeMove; });
    $("ch-type").hidden = !CB.prefs().typeMove;
    if (MODE === "play") wirePlay(); else wireAnalysis();
  }

  function wirePlay() {
    var form = $("cx-setup-form"), opp = form.elements.opp, levelRow = $("cx-level-row"), level = $("cx-level");
    EN.LEVELS.forEach(function (l) { var o = document.createElement("option"); o.value = String(l.id); o.textContent = l.id + ". " + l.name + (l.elo ? ", about " + l.elo : ""); level.appendChild(o); });
    var saved = {}; try { saved = JSON.parse(localStorage.getItem("pl-chess-setup")) || {}; } catch (e) { /* ignore */ }
    level.value = String(saved.level || 3); if (saved.clock) form.elements.clock.value = saved.clock; if (saved.color) form.elements.color.value = saved.color;
    if (saved.opp) Array.prototype.forEach.call(opp, function (r) { r.checked = r.value === saved.opp; });
    var sync = function () { var v = form.elements.opp.value; levelRow.hidden = v !== "bot"; form.elements.color.disabled = v !== "bot"; $("cx-level-note").textContent = (EN.LEVELS.filter(function (l) { return String(l.id) === level.value; })[0] || {}).note || ""; };
    Array.prototype.forEach.call(opp, function (r) { r.addEventListener("change", sync); });
    level.addEventListener("change", sync); sync();
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var o = { opp: form.elements.opp.value, level: Number(level.value), color: form.elements.color.value, clock: form.elements.clock.value === "none" ? null : form.elements.clock.value };
      try { localStorage.setItem("pl-chess-setup", JSON.stringify({ opp: o.opp, level: o.level, color: o.color, clock: o.clock || "none" })); } catch (err) { /* ignore */ }
      if (o.opp === "bot") EN.boot().catch(function () { /* reported on the first move */ });
      newGame(o);
    });
    $("cx-hint").addEventListener("click", function () {
      var c = view(); if (!humanToMove(c)) return;
      g.hints++; $("cx-hint").disabled = true; say("Looking for a good move.");
      EN.search(c.fen(), { ms: 700 }).then(function (r) {
        $("cx-hint").disabled = false;
        if (!r.best || view().fen() !== c.fen()) return;
        g.hint = { from: r.best.slice(0, 2), to: r.best.slice(2, 4) };
        var san = pvSan(c.fen(), [r.best], 1)[0];
        say("A good move: " + san + ", marked on the board."); announce("Hint: " + CB.spoken(san) + "."); save(); paint();
      }, function () { $("cx-hint").disabled = false; say("The engine could not start in this browser. Reload the page to try again."); });
    });
    $("cx-takeback").addEventListener("click", function () {
      if (!g.live || g.over || !g.moves.length) return;
      EN.stop(); g.thinking = false; g.gameId = Date.now();
      var back = g.opp === "bot" ? (live().turn() === g.you ? 2 : 1) : 1;
      back = Math.min(back, g.moves.length);
      g.moves = g.moves.slice(0, g.moves.length - back); g.cursor = g.moves.length; g.hint = null; g.sel = null;
      say(back === 2 ? "Took back your last move and the reply." : "Took back the last move."); save(); paint();
      if (g.opp === "bot" && live().turn() !== g.you) botTurn();
    });
    $("cx-resign").addEventListener("click", function () {
      var b = $("cx-resign"); if (!g.live || g.over) return;
      if (!b.hasAttribute("data-armed")) { b.setAttribute("data-armed", ""); b.textContent = "Press again to resign"; window.setTimeout(function () { b.removeAttribute("data-armed"); b.textContent = "Resign"; }, 4000); return; }
      b.removeAttribute("data-armed"); b.textContent = "Resign";
      var loser = g.opp === "bot" ? g.you : live().turn();
      finish({ winner: loser === "w" ? "b" : "w", why: "resignation" });
    });
    $("cx-draw").addEventListener("click", function () {
      if (!g.live || g.over) return;
      var c = live();
      if (g.opp === "friend") {
        if (g.drawOffer && g.drawOffer !== c.turn()) { finish({ winner: null, why: "agreement" }); return; }
        g.drawOffer = c.turn(); $("cx-draw").textContent = "Accept the draw"; say((c.turn() === "w" ? "White" : "Black") + " offers a draw. The other player can accept on their move."); return;
      }
      // the computer takes a draw only in a level position after move 20
      say("The computer is considering the offer.");
      EN.search(c.fen(), { ms: 500 }).then(function (r) {
        var l = r.lines[0], level = l && l.kind === "cp" && Math.abs(l.value) <= 30;
        if (!g.live || g.over) return;
        if (level && g.moves.length >= 40) finish({ winner: null, why: "agreement" }); else say("The computer declines the draw.");
      }, function () { say("The engine could not start in this browser. Reload the page to try again."); });
    });
    $("cx-review-game").addEventListener("click", function () {
      try { localStorage.setItem(ANALYSIS_KEY, JSON.stringify({ start: g.start, moves: g.moves.map(function (m) { return m.san; }), cursor: 0, review: true })); } catch (e) { /* ignore */ }
      location.href = "/games/chess/analysis/?review=1";
    });
    $("cx-new").addEventListener("click", function () { $("cx-setup").hidden = false; $("cx-game").hidden = true; g.live = false; window.clearInterval(g.tick); $("cx-setup-go").focus(); });
    $("cx-abort").addEventListener("click", function () {
      if (g.live && g.moves.length > 1 && !g.over) { var b = $("cx-abort"); if (!b.hasAttribute("data-armed")) { b.setAttribute("data-armed", ""); b.textContent = "Press again: this game ends"; window.setTimeout(function () { b.removeAttribute("data-armed"); b.textContent = "New game"; }, 4000); return; } }
      EN.stop(); g.live = false; g.over = null; window.clearInterval(g.tick); try { localStorage.removeItem(SAVE_KEY); } catch (e) { /* ignore */ }
      $("cx-setup").hidden = false; $("cx-game").hidden = true; $("cx-setup-go").focus();
    });
  }

  function wireAnalysis() {
    $("cx-engine-on").checked = g.engineOn;
    $("cx-engine-on").addEventListener("change", function () { if (!(g.review && g.review.running)) { g.engineOn = this.checked; paint(); } });
    $("cx-lines").addEventListener("click", function (e) { var b = e.target.closest(".cx-line"); if (!b) return; var u = b.getAttribute("data-uci"); play(u.slice(0, 2), u.slice(2, 4), u[4]); });
    $("cx-book").addEventListener("click", function (e) { var b = e.target.closest(".cx-book-mv"); if (!b) return; var m = view().move(b.getAttribute("data-san")); if (m) play(m.from, m.to, m.promotion); });
    $("cx-review-run").addEventListener("click", review);
    $("cx-mark-next").addEventListener("click", function () { nextMark(1); });
    $("cx-mark-prev").addEventListener("click", function () { nextMark(-1); });
    $("cx-import").addEventListener("submit", function (e) {
      e.preventDefault();
      var err = importText($("cx-import-text").value);
      $("cx-import-msg").textContent = err || "Loaded. Use the arrow keys or the move list to step through it.";
      if (!err) { CB.build($("ch-board"), g.orient); $("cx-review-out").hidden = true; save(); paint(); }
    });
    $("cx-reset").addEventListener("click", function () { loadLine(START, []); g.cursor = 0; $("cx-review-out").hidden = true; save(); paint(); });
    var q = $("cx-learn-q"), list = $("cx-learn-list");
    q.addEventListener("input", function () {
      loadBook().then(function () {
        list.textContent = "";
        searchOpenings(q.value).forEach(function (r) {
          var li = document.createElement("li"), b = document.createElement("button");
          b.type = "button"; b.className = "cx-learn-item"; b.setAttribute("data-id", r[0]);
          var e = document.createElement("span"); e.className = "cx-eco"; e.textContent = r[1][0]; b.appendChild(e);
          b.appendChild(document.createTextNode(" " + r[1][1]));
          li.appendChild(b); list.appendChild(li);
        });
        $("cx-learn-empty").hidden = list.children.length > 0 || q.value.trim().length < 2;
      });
    });
    list.addEventListener("click", function (e) {
      var b = e.target.closest(".cx-learn-item"); if (!b) return;
      var id = b.getAttribute("data-id"), path = pathTo(id);
      loadLine(START, path); g.cursor = 0; $("cx-review-out").hidden = true;
      say(book.n[id][1] + ": " + path.length + " moves. Step through with the arrow keys or the move list.");
      save(); paint();
      $("cx-next").focus();
    });
  }

  function start() {
    wire();
    var resumed = restore();
    CB.build($("ch-board"), g.orient);
    if (MODE === "play") {
      if (resumed && (g.live || g.over)) {
        $("cx-setup").hidden = true; $("cx-game").hidden = false;
        $("cx-over").hidden = !g.over; $("cx-play-actions").hidden = !!g.over;
        if (g.over) { finishLabels(); } else { say("Game resumed."); startTicking(); if (g.opp === "bot" && live().turn() !== g.you) botTurn(); }
      }
    } else {
      var wantReview = /[?&]review=1/.test(location.search);
      if (wantReview) { history.replaceState(null, "", location.pathname); window.setTimeout(review, 300); }
    }
    paint();
    loadBook().then(function () { paint(); }, function () { /* the book is optional */ });
  }
  function finishLabels() {
    var end = g.over, youWon = end.winner && end.winner === g.you;
    $("cx-over-head").textContent = !end.winner ? "Draw" : g.opp === "friend" ? (end.winner === "w" ? "White" : "Black") + " wins" : youWon ? "You win" : "Stockfish wins";
    $("cx-over-why").textContent = "By " + end.why + ".";
  }

  Promise.all([import("/assets/vendor/chessjs/chess-1.4.0.js")]).then(function (res) {
    Chess = res[0].Chess;
    return (window.PLGames && window.PLGames.ready ? window.PLGames.ready : Promise.resolve()).then(start);
  }, function () { say("The chess board could not load. Check your connection and reload the page."); });
})();
