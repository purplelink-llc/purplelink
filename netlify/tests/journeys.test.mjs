// Journeys (netlify/lib/journeys.mjs): one browser's pages in order, from event records that already exist. A browser
// without consent has no journey, a purchase needs a checkout click first, and the report carries no codes or times.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/journeys.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { journeyReport } from "../lib/journeys.mjs";

const stores = new Map();
const blobsModule = {
  getStore: (o) => { const name = typeof o === "string" ? o : o.name; return {
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, v); },
    delete: async (k) => { stores.delete(`${name}/${k}`); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }; },
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };
const stats = (await import("../functions/stats.mjs")).default;
beforeEach(() => stores.clear());

const T = Date.UTC(2026, 11, 20, 15);
const MIN = 60000;
const kindOf = (p) => (p === "/" ? "home" : p.startsWith("/guides/") ? "guide" : "product");
const productOf = (p) => (p.startsWith("/moderntex/") ? "moderntex" : "");
const report = (recs) => journeyReport(recs, { kindOf, productOf });
const view = (cid, path, min, cs = "implied") => ({ type: "pageview", path, ts: T + min * MIN, cid, cs });
const ev = (cid, type, path, min, cs = "implied") => ({ type, path, ts: T + min * MIN, cid, cs });

test("one consenting browser's day is put in order, in two visits, ending in a purchase", () => {
  const one = (c) => [
    view(c, "/moderntex/", 5), view(c, "/guides/a/", 0),                    // stored out of order
    view(c, "/guides/a/", 6), view(c, "/moderntex/", 8), ev(c, "mtx_trial_download", "/moderntex/", 9),
    view(c, "/moderntex/", 200), ev(c, "checkout_click", "/moderntex/", 201), view(c, "/moderntex/success/", 205),
  ];
  const r = report([...one("aaa"), ...one("bbb")]);
  assert.equal(r.totals.browsers, 2);
  assert.equal(r.totals.sessions, 4);
  assert.equal(r.totals.trial, 2);
  assert.equal(r.totals.checkout, 2);
  assert.equal(r.totals.purchase, 2);
  assert.equal(r.checkout.sameSession, 2);
  assert.deepEqual(r.moves.find((m) => m.from === "/guides/a/" && m.to === "/moderntex/"), { from: "/guides/a/", to: "/moderntex/", n: 4 });
  assert.ok(r.totals.turnedBack >= 2);
  const text = JSON.stringify(r);
  assert.ok(!/aaa|bbb/.test(text) && !text.includes(String(T).slice(0, 7)), "no codes and no times");
});

test("a browser that declined, or has no code, has no journey; it only lowers the coverage", () => {
  const r = report([view("aaa", "/", 0), view(undefined, "/", 0, "none"), view("ccc", "/", 1, "declined"), view("ddd", "/", 1, "gpc")]);
  assert.deepEqual(r.coverage, { pageviews: 4, withCode: 1 });
  assert.equal(r.totals.browsers, 1);
});

test("a thank-you page opened without a checkout click is not a purchase", () => {
  const r = report([view("aaa", "/moderntex/success/", 0), ev("bbb", "checkout_click", "/moderntex/", 0)]);
  assert.equal(r.totals.purchase, 0);
  assert.equal(r.checkout.browsers, 1);
  assert.equal(r.checkout.notSeen, 1);
});

test("a move made once is in the totals but not listed", () => {
  const r = report([view("aaa", "/", 0), view("aaa", "/guides/rare/", 1)]);
  assert.equal(r.totals.sessions, 1);
  assert.deepEqual([r.moves, r.paths], [[], []]);
  assert.ok(!JSON.stringify(r).includes("rare"));
});

test("stats ?section=journeys needs the token, checks its dates and leaves out synthetic and owner-free noise", async () => {
  const day = "2026-12-20";
  const put = (r, i) => stores.set(`analytics/ev/${day}/${r.ts}-${String(i).padStart(8, "0")}`, { host: "purplelink.llc", ...r });
  [view("aaa", "/", 0), view("aaa", "/moderntex/", 1), view("bbb", "/", 2), view("bbb", "/moderntex/", 3)].forEach(put);
  const get = (q, h = { authorization: "Bearer tok" }) => stats(new Request(`https://purplelink.llc/.netlify/functions/stats?section=journeys&${q}`, { headers: h }));
  assert.equal((await get("days=1", {})).status, 401);
  assert.equal((await get("days=2&through=nope")).status, 400);
  const res = await get(`days=1&through=${day}`);
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.totals.browsers, 2);
  assert.deepEqual(body.moves, [{ from: "/", to: "/moderntex/", n: 2 }]);
  assert.ok(![...stores.keys()].some((k) => k.startsWith("stats-cache/")), "journeys are never cached: they hold data under the 180-day rule");
});
