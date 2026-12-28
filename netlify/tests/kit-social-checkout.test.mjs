// The Agent Posting Playbook kit: refused until KIT_SOCIAL_OPEN=1 (the two files must be in the kit-files store first),
// then sold at the catalog's inline $39 price and landing on the kits success page. Stripe is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/kit-social-checkout.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ get: async () => null, set: async () => {}, delete: async () => {}, list: async () => ({ blobs: [] }) }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const { default: checkout } = await import("../functions/checkout.mjs");

let calls;
let ipN = 100;
beforeEach(() => {
  calls = [];
  delete env.KIT_SOCIAL_OPEN;
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url: String(url), opts });
    if (String(url).includes("api.stripe.com/v1/checkout/sessions") && opts.method === "POST") {
      return new Response(JSON.stringify({ id: "cs_test_1", url: "https://checkout.stripe.com/pay/cs_test_1" }), { status: 200 });
    }
    return new Response("{}", { status: 200 });
  };
});

const post = (body) => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": `198.51.100.${ipN++}` }, body: JSON.stringify(body) }));

test("the playbook is not for sale until KIT_SOCIAL_OPEN=1, and Stripe is never called", async () => {
  for (const v of [undefined, "", "0"]) {
    if (v === undefined) delete env.KIT_SOCIAL_OPEN; else env.KIT_SOCIAL_OPEN = v;
    const res = await post({ product: "kit-social" });
    assert.equal(res.status, 400, `KIT_SOCIAL_OPEN=${v}`);
    assert.equal((await res.json()).error, "not_for_sale");
  }
  assert.equal(calls.filter((c) => c.url.startsWith("https://api.stripe.com/")).length, 0);
});

test("once open it sells at 3900 cents from the catalog and lands on the kits success page", async () => {
  env.KIT_SOCIAL_OPEN = "1";
  const res = await post({ product: "kit-social", amount: 1 });
  assert.equal(res.status, 200);
  const p = new URLSearchParams(calls.find((c) => c.url.includes("/checkout/sessions")).opts.body);
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "3900");
  assert.match(p.get("success_url"), /\/kits\/success\/\?session_id=/);
  assert.equal(p.get("metadata[product]"), "kit-social");
});
