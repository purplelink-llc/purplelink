// App events with an id (schema version 2): 400 for a request that can never succeed, 503 + Retry-After when storage
// fails, 204 only after the write, the same id stored once under ev2/<app>/<day of at>/<id>, old builds (no id) keep their
// answers and are stored with legacy: true, and stats counts both by the day the event happened.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/track-app-events-v2.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let failWrites = false, n = 0;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { if (failWrites && name !== "rate-limits") throw new Error("blobs 503"); stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { if (failWrites) throw new Error("blobs 503"); stores.set(`${name}/${k}`, structuredClone(v)); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };
const { default: track } = await import("../functions/track.mjs");
const stats = (await import("../functions/stats.mjs")).default;

const post = (body, ip) => track(new Request("https://purplelink.llc/.netlify/functions/track", {
  method: "POST", headers: { "user-agent": "ModernPaper/1.3.0 CFNetwork/3826", "x-nf-client-connection-ip": ip || `198.51.100.${++n % 250}` }, body: JSON.stringify(body),
}));
const read = async () => (await stats(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=10"))).json();
const ev2 = () => [...stores.entries()].filter(([k]) => k.startsWith("analytics/ev2/"));
const ev1 = () => [...stores.entries()].filter(([k]) => k.startsWith("analytics/ev/"));
const ID = "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";
const ev = (o = {}) => ({ t: "app_first_launch", m: "modernpaper:1.3.0", h: "app", id: ID, at: Math.floor(Date.now() / 1000) - 120, ...o });
const TODAY = new Date().toISOString().slice(0, 10);
let errors; const orig = console.error;
beforeEach(() => { stores.clear(); failWrites = false; n = 0; errors = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });

test("a valid event is stored by app, event day and id, with sv 2, and answered 204", async () => {
  const r = await post(ev());
  assert.equal(r.status, 204);
  const [[key, rec]] = ev2();
  assert.equal(key, `analytics/ev2/modernpaper/${TODAY}/${ID}`);
  assert.equal(rec.sv, 2);
  assert.equal(rec.version, "1.3.0");
  assert.equal(rec.app, "modernpaper");
  assert.ok(rec.at && rec.ts);
  assert.equal(ev1().length, 0);
});

test("the same id sent again is stored once and keeps its first receipt time", async () => {
  await post(ev());
  const first = ev2()[0][1].ts;
  await new Promise((r) => setTimeout(r, 5));
  assert.equal((await post(ev())).status, 204);
  assert.equal(ev2().length, 1);
  assert.equal(ev2()[0][1].ts, first);
});

test("malformed new-build requests are 400, never 204", async () => {
  for (const bad of [ev({ id: "not-a-uuid" }), ev({ id: "3f2b8c1e-5a47-1d09-9b6e-0c1d2e3f4a5b" }), ev({ id: 7 }), ev({ at: "yesterday" }), ev({ at: -5 }),
    ev({ t: "app_secret" }), ev({ m: "other:1.0" }), ev({ m: "modernpaper:1.3.0 x@y.z" })]) {
    assert.equal((await post(bad)).status, 400, JSON.stringify(bad));
  }
  assert.equal(ev2().length, 0);
});

test("a storage failure is 503 with Retry-After, logged, and nothing is acknowledged", async () => {
  failWrites = true;
  const r = await post(ev());
  assert.equal(r.status, 503);
  assert.ok(r.headers.get("retry-after"));
  assert.ok(errors.some((e) => /app event \(v2\) write failed/.test(e)), errors.join("\n"));
  failWrites = false;
  assert.equal((await post(ev())).status, 204);   // the retry works and counts once
  assert.equal(ev2().length, 1);
});

test("old builds (no id): the old record plus legacy true, 204 for a payload they cannot fix, 503 for a storage failure", async () => {
  assert.equal((await post({ t: "app_first_launch", m: "modernpaper:1.3.0", h: "app" })).status, 204);
  assert.equal(ev1().length, 1);
  assert.equal(ev1()[0][1].legacy, true);
  assert.equal((await post({ t: "app_secret", m: "modernpaper:1.3.0" })).status, 204);
  failWrites = true;
  assert.equal((await post({ t: "app_first_launch", m: "modernpaper:1.3.0", h: "app" })).status, 503);
});

test("the per-IP cap answers 204 for both kinds, so a capped build does not retry", async () => {
  for (let i = 0; i < 500; i++) stores.set(`rate-limits/rl:track:${TODAY}:x${i}`, "1");   // unrelated keys, to be sure the cap is per address
  const ip = "203.0.113.77";
  const { createHash } = await import("node:crypto");
  stores.set(`rate-limits/rl:track:${TODAY}:${createHash("sha256").update(ip).digest("hex").slice(0, 16)}`, "500");
  assert.equal((await post(ev(), ip)).status, 204);
  assert.equal((await post({ t: "app_first_launch", m: "modernpaper:1.3.0" }, ip)).status, 204);
  assert.equal(ev2().length + ev1().length, 0);
});

test("an event time far in the past or future is replaced by the receipt time and marked", async () => {
  await post(ev({ at: 1000000000 }));
  await post(ev({ id: "4f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", at: Math.floor(Date.now() / 1000) + 10 * 86400 }));
  for (const [, rec] of ev2()) assert.equal(rec.atClamped, true);
});

test("stats counts both kinds per app and by the day the event happened, and reports the instrumented share", async () => {
  const yesterday = Math.floor(Date.now() / 1000) - 86400;
  await post(ev());                                                                       // today
  await post(ev({ id: "5f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", at: yesterday, t: "app_trial_end" })); // arrives today, happened yesterday
  await post(ev({ id: "6f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", m: "modernpaper:0.0.0" }));  // self-test: stored, not counted
  await post({ t: "app_first_launch", m: "modernpaper:1.2.0", h: "app" });                 // an old build
  const out = await read();
  assert.equal(out.appEvents["modernpaper:app_first_launch"], 2);
  assert.equal(out.appEvents["modernpaper:app_trial_end"], 1);
  const yDay = new Date(yesterday * 1000).toISOString().slice(0, 10);
  assert.equal(out.appEventsByDay[yDay]["modernpaper:app_trial_end"], 1);
  assert.equal(out.appEventTelemetry.instrumented, 2);
  assert.equal(out.appEventTelemetry.legacy, 1);
  assert.equal(out.appEventTelemetry.instrumentedShare, 0.667);
});

// Trial id (tid) and app_active_day (PR B).
test("a valid tid is kept on the record, lower case; a bad one is a 400", async () => {
  const TID = "7A2B8C1E-5A47-4D09-9B6E-0C1D2E3F4A5B";
  assert.equal((await post(ev({ tid: TID }))).status, 204);
  assert.equal(ev2()[0][1].tid, TID.toLowerCase());
  for (const bad of ["x", 5, "7a2b8c1e-5a47-1d09-9b6e-0c1d2e3f4a5b", "a".repeat(500)]) {
    assert.equal((await post(ev({ id: "8f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", tid: bad }))).status, 400, String(bad));
  }
  assert.equal(ev2().length, 1);
});

test("app_active_day is accepted, stored once per id, and counted per app and day", async () => {
  const tid = "9f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";
  await post(ev({ t: "app_active_day", id: "af2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", tid }));
  await post(ev({ t: "app_active_day", id: "af2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", tid }));
  const out = await read();
  assert.equal(out.appEvents["modernpaper:app_active_day"], 1);
});

test("the two compile counts are ModernTex's only, and are counted per app and day", async () => {
  const tid = "9f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";
  assert.equal((await post(ev({ t: "app_first_compile", m: "moderntex:3.6.0", id: "bf2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", tid }))).status, 204);
  assert.equal((await post(ev({ t: "app_sample_compile", m: "moderntex:3.6.0", id: "cf2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b", tid }))).status, 204);
  assert.equal((await post(ev({ t: "app_first_compile", m: "modernpaper:1.4.0", id: "df2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b" }))).status, 400);
  const out = await read();
  assert.equal(out.appEvents["moderntex:app_first_compile"], 1);
  assert.equal(out.appEvents["moderntex:app_sample_compile"], 1);
  assert.equal(out.appEvents["modernpaper:app_first_compile"], undefined);
});

test("a tid on an old build's request (no id) is ignored and never stored", async () => {
  await post({ t: "app_first_launch", m: "modernpaper:1.2.0", h: "app", tid: "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b" });
  assert.equal(ev1()[0][1].tid, undefined);
});

test("parseAt accepts the apps' ISO 8601 UTC time and still refuses free text", async () => {
  const { parseAt } = await import("../lib/app-events.mjs");
  assert.equal(parseAt("2026-12-22T14:03:09Z"), Date.parse("2026-12-22T14:03:09Z"));
  assert.equal(parseAt("2026-12-22T14:03:09.123Z"), Date.parse("2026-12-22T14:03:09.123Z"));
  for (const bad of ["yesterday", "2026-12-22", "2026-12-22T14:03:09+01:00", "2026-13-40T99:99:99Z", ""]) assert.equal(parseAt(bad), null, bad);
  assert.equal(parseAt(1766412189), 1766412189000);
});
