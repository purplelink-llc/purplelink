// stripe-webhook.mjs: the body is capped before the signature check. A body over the cap is refused with 413 and never
// reaches signature verification; a normal signed event is still accepted past it. Stripe, Modal and Blobs are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stripe-webhook-body-cap.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    delete: async (k) => { store.delete(`${name}/${k}`); },
    list: async () => ({ blobs: [], cursor: undefined }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
Object.assign(process.env, { BACKEND_WEBHOOK_SECRET: "backend", STRIPE_SECRET_KEY: "sk_test_dummy" });
globalThis.fetch = async () => new Response("{}", { status: 200 });

const { default: webhook, MAX_WEBHOOK_BYTES } = await import("../functions/stripe-webhook.mjs");

function signed(body, { chunked = false } = {}) {
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  const init = { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` } };
  if (chunked) {
    const enc = new TextEncoder().encode(body);
    init.body = new ReadableStream({ start(c) { c.enqueue(enc); c.close(); } });
    init.duplex = "half";
  } else {
    init.body = body;
  }
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", init);
}

const realError = console.error;

test("a validly signed body over the cap is refused with 413", async () => {
  console.error = () => {};
  try {
    const body = JSON.stringify({ id: "evt_big", type: "ping", pad: "x".repeat(MAX_WEBHOOK_BYTES) });
    assert.equal((await webhook(signed(body))).status, 413);
    assert.equal((await webhook(signed(body, { chunked: true }))).status, 413);
  } finally { console.error = realError; }
});

test("an unsigned body over the cap gets 413, not a signature check", async () => {
  console.error = () => {};
  try {
    const req = new Request("https://purplelink.llc/x", { method: "POST", body: "x".repeat(MAX_WEBHOOK_BYTES + 1) });
    assert.equal((await webhook(req)).status, 413);
  } finally { console.error = realError; }
});

test("a normal signed event still passes the cap and the signature", async () => {
  const res = await webhook(signed(JSON.stringify({ id: "evt_ok", type: "ping", data: { object: {} } })));
  assert.notEqual(res.status, 413);
  assert.notEqual(res.status, 400);
});

test("a bad signature on a normal body is still rejected", async () => {
  const req = new Request("https://purplelink.llc/x", {
    method: "POST", headers: { "stripe-signature": "t=1,v1=bad" }, body: JSON.stringify({ id: "evt_x" }),
  });
  const res = await webhook(req);
  assert.equal(res.status, 400);
  assert.equal((await res.json()).error, "invalid_signature");
});
