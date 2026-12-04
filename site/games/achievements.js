/* Achievements for the daily games. Unlocks are stored with the rest of the saved progress
   (and follow a signed-in player between devices). Load after core.js. */
(function () {
  "use strict";
  var G = window.PLGames;
  if (!G) return;
  var EPOCH = "2026-10-04", EPOCH_DOW = 0;   // puzzle day 0 is a Sunday

  function stats(all, g) { return (all[g] && all[g].stats) || {}; }
  function wins(all, g) { return stats(all, g).wins || []; }
  // PLAYED counts toward streak and total achievements; it keeps the games retired on 2026-11-12 (and Lockerlink, which moved to Circled Hoops on 2026-12-04) so earned
  // history still counts. RUN is today's daily lineup.
  var PLAYED = ["linkle", "quadlink", "crossword", "peaklink", "lockerlink", "daily-five", "daily-photo", "daily-chess", "sudoku"];
  var RUN = ["linkle", "quadlink", "crossword", "peaklink"];
  // New crosswords stopped with the 2026-11-14 puzzle; after that day the daily set is the other three games.
  var CW_LAST = G.dayIndex(new Date("2026-11-14T12:00:00"), EPOCH);
  function runFor(idx) { return idx > CW_LAST ? RUN.filter(function (g) { return g !== "crossword"; }) : RUN; }
  function best(all) { return PLAYED.reduce(function (n, g) { return Math.max(n, stats(all, g).max || 0); }, 0); }
  function played(all) { return PLAYED.reduce(function (n, g) { return n + (stats(all, g).played || 0); }, 0); }
  function dowOf(idx) { return (EPOCH_DOW + idx) % 7; }

  var DEFS = [
    { id: "first-link", name: "First link", desc: "Win your first Linkle.", test: function (a) { return stats(a, "linkle").won >= 1; } },
    { id: "sharp", name: "Sharp", desc: "Solve Linkle in two guesses or fewer.", test: function (a, c) { return c.game === "linkle" && c.won && c.tries <= 2; } },
    { id: "hard-mode", name: "No shortcuts", desc: "Win a Sunday Linkle in hard mode.", test: function (a, c) { return c.game === "linkle" && c.won && c.weekday === 0; } },
    { id: "every-twist", name: "Every twist", desc: "Win Linkle on all seven weekday twists.", test: function (a) {
      var seen = {}; wins(a, "linkle").forEach(function (d) { seen[dowOf(d)] = 1; }); return Object.keys(seen).length >= 7; } },
    { id: "full-week", name: "Full week", desc: "Solve Linkle on all seven days of a Monday-to-Sunday week.", test: function (a, c) {
      return G.weekProgress(wins(a, "linkle"), c.idx !== undefined ? c.idx : 0, EPOCH_DOW).fullWeeks >= 1; } },
    { id: "scribe", name: "Scribe", desc: "Win 15 Linkle puzzles.", test: function (a) { return stats(a, "linkle").won >= 15; } },
    { id: "sage", name: "Sage", desc: "Win 100 Linkle puzzles.", test: function (a) { return stats(a, "linkle").won >= 100; } },
    { id: "quad-first", name: "Four at once", desc: "Win your first Quadlink.", test: function (a) { return stats(a, "quadlink").won >= 1; } },
    { id: "quad-fast", name: "Quick quad", desc: "Solve Quadlink in seven guesses or fewer.", test: function (a, c) { return c.game === "quadlink" && c.won && c.tries <= 7; } },
    { id: "five-perfect", retired: true, name: "Perfect five", desc: "Answer all five Daily Five questions correctly.", test: function (a, c) { return c.game === "daily-five" && c.score === 5; } },
    { id: "five-habit", retired: true, name: "Quiz habit", desc: "Finish Daily Five on ten different days.", test: function (a) { return stats(a, "daily-five").played >= 10; } },
    { id: "photo-perfect", retired: true, name: "Globetrotter", desc: "Place all five photographs in Daily Photo correctly.", test: function (a, c) { return c.game === "daily-photo" && c.score === 5; } },
    { id: "photo-habit", retired: true, name: "Armchair traveller", desc: "Finish Daily Photo on ten different days.", test: function (a) { return stats(a, "daily-photo").played >= 10; } },
    { id: "chess-first", retired: true, name: "First checkmate", desc: "Solve your first Daily Chess puzzle.", test: function (a) { return stats(a, "daily-chess").won >= 1; } },
    { id: "chess-clean", retired: true, name: "Clean tactic", desc: "Solve a chess puzzle with no wrong moves and no hints.", test: function (a, c) { return c.game === "daily-chess" && c.won && c.clean; } },
    { id: "chess-hard", retired: true, name: "Grandmaster eyes", desc: "Solve a chess puzzle rated 1900 or higher.", test: function (a, c) { return c.game === "daily-chess" && c.won && c.rating >= 1900; } },
    { id: "sudoku-first", retired: true, name: "Digits in place", desc: "Solve your first daily Sudoku.", test: function (a) { return stats(a, "sudoku").won >= 1; } },
    { id: "sudoku-hard", retired: true, name: "No pencil needed", desc: "Solve a Hard or Expert Sudoku with no help.", test: function (a, c) { return c.game === "sudoku" && c.clean && (c.level === "Hard" || c.level === "Expert"); } },
    { id: "sudoku-clean-5", retired: true, name: "Sharp eyes", desc: "Solve five Sudokus with no help.", test: function (a) { return ((a.sudoku && a.sudoku.clean) || 0) >= 5; } },
    // The crossword achievements are retired with the freeze: a replay of the last puzzle does not count, so they
    // can only be earned through 2026-11-14 and show only to players who earned them.
    { id: "cw-first", retired: true, name: "First crossword", desc: "Solve your first daily crossword.", test: function (a) { return stats(a, "crossword").won >= 1; } },
    { id: "cw-monday", retired: true, name: "Quick Monday", desc: "Solve a Monday crossword with no help in under four minutes.", test: function (a, c) { return c.game === "crossword" && c.clean && c.weekdayName === "Monday" && c.seconds < 240; } },
    { id: "cw-sunday", retired: true, name: "Sunday finisher", desc: "Solve a Sunday crossword with no help.", test: function (a, c) { return c.game === "crossword" && c.clean && c.weekdayName === "Sunday"; } },
    { id: "cw-clean-5", retired: true, name: "Unaided", desc: "Solve five crosswords with no help.", test: function (a) { return ((a.crossword && a.crossword.clean) || 0) >= 5; } },
    { id: "rush-10", name: "Rush ten", desc: "Solve ten puzzles in one Rush run.", test: function (a, c) { return c.game === "chess-puzzles" && c.rush >= 10; } },
    { id: "rush-20", name: "Rush twenty", desc: "Solve twenty puzzles in one Rush run.", test: function (a, c) { return c.game === "chess-puzzles" && c.rush >= 20; } },
    { id: "rated-first", name: "Rated", desc: "Finish your first rated chess puzzle.", test: function (a, c) { return c.game === "chess-puzzles" && c.n >= 1; } },
    { id: "rated-1200", name: "Club tactics", desc: "Reach a chess puzzle rating of 1200.", test: function (a, c) { return c.game === "chess-puzzles" && c.rating >= 1200; } },
    { id: "rated-1500", name: "Strong tactics", desc: "Reach a chess puzzle rating of 1500.", test: function (a, c) { return c.game === "chess-puzzles" && c.rating >= 1500; } },
    { id: "rated-1800", name: "Expert tactics", desc: "Reach a chess puzzle rating of 1800.", test: function (a, c) { return c.game === "chess-puzzles" && c.rating >= 1800; } },
    { id: "rated-run-10", name: "Ten in a row", desc: "Solve ten rated chess puzzles in a row.", test: function (a, c) { return c.game === "chess-puzzles" && c.streak >= 10; } },
    { id: "rated-hard-hit", name: "Giant killer", desc: "Solve a chess puzzle rated 400 or more above you.", test: function (a, c) { return c.game === "chess-puzzles" && c.won && c.puzzleRating - c.rating >= 300; } },
    { id: "su-rated-first", retired: true, name: "Rated grid", desc: "Finish your first rated Sudoku.", test: function (a, c) { return c.game === "sudoku-unlimited" && c.n >= 1; } },
    { id: "su-rated-1500", retired: true, name: "Sharp grid", desc: "Reach a Sudoku rating of 1500.", test: function (a, c) { return c.game === "sudoku-unlimited" && c.rating >= 1500; } },
    { id: "su-rated-expert", retired: true, name: "Expert grid", desc: "Solve an Expert Sudoku in Sudoku Unlimited with no help.", test: function (a, c) { return c.game === "sudoku-unlimited" && c.clean && c.level === "Expert"; } },
    { id: "su-run-10", retired: true, name: "Ten grids", desc: "Solve ten rated Sudokus in a row.", test: function (a, c) { return c.game === "sudoku-unlimited" && c.streak >= 10; } },
    { id: "streak-3", name: "On a roll", desc: "Keep a three-day streak in any game.", test: function (a) { return best(a) >= 3; } },
    { id: "streak-7", name: "Week streak", desc: "Keep a seven-day streak in any game.", test: function (a) { return best(a) >= 7; } },
    { id: "streak-30", name: "Month streak", desc: "Keep a thirty-day streak in any game.", test: function (a) { return best(a) >= 30; } },
    { id: "full-set", name: "Full set", desc: "Finish Linkle, Quadlink and Peaklink on the same day.", test: function (a, c) {
      return ["linkle", "quadlink", "peaklink"].every(function (g) { var t = a[g] && a[g].today; return t && t.done && t.idx === c.idx; }); } },
    { id: "daily-set", name: "Daily set", desc: "Finish every daily puzzle on the same day.", test: function (a, c) {
      return runFor(c.idx).every(function (g) { var t = a[g] && a[g].today; return t && t.done && t.idx === c.idx; }); } },
    { id: "close-call", name: "Close call", desc: "Let the weekly streak saver rescue a streak.", test: function (a) {
      return PLAYED.some(function (g) { return (stats(a, g).freezes || []).length > 0; }); } },
    { id: "level-5", name: "Level 5", desc: "Reach level 5.", test: function (a) { return G.xpOf(a).level >= 5; } },
    { id: "top-tenth", name: "Top tenth", desc: "Finish ahead of 90% of the day's players (at least 20 played).", test: function (a, c) { return c.pct >= 90 && c.total >= 20; } },
    { id: "regular", name: "Regular", desc: "Finish 30 daily puzzles.", test: function (a) { return played(a) >= 30; } },
    { id: "centurion", name: "Centurion", desc: "Finish 100 daily puzzles.", test: function (a) { return played(a) >= 100; } },
    { id: "tank-first", retired: true, name: "First shot", desc: "Win your first Tanklink round.", test: function (a) { return stats(a, "tanklink").won >= 1; } },
    { id: "tank-clean", retired: true, name: "Untouched", desc: "Win Tanklink without taking a hit.", test: function (a, c) { return c.game === "tanklink" && c.won && c.clean; } },
    { id: "stargazer", retired: true, name: "Stargazer", desc: "Read your sign on seven different days.", test: function (a) { return ((a["daily-stars"] && a["daily-stars"].viewed) || []).length >= 7; } }
  ];

  function toast(list) {
    var box = document.getElementById("pl-toast");
    if (!box) {
      box = document.createElement("div");
      box.id = "pl-toast";
      box.className = "pl-toast";
      box.setAttribute("role", "status");
      box.setAttribute("aria-live", "polite");
      document.body.appendChild(box);
    }
    list.forEach(function (d) {
      var item = document.createElement("div");
      item.className = "pl-toast-item";
      var b = document.createElement("strong");
      b.textContent = "Achievement unlocked: " + d.name;
      var s = document.createElement("span");
      s.textContent = d.desc;
      item.appendChild(b); item.appendChild(s);
      box.appendChild(item);
      window.setTimeout(function () { if (item.parentNode) item.parentNode.removeChild(item); }, 7000);
    });
  }

  // ctx: { game, idx, won, tries, score, clean, seconds, weekday, weekdayName, pct, total }. Safe to call twice for one game
  // (once at the end, once when the percentile arrives); an achievement only unlocks once.
  function check(ctx) {
    var all = G.all(), have = (all.ach && typeof all.ach === "object") ? all.ach : {}, fresh = [];
    DEFS.forEach(function (d) {
      if (have[d.id] !== undefined) return;
      var ok = false;
      try { ok = !!d.test(all, ctx || {}); } catch (e) { ok = false; }
      if (ok) { have[d.id] = ctx && ctx.idx !== undefined ? ctx.idx : 0; fresh.push(d); }
    });
    if (fresh.length) { G.setGame("ach", have); toast(fresh); if (window.PLFX) window.setTimeout(function () { window.PLFX.play("ach"); }, 350); }
    if (window.PLGoals && ctx && ctx.game) window.setTimeout(function () { window.PLGoals.afterResult(ctx); }, 0);   // after the game has saved its own result
    return fresh;
  }

  window.PLAch = { defs: DEFS, check: check, unlocked: function () { return G.getGame("ach"); } };
})();
