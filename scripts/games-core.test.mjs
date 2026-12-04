import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import vm from "node:vm";

// core.js is a browser script (UMD); load it in a sandbox so the repo's module settings do not matter.
const mod = { exports: {} };
vm.runInThisContext("(function (module, Buffer) {" + readFileSync("site/games/core.js", "utf8") + "\n})")(mod, Buffer);
const G = mod.exports;

test("score: plain cases", () => {
  assert.deepEqual(G.score("crane", "crane"), ["c", "c", "c", "c", "c"]);
  assert.deepEqual(G.score("xxxxx", "crane"), ["a", "a", "a", "a", "a"]);
  assert.deepEqual(G.score("nacre", "crane"), ["p", "p", "p", "p", "c"]);
});

test("score: a repeated guess letter is present only as often as the answer has it", () => {
  assert.deepEqual(G.score("geese", "creak"), ["a", "a", "c", "a", "a"]);
  assert.deepEqual(G.score("llama", "hello"), ["p", "p", "a", "a", "a"]);
  assert.deepEqual(G.score("speed", "abide"), ["a", "a", "p", "a", "p"]);
  assert.deepEqual(G.score("eerie", "there"), ["p", "a", "p", "a", "c"]);
  assert.deepEqual(G.score("sleep", "geese"), ["p", "a", "c", "p", "a"]);
});

test("dayIndex counts calendar days and ignores daylight saving", () => {
  assert.equal(G.dayIndex(new Date(2026, 9, 5), "2026-10-05"), 0);
  assert.equal(G.dayIndex(new Date(2026, 9, 6, 23, 59), "2026-10-05"), 1);
  assert.equal(G.dayIndex(new Date(2026, 10, 2, 0, 5), "2026-10-05"), 28); // clocks go back Nov 1 2026
  assert.equal(G.dayIndex(new Date(2027, 0, 1), "2026-10-05"), 88);
  assert.equal(G.dayIndex(new Date(2026, 9, 4), "2026-10-05"), -1);
});

test("pick wraps in both directions", () => {
  assert.equal(G.pick(["a", "b", "c"], 4), "b");
  assert.equal(G.pick(["a", "b", "c"], -1), "c");
});

test("decode round-trips the generator's encoding", () => {
  const enc = (w) => Buffer.from(w.split("").reverse().join("")).toString("base64");
  assert.equal(G.decode(enc("point")), "point");
});

test("decodeText handles accents and symbols", () => {
  const enc = (s) => Buffer.from(s, "utf8").toString("base64");
  assert.equal(G.decodeText(enc("Erwin Schrödinger")), "Erwin Schrödinger");
  assert.equal(G.decodeText(enc("9π")), "9π");
});

test("mergeKeys keeps the best state per letter", () => {
  const k = {};
  G.mergeKeys(k, "crane", ["a", "p", "a", "a", "c"]);
  G.mergeKeys(k, "react", ["c", "a", "a", "a", "a"]);
  assert.equal(k.r, "c"); // present first, then correct
  assert.equal(k.e, "c"); // stays correct after an absent mark
  assert.equal(k.c, "a");
  assert.equal(k.t, "a");
});

test("shareRow uses plain shapes, no emoji", () => {
  const row = G.shareRow(["c", "p", "a"]);
  assert.equal(row, "■▣□");
  assert.ok(!/\p{Extended_Pictographic}/u.test(row));
});

test("recordResult: streaks, losses and distribution", () => {
  let s = G.recordResult(null, 10, true, 4);
  assert.equal(s.streak, 1);
  s = G.recordResult(s, 11, true, 3);
  assert.equal(s.streak, 2);
  assert.equal(s.max, 2);
  s = G.recordResult(s, 14, true, 5);   // missed two days: no saver, streak restarts
  assert.equal(s.streak, 1);
  s = G.recordResult(s, 15, false, 6);
  assert.equal(s.streak, 0);
  assert.equal(s.played, 4);
  assert.equal(s.won, 3);
  assert.deepEqual(JSON.parse(JSON.stringify(s.dist)), { 3: 1, 4: 1, 5: 1 });
});

test("streak saver forgives one missed day a week", () => {
  let s = G.recordResult(null, 10, true, 4);
  s = G.recordResult(s, 11, true, 3);
  s = G.recordResult(s, 13, true, 3);   // day 12 missed: the saver covers it
  assert.equal(s.streak, 4);
  assert.deepEqual(JSON.parse(JSON.stringify(s.freezes)), [12]);
  assert.match(G.saverNote(s, 13), /streak saver/);
  s = G.recordResult(s, 15, true, 3);   // day 14 missed within a week of the last saver: streak restarts
  assert.equal(s.streak, 1);
  s = G.recordResult(s, 16, true, 3);
  s = G.recordResult(s, 18, true, 3);   // day 17 missed; the last saver was day 12, only six days earlier, so none is left
  assert.equal(s.streak, 1);
});

test("xpOf and levels", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(G.xpOf({}))), { xp: 0, level: 1, into: 0, need: 60, title: "Newcomer" });
  const all = { linkle: { stats: { played: 10, won: 8, max: 5 } }, ach: { a: 1, b: 2 } };
  const r = G.xpOf(all);   // 100 + 40 + 15 + 50 = 205
  assert.equal(r.xp, 205);
  assert.equal(r.level, 3);   // level 3 starts at 180
  assert.equal(r.into, 25);
});

test("daily run bonuses count toward XP and survive pruning", () => {
  const goals = { d: { 3: { t: 2, q: 0b0101 }, 4: { t: 3, q: 0b1111 } }, w: { 0: 1 }, banked: 10 };
  // day 3: 40 + 2*15, day 4: 100 + 4*15, week 50, banked 10
  assert.equal(G.goalXp({ goals }), 40 + 30 + 100 + 60 + 50 + 10);
  assert.equal(G.goalXp({}), 0);
  assert.equal(G.xpOf({ goals }).xp, G.goalXp({ goals }));
  assert.equal(G.titleFor(1), "Newcomer");
  assert.equal(G.titleFor(99), "Sage");
});

test("rankFor climbs the ladder", () => {
  assert.deepEqual(G.rankFor(0), { name: "Newcomer", next: "Reader", toNext: 5 });
  assert.equal(G.rankFor(5).name, "Reader");
  assert.equal(G.rankFor(29).name, "Scribe");
  assert.deepEqual(G.rankFor(150), { name: "Sage", next: null, toNext: 0 });
});

test("weekProgress follows Monday to Sunday weeks", () => {
  // epoch is a Sunday (dow 0): day 0 Sun, day 1 Mon ... day 7 Sun, day 8 Mon
  const wins = [1, 2, 3, 4, 5, 6, 7, 9, 10];
  let p = G.weekProgress(wins, 10, 0); // Wednesday of the second week (days 8..14)
  assert.deepEqual(p.days, [false, true, true, false, false, false, false]);
  assert.equal(p.today, 2);
  assert.equal(p.fullWeeks, 1);
  p = G.weekProgress(wins, 3, 0); // Wednesday of the first week (days 1..7)
  assert.equal(p.count, 7);
  assert.equal(G.weekNo(0, 0), 0);
  assert.equal(G.weekNo(1, 0), 1);
  assert.equal(G.weekNo(7, 0), 1);
  assert.equal(G.weekNo(8, 0), 2);
});

test("recordResult keeps the list of won days", () => {
  let s = G.recordResult(null, 5, true, 3);
  s = G.recordResult(s, 6, false, 6);
  s = G.recordResult(s, 7, true, 2);
  assert.deepEqual(JSON.parse(JSON.stringify(s.wins)), [5, 7]);
});

test("hardModeError enforces known letters", () => {
  const hist = [{ guess: "crane", score: G.score("crane", "trace") }]; // c a e present, r correct? trace: t r a c e
  assert.equal(G.hardModeError("trace", hist), null);
  assert.match(G.hardModeError("stout", hist), /second letter must be R|must contain/);
  // a present letter must be reused
  const h2 = [{ guess: "slate", score: G.score("slate", "tower") }]; // t, e present
  assert.match(G.hardModeError("brick", h2), /must contain/);
  assert.equal(G.hardModeError("tower", h2), null);
});

test("generated data: deterministic, stable prefix, valid words", () => {
  const out = (args) => execFileSync("python3", ["scripts/gen_games.py", ...args], { encoding: "utf8" });
  assert.match(out(["--check"]), /up to date/);
  const valid = new Set(readFileSync("site/games/data/valid5.txt", "utf8").split("\n").filter(Boolean));
  const linkle = JSON.parse(readFileSync("site/games/data/linkle.json", "utf8"));
  const quad = JSON.parse(readFileSync("site/games/data/quadlink.json", "utf8"));
  assert.equal(linkle.answers.length, 730);
  for (const a of linkle.answers) assert.ok(valid.has(G.decode(a)), G.decode(a));
  for (const day of quad.days) {
    const w = day.map(G.decode);
    assert.equal(new Set(w).size, 4);
    for (const x of w) assert.ok(valid.has(x), x);
  }
});

test("crossword grids and clues are structurally sound", () => {
  const out = execFileSync("python3", ["scripts/check_crossword.py"], { encoding: "utf8" });
  assert.match(out, /0 problem/);
});

test("achievements unlock once, from saved progress and the finishing context", () => {
  const store = {};
  const ctx = {
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } },
    document: { getElementById: () => null, createElement: () => ({ setAttribute() {}, appendChild() {}, style: {} }), body: { appendChild() {} } },
    window: {}, Buffer, setTimeout: () => 0,
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(readFileSync("site/games/core.js", "utf8").replace("})(typeof self", "})(typeof self"), ctx);
  const core = vm.runInContext("typeof PLGames !== 'undefined' ? PLGames : null", ctx);
  assert.ok(core, "core.js loaded as a browser script");
  vm.runInContext(readFileSync("site/games/achievements.js", "utf8"), ctx);
  const G = ctx.PLGames, A = ctx.PLAch;
  // a Linkle win in two guesses on a Sunday
  G.setGame("linkle", { stats: G.recordResult(null, 0, true, 2) });
  let fresh = A.check({ game: "linkle", idx: 0, won: true, tries: 2, weekday: 0 });
  const ids = (list) => JSON.parse(JSON.stringify(list.map((d) => d.id).sort()));
  assert.deepEqual(ids(fresh), ["first-link", "hard-mode", "sharp"]);
  assert.deepEqual(ids(A.check({ game: "linkle", idx: 0, won: true, tries: 2, weekday: 0 })), []);   // nothing twice
  assert.equal(Object.keys(JSON.parse(store["pl-games-v1"]).ach).length, 3);
  // a clean Monday crossword in under four minutes
  G.setGame("crossword", { stats: G.recordResult(null, 1, true, 1), clean: 1 });
  fresh = A.check({ game: "crossword", idx: 1, won: true, clean: true, seconds: 200, weekdayName: "Monday" });
  assert.ok(fresh.some((d) => d.id === "cw-monday") && fresh.some((d) => d.id === "cw-first"));
  // percentile achievements need a real crowd
  assert.deepEqual(ids(A.check({ game: "linkle", idx: 1, pct: 95, total: 5 })), []);
  assert.deepEqual(ids(A.check({ game: "linkle", idx: 1, pct: 95, total: 40 })), ["top-tenth"]);
});

test("offerText adds the browser-only reminder on the first recorded game", () => {
  const first = G.recordResult(null, 10, true, 4);
  assert.match(G.offerText(first), /Save your score and streak/);
  assert.match(G.offerText(first), /this browser only/);
  const second = G.recordResult(first, 11, true, 3);
  assert.doesNotMatch(G.offerText(second), /this browser only/);
});

test("the browser's day-by-day history code matches the server's", async () => {
  const L = await import("../netlify/lib/games-logic.mjs");
  let seed = 12345;
  const rnd = (n) => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed % n; };
  for (let trial = 0; trial < 60; trial++) {
    let a = null, b = null;
    for (let i = 0; i < 40; i++) {
      const idx = rnd(900), score = [0, 1, 2, 3, 5, 9, 20, 99, 400, 1500][rnd(10)];
      a = G.histSet(a, idx, score); b = L.histSet(b, idx, score);
      assert.deepEqual(a, b);
    }
    if (a) for (let d = a.s - 2; d < a.s + 20; d++) assert.equal(G.histGet(a, d), L.histGet(b, d));
  }
  assert.equal(G.histSet(null, -1, 3), null);
  assert.equal(G.histSet(null, 3.5, 3), null);
  assert.deepEqual(G.histSet({ s: 5, c: "03" }, 5, 7), { s: 5, c: "03" });   // an existing day is never overwritten
});

test("a browser that has signed in, or asked for a link, is never offered the sign-in prompt again", () => {
  const store = {};
  globalThis.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } };
  assert.equal(G.offerQuiet(), false);                  // a new visitor is offered it
  G.markKnown(true);
  assert.equal(G.offerQuiet(), true);                   // known: left alone, with no expiry
  store["pl-games-offer-v1"] = String(Date.now() - 400 * 86400000);
  assert.equal(G.offerQuiet(), true);
  G.markKnown(false);                                   // signing out on purpose
  assert.equal(G.offerQuiet(), false);
  store["pl-games-offer-v1"] = String(Date.now() - 86400000);
  assert.equal(G.offerQuiet(), true);                   // "Not now" still silences it for a week
  delete globalThis.localStorage;
});

// The crossword froze on 2026-11-12 and its last new puzzle is 2026-11-14. Load the hub's progress layer as if it were
// a given day: through the 14th the crossword is in the daily run; from the 15th the run, quests, tiers and the
// achievements that need "every game today" use the other four games.
function gamesOn(ymd) {
  const store = {};
  const RealDate = Date;
  class FixedDate extends RealDate { constructor(...a) { if (a.length) super(...a); else super(ymd + "T09:00:00"); } static now() { return new RealDate(ymd + "T09:00:00").getTime(); } }
  const ctx = {
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } },
    document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], createElement: () => ({ setAttribute() {}, appendChild() {}, style: {} }), body: { appendChild() {} }, addEventListener() {}, dispatchEvent() {} },
    CustomEvent: class {}, Buffer, setTimeout: () => 0, Date: FixedDate,
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  for (const f of ["core.js", "achievements.js", "goals.js"]) vm.runInContext(readFileSync("site/games/" + f, "utf8"), ctx);
  return ctx;
}

test("the crossword leaves the daily run after its last puzzle (2026-11-14)", () => {
  const before = gamesOn("2026-11-14"), after = gamesOn("2026-11-15");
  const ids = (c) => JSON.parse(JSON.stringify(c.PLGoals.summary().games.map((g) => g.id)));
  assert.deepEqual(ids(before), ["linkle", "quadlink", "crossword", "peaklink"]);
  assert.deepEqual(ids(after), ["linkle", "quadlink", "peaklink"]);
  assert.equal(before.PLGoals.TIERS.at(-1).n, 4);
  assert.equal(after.PLGoals.TIERS.at(-1).n, 3);
  const P = after.PLGoals, idx = P.todayIdx();
  for (let d = idx; d < idx + 60; d++) {
    assert.notEqual(P.spotFor(d), "crossword");
    assert.ok(!P.questsFor(d).includes("long"));
  }
  assert.notEqual(P.summary().next.id, "crossword");
  assert.equal(P.QUESTS.five.text, "Finish all three games");
  // before the cutoff the quest pool and its order are what they were, so recorded quest bits keep their meaning
  assert.ok(Array.from({ length: 30 }, (_, k) => before.PLGoals.questsFor(k)).flat().includes("long"));
});

// Lockerlink moved to Circled Hoops (2026-12-04): the run is three games, so Steady (three puzzles) would land on the
// same puzzle as the Full run, and "any three" would be the same quest as "all three".
test("a three-game run has two milestones and no duplicate quest", () => {
  const c = gamesOn("2026-12-06"), P = c.PLGoals, G = c.PLGames, idx = P.todayIdx();
  const tiers = JSON.parse(JSON.stringify(P.TIERS));
  assert.deepEqual(tiers.map((t) => [t.name, t.n, t.t]), [["Warm-up", 2, 1], ["Full run", 3, 3]]);
  assert.equal(tiers.reduce((a, t) => a + t.xp, 0), G.TIER_XP[3]);   // the same 100 XP as a four-game run
  for (let d = P.LL_GONE; d < P.LL_GONE + 60; d++) assert.ok(!P.questsFor(d).includes("three"));
  // days before the cutoff keep their pool, so recorded quest bits keep their meaning
  assert.deepEqual(JSON.parse(JSON.stringify(Array.from({ length: 40 }, (_, k) => P.questsFor(P.LL_GONE - 40 + k)))), JSON.parse(JSON.stringify(Array.from({ length: 40 }, (_, k) => gamesOn("2026-11-20").PLGoals.questsFor(P.LL_GONE - 40 + k)))));
  assert.equal(P.summary().toNextTier.name, "Warm-up");
  G.setGame("linkle", { today: { idx, done: true } }); G.setGame("quadlink", { today: { idx, done: true } });
  P.refresh();
  assert.deepEqual(JSON.parse(JSON.stringify(P.summary().toNextTier)), { name: "Full run", need: 1, xp: 80 });
  G.setGame("peaklink", { today: { idx, done: true } });
  P.refresh();
  assert.equal(P.summary().tier, 3);
  assert.equal(P.summary().toNextTier, null);
});

test("after the crossword stops, the daily set and full set can be finished without it", () => {
  const c = gamesOn("2026-11-15"), G = c.PLGames, A = c.PLAch, idx = c.PLGoals.todayIdx();
  for (const g of ["linkle", "quadlink", "peaklink"]) G.setGame(g, { today: { idx, done: true } });
  const got = JSON.parse(JSON.stringify(A.check({ game: "peaklink", idx }).map((d) => d.id)));
  assert.ok(got.includes("daily-set") && got.includes("full-set"));
  // on or before the 14th the daily set still needs the crossword
  const b = gamesOn("2026-11-14"), bi = b.PLGoals.todayIdx();
  for (const g of ["linkle", "quadlink", "peaklink"]) b.PLGames.setGame(g, { today: { idx: bi, done: true } });
  assert.ok(!b.PLAch.check({ game: "peaklink", idx: bi }).some((d) => d.id === "daily-set"));
});
