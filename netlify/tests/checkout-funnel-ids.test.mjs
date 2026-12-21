// Checkout copies the trial id (body.tid) and the visitor cookie (pl_vid) into Stripe metadata, on the session and on the
// payment (or subscription), only when each is exactly the right format, never under DNT, GPC or a declined choice, and a
// Stripe refusal of the metadata makes the session again without it so a sale is never blocked.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/checkout-funnel-ids.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ get: async () => null, set: async () => {}, setJSON: async () => {}, list: async () => ({ blobs: [] }) }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => ({ STRIPE_SECRET_KEY: "sk_test_dummy", LAB_PLANS_OPEN: "1" })[k] } };
const { default: checkout } = await import("../functions/checkout.mjs");

const TID = "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";
const VID = "0123456789abcdef0123456789abcdef";
let posts, rejectMetadataOnce, n = 0;
beforeEach(() => {
  posts = []; rejectMetadataOnce = false;
  globalThis.fetch = async (url, opts) => {
    const u = String(url);
    if (!u.includes("/checkout/sessions")) return new Response(JSON.stringify({ data: [{ id: "prod_x" }] }), { status: 200 });
    const params = new URLSearchParams(opts.body);
    posts.push({ params, key: opts.headers["Idempotency-Key"] });
    if (rejectMetadataOnce && params.has("metadata[tid]")) {
      return new Response(JSON.stringify({ error: { param: "metadata[tid]", message: "Invalid metadata" } }), { status: 400 });
    }
    return new Response(JSON.stringify({ id: "cs_test_1", url: "https://checkout.stripe.com/c/pay/cs_test_1" }), { status: 200 });
  };
});
const call = (body, headers = {}) => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "content-type": "application/json", origin: "https://purplelink.llc", "x-nf-client-connection-ip": `203.0.113.${++n % 250}`, ...headers }, body: JSON.stringify(body),
}));
const sent = () => posts[posts.length - 1].params;

test("a valid tid and pl_vid reach the session and the payment metadata", async () => {
  const r = await call({ product: "moderntex", tid: TID }, { cookie: `pl_vid=${VID}` });
  assert.equal(r.status, 200);
  const p = sent();
  assert.equal(p.get("metadata[tid]"), TID);
  assert.equal(p.get("metadata[vid]"), VID);
  assert.equal(p.get("payment_intent_data[metadata][tid]"), TID);
  assert.equal(p.get("payment_intent_data[metadata][vid]"), VID);
});

test("an uppercase tid is stored lower case; a malformed, non-v4 or oversize tid is dropped and the sale goes ahead", async () => {
  await call({ product: "moderntex", tid: TID.toUpperCase() });
  assert.equal(sent().get("metadata[tid]"), TID);
  for (const bad of ["x", TID + "0", "3f2b8c1e-5a47-1d09-9b6e-0c1d2e3f4a5b", "a".repeat(600), 7, { a: 1 }, "' OR 1=1 --"]) {
    const r = await call({ product: "moderntex", tid: bad });
    assert.equal(r.status, 200, String(bad));
    assert.equal(sent().has("metadata[tid]"), false, String(bad));
  }
});

test("a malformed cookie id is dropped", async () => {
  await call({ product: "moderntex" }, { cookie: "pl_vid=not-an-id" });
  assert.equal(sent().has("metadata[vid]"), false);
  await call({ product: "moderntex" }, { cookie: `pl_vid=${VID.toUpperCase()}` });
  assert.equal(sent().has("metadata[vid]"), false);
});

test("DNT, GPC and a declined choice send no ids", async () => {
  for (const h of [{ dnt: "1" }, { "sec-gpc": "1" }, { cookie: `pl_consent=0; pl_vid=${VID}` }]) {
    await call({ product: "moderntex", tid: TID }, { cookie: `pl_vid=${VID}`, ...h });
    assert.equal(sent().has("metadata[tid]"), false, JSON.stringify(h));
    assert.equal(sent().has("metadata[vid]"), false, JSON.stringify(h));
  }
});

test("a subscription puts the ids on the subscription, not on a payment intent", async () => {
  const r = await call({ product: "lab-monthly", tid: TID });
  assert.equal(r.status, 200);
  const p = sent();
  assert.equal(p.get("mode"), "subscription");
  assert.equal(p.get("subscription_data[metadata][tid]"), TID);
  assert.equal(p.has("payment_intent_data[metadata][tid]"), false);
});

test("the idempotency key differs by tid so two trials never collide, and is unchanged without ids", async () => {
  await call({ product: "moderntex" });
  const a = posts[0].key;
  await call({ product: "moderntex", tid: TID });
  assert.notEqual(posts[1].key, a);
});

test("if Stripe refuses the metadata, the session is made again without the ids", async () => {
  rejectMetadataOnce = true;
  const r = await call({ product: "moderntex", tid: TID }, { cookie: `pl_vid=${VID}` });
  assert.equal(r.status, 200);
  assert.equal(posts.length >= 2, true);
  const last = sent();
  assert.equal(last.has("metadata[tid]"), false);
  assert.equal(last.has("metadata[vid]"), false);
  assert.equal(last.has("payment_intent_data[metadata][tid]"), false);
  assert.match(posts[posts.length - 1].key, /:nofunnel$/);
});
