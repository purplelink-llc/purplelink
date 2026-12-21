/* Chess Puzzles: unlimited rated tactics from the Lichess puzzle database (CC0). The first wrong move ends the
   puzzle, like the Lichess trainer. A solve raises your rating, a miss lowers it. Move rules come from the
   self-hosted chess.js (proven by netlify/tests/chess-rules.test.mjs). The next puzzle is a fresh page load.
   After a puzzle ends, the board waits: the player steps through the solution or replays it at a chosen speed.
   The rating report goes out the moment a puzzle is missed, so time spent reviewing never counts. */
(function () {
  "use strict";
  var G = window.PLGames, R = window.PLRating, CB = window.PLChessBoard, NAME = "chess-puzzles";
  if (!G || !R || !CB) return;
  var $ = function (id) { return document.getElementById(id); };

  // Games review 2026-12-21. Visitors from The Long Diagonal's videos (utm_campaign=longdiagonal) get a one-line
  // welcome above the rating, and no app promo card for the rest of the visit: they came for chess.
  (function () {
    if (!/[?&]utm_campaign=longdiagonal(&|$)/.test(location.search)) return;
    var note = $("ld-note");
    if (note) note.hidden = false;
    var card = document.querySelector(".house-promo");
    if (card) card.remove();
    try { sessionStorage.setItem("pl-promo-hidden", "1"); } catch (e) { /* storage blocked */ }
  })();

  // N opens the next puzzle once a rated puzzle is over (the Next puzzle link also takes focus then).
  document.addEventListener("keydown", function (e) {
    if ((e.key !== "n" && e.key !== "N") || e.altKey || e.ctrlKey || e.metaKey) return;
    var res = $("cr-result"), next = $("cr-next");
    if (!res || res.hidden || !next) return;
    var el = e.target, tag = el && el.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || (el && el.isContentEditable)) return;
    e.preventDefault();
    location.href = next.href;
  });
  var NAMES = { k: "king", q: "queen", r: "rook", b: "bishop", n: "knight", p: "pawn" };
  var THEME_LABEL = { mateIn1: "Mate in 1", mateIn2: "Mate in 2", mateIn3: "Mate in 3", mateIn4: "Mate in 4", fork: "Fork", pin: "Pin", skewer: "Skewer", discoveredAttack: "Discovered attack",
    hangingPiece: "Hanging piece", trappedPiece: "Trapped piece", backRankMate: "Back-rank mate", smotheredMate: "Smothered mate", deflection: "Deflection", attraction: "Attraction",
    sacrifice: "Sacrifice", promotion: "Promotion", quietMove: "Quiet move", doubleCheck: "Double check", endgame: "Endgame", middlegame: "Middlegame", opening: "Opening",
    advantage: "Winning advantage", crushing: "Crushing", short: "Short", long: "Long", mate: "Mate", exposedKing: "Exposed king", capturingDefender: "Capturing the defender",
    clearance: "Clearance", interference: "Interference", intermezzo: "In-between move", zugzwang: "Zugzwang", advancedPawn: "Advanced pawn",
    rookEndgame: "Rook endgame", pawnEndgame: "Pawn endgame", queenEndgame: "Queen endgame", knightEndgame: "Knight endgame", bishopEndgame: "Bishop endgame" };


  // One theme sentence per theme, shown when a puzzle ends: what the idea is and what to look for next time.
  var THEME_HELP = {
    mateIn1: "Mate in one: one move ends the game. Check every check first.",
    mateIn2: "Mate in two: a forcing first move, usually a check or a sacrifice, leaves the king with no way out.",
    mateIn3: "Mate in three: a short forcing sequence. Checks keep the defender's choices down to one or two.",
    fork: "A fork attacks two targets with one piece, so only one can be saved. Knights and queens fork most often.",
    pin: "A pin stops a piece from moving because the piece behind it, often the king or queen, would then be exposed.",
    skewer: "A skewer attacks a valuable piece in a line; when it moves, the piece behind it falls. A pin in reverse.",
    discoveredAttack: "A discovered attack moves one piece out of the way so the piece behind it attacks. The moving piece can make a threat of its own.",
    doubleCheck: "Double check: two pieces give check at once, so the king must move. Nothing can block or capture both.",
    hangingPiece: "A hanging piece is one nobody defends. Before anything else, look for pieces you can take for free.",
    trappedPiece: "A trapped piece has no safe square. Attack it and it is lost, even if it is not taken at once.",
    backRankMate: "Back-rank mate: a rook or queen mates a king shut in behind its own pawns. Watch the first and last rank.",
    smotheredMate: "Smothered mate: a knight mates a king boxed in by its own pieces, often after a queen sacrifice.",
    deflection: "Deflection pulls a defender away from what it guards, usually with a capture or a check it must answer.",
    attraction: "Attraction lures a piece, often the king, onto a square where it can be attacked, usually by a sacrifice.",
    capturingDefender: "Capturing the defender removes the piece that guards something, then takes what it was guarding.",
    clearance: "A clearance move empties a square or line so another piece can use it, often with tempo.",
    interference: "Interference puts a piece between a defender and what it defends, cutting the line between them.",
    intermezzo: "An in-between move: instead of the expected recapture, a stronger threat first. Check every check before recapturing.",
    sacrifice: "A sacrifice gives up material on purpose for an attack, a mate or more material back.",
    quietMove: "A quiet move neither checks nor captures, yet sets up a threat that cannot be met.",
    zugzwang: "Zugzwang: every move the opponent has makes things worse. Sometimes the best move is one that waits.",
    promotion: "Promotion: the pawn reaching the last rank decides it. Look at what blocks or guards the queening square.",
    advancedPawn: "An advanced pawn near promotion ties the defence down. Pushing it or using its threat wins material.",
    exposedKing: "An exposed king has few defenders around it. Open lines and checks usually win.",
    opening: "An opening trap: an early mistake punished at once, often by a check or a piece left undefended.",
    middlegame: "A middlegame tactic. Look at loose pieces, open lines to the king and forcing moves.",
    endgame: "An endgame: few pieces, so king activity and passed pawns count for more than usual.",
    rookEndgame: "A rook endgame: active rooks behind passed pawns, and the king cut off along a rank or file.",
    pawnEndgame: "A pawn endgame: counting moves and the opposition (kings facing with one square between) decide it.",
    queenEndgame: "A queen endgame: checks, forks and a passed pawn. Look for a check that also attacks the other king or queen.",
    knightEndgame: "A knight endgame: knights are slow over long distances, so a far passed pawn is hard to stop.",
    bishopEndgame: "A bishop endgame: which colour of square each bishop controls decides what can be defended."
  };
  var Q = new URLSearchParams(location.search);
  var RUSH = Q.get("mode") === "rush";
  // rated (the default), theme (rated, one theme), daily (one a day, unrated), streak (unrated, one miss ends it)
  var THEME = /^[A-Za-z0-9]{2,30}$/.test(Q.get("theme") || "") ? Q.get("theme") : null;
  var MODE = RUSH ? "rush" : Q.get("mode") === "daily" ? "daily" : Q.get("mode") === "streak" ? "streak" : THEME ? "theme" : "rated";
  var RATED = MODE === "rated" || MODE === "theme";
  var DIFF = { easier: -300, normal: 0, harder: 300 };
  var rush = { ms: 180000, penalty: 0, t0: 0, score: 0, strikes: 0, over: false, level: 600, seen: {}, timer: 0 };
  window.PLChessPuzzle = function () { return st.pz; };   // lets tests read the current puzzle
  var Chess = null;
  var st = { pz: null, raw: null, bucket: 0, game: null, ply: 1, done: false, won: false, sel: null, last: null, orient: "w", busy: false, focus: "e1", pendingPromo: null, t0: 0, rec: null, signedIn: false,
    practice: false, hint: null, wrong: null, rv: null };

  var prefs = CB.prefs, SPEED_MS = CB.SPEEDS;

  function cur() { return { id: st.pz.id, bucket: st.bucket, t0: st.t0, ply: st.ply }; }
  function save() { if (RATED && !st.done && !st.practice) R.current("chess", cur()); }
  function say(t) { $("ch-msg").textContent = t || ""; }
  // Moves are read aloud through a separate live region, so they never overwrite a message.
  function announce(t) { if (prefs().announce) { var el = $("ch-sr"); el.textContent = ""; window.setTimeout(function () { el.textContent = t; }, 30); } }

  function build() { CB.build($("ch-board"), st.orient); }
  function cellOf(name) { return CB.cellOf($("ch-board"), name); }

  function kingInCheck() {
    if (!st.game.isCheck()) return null;
    var b = st.game.board(), turn = st.game.turn();
    for (var r = 0; r < 8; r++) for (var f = 0; f < 8; f++) { var p = b[r][f]; if (p && p.type === "k" && p.color === turn) return "abcdefgh"[f] + (8 - r); }
    return null;
  }
  function targetsOf(from) { var t = {}; if (from) st.game.moves({ square: from, verbose: true }).forEach(function (m) { t[m.to] = 1; }); return t; }

  function paint() {
    var live = !st.done && !st.busy && st.game.turn() === st.orient;
    $("ch-board").toggleAttribute("data-live", live);
    CB.paint($("ch-board"), { board: st.game.board(), sel: st.sel, targets: targetsOf(st.sel), last: st.last, hint: st.hint, wrong: st.wrong,
      check: kingInCheck(), focus: st.focus, mover: live ? st.orient : null, turn: st.game.turn() });
    var side = st.game.turn() === "w" ? "White" : "Black";
    $("ch-turn").textContent = st.done ? "" : (st.practice ? "Unrated retry. " : "") + side + " to move. " + (st.pz.moves.length - st.ply > 1 ? "Find the best move." : "Find the finishing move.");
    $("ch-fen").textContent = st.game.fen();
  }

  function parse(uci) { return { from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci.length > 4 ? uci[4] : undefined }; }

  // the sound and a small landing pulse for a move that was just played
  function moveFx(m, who) {
    if (who) announce(who + " " + CB.spoken(m.san) + ".");
    var FX = window.PLFX; if (!FX) return;
    FX.play(m.captured ? "capture" : "place");
    if (m.san && /[+#]/.test(m.san)) window.setTimeout(function () { FX.play("check"); }, 110);
    var c = cellOf(m.to); if (c) FX.kick(c.querySelector(".cb-piece"), "fx-pop", 200);
  }

  function reply() {
    // the opponent's scripted answer, shown after a short pause so the move can be seen
    st.busy = true;
    window.setTimeout(function () {
      var m = st.game.move(parse(st.pz.moves[st.ply]));
      st.last = { from: m.from, to: m.to };
      st.ply += 1;
      st.busy = false;
      save(); paint(); moveFx(m, "Opponent played");
    }, 500);
  }


  function attempt(from, to, promo) {
    var legal = st.game.moves({ square: from, verbose: true }).filter(function (m) { return m.to === to; });
    if (!legal.length) { st.sel = null; paint(); return; }
    var expected = st.pz.moves[st.ply];
    if (legal[0].promotion && !promo) {
      // Auto-queen, unless this puzzle's answer here is a different piece: then the player must be able to choose it.
      var under = expected && expected.slice(0, 4) === from + to && expected.length > 4 && expected[4] !== "q";
      if (prefs().autoQueen && !under) promo = "q";
      else { openPromotion(from, to); return; }
    }
    var uci = from + to + (promo || "");
    var m = st.game.move({ from: from, to: to, promotion: promo });
    var ok = uci === expected || st.game.isCheckmate();
    st.sel = null;
    if (!ok) {
      if (window.PLFX) { window.PLFX.play("bad"); window.PLFX.vibrate(40); window.PLFX.kick($("ch-board"), "fx-shake", 500); }
      if (RUSH) { st.game.undo(); paint(); flashWrong(to); say("That is not the move."); rushMiss(); return; }
      // Leave the wrong move on the board, marked, so the player sees what was played; then take it back.
      st.wrong = { from: m.from, to: m.to, san: m.san };
      st.last = { from: m.from, to: m.to };
      paint();
      miss(m.san);
      return;
    }
    st.last = { from: m.from, to: m.to };
    st.ply += 1;
    say("");
    paint(); moveFx(m, "You played");
    if (st.game.isCheckmate() || st.ply >= st.pz.moves.length) {
      st.done = true; st.won = true;
      if (RUSH) { rushSolved(); return; }
      if (st.practice) { practiceOver(true); return; }
      if (MODE === "streak") { streakSolved(); return; }
      if (MODE === "daily") { dailyOver(true); review(st.ply - 1, "Solved. Step back through the line to see it again."); return; }
      finish(true, "solved");
      review(st.ply - 1, "Solved. Step back through the line to see it again.");
      return;
    }
    save();
    reply();
  }

  function flashWrong(to) {
    var bad = cellOf(to);
    if (bad) { bad.setAttribute("data-wrong", "1"); window.setTimeout(function () { bad.removeAttribute("data-wrong"); }, 700); }
  }

  // The promotion picker sits on the board over the promotion square, like a real board's piece box.
  // Escape, Cancel or a click on the board puts the pawn back; Tab and the arrow keys stay inside it.
  function openPromotion(from, to) {
    st.pendingPromo = { from: from, to: to };
    var box = $("ch-promo"), f = to.charCodeAt(0) - 97, col = st.orient === "w" ? f : 7 - f;
    var color = st.game.turn();
    box.setAttribute("data-col", String(col));
    box.querySelectorAll(".cb-piece").forEach(function (s) { s.setAttribute("data-p", color + s.getAttribute("data-t")); });
    box.hidden = false;
    $("ch-wrap").setAttribute("data-promo", "");
    say("Choose a piece for the pawn on " + to + ".");
    box.querySelector("button").focus({ preventScroll: true });
    window.requestAnimationFrame(function () {
      var r = box.getBoundingClientRect();
      if (r.bottom > window.innerHeight - 8) window.scrollBy(0, r.bottom - window.innerHeight + 16);
      else if (r.top < 64) window.scrollBy(0, r.top - 72);   // clear the sticky header
    });
  }
  function closePromotion() {
    var p = st.pendingPromo; st.pendingPromo = null;
    $("ch-promo").hidden = true;
    $("ch-wrap").removeAttribute("data-promo");
    return p;
  }
  function choosePromotion(piece) {
    var p = closePromotion(); if (!p) return;
    if (!piece) { st.sel = null; say(""); paint(); var c = cellOf(p.from); if (c) c.focus(); return; }
    say("");
    attempt(p.from, p.to, piece);
  }

  function onSquare(name) {
    if (st.pendingPromo) { choosePromotion(null); return; }
    if (st.done || st.busy) return;
    st.focus = name;
    var piece = st.game.get(name);
    if (st.sel && st.sel !== name) {
      var legal = st.game.moves({ square: st.sel, verbose: true }).some(function (m) { return m.to === name; });
      if (legal) { attempt(st.sel, name); return; }
    }
    if (piece && piece.color === st.game.turn()) { st.sel = st.sel === name ? null : name; if (G.track && !st.started) { st.started = true; G.track("game_start", NAME); } }
    else st.sel = null;
    paint();
    var el = cellOf(name); if (el) el.focus();
  }

  // A miss (a wrong move or "Show solution"). The result is reported now, so the clock stops here and a reload
  // cannot undo it. Then the board takes back the wrong move and waits at the missed position for the player.
  function miss(wrongSan) {
    if (st.done) return;
    st.done = true; st.won = false; st.busy = true;
    var at = st.ply - 1;
    st.rv0 = line();
    if (st.practice) practiceOver(false);
    else if (MODE === "streak") streakOver();
    else if (MODE === "daily") dailyOver(false);
    else { R.current("chess", null); finish(true, "failed"); }
    window.setTimeout(function () {
      if (st.wrong) { st.game.undo(); }
      st.busy = false;
      review(at, wrongSan ? "You played " + wrongSan + ". The right move was " + st.rv0[at + 1].san + ", marked on the board." : "The right move is " + st.rv0[at + 1].san + ", marked on the board.");
    }, wrongSan ? 900 : 0);
  }

  // Every position of the puzzle line: index k is the board after the first k+1 moves (index 0 is the start).
  function line() {
    var g = new Chess(st.pz.fen), out = [];
    st.pz.moves.forEach(function (uci) { var m = g.move(parse(uci)); out.push({ fen: g.fen(), from: m.from, to: m.to, san: m.san }); });
    return out;
  }

  function review(at, note) {
    explain();
    stopPlay();
    st.rv0 = st.rv0 || line();
    st.rv = { i: at, missAt: st.won ? -1 : at, timer: 0 };
    $("ch-controls").hidden = true;
    $("ch-review-note").textContent = note || "";
    $("rv-retry").hidden = RUSH || st.won;
    var ol = $("ch-line"); ol.textContent = "";
    st.rv0.forEach(function (p, k) {
      if (k === 0) return;
      var li = document.createElement("li"), b = document.createElement("button");
      b.type = "button"; b.className = "ch-mv"; b.setAttribute("data-k", String(k));
      b.setAttribute("data-side", k % 2 ? "you" : "them");
      b.textContent = p.san;
      b.setAttribute("aria-label", "Move " + k + ", " + (k % 2 ? "your move " : "reply ") + spoken(p.san));
      li.appendChild(b); ol.appendChild(li);
    });
    $("ch-review").hidden = false;
    goTo(at, true);
    $("rv-fwd").focus({ preventScroll: true });
  }

  var spoken = CB.spoken;

  function goTo(i, quiet) {
    var n = st.rv0.length - 1;
    i = Math.max(0, Math.min(n, i));
    st.rv.i = i;
    var p = st.rv0[i];
    st.game = new Chess(p.fen);
    st.last = { from: p.from, to: p.to };
    st.wrong = null;
    st.hint = i === st.rv.missAt && i < n ? { from: st.rv0[i + 1].from, to: st.rv0[i + 1].to } : null;
    st.sel = null;
    paint();
    $("ch-line").querySelectorAll(".ch-mv").forEach(function (b) {
      var k = Number(b.getAttribute("data-k"));
      if (k === i) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
    });
    $("rv-start").disabled = $("rv-back").disabled = i === 0;
    $("rv-end").disabled = $("rv-fwd").disabled = i === n;
    if (i === n && st.rv.timer) stopPlay();
    if (!quiet) say(i === 0 ? "The starting position." : "Move " + i + " of " + n + ": " + spoken(p.san) + ".");
  }

  function stepTo(i) {
    var before = st.rv.i;
    goTo(i);
    if (st.rv.i === before + 1 && window.PLFX) { var m = st.rv0[st.rv.i]; window.PLFX.play(/x/.test(m.san) ? "capture" : "place"); }
  }

  function stopPlay() {
    if (st.rv && st.rv.timer) { window.clearInterval(st.rv.timer); st.rv.timer = 0; }
    var b = $("rv-play"); if (b) { b.textContent = "Play"; b.removeAttribute("aria-pressed"); }
  }
  function togglePlay() {
    if (!st.rv) return;
    if (st.rv.timer) { stopPlay(); return; }
    if (st.rv.i >= st.rv0.length - 1) goTo(st.rv.missAt >= 0 ? st.rv.missAt : 0);
    $("rv-play").textContent = "Pause"; $("rv-play").setAttribute("aria-pressed", "true");
    st.rv.timer = window.setInterval(function () { stepTo(st.rv.i + 1); }, SPEED_MS[prefs().speed]);
  }

  // A retry is for practice: it never reports to the rating service.
  function retry() {
    stopPlay();
    $("ch-review").hidden = true; $("cr-result").hidden = true; $("ch-controls").hidden = false;
    st.practice = true;
    begin(st.raw, st.bucket, null);
    say("Unrated retry. Your rating already counted the first try.");
  }
  function practiceOver(won) {
    $("ch-controls").hidden = true;
    if (won) {
      review(st.ply - 1, "Solved on a retry. It does not change your rating.");
      $("cr-result").hidden = true;
      $("rv-retry").hidden = true;
      var next = document.createElement("a"); next.className = "gbtn"; next.href = "/games/chess-puzzles/"; next.textContent = "Next puzzle"; next.setAttribute("data-g", "chess-puzzles");
      $("rv-retry").parentNode.appendChild(next);
    }
  }

  function explain() {
    var el = $("ch-explain"); if (!el) return;
    // the most specific idea wins: the order of THEME_HELP runs from mates and named tactics to the general phases
    var order = Object.keys(THEME_HELP), mine = st.pz.themes.filter(function (x) { return THEME_HELP[x]; });
    var rank = function (x) { return order.indexOf(x) + (/^(opening|middlegame|endgame)$/.test(x) ? 100 : 0); };   // a rook endgame says more than "endgame"
    mine.sort(function (a, b) { return rank(a) - rank(b); });
    var t = (THEME && THEME_HELP[THEME]) ? THEME : mine[0];
    el.textContent = t ? THEME_HELP[t] : "";
    el.hidden = !t;
  }
  function themes() {
    return st.pz.themes.filter(function (t) { return THEME_LABEL[t]; }).slice(0, 3).map(function (t) { return THEME_LABEL[t]; });
  }

  function finish(fresh, result) {
    $("ch-controls").hidden = true;
    var ms = Date.now() - st.t0;
    R.current("chess", null);
    var done = function (out) {
      var rec = out.rec, delta = out.delta;
      R.current("chess", null); R.recentIds("chess", st.pz.id);
      st.rec = rec; st.delta = delta;
      var up = delta >= 0;
      $("cr-head").textContent = st.won ? "Solved" : "Missed";
      $("cr-delta").textContent = (up ? "+" : "−") + Math.abs(delta);
      $("cr-delta").setAttribute("data-up", up ? "1" : "0");
      $("cr-new").textContent = String(rec.r);
      $("cr-tier").textContent = R.tierFor(rec.r);
      $("cr-streak").textContent = String(rec.streak); $("cr-streak-top").textContent = String(rec.streak);
      $("cr-peak").textContent = String(rec.peak);
      $("cr-about").textContent = "Puzzle rated " + st.pz.rating + (themes().length ? ". Themes: " + themes().join(", ") + "." : ".") + (rec.rd ? " Your rating is within about " + Math.round(rec.rd * 2) + " points of your true level." : "");
      $("cr-next").href = THEME ? "/games/chess-puzzles/?theme=" + THEME : "/games/chess-puzzles/";
      var link = $("ch-game-link"); link.href = "https://lichess.org/training/" + st.pz.id;
      $("cr-rating").textContent = String(rec.r); $("cr-tier-top").textContent = R.tierFor(rec.r);
      $("cr-result").hidden = false;
      if (window.PLPartners) window.PLPartners.show();
      var FX = window.PLFX;
      if (FX) { FX.play(st.won ? (delta >= 14 ? "big" : "win") : "lose"); FX.vibrate(st.won ? [20, 40, 20] : 60); FX.kick($("cr-delta"), "fx-pop", 300); if (st.won && window.PLConfetti && delta >= 14) window.PLConfetti.small(); }
      join(out);
      if (window.PLAch) window.PLAch.check({ game: NAME, rated: true, idx: G.dayIndex(new Date(), "2026-10-04"), won: st.won, rating: rec.r, streak: rec.streak, n: rec.n, puzzleRating: st.pz.rating });
      G.track("game_end", NAME + ":" + (st.won ? "win" : "loss"));
      if (!st.rv) $("cr-next").focus({ preventScroll: true });
    };
    R.report("chess", { id: st.pz.id, puzzleRating: st.pz.rating, result: result, ms: ms }).then(done);
  }

  // The leaderboard prompt depends on whether the player is signed in and has opted in.
  function join(out) {
    var box = $("cr-join"), s = G.session && G.session.get();
    box.textContent = "";
    function p(text) { var e = document.createElement("p"); e.textContent = text; box.appendChild(e); return e; }
    function btn(text, fn) { var b = document.createElement("button"); b.type = "button"; b.className = "gbtn gbtn--ghost"; b.textContent = text; b.addEventListener("click", fn); box.appendChild(b); return b; }
    if (!s) {
      p("Your rating is saved on this device. Sign in with an email link to keep it across devices and appear on the leaderboard.");
      var a = document.createElement("a"); a.className = "gbtn gbtn--ghost"; a.href = "/games/account/"; a.textContent = "Sign in"; box.appendChild(a);
    } else if (!out.public && !st.isPublic) {
      p(s.name ? "You are not on the leaderboard. Show " + s.name + " there?" : "Pick a display name on your account page to appear on the leaderboard.");
      if (s.name) btn("Show me on the leaderboard", function () {
        R.setPublic(true).then(function (res) { if (res.status === 200) { st.isPublic = true; box.textContent = ""; p("You are on the leaderboard."); } else p("That name cannot be shown. Choose another on your account page."); });
      });
    } else {
      p("You are on the leaderboard.");
    }
  }

  function shareText() {
    var d = st.delta || 0, sign = d >= 0 ? "+" : "\u2212";
    return "Chess Puzzles: " + (st.won ? "solved a puzzle rated " : "missed a puzzle rated ") + st.pz.rating + ". My rating is " + (st.rec ? st.rec.r : "") + " (" + sign + Math.abs(d) + ").\n\nhttps://purplelink.llc/games/chess-puzzles/";
  }
  window.PLShareText = shareText;

  function wire() {
    CB.attach($("ch-board"), {
      click: onSquare,
      focus: function (name) { st.focus = name; paint(); },
      canDrag: function (name) { var p = st.game.get(name); return !st.done && !st.busy && !st.pendingPromo && !!p && p.color === st.game.turn() && st.game.turn() === st.orient; },
      dests: function (from) { return Object.keys(targetsOf(from)); },
      dragStart: function (from) { st.sel = from; st.focus = from; paint(); },
      dragCancel: function () { paint(); },
      drop: function (from, to) { st.focus = to; attempt(from, to); }
    });
    // Type to move: chess notation (Nf3, exd5, e8=Q, O-O) or the two squares (g1f3, e7e8q).
    $("ch-type").addEventListener("submit", function (e) {
      e.preventDefault();
      var input = $("ch-type-in"), raw = input.value.trim(), m = typed(raw);
      if (!raw) return;
      if (st.done || st.busy || !m) { input.setAttribute("aria-invalid", "true"); say(st.done ? "This puzzle is over." : "That is not a legal move here. Try notation such as Nf3, or the two squares such as g1f3."); return; }
      input.removeAttribute("aria-invalid"); input.value = "";
      attempt(m.from, m.to, m.promotion);
    });
    $("ch-type-in").addEventListener("input", function () { this.removeAttribute("aria-invalid"); });
    CB.wireSettings($("ch-settings"));
    CB.onPrefs(function (p, k) {
      $("ch-type").hidden = !p.typeMove;
      if (k === "speed" && st.rv && st.rv.timer) { stopPlay(); togglePlay(); }
    });
    $("ch-type").hidden = !prefs().typeMove;
    $("ch-giveup").addEventListener("click", function () {
      var b = $("ch-giveup");
      if (st.busy || st.done) return;
      if (!st.practice && !b.hasAttribute("data-armed")) { b.setAttribute("data-armed", "1"); b.textContent = "Press again: counts as a miss"; window.setTimeout(function () { b.removeAttribute("data-armed"); b.textContent = "Show solution"; }, 4000); return; }
      b.removeAttribute("data-armed"); b.textContent = "Show solution";
      if (st.pendingPromo) closePromotion();
      miss(null);
    });
    var promo = $("ch-promo");
    promo.addEventListener("click", function (e) {
      var b = e.target.closest("[data-p]"); if (!b || !st.pendingPromo) return;
      choosePromotion(b.getAttribute("data-p"));
    });
    promo.addEventListener("keydown", function (e) {
      var opts = Array.prototype.slice.call(promo.querySelectorAll("button")), k = opts.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); choosePromotion(null); return; }
      var d = e.key === "ArrowDown" || e.key === "ArrowRight" || (e.key === "Tab" && !e.shiftKey) ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" || (e.key === "Tab" && e.shiftKey) ? -1 : 0;
      if (!d) return;
      e.preventDefault();
      opts[(k + d + opts.length) % opts.length].focus();
    });
    $("rv-start").addEventListener("click", function () { stopPlay(); stepTo(0); });
    $("rv-back").addEventListener("click", function () { stopPlay(); stepTo(st.rv.i - 1); });
    $("rv-fwd").addEventListener("click", function () { stopPlay(); stepTo(st.rv.i + 1); });
    $("rv-end").addEventListener("click", function () { stopPlay(); stepTo(st.rv0.length - 1); });
    $("rv-play").addEventListener("click", togglePlay);
    $("rv-retry").addEventListener("click", retry);
    $("ch-line").addEventListener("click", function (e) { var b = e.target.closest(".ch-mv"); if (b) { stopPlay(); stepTo(Number(b.getAttribute("data-k"))); } });
    // Step keys work anywhere on the page once a puzzle is over, except where the keys already mean something.
    document.addEventListener("keydown", function (e) {
      if (!st.rv || $("ch-review").hidden || e.altKey || e.ctrlKey || e.metaKey) return;
      var el = e.target, tag = el && el.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || (el && el.isContentEditable)) return;
      if (el && el.closest && el.closest(".cb-sq")) return;
      var go = { ArrowLeft: st.rv.i - 1, ArrowRight: st.rv.i + 1, Home: 0, End: st.rv0.length - 1 }[e.key];
      if (go === undefined) return;
      e.preventDefault(); stopPlay(); stepTo(go);
    });
  }

  // A typed move, matched against the legal moves only, so nothing typed can be illegal.
  function typed(raw) {
    if (!st.game || st.game.turn() !== st.orient) return null;
    var s = raw.replace(/[+#!?\s]/g, "").replace(/^0-0-0$/, "O-O-O").replace(/^0-0$/, "O-O"), legal = st.game.moves({ verbose: true }), i, m;
    var u = s.toLowerCase().replace(/[-x]/g, "");
    if (/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(u)) {
      for (i = 0; i < legal.length; i++) { m = legal[i]; if (m.from + m.to === u.slice(0, 4) && (!m.promotion || m.promotion === (u[4] || m.promotion))) return { from: m.from, to: m.to, promotion: u[4] || undefined }; }
      return null;
    }
    var bare = function (x) { return x.replace(/[+#]/g, "").replace("=", ""); }, want = bare(s);
    for (i = 0; i < legal.length; i++) { m = legal[i]; if (bare(m.san) === want) return { from: m.from, to: m.to, promotion: m.promotion }; }
    // forgive a lower-case piece letter ("nf3"), but never for b, which is also a pawn file
    if (/^[kqrn]/.test(want)) { want = want[0].toUpperCase() + want.slice(1); for (i = 0; i < legal.length; i++) { m = legal[i]; if (bare(m.san) === want) return { from: m.from, to: m.to, promotion: m.promotion }; } }
    return null;
  }

  function pickBucket(target) { return Math.min(2900, Math.max(500, Math.floor(target / 100) * 100)); }
  function diffOffset() { var d; try { d = localStorage.getItem("pl-chess-diff"); } catch (e) { d = null; } return DIFF[d] || 0; }
  var themeCache = {};
  function loadTheme(t) {
    if (themeCache[t]) return Promise.resolve(themeCache[t]);
    return fetch("/games/data/chess-themes/" + t + ".json").then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (d) { themeCache[t] = d; return d; });
  }
  // Puzzles near a rating, skipping ones seen lately. A thin bucket at either end borrows from the next one inward.
  function poolNear(target, seen) {
    if (THEME) {
      return loadTheme(THEME).then(function (d) {
        var fresh = d.p.filter(function (p) { return seen.indexOf(p.i) < 0; });
        if (!fresh.length) fresh = d.p;
        fresh.sort(function (a, b) { return Math.abs(a.r - target) - Math.abs(b.r - target); });
        return { list: fresh.slice(0, 24) };
      });
    }
    var b = pickBucket(target);
    return loadBucket(b).then(function (d) {
      var fresh = d.p.filter(function (p) { return seen.indexOf(p.i) < 0; });
      if (fresh.length >= 12) return { list: fresh };
      var inward = b < 1500 ? b + 100 : b - 100;
      return loadBucket(inward).then(function (e) {
        var more = fresh.concat(e.p.filter(function (p) { return seen.indexOf(p.i) < 0; }));
        return { list: more.length ? more : d.p };
      });
    });
  }

  function loadBucket(b) {
    if (typeof b === "string" && b.indexOf("t:") === 0) return loadTheme(b.slice(2)).then(function (d) { return { b: b, p: d.p }; });
    return fetch("/games/data/chess-pool/" + b + ".json").then(function (r) { if (!r.ok) throw 0; return r.json(); });
  }

  function begin(raw, bucket, resume) {
    st.bucket = bucket; st.raw = raw;
    st.pz = { id: raw.i, fen: raw.f, moves: G.decodeText(raw.m).split(" "), rating: raw.r, themes: raw.t || [] };
    st.game = new Chess(st.pz.fen);
    var first = st.game.move(parse(st.pz.moves[0]));
    st.orient = st.game.turn();
    st.last = { from: first.from, to: first.to };
    st.ply = 1;
    st.t0 = resume ? resume.t0 : Date.now();
    if (resume) for (var k = 1; k < (resume.ply || 1) && k < st.pz.moves.length; k++) { var mv = st.game.move(parse(st.pz.moves[k])); st.last = { from: mv.from, to: mv.to }; st.ply = k + 1; }
    $("ch-number").textContent = "Puzzle rated " + st.pz.rating;
    st.sel = null; st.done = false; st.won = false; st.busy = false; st.hint = null; st.wrong = null; st.rv = null; st.rv0 = null;
    closePromotion();
    if (!RUSH) $("ch-review").hidden = true;
    build(); if (!st.wired) { wire(); st.wired = true; }
    st.focus = st.orient === "w" ? "e2" : "e7";
    $("ch-loading").hidden = true; $("ch-game").hidden = false;
    paint(); save();
    if (st.game.turn() !== st.orient) reply();
  }

  // ---- Rush: three minutes, as many puzzles as you can. Each miss costs five seconds and a strike; three strikes end it. ----
  function rushBest() { try { return Number(localStorage.getItem("pl-chess-rush-best")) || 0; } catch (e) { return 0; } }
  function rushLeft() { return Math.max(0, rush.ms - rush.penalty - (Date.now() - rush.t0)); }
  function fmtClock(ms) { var t = Math.ceil(ms / 1000); return Math.floor(t / 60) + ":" + ("0" + (t % 60)).slice(-2); }
  function rushHud() {
    $("rush-score").textContent = String(rush.score);
    $("rush-strikes").textContent = rush.strikes + " of 3";
    $("rush-time").textContent = fmtClock(rushLeft());
  }
  function rushPuzzle() {
    var target = rush.level + Math.round((Math.random() - 0.5) * 160);
    return loadBucket(pickBucket(target)).then(function (d) {
      var pool = d.p.filter(function (p) { return !rush.seen[p.i]; });
      if (!pool.length) pool = d.p;
      var raw = pool[Math.floor(Math.random() * pool.length)];
      rush.seen[raw.i] = 1;
      return { raw: raw, bucket: d.b };
    });
  }
  function rushNext() {
    if (rush.over) return;
    rushPuzzle().then(function (x) { if (!rush.over) begin(x.raw, x.bucket, null); }).catch(fail);
  }
  function rushSolved() {
    rush.score += 1; rush.level = 600 + 100 * Math.floor(rush.score / 2);
    rushHud();
    if (window.PLFX) { window.PLFX.play("good"); window.PLFX.kick($("rush-score"), "fx-pop", 300); }
    window.setTimeout(rushNext, 380);
  }
  function rushMiss() {
    rush.strikes += 1; rush.penalty += 5000; rushHud();
    if (window.PLFX) window.PLFX.kick($("rush-strikes"), "fx-shake", 400);
    if (rush.strikes >= 3 || rushLeft() <= 0) { rushEnd(rush.strikes >= 3 ? "Three strikes" : "Time is up"); return; }
    window.setTimeout(rushNext, 750);
  }
  function rushEnd(why) {
    if (rush.over) return;
    rush.over = true; window.clearInterval(rush.timer); st.busy = true;
    var best = rushBest(), isBest = rush.score > best;
    if (isBest) { try { localStorage.setItem("pl-chess-rush-best", String(rush.score)); } catch (e) { /* ignore */ } best = rush.score; }
    $("ru-head").textContent = why;
    $("ru-score").textContent = String(rush.score);
    $("ru-best").textContent = isBest ? "A new personal best." : "Your best is " + best + ".";
    $("ch-game").hidden = true; $("rush-hud").hidden = true; $("rush-result").hidden = false;
    window.PLShareText = function () { return "Chess Puzzles Rush: " + rush.score + " puzzle" + (rush.score === 1 ? "" : "s") + " in three minutes" + (isBest && rush.score > 0 ? " (a new best)" : "") + ".\n\nhttps://purplelink.llc/games/chess-puzzles/"; };
    if (window.PLFX) { window.PLFX.play(rush.score >= 8 ? "big" : rush.score ? "win" : "lose"); }
    if (rush.score >= 10 && window.PLConfetti) window.PLConfetti.big();
    if (window.PLAch) window.PLAch.check({ game: "chess-puzzles", rated: true, idx: G.dayIndex(new Date(), "2026-10-04"), rush: rush.score });
    G.track("game_end", "chess-rush:" + rush.score);
    $("ru-again").focus({ preventScroll: true });
  }
  function startRush() {
    $("rate-hud").hidden = true; $("rush-start").hidden = false; $("ch-loading").hidden = true;
    $("rush-best-line").textContent = rushBest() ? "Your best: " + rushBest() + "." : "No score yet.";
    $("rush-go").addEventListener("click", function () {
      $("rush-start").hidden = true; $("rush-hud").hidden = false; $("ch-loading").hidden = false; $("ch-loading").textContent = "Loading the first puzzle.";
      rush.t0 = Date.now(); rushHud();
      rush.timer = window.setInterval(function () { rushHud(); if (rushLeft() <= 0) rushEnd("Time is up"); }, 250);
      rushPuzzle().then(function (x) { begin(x.raw, x.bucket, null); $("ch-controls").hidden = true; }).catch(fail);
    });
    window.PLShareText = function () { return ""; };
  }

  // ---- Daily: one puzzle a day, the same for everyone, unrated. A run of days solved is kept on this device. ----
  var DAILY_KEY = "pl-chess-daily", daily = null;
  function dailyRec() { try { return JSON.parse(localStorage.getItem(DAILY_KEY)) || {}; } catch (e) { return {}; } }
  function dailyOver(won) {
    var rec = dailyRec(), idx = daily.idx;
    if (rec.idx !== idx) {
      var run = won ? (rec.idx === idx - 1 && rec.won ? (rec.run || 0) + 1 : 1) : 0;
      rec = { idx: idx, won: won, run: run, best: Math.max(rec.best || 0, run) };
      try { localStorage.setItem(DAILY_KEY, JSON.stringify(rec)); } catch (e) { /* ignore */ }
    }
    $("ch-controls").hidden = true;
    $("dy-head").textContent = won ? "Solved" : "Missed";
    $("dy-line").textContent = rec.run > 1 ? rec.run + " days in a row." : won ? "A new puzzle comes at midnight." : "Tomorrow's puzzle comes at midnight.";
    $("dy-result").hidden = false;
    window.PLShareText = function () { return "Chess Puzzles daily #" + (idx + 1) + ": " + (won ? "solved" : "missed") + (rec.run > 1 ? ", " + rec.run + " days in a row" : "") + ".\n\nhttps://purplelink.llc/games/chess-puzzles/?mode=daily"; };
    if (window.PLFX) window.PLFX.play(won ? "win" : "lose");
    G.track("game_end", "chess-daily:" + (won ? "win" : "loss"));
  }
  function startDaily() {
    $("rate-hud").hidden = true;
    fetch("/games/data/chess-daily.json").then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (d) {
      var day = G.dayIndex(new Date(), d.start), idx = ((day % d.p.length) + d.p.length) % d.p.length;
      daily = { idx: idx };
      var rec = dailyRec();
      begin(d.p[idx], "daily", null);
      $("ch-number").textContent = "Daily puzzle " + (idx + 1) + ", rated " + d.p[idx].r;
      if (rec.idx === idx) { st.practice = true; say("You " + (rec.won ? "solved" : "tried") + " today's puzzle already. Playing it again does not count."); }
    }).catch(fail);
  }

  // ---- Streak: unrated, puzzles get a little harder with each solve, one miss ends the run, one skip allowed. ----
  var streak = { n: 0, level: 800, skip: true, seen: [] };
  function streakBest() { try { return Number(localStorage.getItem("pl-chess-streak-best")) || 0; } catch (e) { return 0; } }
  function streakHud() { $("sk-n").textContent = String(streak.n); $("sk-best").textContent = String(Math.max(streakBest(), streak.n)); $("sk-skip").disabled = !streak.skip || st.done; }
  function streakNext() {
    var target = streak.level + Math.round((Math.random() - 0.5) * 100);
    poolNear(target, streak.seen).then(function (x) {
      var raw = x.list[Math.floor(Math.random() * x.list.length)];
      streak.seen.push(raw.i);
      begin(raw, pickBucket(raw.r), null); streakHud();
    }).catch(fail);
  }
  function streakSolved() {
    streak.n += 1; streak.level = 800 + 50 * streak.n;
    if (window.PLFX) { window.PLFX.play("good"); window.PLFX.kick($("sk-n"), "fx-pop", 300); }
    streakHud();
    window.setTimeout(streakNext, 600);
  }
  function streakOver() {
    var best = streakBest(), isBest = streak.n > best;
    if (isBest) { try { localStorage.setItem("pl-chess-streak-best", String(streak.n)); } catch (e) { /* ignore */ } }
    $("ch-controls").hidden = true; say("");
    $("ru-head").textContent = "The streak ends";
    $("ru-score").textContent = String(streak.n);
    $("ru-best").textContent = isBest && streak.n ? "A new personal best." : "Your best is " + Math.max(best, streak.n) + ".";
    $("ru-again").href = "/games/chess-puzzles/?mode=streak";
    $("rush-result").hidden = false;
    window.PLShareText = function () { return "Chess Puzzles Streak: " + streak.n + " in a row" + (isBest && streak.n ? " (a new best)" : "") + ".\n\nhttps://purplelink.llc/games/chess-puzzles/?mode=streak"; };
    if (window.PLFX) window.PLFX.play(streak.n >= 10 ? "big" : streak.n ? "win" : "lose");
    G.track("game_end", "chess-streak:" + streak.n);
    streakHud();
  }
  function startStreak() {
    $("rate-hud").hidden = true; $("streak-hud").hidden = false;
    $("sk-skip").addEventListener("click", function () {
      if (!streak.skip || st.done) return;
      streak.skip = false; st.done = true; say("Skipped. That was your one skip for this run.");
      streakNext();
    });
    streakHud(); streakNext();
  }

  // The theme list and the difficulty setting, on the rated and theme pages.
  function wireThemes() {
    var list = $("ch-theme-list"), diff = $("ch-diff");
    if (diff) {
      var d; try { d = localStorage.getItem("pl-chess-diff"); } catch (e) { d = null; }
      diff.value = DIFF[d] !== undefined ? d : "normal";
      diff.addEventListener("change", function () { try { localStorage.setItem("pl-chess-diff", diff.value); } catch (e) { /* ignore */ } say("The next puzzle will be " + (diff.value === "normal" ? "near your rating." : diff.value + " than your rating.")); });
    }
    if (!list) return;
    fetch("/games/data/chess-themes/index.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      d.themes.forEach(function (t) {
        var li = document.createElement("li"), a = document.createElement("a");
        a.href = "/games/chess-puzzles/?theme=" + t[0]; a.className = "ch-theme";
        if (t[0] === THEME) a.setAttribute("aria-current", "page");
        a.textContent = THEME_LABEL[t[0]] || t[0];
        li.appendChild(a); list.appendChild(li);
      });
    });
  }

  function start() {
    var tab = { rush: "mode-rush", daily: "mode-daily", streak: "mode-streak" }[MODE] || "mode-rated";
    if ($(tab)) $(tab).setAttribute("aria-current", "page");
    if (RATED) wireThemes();
    if (THEME) { $("ch-theme-name").textContent = "Theme: " + (THEME_LABEL[THEME] || THEME) + ". "; $("ch-themes").open = false; }
    if (RUSH) { startRush(); return; }
    if (MODE === "daily") { startDaily(); return; }
    if (MODE === "streak") { startStreak(); return; }
    R.load("chess").then(function (info) {
      st.rec = info.rec; st.signedIn = info.signedIn; st.isPublic = !!info.public;
      $("cr-rating").textContent = String(info.rec.r); $("cr-tier-top").textContent = R.tierFor(info.rec.r);
      $("cr-streak-top").textContent = String(info.rec.streak);
      var saved = R.current("chess");
      if (saved && saved.id) {
        return loadBucket(saved.bucket).then(function (d) {
          var raw = d.p.filter(function (p) { return p.i === saved.id; })[0];
          if (raw) return begin(raw, saved.bucket, saved);
          R.current("chess", null); return fresh(info.rec.r);
        }, function () { R.current("chess", null); return fresh(info.rec.r); });
      }
      return fresh(info.rec.r);
    });
  }

  // Aim a little around the player's rating (moved by the difficulty setting), away from puzzles seen recently.
  function fresh(rating) {
    var target = rating + diffOffset() + Math.round((Math.random() - 0.5) * 240), seen = R.recentIds("chess");
    return poolNear(target, seen).then(function (x) {
      var raw = x.list[Math.floor(Math.random() * x.list.length)];
      begin(raw, THEME ? "t:" + THEME : pickBucket(raw.r), null);   // the bucket follows from the rating, so a reload finds it
    }).catch(fail);
  }
  function fail() { $("ch-loading").textContent = "The puzzles could not be loaded. Check your connection and reload the page."; }

  Promise.all([import("/assets/vendor/chessjs/chess-1.4.0.js")]).then(function (res) { Chess = res[0].Chess; return G.ready.then(start); }, fail);
})();
