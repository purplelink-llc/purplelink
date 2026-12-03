// stats.mjs per-day cache (2026-12-02). At ~13,000 events over 28 days the function took 14-16 s and returned 502 at the
// 30 s limit on two of three calls. Finished days (today - 2 and older) are now cached as per-day partials; today and
// yesterday are always read. Old and new output were compared byte for byte on a seeded 14,468-record store (see the PR).
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-day-cache.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const stores = new Map();
const io = { gets: 0, fail: new Set() };
const storeFor = (name) => {
  if (!stores.has(name)) stores.set(name, new Map());
  const m = stores.get(name);
  return {
    list: async ({ prefix }) => ({ blobs: [...m.keys()].filter((k) => k.startsWith(prefix)).sort().map((key) => ({ key })) }),
    get: async (k) => {
      if (name === "analytics") { io.gets++; if (io.fail.has(k)) throw new Error("injected"); }
      const v = m.get(k); return v === undefined ? null : JSON.parse(JSON.stringify(v));
    },
    setJSON: async (k, v) => { m.set(k, JSON.parse(JSON.stringify(v))); },
  };
};
const blobsModule = { getStore: (name) => storeFor(name) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };
const { default: handler, CACHE_MIN_AGE_DAYS, FINGERPRINT_PARTS } = await import("../functions/stats.mjs");

const day = (i) => new Date(Date.now() - i * 86400000).toISOString().slice(0, 10);
const put = (i, n, rec) => storeFor("analytics").setJSON(`ev/${day(i)}/${String(n).padStart(6, "0")}`,
  { type: "pageview", path: "/", host: "purplelink.llc", vid: `v${n}`, ts: 1000 + n, ...rec });
const call = async (q = "days=7") => {
  const r = await handler(new Request(`https://purplelink.llc/.netlify/functions/stats?token=tok&${q}`));
  const b = await r.json(); delete b.generatedAt; return b;
};

beforeEach(async () => {
  stores.clear(); io.gets = 0; io.fail.clear();
  let n = 0;
  for (let i = 0; i < 7; i++) for (let k = 0; k < 5; k++) await put(i, ++n, { path: k % 2 ? "/suite/" : "/guides/a/", ft: k ? "google.com" : "linkedin.com" });
});

test("only days that ended a full day ago are cached; warm output equals cold", async () => {
  assert.equal(CACHE_MIN_AGE_DAYS, 2);
  const cold = await call();
  const cached = [...stores.get("stats-cache").keys()].map((k) => k.split("/").pop()).sort();
  assert.deepEqual(cached, [day(6), day(5), day(4), day(3), day(2)]);
  io.gets = 0;
  const warm = await call();
  assert.deepEqual(warm, cold);
  assert.equal(io.gets, 10, "only today's and yesterday's 5 records each are read");
  assert.equal(warm.totals.pageviews, 35);
});

test("a late event on yesterday is counted (yesterday is never served from the cache)", async () => {
  await call();
  await put(1, 999, { path: "/late/" });
  const b = await call();
  assert.equal(b.totals.pageviews, 36);
  assert.equal(b.byDay[day(1)].pageviews, 6);
});

test("a day with a failed read is not cached, so the next call counts the record", async () => {
  io.fail.add(`ev/${day(4)}/${String(4 * 5 + 1).padStart(6, "0")}`);
  const first = await call();
  assert.equal(first.totals.pageviews, 34);
  assert.ok(![...stores.get("stats-cache").keys()].some((k) => k.endsWith(day(4))), "day 4 not cached");
  io.fail.clear();
  assert.equal((await call()).totals.pageviews, 35);
});

test("the ?host= view and the default view are cached apart", async () => {
  await put(3, 500, { host: "rubblefront.com", path: "rubblefront.com/" });
  const own = await call();
  const rf = await call("days=7&host=rubblefront.com");
  assert.equal(own.totals.pageviews, 35);
  assert.equal(rf.totals.pageviews, 1);
  assert.deepEqual(await call(), own);
  assert.deepEqual(await call("days=7&host=rubblefront.com"), rf);
});

test("every top-level function or constant dayPartial reaches is part of the cache fingerprint", () => {
  const src = readFileSync(new URL("../functions/stats.mjs", import.meta.url), "utf8");
  // Top-level declarations and their text, up to the next top-level declaration.
  const decl = /^(?:export )?(?:async )?(?:function\s+(\w+)|const\s+(\w+)\s*=)/gm;
  const marks = [...src.matchAll(decl)].map((m) => ({ name: m[1] || m[2], at: m.index, head: m[0].length }));
  // Each declaration's text after its own "const X =" / "function X", so one-line arrow functions keep their references.
  const text = Object.fromEntries(marks.map((m, i) => [m.name, src.slice(m.at + m.head, i + 1 < marks.length ? marks[i + 1].at : undefined)]));
  const names = Object.keys(text);
  const reached = new Set(["dayPartial"]);
  for (const n of reached) for (const other of names) if (!reached.has(other) && new RegExp(`\\b${other}\\b`).test(text[n])) reached.add(other);
  assert.ok(reached.has("journeysOf") && reached.has("PRODUCT_RE") && reached.has("toolName"), [...reached].join(", "));
  const parts = FINGERPRINT_PARTS.toString();
  const missing = [...reached].filter((n) => !new RegExp(`\\b${n}\\b`).test(parts));
  assert.deepEqual(missing, [], `add these to FINGERPRINT_PARTS: ${missing.join(", ")}`);
});
