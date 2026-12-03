// The sales report still answers 200 when the balance or the backend lifecycle stats cannot be read (both stay null),
// but each failure is now logged, so a null is not read as "nothing there". Every Stripe call carries a timeout.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/sales-optional-reads-logged.test.mjs

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok-123", STRIPE_SECRET_KEY: "sk_test_x", BACKEND_WEBHOOK_SECRET: "b" })[k] } };

let mode, errors, stripeSignals;
const orig = console.error;
beforeEach(() => { errors = []; stripeSignals = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  if (u.startsWith("https://api.stripe.com/")) {
    stripeSignals.push(init.signal);
    if (u.includes("/balance?") || u.endsWith("/balance")) {
      return mode === "fail" ? new Response("err", { status: 500 }) : Response.json({ available: [{ amount: 5 }], pending: [] });
    }
    return Response.json({ data: [], has_more: false });
  }
  // backend lifecycle stats
  if (mode === "fail") return new Response("offline", { status: 503 });
  return Response.json({ trials: 1 });
};
const sales = (await import("../functions/sales.mjs")).default;
const call = async () => {
  const r = await sales(new Request("https://purplelink.llc/.netlify/functions/sales?days=30", { headers: { "x-stats-token": "tok-123" } }));
  assert.equal(r.status, 200);
  return r.json();
};

test("balance and lifecycle failures: still 200 with nulls, and both logged", async () => {
  mode = "fail";
  const b = await call();
  assert.equal(b.balance, null);
  assert.equal(b.lifecycle, null);
  assert.ok(errors.some((e) => /sales: balance read failed/.test(e)), errors.join("\n"));
  assert.ok(errors.some((e) => /sales: lifecycle stats answered 503/.test(e)), errors.join("\n"));
});

test("healthy reads: values present, nothing logged, every Stripe call has a timeout", async () => {
  mode = "ok";
  const b = await call();
  assert.equal(b.balance.available, 5);
  assert.deepEqual(b.lifecycle, { trials: 1 });
  assert.deepEqual(errors, []);
  assert.ok(stripeSignals.length > 0);
  for (const s of stripeSignals) assert.ok(s instanceof AbortSignal);
});
