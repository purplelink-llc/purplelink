// `truncated` must say when any Stripe list hit the page cap. Balance transactions grow with every charge (checkout
// sessions and renewal invoices both), so the fee ledger fills its 1000 rows first; when it did, older orders showed
// a null fee and net while `truncated` still read false.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/sales-truncated.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok-123", STRIPE_SECRET_KEY: "sk_test_x" })[k] } };

let feePages = 0;
globalThis.fetch = async (url) => {
  const u = String(url);
  if (u.includes("/balance_transactions")) {
    feePages += 1;
    return Response.json({ data: [{ id: `txn_${feePages}`, source: `ch_${feePages}`, type: "charge", fee: 1, net: 1 }],
                           has_more: true });
  }
  if (u.includes("/balance")) return Response.json({ available: [], pending: [] });
  if (u.startsWith("https://api.stripe.com/")) return Response.json({ data: [], has_more: false });
  return new Response("offline", { status: 503 });
};

const sales = (await import("../functions/sales.mjs")).default;

test("a fee ledger cut at the page cap marks the report truncated", async () => {
  const r = await sales(new Request("https://purplelink.llc/.netlify/functions/sales?days=30",
                                    { headers: { "x-stats-token": "tok-123" } }));
  assert.equal(r.status, 200);
  const body = await r.json();
  assert.ok(feePages >= 10, `the fee list reached the cap (${feePages} pages)`);
  assert.equal(body.truncated, true);
});
