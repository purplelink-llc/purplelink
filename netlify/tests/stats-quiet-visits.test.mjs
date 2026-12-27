// stats.mjs quietByDay: visitors with one page view, no source and no action, grouped by country, system and section.
// Every total stays as it was. The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-quiet-visits.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const DAY = new Date().toISOString().slice(0, 10);
const store = new Map();
const blobsModule = {
  getStore: () => ({
    list: async ({ prefix }) => ({ blobs: [...store.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })) }),
    get: async (k) => store.get(k) ?? null,
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok" })[k] } };
const { default: handler, dayPartial, quietVisits } = await import("../functions/stats.mjs");

let n = 0;
const view = (vid, extra = {}) => ({ type: "pageview", path: "/guides/x/", host: "purplelink.llc", refHost: "", utm: "", meta: "", ft: "direct", os: "windows", vid, cc: "SG", ts: Date.now() + (++n), ...extra });

test("quiet visitors are grouped, and what a page sends by itself does not count as an action", () => {
  const recs = [view("a"), { ...view("a"), type: "promo_view", os: undefined }, view("b"), { ...view("b"), type: "chat_shown" },
    view("c", { path: "/", cc: "US", os: "mac" }), view("d", { cc: "", os: undefined, path: "/tools/x/" })];
  assert.deepEqual(quietVisits(recs), { "SG|windows|guides": 2, "US|mac|home": 1, "??|none|tools": 1 });
});

test("a visitor who came from somewhere, did something or read a second page is not quiet", () => {
  const recs = [view("ref", { refHost: "www.google.com" }), view("utm", { utm: "email" }), view("fc", { fc: "x" }), view("ft", { ft: "chatgpt.com" }),
    view("two"), view("two", { path: "/moderntex/" }), view("act"), { ...view("act"), type: "tool_use" },
    view("ext", { path: "/scholar-utility-belt/start/" }), { ...view("noview"), type: "promo_view" }];
  assert.deepEqual(quietVisits(recs), {});
});

test("other sites, app counts, the probe and excluded visitors are left out", () => {
  const recs = [view("a", { host: "rubblefront.com" }), view("b", { host: "app" }), view("c", { synthetic: true }), view("d")];
  assert.deepEqual(quietVisits(recs, new Set(["d"])), {});
});

test("the report carries quietByDay, totals still include quiet visitors, and a ?host= report has none", async () => {
  store.set(`ev/${DAY}/1`, view("a"));
  store.set(`ev/${DAY}/2`, view("b"));
  const get = async (q) => (await handler(new Request(`https://purplelink.llc/.netlify/functions/stats?token=tok&days=1${q}`))).json();
  const out = await get("");
  assert.deepEqual(out.quietByDay, { [DAY]: { "SG|windows|guides": 2 } });
  assert.equal(out.totals.pageviews, 2);
  assert.equal(out.byDay[DAY].uniques, 2);
  assert.ok(!("quietByDay" in (await get("&host=rubblefront.com"))));
  assert.equal(dayPartial(DAY, [view("a", { host: "rubblefront.com" })], "rubblefront.com").quiet, undefined);
});
