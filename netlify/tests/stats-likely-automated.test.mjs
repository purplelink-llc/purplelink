// stats.mjs: likelyAutomated and likelyAutomatedPageviews, the crowd of quiet one-page visits from one country that a
// reader can take out of uniques and pageviews. Every total stays as it was. The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-likely-automated.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ list: async () => ({ blobs: [] }), get: async () => null }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => "tok" } };
const { dayPartial, likelyAutomatedVids, AUTOMATED_MIN } = await import("../functions/stats.mjs");

const DAY = "2026-12-22";
const T0 = Date.parse(`${DAY}T00:30:00Z`);
let n = 0;
const view = (vid, cc, extra = {}) => ({ type: "pageview", path: "/guides/x/", host: "purplelink.llc", refHost: "", utm: "", meta: "", ft: "direct", vid, cc, ts: T0 + (++n) * 60000, ...extra });
const crowd = (cc, size, extra) => Array.from({ length: size }, (_, i) => view(`${cc}${i}`, cc, extra));

test("a crowd of quiet one-page visits from one country is counted apart, and every total stays", () => {
  const recs = [...crowd("SG", 20), { ...view("SG0", "SG"), type: "promo_view" }, view("us1", "US")];
  const p = dayPartial(DAY, recs, null);
  assert.equal(p.row.uniques, 21);
  assert.equal(p.row.pageviews, 21);
  assert.equal(p.row.likelyAutomated, 20);
  assert.equal(p.row.likelyAutomatedPageviews, 20);
  assert.equal(p.totals.likelyAutomated, 20);
  assert.deepEqual(p.likelyAutomatedByCountry, { SG: 20 });
});

test("below the minimum, or below the share of a country's visitors, nobody is labelled", () => {
  assert.equal(likelyAutomatedVids(crowd("SG", AUTOMATED_MIN - 1)).size, 0);
  const readers = Array.from({ length: 20 }, (_, i) => view(`r${i}`, "US", { ft: "www.google.com", refHost: "www.google.com" }));
  assert.equal(likelyAutomatedVids([...crowd("US", 20), ...readers]).size, 0);
});

test("a visitor who came from somewhere, did something or read a second page is never labelled", () => {
  const recs = [...crowd("SG", 30),
    view("ref", "SG", { refHost: "www.google.com" }), view("utm", "SG", { utm: "email" }), view("ft", "SG", { ft: "chatgpt.com" }),
    view("two", "SG"), view("two", "SG", { path: "/moderntex/" }),
    view("act", "SG"), { ...view("act", "SG"), type: "tool_use" },
    view("ext", "SG", { path: "/scholar-utility-belt/start/" })];
  const out = likelyAutomatedVids(recs);
  assert.equal(out.size, 30);
  for (const v of ["ref", "utm", "ft", "two", "act", "ext"]) assert.ok(!out.has(v), v);
});

test("other sites, app counts, the probe and visitors already excluded are left out; no country means no label", () => {
  assert.equal(likelyAutomatedVids(crowd("SG", 20, { host: "rubblefront.com" })).size, 0);
  assert.equal(likelyAutomatedVids(crowd("SG", 20, { host: "app" })).size, 0);
  assert.equal(likelyAutomatedVids(crowd("SG", 20, { synthetic: true })).size, 0);
  assert.equal(likelyAutomatedVids(crowd("", 20)).size, 0);
  assert.equal(likelyAutomatedVids(crowd("SG", 20), new Set(["SG0", "SG1", "SG2", "SG3", "SG4", "SG5"])).size, 0);
});

test("the Eastern pieces of a day use the whole day's crowd and add up to it", () => {
  const recs = crowd("SG", 20).map((r, i) => ({ ...r, ts: Date.parse(`${DAY}T${i < 10 ? "02" : "12"}:00:00Z`) + i }));
  const p = dayPartial(DAY, recs, null);
  assert.deepEqual(Object.values(p.et).map((e) => e.row.likelyAutomated), [10, 10]);
});

test("a ?host= report does not carry the count", () => {
  const p = dayPartial(DAY, crowd("SG", 20, { host: "rubblefront.com" }), "rubblefront.com");
  assert.ok(!("likelyAutomated" in p.row) && !("likelyAutomated" in p.totals));
});
