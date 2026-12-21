// Newsletter opt-in from the purchase email: who gets the line (buyers a purchase did not add), the signed link for this
// purpose only, and the endpoint that adds an address only on a button press.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/newsletter-optin.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { store.set(`${name}/${k}`, v); },
    delete: async (k) => { store.delete(`${name}/${k}`); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const SECRET = "sub-secret";
const env = {
  STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", RESEND_API_KEY: "re_dummy",
  STRIPE_SECRET_KEY: "sk_test_dummy", SUBSCRIBE_SECRET: SECRET,
};
process.env.SUBSCRIBE_SECRET = SECRET;
globalThis.Netlify = { env: { get: (k) => (k.startsWith("STRIPE_PRICE_") ? "price_dummy" : env[k]) } };

const nl = await import("../lib/newsletter.mjs");
const { emailHash } = await import("../lib/followup.mjs");
const { default: webhook } = await import("../functions/stripe-webhook.mjs");
const { default: optin } = await import("../functions/newsletter-optin.mjs");

let calls;
beforeEach(() => {
  store.clear();
  calls = [];
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url: String(url), opts });
    if (String(url).startsWith("https://api.stripe.com/")) return new Response(JSON.stringify({ id: "x" }), { status: 200 });
    return new Response("{}", { status: 200 });
  };
});

const listed = (email) => JSON.parse(store.get(`${nl.NEWSLETTER_STORE}/${emailHash(email)}`) || "null");
function signed(event) {
  const body = JSON.stringify(event);
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", {
    method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body,
  });
}
const order = (id, country, metadata) => ({
  id, type: "checkout.session.completed",
  data: { object: { id: `cs_live_${id}_abcdefg1`, status: "complete", payment_status: "paid", mode: "payment",
    amount_total: 1999, total_details: { amount_discount: 0 },
    customer_details: { email: "Buyer@Example.com", address: country ? { country } : undefined }, metadata } },
});
const mailOf = () => JSON.parse(calls.find((c) => c.url.startsWith("https://api.resend.com/")).opts.body);
const optinLink = (text) => (text.match(/https:\/\/purplelink\.llc\/\.netlify\/functions\/newsletter-optin\?u=\S+/) || [])[0];

// ---------- who gets the line ----------

test("a Mac app order without the checkout notice (Managed Payments) gets an opt-in link and is not added", async () => {
  const res = await webhook(signed(order("evt_mp", "US", { product: "legroom" })));
  assert.equal((await res.json()).status, "delivered_by_blobs");
  const mail = mailOf();
  const link = optinLink(mail.text);
  assert.ok(link, "the text email carries the link");
  assert.ok(mail.html.includes(link.replace(/&/g, "&amp;")), "and the html one");
  assert.equal(nl.verifyNewsletterOptinToken(new URL(link).searchParams.get("u"), SECRET), "buyer@example.com");
  assert.equal(listed("buyer@example.com"), null, "an email line is not consent");
});

test("an EU buyer, whom a purchase may not add, gets the link too", async () => {
  await webhook(signed(order("evt_de", "DE", { product: "legroom", nl_notice: "1" })));
  assert.ok(optinLink(mailOf().text));
  assert.equal(listed("buyer@example.com"), null);
});

test("a buyer the purchase added, or who unsubscribed, gets no opt-in line", async () => {
  await webhook(signed(order("evt_us", "US", { product: "legroom", nl_notice: "1" })));
  assert.equal(listed("buyer@example.com").basis, "customer");
  assert.equal(optinLink(mailOf().text), undefined);

  store.clear(); calls = [];
  store.set(`${nl.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`, "2026-12-01T00:00:00Z");
  await webhook(signed(order("evt_un", "US", { product: "legroom", nl_notice: "1" })));
  assert.equal(optinLink(mailOf().text), undefined);
});

test("the offer only follows the enrollment results that leave a buyer off the list", () => {
  for (const r of ["added", "exists", "unsubscribed", "off", "not_paid", "no_email", "error", undefined]) {
    assert.deepEqual(nl.newsletterOptinOffer("a@example.com", SECRET, r), { text: "", html: "" }, String(r));
  }
  assert.deepEqual(nl.newsletterOptinOffer("a@example.com", "", "no_notice"), { text: "", html: "" });
  const o = nl.newsletterOptinOffer("a@example.com", SECRET, "no_notice");
  assert.doesNotMatch(o.text + o.html, /[—]|\p{Extended_Pictographic}|!/u);
});

// ---------- tokens ----------

test("an opt-in token is not an unsubscribe token, and the reverse", () => {
  const optTok = nl.newsletterOptinToken("a@example.com", SECRET);
  const unsubTok = nl.newsletterUnsubscribeToken("a@example.com", SECRET);
  assert.equal(nl.verifyNewsletterOptinToken(optTok, SECRET), "a@example.com");
  assert.equal(nl.verifyNewsletterOptinToken(unsubTok, SECRET), null);
  assert.equal(nl.verifyNewsletterUnsubscribeToken(optTok, SECRET), null);
  assert.equal(nl.verifyNewsletterOptinToken(optTok, "other"), null);
  const [enc, mac] = optTok.split(".");
  assert.equal(nl.verifyNewsletterOptinToken(`${Buffer.from("b@example.com").toString("base64url")}.${mac}`, SECRET), null);
  const flipped = mac.slice(0, -1) + (mac.endsWith("0") ? "1" : "0");
  assert.equal(nl.verifyNewsletterOptinToken(`${enc}.${flipped}`, SECRET), null);
});

// ---------- the endpoint ----------

const url = (tok) => `https://purplelink.llc/.netlify/functions/newsletter-optin?u=${encodeURIComponent(tok)}`;

test("opening the link (a GET, as mail scanners do) shows the button and adds no one", async () => {
  const tok = nl.newsletterOptinToken("buyer@example.com", SECRET);
  const res = await optin(new Request(url(tok)));
  assert.equal(res.status, 200);
  const body = await res.text();
  assert.match(body, /<form method="post"/);
  assert.equal(listed("buyer@example.com"), null);
});

test("pressing the button adds the address as confirmed and clears an old unsubscribe", async () => {
  store.set(`${nl.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`, "2026-12-01T00:00:00Z");
  const tok = nl.newsletterOptinToken("buyer@example.com", SECRET);
  const res = await optin(new Request(url(tok), { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: "" }));
  assert.equal(res.status, 200);
  assert.match(await res.text(), /You are on the list/);
  const rec = listed("buyer@example.com");
  assert.equal(rec.basis, "confirmed");
  assert.equal(rec.source, "purchase-email-optin");
  assert.equal(store.get(`${nl.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`), undefined);
});

test("a bad token or an unsubscribe token adds no one", async () => {
  for (const tok of ["bogus.token", nl.newsletterUnsubscribeToken("buyer@example.com", SECRET), ""]) {
    const res = await optin(new Request(url(tok), { method: "POST", body: "" }));
    assert.equal(res.status, 200);
  }
  assert.equal([...store.keys()].filter((k) => k.startsWith(`${nl.NEWSLETTER_STORE}/`)).length, 0);
});

test("other methods are refused", async () => {
  assert.equal((await optin(new Request(url("x"), { method: "PUT", body: "" }))).status, 405);
});
