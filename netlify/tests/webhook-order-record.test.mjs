// The webhook writes one order record per paid or free Checkout Session (netlify/lib/order-record.mjs), keyed by session id,
// with the validated vid and tid from the session metadata. A Stripe retry does not duplicate or change it; a failed record
// write is logged and counted but delivery still goes ahead; an unpaid session writes nothing.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/webhook-order-record.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
let failOrders = false;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { if (failOrders && name === "orders") throw new Error("blobs 503"); store.set(`${name}/${k}`, structuredClone(v)); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", RESEND_API_KEY: "re_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler, LIVE_PRODUCTS } = await import("../functions/stripe-webhook.mjs");

let calls, errors; const orig = console.error;
beforeEach(() => {
  store.clear(); calls = []; errors = []; failOrders = false;
  console.error = (...a) => errors.push(a.join(" "));
  globalThis.fetch = async (url, opts = {}) => { calls.push(String(url)); return new Response(JSON.stringify({ tokens: ["tok"] }), { status: 200 }); };
});
process.on("exit", () => { console.error = orig; });

const signed = (event) => {
  const body = JSON.stringify(event);
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body });
};
const TID = "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";
const VID = "0123456789abcdef0123456789abcdef";
const completed = (over = {}, id = "evt_1") => ({
  id, type: "checkout.session.completed",
  data: { object: { id: "cs_live_order_abcdefghij", status: "complete", payment_status: "paid", amount_total: 900, amount_subtotal: 900, currency: "usd", livemode: true, created: 1766300000,
    customer_details: { email: "buyer@example.com" }, metadata: { product: "paper-review-standard", tid: TID, vid: VID }, ...over } },
});
const order = () => store.get("orders/order/cs_live_order_abcdefghij") ?? null;

test("a paid session writes one order record with vid and tid, and no email", async () => {
  assert.equal((await handler(signed(completed()))).status, 200);
  const o = order();
  assert.equal(o.product, "paper-review-standard");
  assert.equal(o.tid, TID);
  assert.equal(o.vid, VID);
  assert.equal(o.amount, 900);
  assert.equal(o.test, false);
  assert.equal(o.free, false);
  assert.equal(o.event, "evt_1");
  assert.ok(!JSON.stringify(o).includes("buyer@example.com"));
});

test("a retry or a second event for the same session leaves the first record untouched", async () => {
  await handler(signed(completed()));
  const first = JSON.stringify(order());
  await handler(signed(completed({}, "evt_2")));
  assert.equal(JSON.stringify(order()), first);
  assert.equal([...store.keys()].filter((k) => k.startsWith("orders/")).length, 1);
});

test("a malformed vid or tid in metadata is dropped", async () => {
  await handler(signed(completed({ metadata: { product: "paper-review-standard", tid: "x".repeat(40), vid: "nope" } })));
  assert.equal(order().tid, "");
  assert.equal(order().vid, "");
});

test("a test-mode session is recorded and marked test; a free one is marked free", async () => {
  await handler(signed(completed({ livemode: false, payment_status: "no_payment_required", amount_total: 0 })));
  assert.equal(order().test, true);
  assert.equal(order().free, true);
});

test("an unpaid session writes no order", async () => {
  await handler(signed(completed({ payment_status: "unpaid" })));
  assert.equal(order(), null);
});

test("a failed order write is logged and counted, and the buyer is still delivered", async () => {
  failOrders = true;
  const res = await handler(signed(completed()));
  assert.equal(res.status, 200);
  assert.ok(calls.some((u) => u.includes("/paper-review/register-token")), "delivery still ran");
  assert.ok(errors.some((e) => /order record write failed/.test(e)), errors.join("\n"));
});

// ---- Vitae Plus and live sheets take their own delivery paths; each still gets one order record ----
const vitaeTrial = (over = {}) => completed({ mode: "subscription", subscription: "sub_1", payment_status: "no_payment_required",
  amount_total: 0, amount_subtotal: 0, metadata: { product: "vitae-plus-monthly", tid: TID, vid: VID }, ...over });

test("a Vitae Plus free trial is recorded at checkout, marked trial, with its ids", async () => {
  await handler(signed(vitaeTrial()));
  assert.equal(order().product, "vitae-plus-monthly");
  assert.equal(order().trial, true);
  assert.equal(order().amount, 0);
  assert.equal(order().vid, VID);
});

test("Vitae Plus paid at once is recorded and is not a trial; unpaid is not recorded", async () => {
  await handler(signed(vitaeTrial({ payment_status: "unpaid", amount_total: 599 })));
  assert.equal(order(), null);
  await handler(signed(vitaeTrial({ payment_status: "paid", amount_total: 599 })));
  assert.equal(order().trial, false);
  assert.equal(order().amount, 599);
});

test("a live sheet is recorded once, on the first event and on a retry", async () => {
  const live = [...LIVE_PRODUCTS.keys()][0];
  const event = completed({ metadata: { product: live } });
  await handler(signed(event));
  const first = JSON.stringify(order());
  assert.equal(order().product, live);
  await handler(signed(event));
  assert.equal(JSON.stringify(order()), first);
});
