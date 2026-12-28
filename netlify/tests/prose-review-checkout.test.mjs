// Selling Wording Review ($12 up to 12,000 words, $24 up to 40,000): refused until PROSE_REVIEW_OPEN=1, then sold at the
// catalog's inline price, landing on the upload page; a canceled checkout returns to the free checker. Stripe is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/prose-review-checkout.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";

const blobsModule = { getStore: () => ({ get: async () => null, set: async () => {}, delete: async () => {}, list: async () => ({ blobs: [] }) }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const { default: checkout } = await import("../functions/checkout.mjs");

let calls;
let ipN = 10;
beforeEach(() => {
  calls = [];
  delete env.PROSE_REVIEW_OPEN;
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
const stripeParams = () => new URLSearchParams(calls.find((c) => c.url.includes("/checkout/sessions")).opts.body);

test("Wording Review is not for sale until PROSE_REVIEW_OPEN=1, and Stripe is never called", async () => {
  for (const v of [undefined, "", "0"]) {
    if (v === undefined) delete env.PROSE_REVIEW_OPEN; else env.PROSE_REVIEW_OPEN = v;
    for (const product of ["prose-review", "prose-review-long"]) {
      const res = await post({ product });
      assert.equal(res.status, 400, `${product} with PROSE_REVIEW_OPEN=${v}`);
      assert.equal((await res.json()).error, "not_for_sale");
    }
  }
  assert.equal(calls.filter((c) => c.url.startsWith("https://api.stripe.com/")).length, 0);
});

for (const [product, cents] of [["prose-review", "1200"], ["prose-review-long", "2400"]]) {
  test(`${product} sells at ${cents} cents once open and lands on the upload page`, async () => {
    env.PROSE_REVIEW_OPEN = "1";
    const res = await post({ product, amount: 1 });
    assert.equal(res.status, 200);
    const p = stripeParams();
    assert.equal(p.get("line_items[0][price_data][unit_amount]"), cents, "the price comes from the catalog");
    assert.match(p.get("success_url"), /\/tools\/wording-review\/upload\/\?session_id=/);
    assert.match(p.get("cancel_url"), /\/tools\/wording-review\/\?checkout=canceled/);
    assert.equal(p.get("metadata[product]"), product);
  });
}

test("the webhook forwards both products to Modal and revokes them on a refund", () => {
  const src = readFileSync(new URL("../functions/stripe-webhook.mjs", import.meta.url), "utf8");
  const order = src.slice(src.indexOf("const ORDER_PRODUCTS"), src.indexOf("]);", src.indexOf("const ORDER_PRODUCTS")));
  const purple = src.slice(src.indexOf("PURPLELINK_PRODUCTS"), src.indexOf("]);", src.indexOf("PURPLELINK_PRODUCTS")));
  for (const k of ["prose-review", "prose-review-long"]) {
    assert.ok(order.includes(`"${k}"`), `ORDER_PRODUCTS has ${k}`);
    assert.ok(purple.includes(`"${k}"`), `PURPLELINK_PRODUCTS has ${k}`);
  }
});

test("the upload page sends the file, the mode and the email to /prose-review/submit", () => {
  const page = new URL("../../site/tools/wording-review/upload/index.html", import.meta.url);
  assert.ok(existsSync(page));
  const html = readFileSync(page, "utf8");
  assert.match(html, /accept="\.docx,\.tex,\.txt,\.md"/);
  assert.match(html, /<select id="mode-input"/);
  assert.match(html, /name="robots" content="noindex, nofollow"/);
  const js = readFileSync(new URL("../../site/tools/wording-review/upload.js", import.meta.url), "utf8");
  assert.match(js, /productCategory: "prose-review"/);
  assert.match(js, /submitPath: "\/prose-review\/submit"/);
  assert.match(js, /elementId: "mode-input"/);
});
