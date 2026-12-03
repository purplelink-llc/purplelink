// Unsubscribe never drops the only record of a paid subscription that may still bill. If the Stripe cancel fails,
// emails stop as asked, the record moves to subscribers-cancel-pending, the operator is alerted and the page says the
// cancel will be done by hand. If the record cannot be read, nothing changes, the operator is alerted and the page
// asks for a retry (503). Already-cancelled or gone counts as cancelled.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/unsubscribe-cancel-first.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const blobs = new Map();
let readFails = false;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => { if (readFails) throw new Error("blobs 503"); return blobs.get(`${name}/${k}`) ?? null; },
    set: async (k, v) => { blobs.set(`${name}/${k}`, v); },
    delete: async (k) => { blobs.delete(`${name}/${k}`); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const SECRET = "unit-test-secret";
process.env.SUBSCRIBE_SECRET = SECRET;
process.env.STRIPE_SECRET_KEY = "sk_test_dummy";
process.env.RESEND_API_KEY = "re_dummy";
process.env.ALERT_EMAIL_TO = "ops@example.com";
globalThis.Netlify = { env: { get: (k) => process.env[k] } };
const unsubscribe = (await import("../functions/unsubscribe.mjs")).default;

const EMAIL = "paid@example.com";
const KEY = `subscribers/${EMAIL}`;
const token = createHmac("sha256", SECRET).update(EMAIL).digest("hex");
const post = () => unsubscribe(new Request(
  `https://purplelink.llc/.netlify/functions/unsubscribe?email=${encodeURIComponent(EMAIL)}&token=${token}`, { method: "POST" }));

let stripe; // (method) => Response
let alerts;
beforeEach(() => {
  blobs.clear();
  readFails = false;
  alerts = [];
  blobs.set(KEY, JSON.stringify({ email: EMAIL, tier: "paid", stripe_subscription_id: "sub_1" }));
  globalThis.fetch = async (url, init = {}) => {
    if (String(url).startsWith("https://api.resend.com/")) { alerts.push(JSON.parse(init.body)); return new Response("{}", { status: 200 }); }
    return stripe(init.method || "GET");
  };
});
const PENDING = `subscribers-cancel-pending/${EMAIL}`;
async function quiet(fn) { const e = console.error; console.error = () => {}; try { return await fn(); } finally { console.error = e; } }

test("Stripe cancels: the record is removed and the page says Unsubscribed", async () => {
  stripe = () => new Response("{}", { status: 200 });
  const res = await post();
  assert.equal(res.status, 200);
  const html = await res.text();
  assert.match(html, /Unsubscribed/);
  assert.doesNotMatch(html, /could not cancel/);
  assert.equal(blobs.has(KEY), false);
  assert.equal(blobs.has(PENDING), false);
  assert.equal(alerts.length, 0);
});

for (const status of [429, 500, 503]) {
  test(`Stripe ${status} on cancel: emails stop, sub id kept in cancel-pending, operator alerted, page says so`, async () => {
    stripe = () => new Response("{}", { status });
    const res = await quiet(post);
    const html = await res.text();
    assert.equal(res.status, 200);
    assert.match(html, /could not cancel your paid subscription automatically/);
    assert.equal(blobs.has(KEY), false);
    assert.equal(JSON.parse(blobs.get(PENDING)).stripe_subscription_id, "sub_1");
    assert.equal(alerts.length, 1);
    assert.equal(alerts[0].to[0], "ops@example.com");
    assert.match(alerts[0].text, /subscription=sub_1/);
  });
}

test("network error on cancel: same, the subscription is not silently dropped", async () => {
  stripe = () => { throw new Error("ECONNRESET"); };
  const res = await quiet(post);
  assert.equal(res.status, 200);
  assert.ok(blobs.has(PENDING));
  assert.equal(alerts.length, 1);
});

test("the subscribers read fails: nothing deleted, no cancel attempted, 503", async () => {
  readFails = true;
  let called = 0;
  stripe = () => { called++; return new Response("{}", { status: 200 }); };
  const res = await quiet(post);
  assert.equal(res.status, 503);
  assert.equal(called, 0);
  assert.equal(alerts.length, 1);
  assert.match(alerts[0].subject, /could not read a subscriber record/);
  readFails = false;
  assert.equal(blobs.has(KEY), true);
});

test("already cancelled (DELETE 400, GET says canceled): counts as done", async () => {
  stripe = (m) => m === "DELETE"
    ? new Response(JSON.stringify({ error: { message: "already canceled" } }), { status: 400 })
    : new Response(JSON.stringify({ id: "sub_1", status: "canceled" }), { status: 200 });
  const res = await quiet(post);
  assert.equal(res.status, 200);
  assert.equal(blobs.has(KEY), false);
});

test("subscription gone (404 everywhere): counts as done", async () => {
  stripe = () => new Response("{}", { status: 404 });
  const res = await quiet(post);
  assert.equal(res.status, 200);
  assert.equal(blobs.has(KEY), false);
});

test("a free subscriber never touches Stripe and is removed", async () => {
  blobs.set(KEY, JSON.stringify({ email: EMAIL, tier: "free" }));
  let called = 0;
  stripe = () => { called++; return new Response("{}", { status: 500 }); };
  const res = await post();
  assert.equal(res.status, 200);
  assert.equal(called, 0);
  assert.equal(blobs.has(KEY), false);
});
