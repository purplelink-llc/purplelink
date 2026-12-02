// The newsletter notice in checkout.mjs: every session carries CHECKOUT_NOTICE under the Pay button and the
// metadata[nl_notice] flag beside it; Managed Payments sessions carry neither (Stripe rejects custom_text there);
// if Stripe refuses the notice, the session is made again without the notice and without the flag, so a buyer is
// never added to the newsletter (netlify/lib/newsletter.mjs) from a page that did not say so.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/checkout-newsletter.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ get: async () => null, set: async () => {} }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

let mpFlag = "";
globalThis.Netlify = {
  env: {
    get: (key) => {
      if (key === "STRIPE_SECRET_KEY") return "sk_test_dummy";
      if (key === "STRIPE_MANAGED_PAYMENTS") return mpFlag;
      if (key.startsWith("STRIPE_PRICE_")) return "price_dummy";
      return undefined;
    },
  },
};

const { default: handler } = await import("../functions/checkout.mjs");
const { CHECKOUT_NOTICE } = await import("../lib/newsletter.mjs");

const NOTICE = "custom_text[after_submit][message]";
const FLAG = "metadata[nl_notice]";
let ip = 40;

/** Runs one checkout; `replies` answers successive Stripe calls (the last one repeats). Returns every Stripe call. */
async function checkout(product, { flag = "", replies = [[200, { id: "cs_test_nl", url: "https://checkout.stripe.com/pay/cs_test_nl" }]] } = {}) {
  mpFlag = flag;
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, opts) => {
    const u = new URL(String(url));
    if (u.hostname !== "api.stripe.com") throw new Error(`Unexpected fetch to ${url}`);
    if (!u.pathname.startsWith("/v1/checkout/sessions")) {
      return new Response(JSON.stringify({ object: "list", data: [], has_more: false }), { status: 200 });
    }
    calls.push({ body: new URLSearchParams(opts.body), key: opts.headers["Idempotency-Key"] });
    const [status, json] = replies[Math.min(calls.length - 1, replies.length - 1)];
    return new Response(JSON.stringify(json), { status });
  };
  let res;
  try {
    res = await handler(new Request("https://purplelink.llc/.netlify/functions/checkout", {
      method: "POST",
      headers: { "content-type": "application/json", "x-nf-client-connection-ip": `203.0.113.${ip++}` },
      body: JSON.stringify({ product }),
    }));
  } finally {
    globalThis.fetch = originalFetch;
    mpFlag = "";
  }
  return { res, calls };
}

test("a normal session carries the notice and the flag together", async () => {
  const { res, calls } = await checkout("moderntex");
  assert.equal(res.status, 200);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].body.get(NOTICE), CHECKOUT_NOTICE);
  assert.equal(calls[0].body.get(FLAG), "1");
});

test("a Managed Payments session carries neither the notice nor the flag", async () => {
  const { res, calls } = await checkout("moderntex", { flag: "moderntex" });
  assert.equal(res.status, 200);
  assert.equal(calls[0].body.get("managed_payments[enabled]"), "true");
  assert.equal(calls[0].body.get(NOTICE), null);
  assert.equal(calls[0].body.get(FLAG), null);
});

test("if Stripe refuses the notice, the retry drops notice and flag under its own idempotency key and the sale goes on", async () => {
  const { res, calls } = await checkout("moderntex", {
    replies: [
      [400, { error: { type: "invalid_request_error", param: NOTICE, message: "Invalid custom_text" } }],
      [200, { id: "cs_test_nl2", url: "https://checkout.stripe.com/pay/cs_test_nl2" }],
    ],
  });
  assert.equal(res.status, 200);
  assert.equal(calls.length, 2);
  assert.equal(calls[0].body.get(FLAG), "1");
  assert.equal(calls[1].body.get(NOTICE), null);
  assert.equal(calls[1].body.get(FLAG), null);
  assert.equal(calls[1].key, `${calls[0].key}:nonotice`);
});

test("an unrelated Stripe error does not trigger the notice retry", async () => {
  const { res, calls } = await checkout("moderntex", {
    replies: [[400, { error: { type: "invalid_request_error", param: "line_items", message: "No such price" } }]],
  });
  assert.equal(res.status, 502);
  assert.ok(calls.every((c) => !c.key.endsWith(":nonotice")));
});
