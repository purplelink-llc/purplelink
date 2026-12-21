// Selling Vitae once ($24.99, "vitae", 2026-12-19): the checkout catalog entry, its refund line, the purchase email
// that links the success page, and the Suite and bundle part that now says "Vitae" at $24.99. Stripe, Resend and Blobs
// are stubbed. Run with: node --experimental-test-module-mocks --test netlify/tests/vitae-purchase.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    delete: async (k) => { store.delete(`${name}/${k}`); },
    list: async () => ({ blobs: [] }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STRIPE_SECRET_KEY: "sk_test_dummy", STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", RESEND_API_KEY: "re_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const { default: checkout, cancelPathFor } = await import("../functions/checkout.mjs");
const { default: webhook, BLOB_DELIVERED_PRODUCTS } = await import("../functions/stripe-webhook.mjs");
const { recoveryEmail } = await import("../functions/purchases-recover.mjs");
const { PART_CENTS, BUNDLE_PARTS } = await import("../lib/bundles.mjs");
const { MP_TAX_CODES } = await import("../lib/managed-payments.mjs");

let calls;
beforeEach(() => {
  store.clear(); calls = [];
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url: String(url), opts });
    if (String(url).includes("api.stripe.com/v1/checkout/sessions") && opts.method === "POST") return new Response(JSON.stringify({ id: "cs_test_1", url: "https://checkout.stripe.com/pay/cs_test_1" }), { status: 200 });
    return new Response("{}", { status: 200 });
  };
});

const post = (body, ip = "203.0.113.9") => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": ip }, body: JSON.stringify(body) }));
const stripeParams = () => new URLSearchParams(calls.find((c) => c.url.includes("/checkout/sessions")).opts.body);
function signed(event) {
  const body = JSON.stringify(event); const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body });
}
const mailOf = () => JSON.parse(calls.filter((c) => c.url.startsWith("https://api.resend.com/"))[0].opts.body);

test("checkout sells Vitae at $24.99 once, priced from the catalog, with its success page, cancel page and refund line", async () => {
  const res = await post({ product: "vitae", amount: 1 });
  assert.equal(res.status, 200);
  const p = stripeParams();
  assert.equal(p.get("mode"), "payment");
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "2499", "the price comes from the catalog, not the request");
  assert.equal(p.get("line_items[0][price_data][currency]"), "usd");
  assert.equal(p.get("line_items[0][price_data][product_data][name]"), "Vitae for macOS");
  assert.equal(p.get("metadata[product]"), "vitae");
  assert.match(p.get("success_url"), /\/vitae\/plus\/success\/\?session_id=/);
  assert.match(p.get("cancel_url"), /\/vitae\/plus\/\?checkout=canceled$/);
  assert.equal(cancelPathFor({ successPath: "/vitae/plus/success/" }), "/vitae/plus/");
  assert.match(p.get("custom_text[submit][message]") || "", /full \$24\.99/);
  assert.equal(p.get("subscription_data[trial_period_days]"), null, "no trial is sold through Stripe: the trial is the free download");
});

test("the retired Vitae Plus subscription keys still resolve, so an old tab does not 404", async () => {
  assert.equal((await post({ product: "vitae-plus-monthly" }, "203.0.113.20")).status !== 404, true);
});

test("a paid Vitae order emails the success page and the recovery page once, and no download page", async () => {
  const ev = { id: "evt_v1", type: "checkout.session.completed", data: { object: { id: "cs_live_vitae12345678", status: "complete", payment_status: "paid",
    amount_total: 2499, customer_details: { email: "buyer@example.com" }, metadata: { product: "vitae" } } } };
  const res = await webhook(signed(ev));
  assert.equal((await res.json()).status, "delivered_by_blobs");
  const mail = mailOf();
  assert.deepEqual(mail.to, ["buyer@example.com"]);
  assert.equal(mail.subject, "Your Vitae license key");
  assert.match(mail.text, /https:\/\/purplelink\.llc\/vitae\/plus\/success\/\?session_id=cs_live_vitae12345678/);
  assert.match(mail.text, /https:\/\/purplelink\.llc\/vitae\/plus\/recover\//);
  assert.match(mail.text, /Settings, then License/);
  assert.doesNotMatch(mail.text + mail.html, /subscri|renew|download page/i);
  // A second delivery of the same event sends nothing more.
  calls.length = 0;
  assert.equal((await (await webhook(signed(ev))).json()).status, "duplicate_event_ignored");
  assert.equal(calls.filter((c) => c.url.startsWith("https://api.resend.com/")).length, 0);
});

test("an unpaid Vitae session is not delivered", async () => {
  const ev = { id: "evt_v2", type: "checkout.session.completed", data: { object: { id: "cs_live_vitaeunpaid1234", status: "complete", payment_status: "unpaid",
    customer_details: { email: "buyer@example.com" }, metadata: { product: "vitae" } } } };
  assert.equal((await (await webhook(signed(ev))).json()).status, "not_paid");
});

test("find-my-purchases lists a Vitae order with the page that shows its key", () => {
  assert.equal(BLOB_DELIVERED_PRODUCTS.get("vitae").successPath, "/vitae/plus/success/");
  const mail = recoveryEmail([{ sessionId: "cs_live_vitae12345678", product: "vitae", created: 1, seats: 0, apps: "", addons: "" }], null);
  assert.match(mail.text, /Vitae\nPage with your license key: https:\/\/purplelink\.llc\/vitae\/plus\/success\/\?session_id=cs_live_vitae12345678/);
});

test("the Suite and bundle part is labelled Vitae and priced at $24.99, keeping the shipped slug", () => {
  assert.equal(PART_CENTS["vitae-plus"], 2499);
  assert.equal(BUNDLE_PARTS.find((p) => p.slug === "vitae-plus").label, "Vitae");
  assert.equal(MP_TAX_CODES.vitae, "txcd_10202000");
});
