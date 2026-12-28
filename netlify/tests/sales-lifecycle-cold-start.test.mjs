// The backend lifecycle read survives a Modal cold start: a timeout on the first try is retried once, and the
// timeout is longer than the 5 s that failed hourly from 2026-12-20 (a cold container answered in about 4.6 s).
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/sales-lifecycle-cold-start.test.mjs

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok-123", STRIPE_SECRET_KEY: "sk_test_x", BACKEND_WEBHOOK_SECRET: "b" })[k] } };
let lifecycleCalls, firstTimesOut, timeouts, errors;
const orig = console.error;
beforeEach(() => { lifecycleCalls = 0; timeouts = []; errors = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  if (u.startsWith("https://api.stripe.com/")) {
    return u.includes("balance") ? Response.json({ available: [], pending: [] }) : Response.json({ data: [], has_more: false });
  }
  lifecycleCalls++;
  if (init.signal) timeouts.push(init.signal);
  if (firstTimesOut && lifecycleCalls === 1) { const e = new Error("The operation was aborted due to timeout"); e.name = "TimeoutError"; throw e; }
  return Response.json({ trials: 3 });
};
const sales = (await import("../functions/sales.mjs")).default;
const call = async () => (await sales(new Request("https://purplelink.llc/.netlify/functions/sales?days=30", { headers: { "x-stats-token": "tok-123" } }))).json();

test("a cold-start timeout is retried once and lifecycle is filled", async () => {
  firstTimesOut = true;
  const b = await call();
  assert.deepEqual(b.lifecycle, { trials: 3 });
  assert.equal(lifecycleCalls, 2);
});

test("a warm answer takes one call", async () => {
  firstTimesOut = false;
  const b = await call();
  assert.deepEqual(b.lifecycle, { trials: 3 });
  assert.equal(lifecycleCalls, 1);
});
