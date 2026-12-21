// stats.mjs: byDayET, the day rows by US Eastern date. Each UTC day's events are split by their own time and the
// pieces of neighbouring days added; uniques are the union of visitor ids. byDay is unchanged. The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-et-days.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: () => ({
    list: async ({ prefix }) => ({ blobs: [...store.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })) }),
    get: async (k) => store.get(k) ?? null,
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok" })[k] } };
const { default: handler, etDate } = await import("../functions/stats.mjs");

const day = (back) => new Date(Date.now() - back * 86400000).toISOString().slice(0, 10);
const TODAY = day(0), Y1 = day(1), Y2 = day(2);
const at = (d, hhmm) => Date.parse(`${d}T${hhmm}:00Z`);
let n = 0;
const ev = (folder, ts, vid, type = "pageview") =>
  store.set(`ev/${folder}/${String(++n).padStart(6, "0")}`, { type, path: "/moderntex/", meta: "", host: "purplelink.llc", vid, ts });
const call = async () => (await handler(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=3"))).json();
// the ET date of the evening before a UTC date (03:00 UTC is 22:00 or 23:00 the day before in New York)
const etOf = (d, hhmm) => etDate(at(d, hhmm));

beforeEach(() => { store.clear(); n = 0; });

test("etDate follows New York time, daylight saving included", () => {
  assert.equal(etDate(Date.UTC(2026, 6, 1, 3, 30)), "2026-06-30");    // EDT, 23:30 on June 30
  assert.equal(etDate(Date.UTC(2026, 6, 1, 4, 30)), "2026-07-01");    // 00:30 on July 1
  assert.equal(etDate(Date.UTC(2026, 11, 1, 4, 30)), "2026-11-30");   // EST, 23:30 on November 30
  assert.equal(etDate(Date.UTC(2026, 11, 1, 5, 30)), "2026-12-01");
});

test("an ET day gathers its events from both UTC days; uniques are a union; byDay is unchanged", async () => {
  ev(Y1, at(Y1, "03:00"), "a");       // ET: the evening before Y1
  ev(Y1, at(Y1, "15:00"), "a");       // ET Y1
  ev(Y1, at(Y1, "16:00"), "b");       // ET Y1
  ev(TODAY, at(TODAY, "02:00"), "b"); // ET Y1, filed under today's UTC date
  ev(TODAY, at(TODAY, "15:00"), "c"); // ET today
  const out = await call();
  assert.equal(out.byDay[Y1].pageviews, 3);
  assert.equal(out.byDay[TODAY].pageviews, 2);
  assert.equal(etOf(TODAY, "02:00"), Y1);
  assert.equal(out.byDayET[Y1].pageviews, 3);
  assert.equal(out.byDayET[Y1].uniques, 2);                           // a and b, b counted once
  assert.equal(out.byDayET[TODAY].pageviews, 1);
  assert.equal(out.byDayET[etOf(Y1, "03:00")].pageviews, 1);          // Y2 in ET: UTC Y2 and Y1 were both read
  assert.equal(out.byDayETNoTime, undefined);
});

test("ET dates older than the oldest UTC day read are left out, events without a time are counted apart", async () => {
  ev(Y2, at(Y2, "03:00"), "a");       // ET: the day before Y2, only partly read
  store.set(`ev/${Y2}/zz`, { type: "pageview", path: "/", host: "purplelink.llc", vid: "z" });
  const out = await call();
  assert.equal(out.byDayET[etOf(Y2, "03:00")], undefined);
  assert.equal(out.byDay[Y2].pageviews, 2);
  assert.equal(out.byDayETNoTime, 1);
});
