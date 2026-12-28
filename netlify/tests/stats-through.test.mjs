// stats.mjs ?through=: the window ends on that UTC day instead of today, so the dashboard can ask for full days only
// (its 7-day figures end yesterday; the channel table used to end today, partial, 2026-12-09). The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-through.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: () => ({
    list: async ({ prefix }) => ({ blobs: [...store.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })) }),
    get: async (k) => store.get(k) ?? null,
    set: async () => {},
    setJSON: async () => {},
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STATS_TOKEN: "tok" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler } = await import("../functions/stats.mjs");

const DAY = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);
let n = 0;
const put = (day, rec) => store.set(`ev/${day}/${String(++n).padStart(6, "0")}`, { ts: Date.parse(day + "T12:00:00Z"), ...rec });
const pv = (day, refHost) => put(day, { type: "pageview", path: "/", host: "purplelink.llc", refHost, ft: refHost, utm: "", vid: "v" + n });
const call = async (query) => {
  const res = await handler(new Request(`https://purplelink.llc/.netlify/functions/stats?token=tok${query}`));
  return { status: res.status, body: await res.json() };
};
const channelPv = (body) => Object.values(body.funnelByChannel).reduce((a, v) => a + v.pageviews, 0);

beforeEach(() => { store.clear(); n = 0; });

test("without through the window still ends today and the response has no through field", async () => {
  pv(DAY(0), "google.com"); pv(DAY(1), "google.com"); pv(DAY(2), "google.com");
  const { status, body } = await call("&days=2");
  assert.equal(status, 200);
  assert.equal(body.through, undefined);
  assert.equal(channelPv(body), 2);                     // today and yesterday
  assert.deepEqual(Object.keys(body.byDay).sort(), [DAY(1), DAY(0)].sort());
});

test("through=yesterday drops today and reaches one day further back", async () => {
  pv(DAY(0), "google.com"); pv(DAY(1), "google.com"); pv(DAY(2), "bing.com"); pv(DAY(3), "bing.com");
  const { status, body } = await call(`&days=2&through=${DAY(1)}`);
  assert.equal(status, 200);
  assert.equal(body.through, DAY(1));
  assert.equal(channelPv(body), 2);                     // yesterday and the day before, not today
  assert.deepEqual(Object.keys(body.byDay).sort(), [DAY(2), DAY(1)].sort());
});

test("a malformed, future or too-old through is refused", async () => {
  for (const q of ["2026-13-40", "yesterday", DAY(-1), DAY(121)]) {
    const { status, body } = await call(`&days=7&through=${q}`);
    assert.equal(status, 400, q);
    assert.equal(body.error, "bad_through");
  }
});
