// The scheduled cleanup strips cid, tid and the download cookie id from raw records that are 180 days old (and the days
// before, to catch up), keeps the rest of each record and everything younger, and is idempotent.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/id-retention.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k, o) => { const v = stores.get(`${name}/${k}`); return v === undefined ? null : v; },
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, structuredClone(v)); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const { stripOldIds, RETENTION_DAYS } = await import("../functions/id-retention.mjs");

const NOW = Date.parse("2027-07-01T12:00:00Z");
const day = (back) => new Date(NOW - back * 86400000).toISOString().slice(0, 10);
beforeEach(() => stores.clear());

test("old records lose cid, tid and the download cookie id; their other fields stay; young ones are untouched", async () => {
  stores.set(`analytics/ev/${day(RETENTION_DAYS)}/a`, { type: "pageview", cid: "x", vid: "daily", cs: "granted" });
  stores.set(`analytics/ev/${day(RETENTION_DAYS - 1)}/young`, { type: "pageview", cid: "keep" });
  stores.set(`analytics/ev2/modernpaper/${day(RETENTION_DAYS + 3)}/id1`, { type: "app_first_launch", tid: "t", id: "i", sv: 2 });
  stores.set(`modernpaper-stats/dl/modernpaper-stats/${day(RETENTION_DAYS)}/public/X.dmg/1-aa`, JSON.stringify({ c: "cookie" }));
  stores.set(`modernpaper-stats/dl/modernpaper-stats/${day(RETENTION_DAYS)}/public/X.dmg/2-bb`, "1");
  const r = await stripOldIds(NOW);
  assert.equal(r.stripped, 3);
  assert.deepEqual(stores.get(`analytics/ev/${day(RETENTION_DAYS)}/a`), { type: "pageview", vid: "daily", cs: "granted" });
  assert.equal(stores.get(`analytics/ev/${day(RETENTION_DAYS - 1)}/young`).cid, "keep");
  assert.deepEqual(stores.get(`analytics/ev2/modernpaper/${day(RETENTION_DAYS + 3)}/id1`), { type: "app_first_launch", id: "i", sv: 2 });
  assert.equal(stores.get(`modernpaper-stats/dl/modernpaper-stats/${day(RETENTION_DAYS)}/public/X.dmg/1-aa`), "1");
  assert.equal((await stripOldIds(NOW)).stripped, 0, "a second run changes nothing");
});
