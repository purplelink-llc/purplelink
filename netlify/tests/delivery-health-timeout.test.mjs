// The delivery monitor's Stripe calls carry a timeout, so a hung Stripe ends as the logged 502 stripe_unreachable
// instead of holding the function until it is killed (the monitor would then report nothing at all).
//
// Run with: node --test netlify/tests/delivery-health-timeout.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";

const env = { STATS_TOKEN: "stats-token-for-tests-0123456789", STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler } = await import("../functions/delivery-health.mjs");
const call = () => handler(new Request("https://purplelink.llc/.netlify/functions/delivery-health", { headers: { "x-stats-token": env.STATS_TOKEN } }));

test("every Stripe call carries a timeout signal", async () => {
  const signals = [];
  globalThis.fetch = async (_u, init = {}) => { signals.push(init.signal); return Response.json({ data: [], has_more: false }); };
  assert.equal((await call()).status, 200);
  assert.ok(signals.length >= 3);
  for (const s of signals) assert.ok(s instanceof AbortSignal);
});

test("a Stripe call that hangs until aborted ends as 502 stripe_unreachable", { timeout: 30000 }, async () => {
  globalThis.fetch = (_u, init = {}) => new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(init.signal.reason)));
  const orig = console.error; console.error = () => {};
  let r;
  try { r = await call(); } finally { console.error = orig; }
  assert.equal(r.status, 502);
  assert.equal((await r.json()).error, "stripe_unreachable");
});
