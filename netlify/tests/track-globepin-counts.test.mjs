// GlobePin's first-run counts: its own events are stored and counted under its slug, no other app may send them, and
// GlobePin may not send the Mac apps' trial events.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/track-globepin-counts.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";

const stores = new Map();
let n = 0;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, structuredClone(v)); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };
const { default: track } = await import("../functions/track.mjs");
const stats = (await import("../functions/stats.mjs")).default;
const { GLOBEPIN_EVENTS } = await import("../lib/app-events.mjs");

const NOON = Math.floor(Date.now() / 86400000) * 86400 + 43200;   // what the app sends: may be hours ahead
const post = (t, m = "globepin:1.6.0") => track(new Request("https://purplelink.llc/.netlify/functions/track", {
  method: "POST", headers: { "user-agent": "GlobePin", "x-nf-client-connection-ip": `198.51.100.${++n % 250}` },
  body: JSON.stringify({ t, m, h: "app", id: randomUUID(), at: NOON }),
}));
beforeEach(() => stores.clear());

test("every GlobePin event is stored once under its slug and shows up in the totals", async () => {
  for (const t of ["app_first_launch", ...GLOBEPIN_EVENTS]) assert.equal((await post(t)).status, 204, t);
  const recs = [...stores.entries()].filter(([k]) => k.startsWith("analytics/ev2/globepin/")).map(([, v]) => v);
  assert.equal(recs.length, GLOBEPIN_EVENTS.length + 1);
  assert.ok(recs.every((r) => !r.atClamped && r.tid === undefined && r.country === undefined && r.visitor === undefined));
  const s = await (await stats(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=3"))).json();
  assert.equal(s.appEvents["globepin:app_scan_done"], 1);
  assert.equal(s.appEvents["globepin:app_first_launch"], 1);
  assert.equal(s.totals.appFirstLaunches, 0, "ModernTex's own field is untouched");
});

test("no other app may send them, and GlobePin may not send trial events", async () => {
  assert.equal((await post("app_scan_done", "moderntex:3.6.0")).status, 400);
  for (const t of ["app_trial_end", "app_locked", "app_active_day", "app_nonsense"]) assert.equal((await post(t)).status, 400, t);
  assert.equal([...stores.keys()].filter((k) => k.startsWith("analytics/ev2/")).length, 0);
});
