// Ledger fee is what an order cost (gross minus net), not Stripe's fee, which under Managed Payments includes the
// tax Stripe remits. Abandoned checkouts count `engaged` sessions (buyer typed an email) apart from untouched ones.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/sales-fee-abandoned.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok-123", STRIPE_SECRET_KEY: "sk_test_x" })[k] } };

const NOW = Math.floor(Date.now() / 1000);
const paid = (id, charge, extra = {}) => ({
  id, object: "checkout.session", status: "complete", payment_status: "paid", created: NOW - 3600, currency: "usd",
  amount_total: 1999, customer_details: { email: `${id}@example.com` }, metadata: { product: "moderntex" },
  payment_intent: { latest_charge: { id: charge, refunded: false, amount_refunded: 0, disputed: false } }, ...extra,
});
const expired = (id, product, email, consent = null) => ({
  id, object: "checkout.session", status: "expired", payment_status: "unpaid", created: NOW - 7200, currency: "usd",
  amount_total: 1999, customer_details: email ? { email } : null, metadata: { product },
  consent: consent ? { promotions: consent } : null,
});
const SESSIONS = [
  // Managed Payments: $19.99 + $5.00 VAT charged; Stripe's fee 640 includes the 500 VAT.
  paid("cs_mp", "ch_mp", { amount_total: 2499, total_details: { amount_tax: 500 } }),
  paid("cs_plain", "ch_plain"),
  expired("cs_x1", "legroom", null, "opt_in"),          // consent recorded, no email: not reachable
  expired("cs_x2", "legroom", null),
  expired("cs_x3", "legroom", "buyer@example.com"),
  expired("cs_x4", "keyfeel", "buyer2@example.com", "opt_in"),
];
const BTS = [
  { source: "ch_mp", type: "charge", amount: 2499, fee: 640, net: 1859 },
  { source: "ch_plain", type: "charge", amount: 1999, fee: 88, net: 1911 },
];

globalThis.fetch = async (url) => {
  const u = String(url);
  if (u.includes("/checkout/sessions")) return Response.json({ data: SESSIONS, has_more: false });
  if (u.includes("/balance_transactions")) return Response.json({ data: BTS, has_more: false });
  if (u.includes("/balance")) return Response.json({ available: [], pending: [] });
  if (u.startsWith("https://api.stripe.com/")) return Response.json({ data: [], has_more: false });
  return new Response("offline", { status: 503 });
};

const sales = (await import("../functions/sales.mjs")).default;
const get = async () => {
  const r = await sales(new Request("https://purplelink.llc/.netlify/functions/sales?days=30", { headers: { "x-stats-token": "tok-123" } }));
  assert.equal(r.status, 200);
  return r.json();
};

test("ledger fee is gross minus net, so remitted VAT is not counted as a cost", async () => {
  const body = await get();
  const byId = Object.fromEntries(body.ledger.map((x) => [x.id, x]));
  assert.equal(byId.cs_mp.gross, 1999);
  assert.equal(byId.cs_mp.net, 1859);
  assert.equal(byId.cs_mp.fee, 140);
  assert.equal(byId.cs_plain.fee, 88, "an ordinary order keeps the same fee as Stripe's");
});

test("abandoned checkouts split engaged (email typed) from untouched sessions", async () => {
  const body = await get();
  assert.equal(body.abandoned.legroom.expired, 3);
  assert.equal(body.abandoned.legroom.engaged, 1);
});

test("reachable needs both consent and an email; consent alone does not count", async () => {
  const body = await get();
  assert.equal(body.abandoned.legroom.consented, 1);
  assert.equal(body.abandoned.legroom.reachable, 0);
  assert.equal(body.abandoned.keyfeel.reachable, 1);
});
