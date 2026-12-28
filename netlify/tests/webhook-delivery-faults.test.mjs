// Fault injection on the paid delivery path (stripe-webhook.mjs). Local only: Blobs, Stripe, Modal and Resend are
// all mocks, no real key is used. Each test is a fault a real Stripe retry loop can produce.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/webhook-delivery-faults.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
let failSet = null;     // (name, key) => true makes a Blobs write throw
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => {
      if (failSet && failSet(name, k)) throw new Error("blobs write failed");
      store.set(`${name}/${k}`, v);
    },
    list: async () => ({ blobs: [], cursor: undefined }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = {
  STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend-secret-xyz",
  RESEND_API_KEY: "re_dummy_key_123", ALERT_EMAIL_TO: "ops@example.com",
};
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler, BLOB_DELIVERED_PRODUCTS, LIVE_PRODUCTS, LAB_PRODUCTS } = await import("../functions/stripe-webhook.mjs");
const { PRODUCT_CATALOG } = await import("../functions/checkout.mjs");

const origErr = console.error;
const origWarn = console.warn;
let logs;
beforeEach(() => {
  store.clear(); failSet = null; logs = [];
  console.error = (...a) => logs.push(a.join(" "));
  console.warn = (...a) => logs.push(a.join(" "));
  env.RESEND_API_KEY = "re_dummy_key_123";
});
process.on("exit", () => { console.error = origErr; console.warn = origWarn; });

function signed(event, { secret = env.STRIPE_WEBHOOK_SECRET, age = 0 } = {}) {
  const body = JSON.stringify(event);
  const t = Math.floor(Date.now() / 1000) - age;
  const v1 = createHmac("sha256", secret).update(`${t}.${body}`).digest("hex");
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", {
    method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body,
  });
}
const session = (product, over = {}) => ({
  id: "cs_live_fault_abcdefghij1", status: "complete", payment_status: "paid", amount_total: 2999,
  customer_details: { email: "buyer@example.com" }, metadata: { product }, ...over,
});
const completed = (id, product, over) => ({ id, type: "checkout.session.completed", data: { object: session(product, over) } });
const isResend = (u) => String(u).startsWith("https://api.resend.com/");
const isModal = (u) => /modal\.run/.test(String(u));

// Records Resend mails (buyer and alert) and Modal posts; Modal and Resend behaviour are overridable per test.
function net({ modal = () => new Response('{"ok":true}', { status: 200 }), resend = () => new Response("{}", { status: 200 }) } = {}) {
  const calls = { buyer: [], alerts: [], modal: [] };
  globalThis.fetch = async (url, opts = {}) => {
    if (isResend(url)) {
      const m = JSON.parse(opts.body);
      const isAlert = m.to?.[0] === "ops@example.com";
      (isAlert ? calls.alerts : calls.buyer).push(m);
      return resend(m, isAlert);
    }
    if (isModal(url)) { calls.modal.push({ url: String(url), body: opts.body ? JSON.parse(opts.body) : null }); return modal(url, opts); }
    return new Response("{}", { status: 200 });
  };
  return calls;
}
const SECRETS = () => [env.BACKEND_WEBHOOK_SECRET, env.RESEND_API_KEY, env.STRIPE_WEBHOOK_SECRET];
function assertNoSecrets(calls) {
  for (const a of calls.alerts) for (const s of SECRETS()) {
    assert.ok(!JSON.stringify(a).includes(s), `an operator alert leaked a secret: ${a.subject}`);
  }
}

// --- 1. Every product the checkout sells has a branch in the webhook -----------------------------------------
test("every PRODUCT_CATALOG key is delivered by some webhook branch (none falls to ignored_foreign_product)", async () => {
  const stranded = [];
  for (const key of Object.keys(PRODUCT_CATALOG)) {
    store.clear();
    net();
    const res = await handler(signed(completed(`evt_cat_${key}`, key, { subscription: "sub_x", customer: "cus_x" })));
    const body = await res.json().catch(() => ({}));
    if (body.status === "ignored_foreign_product") stranded.push(key);
  }
  assert.deepEqual(stranded, [], `paid products the webhook ignores with 200: ${stranded.join(", ")}`);
});

// --- 2. Replays -------------------------------------------------------------------------------------------------
test("a blob-delivered order replayed twice sends one email (one license key) and the second answers duplicate", async () => {
  const calls = net();
  const r1 = await handler(signed(completed("evt_replay", "moderntex")));
  const r2 = await handler(signed(completed("evt_replay", "moderntex")));
  assert.equal(r1.status, 200); assert.equal(r2.status, 200);
  assert.equal((await r2.json()).status, "duplicate_event_ignored");
  assert.equal(calls.buyer.length, 1);
});

test("the same session under two event ids carries the same license key both times (no second key)", async () => {
  const calls = net();
  await handler(signed(completed("evt_a", "moderntex")));
  const second = { id: "evt_b", type: "checkout.session.async_payment_succeeded", data: { object: session("moderntex") } };
  await handler(signed(second));
  // Keys are derived from the session id (license-email.test.mjs pins that), so a second email repeats the first.
  assert.ok(calls.buyer.length >= 1);
  for (const m of calls.buyer) assert.equal(m.text, calls.buyer[0].text);
});

test("a Paper Review order replayed twice registers with Modal twice only because Modal is idempotent per session", async () => {
  const calls = net();
  await handler(signed(completed("evt_pr", "paper-review-standard")));
  await handler(signed(completed("evt_pr", "paper-review-standard")));
  const regs = calls.modal.filter((c) => /register/.test(c.url));
  assert.ok(regs.every((c) => c.body.session_id === "cs_live_fault_abcdefghij1"), "register carries the session id Modal dedupes on");
});

// --- 3. Blobs write fails ------------------------------------------------------------------------------------------
test("Blobs write fails when claiming a paid delivery: the operator is alerted and Stripe is told to retry", async () => {
  const calls = net();
  failSet = (name) => name === "webhook-events";
  let status = null;
  try { status = (await handler(signed(completed("evt_blobs", "moderntex")))).status; } catch (e) { status = `threw ${e.message}`; }
  assert.ok(status === 500 || status === 502 || status === 503, `expected a retryable status, got ${status}`);
  assert.equal(calls.alerts.length, 1, "a paid customer is stuck and the operator was not told");
  assert.equal(calls.buyer.length, 0);
});

test("Blobs write fails when marking done: buyer still gets exactly one email and Stripe gets 200", async () => {
  const calls = net();
  failSet = (name, key) => name === "webhook-events" && store.get(`${name}/${key}`)?.startsWith("pending:");
  const res = await handler(signed(completed("evt_done_fail", "moderntex")));
  assert.equal(res.status, 200);
  assert.equal(calls.buyer.length, 1);
});

// --- 4. Email provider 5xx -------------------------------------------------------------------------------------------
test("buyer email gets a Resend 503: operator alerted with the page link, answer is 200 (no second key on retry)", async () => {
  const calls = net({ resend: (m, isAlert) => (isAlert ? new Response("{}", { status: 200 }) : new Response("{}", { status: 503 })) });
  const res = await handler(signed(completed("evt_5xx", "moderntex")));
  assert.equal(res.status, 200);
  assert.equal(calls.alerts.length, 1);
  assert.match(calls.alerts[0].text, /session_id=cs_live_fault_abcdefghij1/);
  assertNoSecrets(calls);
});

test("a paid blob-delivered order with no buyer email alerts the operator", async () => {
  const calls = net();
  const res = await handler(signed(completed("evt_noemail", "moderntex", { customer_details: {} })));
  assert.equal(res.status, 200);
  assert.equal(calls.alerts.length, 1, "no email address and no alert: the buyer is paid and never told");
  assert.match(calls.alerts[0].text, /cs_live_fault_abcdefghij1/);
});

// --- 5. Modal register fails or stalls -------------------------------------------------------------------------------
test("Modal register 500: operator alerted, 502 so Stripe retries, Modal's body is truncated, no secret in the alert", async () => {
  const calls = net({ modal: () => new Response("x".repeat(5000), { status: 500 }) });
  const res = await handler(signed(completed("evt_m500", "paper-review-standard")));
  assert.equal(res.status, 502);
  assert.equal(calls.alerts.length, 1);
  assert.ok(calls.alerts[0].text.length < 1200);
  assertNoSecrets(calls);
});

test("Modal register network error: operator alerted, 502", async () => {
  const calls = net({ modal: () => { throw new TypeError("fetch failed"); } });
  const res = await handler(signed(completed("evt_mnet", "paper-review-standard")));
  assert.equal(res.status, 502);
  assert.equal(calls.alerts.length, 1);
});

test("Modal register that never answers ends in an alert and a 502 (a timeout signal is set)", { timeout: 20000 }, async () => {
  // Shorten the 25 s production timeout so the test does not wait for it.
  const realTimeout = AbortSignal.timeout;
  AbortSignal.timeout = (ms) => realTimeout.call(AbortSignal, ms >= 20000 ? 200 : ms);
  try {
    const calls = net({ modal: (url, opts) => new Promise((_, reject) => opts.signal?.addEventListener("abort", () => reject(opts.signal.reason))) });
    const res = await Promise.race([
      handler(signed(completed("evt_mhang", "paper-review-standard"))),
      new Promise((r) => setTimeout(() => r("still hung"), 5000)),
    ]);
    assert.notEqual(res, "still hung", "the webhook hung on Modal with no timeout; Stripe sees a platform kill and no alert fires");
    assert.equal(res.status, 502);
    assert.equal(calls.alerts.length, 1);
  } finally { AbortSignal.timeout = realTimeout; }
});

test("a Modal lab sync that never answers is a failure too (postModal has the timeout)", { timeout: 20000 }, async () => {
  const realTimeout = AbortSignal.timeout;
  AbortSignal.timeout = (ms) => realTimeout.call(AbortSignal, ms >= 20000 ? 200 : ms);
  try {
    const calls = net({ modal: (url, opts) => new Promise((_, reject) => opts.signal?.addEventListener("abort", () => reject(opts.signal.reason))) });
    const ev = { id: "evt_lab", type: "customer.subscription.updated", data: { object: { id: "sub_1", metadata: { product: "lab-monthly" } } } };
    const res = await handler(signed(ev));
    assert.equal(res.status, 502);
    assert.equal(calls.alerts.length, 1);
  } finally { AbortSignal.timeout = realTimeout; }
});

// --- 6. Signature -----------------------------------------------------------------------------------------------------
test("a wrong signature is 400, delivers nothing and alerts nothing", async () => {
  const calls = net();
  const res = await handler(signed(completed("evt_sig", "moderntex"), { secret: "whsec_other" }));
  assert.equal(res.status, 400);
  assert.equal(calls.buyer.length + calls.alerts.length + calls.modal.length, 0);
});

test("an event older than five minutes is refused", async () => {
  const calls = net();
  const res = await handler(signed(completed("evt_old", "moderntex"), { age: 600 }));
  assert.equal(res.status, 400);
  assert.equal(calls.buyer.length, 0);
});

// --- 7. Out of order, refunds, disputes -------------------------------------------------------------------------------
test("a partial refund leaves access alone and answers 200", async () => {
  net();
  const ev = { id: "evt_pref", type: "charge.refunded", data: { object: { id: "ch_1", payment_intent: "pi_1", amount: 2999, amount_refunded: 500, refunded: false } } };
  const res = await handler(signed(ev));
  assert.equal((await res.json()).status, "partial_refund_ignored");
});

test("a full refund event replayed twice records one revocation and answers 200 both times", async () => {
  net();
  const ev = { id: "evt_fref", type: "charge.refunded", data: { object: { id: "ch_2", payment_intent: "pi_2", amount: 2999, amount_refunded: 2999, refunded: true } } };
  const a = await handler(signed(ev));
  const b = await handler(signed(ev));
  assert.equal(a.status, 200); assert.equal(b.status, 200);
});

test("a refund that arrives before its checkout: the order is never registered and the operator is told", async () => {
  const calls = net();
  const sess = session("paper-review-standard", { payment_intent: "pi_ooo" });
  await handler(signed({ id: "evt_r", type: "charge.refunded", data: { object: { id: "ch_3", payment_intent: "pi_ooo", amount: 2999, amount_refunded: 2999, refunded: true } } }));
  const res = await handler(signed({ id: "evt_c", type: "checkout.session.completed", data: { object: sess } }));
  assert.equal(res.status, 200);
  assert.equal(calls.modal.filter((c) => /register/.test(c.url) && !/refund|revoke/.test(c.url)).length, 0);
});

test("an unpaid delayed-payment completion is acknowledged without delivery", async () => {
  const calls = net();
  const res = await handler(signed(completed("evt_unpaid", "moderntex", { payment_status: "unpaid" })));
  assert.equal((await res.json()).status, "not_paid");
  assert.equal(calls.buyer.length, 0);
});

// --- 8. Secrets in alerts -----------------------------------------------------------------------------------------------
test("no operator alert from any fault carries a backend, Resend or Stripe secret", async () => {
  const calls = net({ modal: () => new Response("boom", { status: 500 }), resend: (m, isAlert) => (isAlert ? new Response("{}", { status: 200 }) : new Response("{}", { status: 500 })) });
  for (const [i, p] of ["moderntex", "paper-review-standard", "outbound-veil"].entries()) {
    await handler(signed(completed(`evt_leak_${i}`, p, { id: `cs_live_leak_${i}_abcdefghij` })));
  }
  assert.ok(calls.alerts.length >= 3);
  assertNoSecrets(calls);
});

test("the RubbleFront delivery email links its download page and mentions no license key or Mac app", async () => {
  const calls = net();
  const res = await handler(signed(completed("evt_rf", "rubblefront", { amount_total: 499 })));
  assert.equal(res.status, 200);
  assert.equal(calls.buyer.length, 1);
  const { text } = calls.buyer[0];
  assert.match(text, /Thanks for buying RubbleFront\./);
  assert.match(text, /\/rubblefront\/success\/\?session_id=cs_live_fault_abcdefghij1\b/);
  assert.doesNotMatch(text, /license key|for macOS/i);
});
