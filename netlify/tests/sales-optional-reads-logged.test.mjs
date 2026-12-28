// The sales report still answers 200 when the balance or the backend lifecycle stats cannot be read (both stay null),
// but each failure is now logged, so a null is not read as "nothing there". Every Stripe call carries a timeout.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/sales-optional-reads-logged.test.mjs

import { test, beforeEach, mock } from "node:test";
import assert from "node:assert/strict";

// Thank-you page answers (netlify/lib/heard.mjs) for the two paid sessions below.
let blobsDown = false;
mock.module("@netlify/blobs", { namedExports: { getStore: () => ({
  get: async () => null,
  list: async () => {
    if (blobsDown) throw new Error("blobs down");
    return { blobs: [{ key: "reddit/cs_live_later0000001" }, { key: "friend/cs_live_older0000001" }, { key: "nope/cs_live_x" }] };
  },
}) } });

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
    if (mode === "orders" && u.includes("/checkout/sessions")) {
      const s = (id, extra) => ({ id, payment_status: "paid", created: 1797800000, amount_total: 999, currency: "usd", metadata: { product: "keyfeel" }, ...extra });
      return Response.json({ has_more: false, data: [
        s("cs_live_later0000001"),
        s("cs_live_older0000001", { custom_fields: [{ key: "heard", dropdown: { value: "search" } }] }),
        s("cs_live_none00000001"),
      ] });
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

test("heard: the payment-page answer first, then the thank-you page answer, else null", async () => {
  mode = "orders";
  const by = Object.fromEntries((await call()).ledger.map((p) => [p.id, p.heard]));
  assert.deepEqual(by, { cs_live_later0000001: "reddit", cs_live_older0000001: "search", cs_live_none00000001: null });
});

test("heard store unreadable: still 200, answers null, logged", async () => {
  mode = "orders"; blobsDown = true;
  try {
    const by = Object.fromEntries((await call()).ledger.map((p) => [p.id, p.heard]));
    assert.equal(by.cs_live_later0000001, null);
    assert.equal(by.cs_live_older0000001, "search");
    assert.ok(errors.some((e) => /sales: heard answers unavailable/.test(e)), errors.join("\n"));
  } finally { blobsDown = false; }
});
