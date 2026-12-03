/* Stockfish 19 (lite, single-threaded WASM, GPL-3) in a Web Worker, self-hosted under /assets/vendor/stockfish/.
   One engine per page. Requests queue: a new search stops the running one first, so the UI never waits on a
   stale analysis. The engine is loaded on first use only; the puzzles page never loads it. */
(function () {
  "use strict";
  var PATH = "/assets/vendor/stockfish/stockfish-19-lite-single.js";

  // Strength levels. Stockfish's own limiter (UCI_Elo) starts at 1320 and is calibrated against engines on the CCRL
  // list at a one-minute time control, so its numbers are a rough human guide. Below 1320 the bot picks among
  // the engine's top moves with deliberate slips, which is not calibrated, so those levels carry no number.
  var LEVELS = [
    { id: 1, name: "Beginner", elo: null, note: "Makes beginner mistakes. Not calibrated.", weak: { pool: 6, slip: 0.45, depth: 4 } },
    { id: 2, name: "Casual", elo: null, note: "Misses some tactics. Not calibrated.", weak: { pool: 4, slip: 0.22, depth: 6 } },
    { id: 3, name: "Club", elo: 1400, note: "About 1400.", ms: 400 },
    { id: 4, name: "Strong club", elo: 1700, note: "About 1700.", ms: 500 },
    { id: 5, name: "Expert", elo: 2000, note: "About 2000.", ms: 600 },
    { id: 6, name: "Master", elo: 2300, note: "About 2300.", ms: 800 },
    { id: 7, name: "Grandmaster", elo: 2600, note: "About 2600.", ms: 1000 },
    { id: 8, name: "Full strength", elo: null, note: "Stockfish at full strength, far above any human.", ms: 1500 }
  ];

  var worker = null, ready = null, queue = Promise.resolve(), current = null, listeners = [], gen = 0;

  function send(cmd) { worker.postMessage(cmd); }
  function boot() {
    if (ready) return ready;
    ready = new Promise(function (resolve, reject) {
      var fail = function (e) { window.clearTimeout(timer); if (worker) worker.terminate(); worker = null; ready = null; reject(e); };
      // a filter that blocks the .wasm, or a browser without WebAssembly, never answers: give up after 20 seconds
      var timer = window.setTimeout(function () { fail(new Error("engine timeout")); }, 20000);
      try { worker = new Worker(PATH); } catch (e) { fail(e); return; }
      worker.onerror = function (e) { fail(e); };
      worker.onmessage = function (e) {
        var line = typeof e.data === "string" ? e.data : "";
        if (line === "uciok") { send("setoption name Threads value 1"); send("setoption name Hash value 16"); send("isready"); return; }
        if (line === "readyok" && !worker.booted) { worker.booted = true; window.clearTimeout(timer); resolve(); return; }
        listeners.forEach(function (fn) { fn(line); });
      };
      send("uci");
    });
    return ready;
  }

  // info depth 14 seldepth 18 multipv 1 score cp 34 nodes ... pv e2e4 e7e5 ...
  function parseInfo(line) {
    if (line.indexOf("info ") !== 0 || line.indexOf(" pv ") < 0) return null;
    var t = line.split(" "), o = { multipv: 1 };
    for (var i = 1; i < t.length; i++) {
      if (t[i] === "depth") o.depth = +t[++i];
      else if (t[i] === "multipv") o.multipv = +t[++i];
      else if (t[i] === "score") { o.kind = t[++i]; o.value = +t[++i]; if (t[i + 1] === "lowerbound" || t[i + 1] === "upperbound") i++; }
      else if (t[i] === "pv") { o.pv = t.slice(i + 1); break; }
    }
    return o.pv ? o : null;
  }

  /* search(fen, opts, onInfo) -> Promise<{ best, lines }>
     opts: { depth, ms, multipv, elo (UCI_Elo or null), skill }. Scores are from the side to move's point of view. */
  function search(fen, opts, onInfo) {
    opts = opts || {};
    var mine = ++gen;
    var run = function () {
      return boot().then(function () {
        if (mine !== gen) return { best: null, lines: [], stopped: true };   // a newer search replaced this one
        return new Promise(function (resolve) {
          var lines = {}, job = { done: false };
          current = job;
          var fn = function (line) {
            if (job.done) return;
            var info = parseInfo(line);
            if (info) { lines[info.multipv] = info; if (onInfo) onInfo(info, lines); return; }
            if (line.indexOf("bestmove") === 0) {
              job.done = true;
              listeners.splice(listeners.indexOf(fn), 1);
              var list = Object.keys(lines).sort(function (a, b) { return a - b; }).map(function (k) { return lines[k]; });
              resolve({ best: line.split(" ")[1], lines: list, stopped: !!job.stopped });
            }
          };
          listeners.push(fn);
          send("setoption name MultiPV value " + (opts.multipv || 1));
          send("setoption name UCI_LimitStrength value " + (opts.elo ? "true" : "false"));
          if (opts.elo) send("setoption name UCI_Elo value " + opts.elo);
          send("setoption name Skill Level value " + (opts.skill === undefined ? 20 : opts.skill));
          send("position fen " + fen);
          send("go " + (opts.depth ? "depth " + opts.depth : "movetime " + (opts.ms || 500)) + (opts.infinite ? " infinite" : ""));
        });
      });
    };
    // stop whatever is running, then run this search after it reports bestmove
    stop();
    queue = queue.then(run, run);
    return queue;
  }
  function stop() { if (current && !current.done && worker) { current.stopped = true; send("stop"); } }

  // The bot's move for a level. Weak levels pick among the top lines and sometimes take a worse one on purpose.
  function botMove(fen, levelId) {
    var L = LEVELS.filter(function (l) { return l.id === levelId; })[0] || LEVELS[2];
    if (L.weak) {
      return search(fen, { depth: L.weak.depth, multipv: L.weak.pool }).then(function (r) {
        var lines = r.lines.filter(function (l) { return l.pv && l.pv[0]; });
        if (!lines.length) return r.best;
        var pick = 0;
        if (Math.random() < L.weak.slip) pick = 1 + Math.floor(Math.random() * Math.max(1, lines.length - 1));
        return lines[Math.min(pick, lines.length - 1)].pv[0];
      });
    }
    return search(fen, { ms: L.ms, elo: L.elo }).then(function (r) { return r.best; });
  }

  // White's winning chances in [-1, 1] from a score seen by the side to move (the formula lichess uses).
  function winChance(kind, value) {
    if (kind === "mate") return value > 0 ? 1 : -1;
    var cp = Math.max(-1000, Math.min(1000, value));
    return 2 / (1 + Math.exp(-0.00368208 * cp)) - 1;
  }

  window.PLEngine = { boot: boot, search: search, stop: stop, botMove: botMove, LEVELS: LEVELS, winChance: winChance, parseInfo: parseInfo };
})();
