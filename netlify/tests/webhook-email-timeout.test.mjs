// The delivery dedupe key is set before the buyer's email. A Resend call that hangs must end as a failure that
// alerts the operator (with the link to send by hand), not hold the function until the platform kills it and the
// email is lost with no trace. Also: a failed operator alert and a missing RESEND_API_KEY are logged.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/webhook-email-timeout.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", RESEND_API_KEY: "re_dummy", ALERT_EMAIL_TO: "ops@example.com" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler } = await import("../functions/stripe-webhook.mjs");

let errors;
const origErr = console.error;
beforeEach(() => { store.clear(); errors = []; console.error = (...a) => errors.push(a.join(" ")); env.RESEND_API_KEY = "re_dummy"; });
process.on("exit", () => { console.error = origErr; });

function signed(event) {
  const body = JSON.stringify(event);
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", {
    method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body,
  });
}
const completed = (id) => ({
  id, type: "checkout.session.completed",
  data: { object: { id: "cs_live_ov_abcdefghij12", status: "complete", payment_status: "paid", amount_total: 2999,
    customer_details: { email: "buyer@example.com" }, metadata: { product: "outbound-veil" } } },
});
const isResend = (u) => String(u).startsWith("https://api.resend.com/");
const toOf = (opts) => JSON.parse(opts.body).to[0];

test("a hung buyer email times out, the operator is alerted with the link, and the webhook answers", { timeout: 20000 }, async () => {
  const alerts = [];
  globalThis.fetch = (url, opts = {}) => {
    if (isResend(url) && toOf(opts) === "buyer@example.com") {
      // Hang like a stalled Resend: settle only if the caller aborts.
      return new Promise((_, reject) => opts.signal?.addEventListener("abort", () => reject(opts.signal.reason)));
    }
    if (isResend(url)) alerts.push(JSON.parse(opts.body));
    return Promise.resolve(new Response("{}", { status: 200 }));
  };
  const res = await handler(signed(completed("evt_hang")));
  const body = await res.json();
  assert.equal(res.status, 200);
  assert.equal(body.emailed, false);
  assert.equal(alerts.length, 1);
  assert.match(alerts[0].subject, /Download email failed/);
  assert.match(alerts[0].text, /outbound-veil\/success\/\?session_id=cs_live_ov_abcdefghij12/);
});

test("every Resend call carries a timeout signal", async () => {
  const signals = [];
  globalThis.fetch = async (url, opts = {}) => {
    if (isResend(url)) signals.push(opts.signal);
    return new Response("{}", { status: 200 });
  };
  await handler(signed(completed("evt_sig")));
  assert.ok(signals.length >= 1);
  for (const s of signals) assert.ok(s instanceof AbortSignal);
});

test("a failed operator alert is logged with its detail, not swallowed", async () => {
  globalThis.fetch = async (url) => (isResend(url) ? new Response("{}", { status: 500 }) : new Response("{}", { status: 200 }));
  await handler(signed(completed("evt_alertfail")));
  assert.ok(errors.some((e) => /operator alert failed \(500\).*Download email failed/s.test(e)), errors.join("\n"));
});

test("a missing RESEND_API_KEY is logged for the paid order", async () => {
  delete env.RESEND_API_KEY;
  globalThis.fetch = async () => new Response("{}", { status: 200 });
  const res = await handler(signed(completed("evt_nokey")));
  assert.equal((await res.json()).emailed, false);
  assert.ok(errors.some((e) => /RESEND_API_KEY unset, download email not sent/.test(e)), errors.join("\n"));
});

// The delivery marker: "pending" while a delivery runs, "done" after. A retry that finds a stale "pending" (the
// function was killed mid-delivery) alerts the operator and sends nothing; a fresh "pending" answers 409.
const KEY = "webhook-events/blob-delivery:evt_mark";
function mailLog() {
  const mails = [];
  globalThis.fetch = async (url, opts = {}) => {
    if (isResend(url)) mails.push(JSON.parse(opts.body));
    return new Response("{}", { status: 200 });
  };
  return mails;
}

test("a normal delivery leaves the marker at done", async () => {
  mailLog();
  await handler(signed(completed("evt_mark")));
  assert.match(store.get(KEY), /^done:/);
});

test("a stale pending marker (killed mid-delivery): operator alerted with the link, buyer not re-sent, marker done", async () => {
  store.set(KEY, `pending:${new Date(Date.now() - 5 * 60_000).toISOString()}`);
  const mails = mailLog();
  const res = await handler(signed(completed("evt_mark")));
  assert.equal(res.status, 200);
  assert.equal((await res.json()).status, "delivery_interrupted_alerted");
  assert.equal(mails.length, 1);
  assert.equal(mails[0].to[0], "ops@example.com");
  assert.match(mails[0].subject, /delivery was interrupted/);
  assert.match(mails[0].text, /outbound-veil\/success\/\?session_id=cs_live_ov_abcdefghij12/);
  assert.match(store.get(KEY), /^done:/);
});

test("a fresh pending marker (delivery may still be running): 409 so Stripe retries, nothing sent", async () => {
  store.set(KEY, `pending:${new Date().toISOString()}`);
  const mails = mailLog();
  const res = await handler(signed(completed("evt_mark")));
  assert.equal(res.status, 409);
  assert.equal(mails.length, 0);
});

test("an older bare-date marker still counts as delivered (duplicate ignored, nothing sent)", async () => {
  store.set(KEY, new Date(Date.now() - 86_400_000).toISOString());
  const mails = mailLog();
  const res = await handler(signed(completed("evt_mark")));
  assert.equal((await res.json()).status, "duplicate_event_ignored");
  assert.equal(mails.length, 0);
});
