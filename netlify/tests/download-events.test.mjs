// Race-free download counts (netlify/lib/download-counts.mjs): one key per served file, so parallel downloads are never
// lost; HEAD, crawlers and range continuations are not counted; one person-marker per address and day; closed days are
// compacted into dlsum/ and readers use it; the legacy counter is compared directionally; each write failure is logged.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/download-events.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let failPrefix = null;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => {
      if (failPrefix && k.startsWith(failPrefix)) throw new Error("blobs 503");
      // Models the real race: a counter read before another writer's set is overwritten, not added to.
      stores.set(`${name}/${k}`, v);
    },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => "" } };
const lib = await import("../lib/download-counts.mjs");

const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15";
const req = (headers = {}, method = "GET", ip = "198.51.100.1") =>
  new Request("https://purplelink.llc/.netlify/functions/x-download?trial=1", { method, headers: { "user-agent": MAC, "x-nf-client-connection-ip": ip, ...headers } });
const today = () => new Date().toISOString().slice(0, 10);
const keys = (prefix) => [...stores.keys()].filter((k) => k.startsWith(`x-stats/${prefix}`));
let errors; const orig = console.error;
beforeEach(() => { stores.clear(); failPrefix = null; errors = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });

test("parallel downloads each get their own key, so none is lost", async () => {
  await Promise.all(Array.from({ length: 12 }, (_, i) => lib.countServed("x-stats", req({}, "GET", `198.51.100.${i}`), "public", "X-1.0.0.dmg", "x")));
  assert.equal(keys(`dl/x-stats/${today()}/public/X-1.0.0.dmg/`).length, 12);
  assert.equal(keys(`dlp/x-stats/${today()}/`).length, 12);
  const t = await lib.tallyDay((await import("@netlify/blobs")).getStore("x-stats"), "x-stats", today());
  assert.deepEqual([t.public, t.buyer, t.people], [12, 0, 12]);
});

test("HEAD, crawlers and range continuations are not counted; a range from byte 0 is", async () => {
  await lib.countServed("x-stats", req({}, "HEAD"), "public", "X.dmg");
  await lib.countServed("x-stats", req({ "user-agent": "Googlebot/2.1" }), "public", "X.dmg");
  await lib.countServed("x-stats", req({ range: "bytes=1048576-" }), "public", "X.dmg");
  assert.equal(keys("dl/").length, 0);
  await lib.countServed("x-stats", req({ range: "bytes=0-" }), "public", "X.dmg");
  assert.equal(keys("dl/").length, 1);
});

test("the same address counts as one person a day", async () => {
  for (let i = 0; i < 3; i++) await lib.countServed("x-stats", req(), "public", "X.dmg");
  assert.equal(keys("dl/").length, 3);
  assert.equal(keys("dlp/").length, 1);
});

test("a failing event key is logged apart from the legacy counter, and the legacy counter still runs", async () => {
  failPrefix = "dl/";
  await lib.countServed("x-stats", req(), "buyer", "X.dmg", "x");
  assert.ok(errors.some((e) => /buyer download event key failed/.test(e)), errors.join("\n"));
  assert.equal(stores.get("x-stats/buyer:X.dmg"), "1");
  failPrefix = "buyer:";
  stores.clear(); errors.length = 0;
  await lib.countServed("x-stats", req(), "buyer", "X.dmg", "x");
  assert.ok(errors.some((e) => /legacy counter failed/.test(e)), errors.join("\n"));
  assert.equal(keys("dl/").length, 1);
});

test("closed days are compacted once and readers use the summary; today is not", async () => {
  const now = Date.parse("2027-01-05T12:00:00Z");
  const day = (n) => new Date(now - n * 86400000).toISOString().slice(0, 10);
  for (const [n, count] of [[0, 2], [1, 1], [3, 4]]) {
    for (let i = 0; i < count; i++) stores.set(`x-stats/dl/x-stats/${day(n)}/public/X.dmg/${i}-aaaaaaaa`, "1");
  }
  stores.set(`x-stats/day:${day(3)}:public`, "5");   // legacy lost one download (5 vs 4 would be the wrong direction; see below)
  const out = await lib.readStats("x-stats", { now });
  assert.ok(stores.has(`x-stats/dlsum/x-stats/${day(3)}`), "day 3 compacted");
  assert.ok(!stores.has(`x-stats/dlsum/x-stats/${day(0)}`), "today not compacted");
  assert.ok(!stores.has(`x-stats/dlsum/x-stats/${day(1)}`), "yesterday waits a day of grace");
  assert.equal(out.byDayV2[day(3)].public, 4);
  assert.equal(out.byDayV2[day(3)].compacted, true);
  assert.equal(out.byDayV2[day(0)].public, 2);
  // the legacy count (5) is above the per-event count (4): flagged and logged
  assert.equal(out.dualWrite[day(3)].ok, false);
  assert.ok(errors.some((e) => /legacy download count is above/.test(e)));
  // a second read does not rewrite the summary
  const before = stores.get(`x-stats/dlsum/x-stats/${day(3)}`);
  await lib.readStats("x-stats", { now });
  assert.equal(stores.get(`x-stats/dlsum/x-stats/${day(3)}`), before);
});

test("readStats keeps the legacy fields exactly", async () => {
  await lib.countServed("x-stats", req(), "public", "X-1.dmg");
  const out = await lib.readStats("x-stats");
  assert.deepEqual(Object.keys(out).slice(0, 4), ["downloads", "public", "buyer", "byDay"]);
  assert.equal(out.public["X-1.dmg"], 1);
  assert.equal(out.byDay[today()].public, 1);
  assert.equal(out.byDayV2[today()].public, 1);
});

test("people: no address counts nobody; a proxy chain counts its first hop once; the downloads still count", async () => {
  const from = (h) => { const r = req(); r.headers.delete("x-nf-client-connection-ip"); r.headers.delete("x-forwarded-for"); for (const [k, v] of Object.entries(h)) r.headers.set(k, v); return r; };
  for (const h of [{}, { "x-forwarded-for": "198.51.100.9, 10.0.0.1" }, { "x-forwarded-for": "198.51.100.9,10.0.0.2" }]) await lib.countServed("x-stats", from(h), "public", "X.dmg");
  const out = await lib.readStats("x-stats");
  const today = new Date().toISOString().slice(0, 10);
  assert.deepEqual(out.byDay[today], { public: 3, buyer: 0, people: 1 });
  assert.equal(out.byDayV2[today].people, 1);
});

test("a closed day whose event keys all failed is reported, and one from before event keys is not", async () => {
  const now = Date.UTC(2027, 0, 5, 12);
  stores.set("x-stats/day:2027-01-03:public", "5");
  stores.set("x-stats/day:2026-12-20:public", "5");
  stores.set("x-stats/day:2026-12-21:public", "10");   // the day event keys began: only some downloads have one
  for (let i = 0; i < 4; i++) stores.set(`x-stats/dl/x-stats/2026-12-21/public/X.dmg/${i}-a`, "1");
  const out = await lib.readStats("x-stats", { now });
  assert.equal(out.dualWrite["2027-01-03"]?.ok, false);
  assert.equal(out.byDayV2["2027-01-03"], undefined);
  assert.equal(out.dualWrite["2026-12-20"], undefined);
  assert.equal(out.dualWrite["2026-12-21"], undefined);
  assert.equal(out.byDayV2["2026-12-21"].public, 4);
  assert.equal(errors.filter((e) => /legacy download count is above/.test(e)).length, 1);
});

test("a damaged day summary is counted again from the keys and not called compacted", async () => {
  const now = Date.UTC(2027, 0, 5, 12);
  const s = (o) => JSON.stringify({ day: "2027-01-02", public: 5, buyer: 0, people: 2, files: { public: { "X.dmg": 5 }, buyer: {} }, ...o });
  for (const bad of ["{}", "not json", "null", s({ public: -1 }), s({ files: undefined }), s({ public: 0, people: 0 }), s({ day: "2027-01-01" }),
    s({ files: { public: { "X.dmg": 2.5, "Y.dmg": 2.5 }, buyer: {} } }), s({ people: "2" }), s({ public: { toString: 1, valueOf: 1 } }), s({ buyer: null }), "[]", "5",
    s({ public: 0, people: 7, files: { public: {}, buyer: {} } }), s({ public: 0, people: 0, files: { public: {}, buyer: {} } })]) {
    stores.clear();
    stores.set("x-stats/dl/x-stats/2027-01-02/public/X.dmg/1-a", "1");
    stores.set("x-stats/dlsum/x-stats/2027-01-02", bad);
    const d = (await lib.readStats("x-stats", { now })).byDayV2["2027-01-02"];
    assert.equal(d?.public, 1, bad);
    assert.equal(d.compacted, undefined, bad);
  }
});
