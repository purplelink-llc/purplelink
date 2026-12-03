// The daily follow-up run: a failed run (Stripe error or throw) or failed sends go to the error log, and a thrown
// Stripe/Blobs call no longer ends the run with no log line at all. A clean run logs as before. Calls time out.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/post-purchase-followup-errors.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    delete: async (k) => { store.delete(`${name}/${k}`); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { STRIPE_SECRET_KEY: "sk_test_dummy", RESEND_API_KEY: "re_dummy", STRIPE_WEBHOOK_SECRET: "whsec_unit", POST_PURCHASE_FOLLOWUP: "on" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler } = await import("../functions/post-purchase-followup.mjs");

const order = { id: "cs_1", payment_status: "paid", metadata: { product: "tapefolio" }, customer_details: { email: "a@b.edu" }, payment_intent: null };
let stripe, resend, errors, logs, signals;
const oe = console.error, ol = console.log;
beforeEach(() => {
  store.clear(); errors = []; logs = []; signals = [];
  console.error = (...a) => errors.push(a.join(" "));
  console.log = (...a) => logs.push(a.join(" "));
  globalThis.fetch = async (url, opts = {}) => {
    signals.push(opts.signal);
    if (String(url).startsWith("https://api.stripe.com/")) return stripe();
    return resend();
  };
});
process.on("exit", () => { console.error = oe; console.log = ol; });
const okStripe = () => Response.json({ data: [order], has_more: false });

test("a Stripe error ends the run in the error log", async () => {
  stripe = () => new Response("{}", { status: 500 });
  const r = await handler();
  assert.equal(r.status, 200);
  assert.ok(errors.some((e) => /post-purchase-followup .*"ok":false/.test(e)), errors.join("\n"));
});

test("a thrown Stripe call is caught and logged instead of ending the run with no line", async () => {
  stripe = () => { throw new Error("TimeoutError"); };
  const r = await handler();
  assert.equal(r.status, 200);
  assert.equal((await r.json()).reason, "error");
  assert.ok(errors.some((e) => /run failed: .*TimeoutError/.test(e)), errors.join("\n"));
});

test("a refused send goes to the error log with failed:1", async () => {
  stripe = okStripe;
  resend = () => new Response("{}", { status: 500 });
  await handler();
  assert.ok(errors.some((e) => /"failed":1/.test(e)), errors.join("\n"));
});

test("a clean run logs as before (console.log), nothing in the error log, and calls carry a timeout", async () => {
  stripe = okStripe;
  resend = () => new Response("{}", { status: 200 });
  await handler();
  assert.deepEqual(errors, []);
  assert.ok(logs.some((l) => /^post-purchase-followup /.test(l)));
  for (const s of signals) assert.ok(s instanceof AbortSignal);
});
