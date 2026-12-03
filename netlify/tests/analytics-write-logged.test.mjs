// A failed analytics write (track events and tool counts, signal counters) still answers the visitor 204, but is
// logged: unlogged, a Blobs outage reads as a quiet day on the dashboard.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/analytics-write-logged.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

let writesFail = false;
const blobsModule = {
  getStore: (name) => ({
    get: async () => { if (writesFail && name !== "rate-limits") throw new Error("blobs 503"); return null; },
    set: async () => { if (writesFail && name !== "rate-limits") throw new Error("blobs 503"); },
    setJSON: async () => { if (writesFail) throw new Error("blobs 503"); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => "" } };

const { default: track } = await import("../functions/track.mjs");
const { default: signal } = await import("../functions/signal.mjs");

let errors;
const orig = console.error;
beforeEach(() => { writesFail = true; errors = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });

const req = (fn, body) => new Request(`https://purplelink.llc/.netlify/functions/${fn}`, {
  method: "POST",
  headers: { "user-agent": "Mozilla/5.0", "x-nf-client-connection-ip": "203.0.113.9", "content-type": "application/json" },
  body: JSON.stringify(body),
});

test("track: a failed event write still answers 204 and is logged", async () => {
  const r = await track(req("track", { t: "pageview", p: "/", h: "purplelink.llc" }), {});
  assert.equal(r.status, 204);
  assert.ok(errors.some((e) => /track: event write failed/.test(e)), errors.join("\n"));
});

test("signal: a failed counter write still answers 204 and is logged", async () => {
  const r = await signal(req("signal", { kind: "whynot", value: "price", td: 3 }));
  assert.equal(r.status, 204);
  assert.ok(errors.some((e) => /signal: counter write failed/.test(e)), errors.join("\n"));
});

test("a healthy write logs nothing", async () => {
  writesFail = false;
  assert.equal((await track(req("track", { t: "pageview", p: "/", h: "purplelink.llc" }), {})).status, 204);
  assert.equal((await signal(req("signal", { kind: "whynot", value: "price", td: 3 }))).status, 204);
  assert.deepEqual(errors, []);
});
