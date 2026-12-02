// The Purplelink newsletter: buyer enrollment rules (netlify/lib/newsletter.mjs), the signup endpoint, the one-click
// unsubscribe, the confirm-signup newsletter branch, and the stripe-webhook hook. Blobs, Resend and Modal are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/newsletter.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const blobs = new Map();
const storeFor = (name) => ({
  get: async (k) => blobs.get(`${name}/${k}`) ?? null,
  set: async (k, v) => { blobs.set(`${name}/${k}`, v); },
  setJSON: async (k, v) => { blobs.set(`${name}/${k}`, v); },
  delete: async (k) => { blobs.delete(`${name}/${k}`); },
});
const blobsModule = { getStore: storeFor };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const SECRET = "unit-test-secret";
process.env.SUBSCRIBE_SECRET = SECRET;
process.env.RESEND_API_KEY = "re_dummy";
process.env.STRIPE_WEBHOOK_SECRET = "whsec_test";
process.env.BACKEND_WEBHOOK_SECRET = "backend";
globalThis.Netlify = { env: { get: (k) => process.env[k] } };

const lib = await import("../lib/newsletter.mjs");
const { emailHash } = await import("../lib/followup.mjs");
const signup = (await import("../functions/newsletter-signup.mjs")).default;
const unsubscribe = (await import("../functions/newsletter-unsubscribe.mjs")).default;
const confirm = (await import("../functions/confirm-signup.mjs")).default;
const webhook = (await import("../functions/stripe-webhook.mjs")).default;

const fn = "https://purplelink.llc/.netlify/functions";
let sent;
let calls;
beforeEach(() => {
  blobs.clear();
  sent = [];
  calls = [];
  delete process.env.NEWSLETTER_BUYER_OPTOUT;
  globalThis.fetch = async (url, init = {}) => {
    const u = String(url);
    calls.push({ url: u, init });
    if (u.startsWith("https://api.resend.com/")) {
      sent.push(JSON.parse(init.body));
      return new Response("{}", { status: 200 });
    }
    return new Response(JSON.stringify({ tokens: ["tok"] }), { status: 200 });
  };
});

const stores = () => ({ list: storeFor(lib.NEWSLETTER_STORE), unsub: storeFor(lib.NEWSLETTER_UNSUB_STORE), followup: storeFor(lib.FOLLOWUP_SUPPRESSED_STORE) });
const listed = (email) => JSON.parse(blobs.get(`${lib.NEWSLETTER_STORE}/${emailHash(email)}`) || "null");
const session = (over = {}) => ({
  payment_status: "paid", amount_total: 900,
  customer_details: { email: "Buyer@Example.com", address: { country: "US" } }, metadata: { nl_notice: "1" }, ...over,
});

// ---------- library ----------

test("a paid US buyer is added as a customer, lowercased", async () => {
  assert.equal(await lib.enrollBuyer(session(), "paper-review-standard", stores()), "added");
  const rec = listed("buyer@example.com");
  assert.equal(rec.basis, "customer");
  assert.equal(rec.email, "buyer@example.com");
  assert.equal(rec.country, "US");
  assert.equal(rec.source, "purchase:paper-review-standard");
  assert.equal(await lib.enrollBuyer(session(), "x", stores()), "exists");
});

test("EU, UK, Swiss and unknown-country buyers are never added by a purchase", async () => {
  for (const country of ["DE", "GB", "CH", "NO", "fr", "", undefined, "USA"]) {
    const s = session({ customer_details: { email: "eu@example.com", address: { country } } });
    assert.equal(await lib.enrollBuyer(s, "p", stores()), "country", String(country));
  }
  assert.equal(await lib.enrollBuyer(session({ customer_details: { email: "eu@example.com" } }), "p", stores()), "country");
  assert.equal(listed("eu@example.com"), null);
});

test("free, unpaid and email-less orders are skipped", async () => {
  assert.equal(await lib.enrollBuyer(session({ amount_total: 0 }), "p", stores()), "not_paid");
  assert.equal(await lib.enrollBuyer(session({ payment_status: "no_payment_required", amount_total: 0 }), "p", stores()), "not_paid");
  assert.equal(await lib.enrollBuyer(session({ payment_status: "unpaid" }), "p", stores()), "not_paid");
  assert.equal(await lib.enrollBuyer(session({ customer_details: { address: { country: "US" } } }), "p", stores()), "no_email");
  assert.equal(await lib.enrollBuyer(null, "p", stores()), "not_paid");
});

test("a session that never showed the checkout notice is not added", async () => {
  assert.equal(await lib.enrollBuyer(session({ metadata: {} }), "p", stores()), "no_notice");
  assert.equal(await lib.enrollBuyer(session({ metadata: { nl_notice: "0" } }), "p", stores()), "no_notice");
  assert.equal(await lib.enrollBuyer(session({ metadata: undefined }), "p", stores()), "no_notice");
  assert.equal(listed("buyer@example.com"), null);
});

test("an unsubscribed or follow-up-suppressed address is not added back", async () => {
  blobs.set(`${lib.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`, "2026-11-01");
  assert.equal(await lib.enrollBuyer(session(), "p", stores()), "unsubscribed");
  blobs.clear();
  blobs.set(`${lib.FOLLOWUP_SUPPRESSED_STORE}/${emailHash("buyer@example.com")}`, "1");
  assert.equal(await lib.enrollBuyer(session(), "p", stores()), "unsubscribed");
  assert.equal(listed("buyer@example.com"), null);
});

test("the kill switch stops enrollment", async () => {
  assert.equal(await lib.enrollBuyer(session(), "p", stores(), { NEWSLETTER_BUYER_OPTOUT: "OFF" }), "off");
  assert.equal(listed("buyer@example.com"), null);
});

test("unsubscribe tokens round-trip and reject tampering", () => {
  const t = lib.newsletterUnsubscribeToken("a@example.com", SECRET);
  assert.equal(lib.verifyNewsletterUnsubscribeToken(t, SECRET), "a@example.com");
  assert.equal(lib.verifyNewsletterUnsubscribeToken(t, "other-secret"), null);
  const [enc, mac] = t.split(".");
  const other = Buffer.from("b@example.com").toString("base64url");
  assert.equal(lib.verifyNewsletterUnsubscribeToken(`${other}.${mac}`, SECRET), null);
  const flipped = mac.slice(0, -1) + (mac.endsWith("0") ? "1" : "0");
  assert.equal(lib.verifyNewsletterUnsubscribeToken(`${enc}.${flipped}`, SECRET), null);
  const followupStyle = createHmac("sha256", SECRET).update("a@example.com").digest("hex").slice(0, 32);
  assert.equal(lib.verifyNewsletterUnsubscribeToken(`${enc}.${followupStyle}`, SECRET), null);
  assert.equal(lib.verifyNewsletterUnsubscribeToken("", SECRET), null);
  assert.equal(lib.verifyNewsletterUnsubscribeToken(t, ""), null);
});

test("a confirmed signup clears an earlier unsubscribe and upgrades a buyer record", async () => {
  await lib.enrollBuyer(session(), "paper-review-standard", stores());
  await lib.unsubscribeNewsletter("buyer@example.com", stores());
  assert.equal(listed("buyer@example.com"), null);
  assert.ok(blobs.get(`${lib.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`));
  assert.equal(await lib.addConfirmedSubscriber("buyer@example.com", "/guides/", stores()), "added");
  assert.equal(listed("buyer@example.com").basis, "confirmed");
  assert.equal(blobs.get(`${lib.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`), undefined);

  blobs.clear();
  await lib.enrollBuyer(session(), "paper-review-standard", stores());
  assert.equal(await lib.addConfirmedSubscriber("buyer@example.com", "/x/", stores()), "exists");
  const rec = listed("buyer@example.com");
  assert.equal(rec.basis, "confirmed");
  assert.equal(rec.source, "purchase:paper-review-standard");
  assert.ok(rec.confirmedAt);
});

// ---------- signup endpoint ----------

const signupPost = (body, ip = "203.0.113.9", headers = {}) => signup(new Request(`${fn}/newsletter-signup`, {
  method: "POST", headers: { "content-type": "application/json", "x-nf-client-connection-ip": ip, ...headers }, body: JSON.stringify(body),
}));

test("signup sends a confirmation and stores nothing", async () => {
  const res = await signupPost({ email: "New@Example.com", page: "/guides/latex/?utm=x" });
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { ok: true, confirm: true });
  assert.equal(sent.length, 1);
  assert.deepEqual(sent[0].to, ["new@example.com"]);
  assert.match(sent[0].text, /confirm-signup\?t=/);
  assert.equal(listed("new@example.com"), null);
  assert.equal([...blobs.keys()].filter((k) => k.startsWith(`${lib.NEWSLETTER_STORE}/`)).length, 0);
});

test("signup rejects bad input, honeypots and other origins", async () => {
  assert.equal((await signupPost({ email: "not-an-email" })).status, 400);
  const bot = await signupPost({ email: "bot@example.com", website: "http://spam" });
  assert.equal(bot.status, 200);
  assert.equal(sent.length, 0);
  assert.equal((await signupPost({ email: "a@example.com" }, "203.0.113.9", { origin: "https://evil.example" })).status, 403);
  const get = await signup(new Request(`${fn}/newsletter-signup`));
  assert.equal(get.status, 405);
});

test("an already confirmed address gets no second email", async () => {
  await lib.addConfirmedSubscriber("done@example.com", "/", stores());
  const res = await signupPost({ email: "done@example.com" });
  assert.deepEqual(await res.json(), { ok: true, already: true });
  assert.equal(sent.length, 0);
});

test("signup is rate limited per address", async () => {
  for (let i = 0; i < 3; i++) assert.equal((await signupPost({ email: "rl@example.com" }, `198.51.100.${i}`)).status, 200);
  assert.equal((await signupPost({ email: "rl@example.com" }, "198.51.100.50")).status, 429);
});

// ---------- confirm-signup newsletter branch ----------

test("confirming the emailed link puts the address on the list", async () => {
  blobs.set(`${lib.NEWSLETTER_UNSUB_STORE}/${emailHash("new@example.com")}`, "2026-10-01");
  await signupPost({ email: "new@example.com", page: "/guides/" });
  const link = sent[0].text.match(/https:\/\/\S+confirm-signup\?t=\S+/)[0];
  const t = new URL(link).searchParams.get("t");
  const getPage = await confirm(new Request(`${fn}/confirm-signup?t=${encodeURIComponent(t)}`));
  assert.equal(getPage.status, 200);
  assert.equal(listed("new@example.com"), null, "a GET alone must not subscribe");
  const res = await confirm(new Request(`${fn}/confirm-signup`, {
    method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ t }).toString(),
  }));
  assert.equal(res.status, 200);
  assert.match(await res.text(), /newsletter-unsubscribe\?u=/);
  const rec = listed("new@example.com");
  assert.equal(rec.basis, "confirmed");
  assert.equal(rec.source, "signup:/guides/");
  assert.equal(blobs.get(`${lib.NEWSLETTER_UNSUB_STORE}/${emailHash("new@example.com")}`), undefined);
});

// ---------- unsubscribe endpoint ----------

const unsubUrl = (u) => `${fn}/newsletter-unsubscribe?u=${encodeURIComponent(u)}`;
const formHeaders = { "Content-Type": "application/x-www-form-urlencoded" };

test("a GET (as a mail scanner sends) shows the button and unsubscribes no one", async () => {
  for (const method of ["GET", "HEAD"]) {
    blobs.clear();
    await lib.enrollBuyer(session(), "p", stores());
    const before = blobs.size;
    const u = lib.newsletterUnsubscribeToken("buyer@example.com", SECRET);
    const res = await unsubscribe(new Request(unsubUrl(u), { method }));
    assert.equal(res.status, 200, method);
    if (method === "GET") {
      const html = await res.text();
      assert.match(html, /<form method="post" action="\/\.netlify\/functions\/newsletter-unsubscribe\?u=/);
      assert.ok(html.includes(encodeURIComponent(u)));
      assert.doesNotMatch(html, /You are unsubscribed/);
    }
    assert.ok(listed("buyer@example.com"), method);
    assert.equal(blobs.size, before, method);
  }
});

test("the button's form POST and an RFC 8058 one-click POST both unsubscribe and store a suppression", async () => {
  for (const kind of ["form", "one-click"]) {
    blobs.clear();
    await lib.enrollBuyer(session(), "p", stores());
    const u = lib.newsletterUnsubscribeToken("buyer@example.com", SECRET);
    const body = kind === "one-click" ? "List-Unsubscribe=One-Click" : "";
    const res = await unsubscribe(new Request(unsubUrl(u), { method: "POST", headers: formHeaders, body }));
    assert.equal(res.status, 200, kind);
    if (kind === "one-click") assert.deepEqual(await res.json(), { ok: true });
    else assert.match(await res.text(), /You are unsubscribed/);
    assert.equal(listed("buyer@example.com"), null, kind);
    assert.ok(blobs.get(`${lib.NEWSLETTER_UNSUB_STORE}/${emailHash("buyer@example.com")}`), kind);
    assert.equal(await lib.enrollBuyer(session(), "p", stores()), "unsubscribed", kind);
  }
});

test("a bad token changes nothing on GET or POST but still shows the page", async () => {
  await lib.enrollBuyer(session(), "p", stores());
  const before = blobs.size;
  const get = await unsubscribe(new Request(unsubUrl("bogus.token")));
  assert.equal(get.status, 200);
  const post = await unsubscribe(new Request(unsubUrl("bogus.token"), { method: "POST", headers: formHeaders, body: "" }));
  assert.equal(post.status, 200);
  assert.match(await post.text(), /You are unsubscribed/);
  const one = await unsubscribe(new Request(unsubUrl("bogus.token"),
    { method: "POST", headers: formHeaders, body: "List-Unsubscribe=One-Click" }));
  assert.deepEqual(await one.json(), { ok: true });
  assert.equal(blobs.size, before);
  assert.ok(listed("buyer@example.com"));
});

// ---------- stripe-webhook hook ----------

function signed(event) {
  const body = JSON.stringify(event);
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", process.env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return new Request(`${fn}/stripe-webhook`, { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body });
}
const completed = (country, over = {}) => ({
  id: `evt_${country}`, type: "checkout.session.completed",
  data: { object: { id: `cs_live_nl_${country}_abcdefghij`, status: "complete", payment_status: "paid", amount_total: 900,
    amount_subtotal: 900, customer_details: { email: "reviewee@example.com", address: { country } },
    metadata: { product: "paper-review-standard", nl_notice: "1" }, ...over } },
});

test("a paid US Paper Review order enrolls the buyer and still registers the order", async () => {
  const res = await webhook(signed(completed("US")));
  assert.equal(res.status, 200);
  assert.equal(calls.filter((c) => c.url.includes("/paper-review/register-token")).length, 1);
  assert.equal(listed("reviewee@example.com").source, "purchase:paper-review-standard");
});

test("a German order registers but is not enrolled", async () => {
  const res = await webhook(signed(completed("DE")));
  assert.equal(res.status, 200);
  assert.equal(calls.filter((c) => c.url.includes("/paper-review/register-token")).length, 1);
  assert.equal(listed("reviewee@example.com"), null);
});

test("the kill switch keeps the webhook from enrolling", async () => {
  process.env.NEWSLETTER_BUYER_OPTOUT = "off";
  await webhook(signed(completed("US")));
  assert.equal(listed("reviewee@example.com"), null);
});

test("a US order whose session carried no notice flag (managed or fallback) registers but is not enrolled", async () => {
  const res = await webhook(signed(completed("US", { metadata: { product: "paper-review-standard" } })));
  assert.equal(res.status, 200);
  assert.equal(calls.filter((c) => c.url.includes("/paper-review/register-token")).length, 1);
  assert.equal(listed("reviewee@example.com"), null);
});
