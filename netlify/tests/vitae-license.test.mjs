// Tests for vitae-license.mjs: key recovery by email and the limited billing portal.
// Stripe, Resend and Netlify Blobs are stubbed; a throwaway Ed25519 key signs the keys.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/vitae-license.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync, verify } from "node:crypto";

const blobs = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => blobs.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { blobs.set(`${name}/${k}`, v); },
  }),
};
// `exports` on newer Node (Node 26 rejects both together), `namedExports` on Node 22.
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const PEM = privateKey.export({ type: "pkcs8", format: "pem" });
const env = { STRIPE_SECRET_KEY: "sk_test_dummy", VITAE_LICENSE_PRIVATE_KEY: PEM, RESEND_API_KEY: "re_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const { default: handler, portalToken, verifyPortalToken } = await import("../functions/vitae-license.mjs");

const NOW = Math.floor(Date.now() / 1000);
const plusSub = (id, status, product = "vitae-plus-monthly", interval = "month") => ({
  id, status, metadata: { product }, current_period_end: NOW + 20 * 86400,
  customer: "cus_1", items: { data: [{ price: { recurring: { interval } } }] },
});

let calls;
let stripe;   // path -> JSON body
let resendStatus;

beforeEach(() => {
  blobs.clear();
  calls = [];
  resendStatus = 200;
  stripe = {};
  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url);
    calls.push({ url: u, opts });
    if (u.startsWith("https://api.resend.com/")) return new Response("{}", { status: resendStatus });
    if (u.startsWith("https://api.stripe.com/v1")) {
      const path = u.slice("https://api.stripe.com/v1".length);
      if (path === "/billing_portal/configurations") return new Response(JSON.stringify({ id: "bpc_limited" }), { status: 200 });
      if (path === "/billing_portal/sessions") {
        return new Response(JSON.stringify({ url: "https://billing.stripe.com/p/session/test" }), { status: 200 });
      }
      for (const [prefix, body] of Object.entries(stripe)) {
        if (path.startsWith(prefix)) return new Response(JSON.stringify(body), { status: 200 });
      }
      return new Response(JSON.stringify({ data: [] }), { status: 200 });
    }
    throw new Error(`Unexpected fetch to ${u}`);
  };
});

// Background work (context.waitUntil) is collected and awaited, as Netlify would finish it.
let pending = [];
async function post(body, ip = "198.51.100.7") {
  const res = await handler(new Request("https://purplelink.llc/.netlify/functions/vitae-license", {
    method: "POST",
    headers: { "content-type": "application/json", "x-nf-client-connection-ip": ip },
    body: JSON.stringify(body),
  }), { waitUntil: (p) => pending.push(p) });
  await Promise.all(pending.splice(0));
  return res;
}

function get(pathAndQuery, ip = "198.51.100.9") {
  return handler(new Request(`https://purplelink.llc/.netlify/functions/vitae-license${pathAndQuery}`, {
    headers: { "x-nf-client-connection-ip": ip },
  }), {});
}

const resendCalls = () => calls.filter((c) => c.url.startsWith("https://api.resend.com/"));

function keyFromEmail(call) {
  const text = JSON.parse(call.opts.body).text;
  const m = text.match(/VP2-[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/);
  assert.ok(m, "the email contains a key");
  return m[0];
}

test("recover emails a verifiable key for a live subscription, to that address only", async () => {
  stripe["/customers?email="] = { data: [{ id: "cus_1" }] };
  stripe["/subscriptions?customer=cus_1"] = { data: [plusSub("sub_live", "trialing")] };
  const res = await post({ recover: "Buyer@Example.com" });
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { status: "sent_if_found" });
  const sent = resendCalls();
  assert.equal(sent.length, 1);
  assert.deepEqual(JSON.parse(sent[0].opts.body).to, ["Buyer@Example.com"]);
  const key = keyFromEmail(sent[0]);
  const [payload, sig] = key.slice(4).split(".");
  assert.ok(verify(null, Buffer.from(payload, "base64url"), publicKey, Buffer.from(sig, "base64url")));
  const decoded = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
  assert.deepEqual(Object.keys(decoded), ["exp", "iat", "id", "p", "plan", "v"]);
  assert.equal(decoded.plan, "monthly");
  // The mapping is restored so the recovered key can refresh.
  assert.ok(blobs.get(`vitae-plus/${decoded.id}`)?.includes("sub_live"));
});

test("recover answers the same and sends nothing when nothing matches", async () => {
  stripe["/customers?email="] = { data: [{ id: "cus_1" }] };
  stripe["/subscriptions?customer=cus_1"] = { data: [plusSub("sub_old", "canceled"), plusSub("sub_x", "active", "digest-pro")] };
  const res = await post({ recover: "nobody@example.com" });
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { status: "sent_if_found" });
  assert.equal(resendCalls().length, 0);
});

test("recover rejects a malformed address and limits requests per address", async () => {
  assert.equal((await post({ recover: "not-an-email" })).status, 400);
  for (let i = 0; i < 3; i++) assert.equal((await post({ recover: "a@b.co" }, `198.51.100.${20 + i}`)).status, 200);
  assert.equal((await post({ recover: "A@B.co" }, "198.51.100.40")).status, 429, "the per-address limit ignores case");
});

test("recover answers the same even when the email fails", async () => {
  stripe["/customers?email="] = { data: [{ id: "cus_1" }] };
  stripe["/subscriptions?customer=cus_1"] = { data: [plusSub("sub_live", "active", "vitae-plus-annual", "year")] };
  resendStatus = 500;
  const res = await post({ recover: "buyer@example.com" });
  assert.equal(res.status, 200, "no status difference reveals a subscriber");
  assert.deepEqual(await res.json(), { status: "sent_if_found" });
});

test("manage emails a portal link to the Stripe customer's own address, not the caller", async () => {
  blobs.set("vitae-plus/0123456789abcdef", JSON.stringify({ subscription: "sub_live", plan: "monthly" }));
  stripe["/subscriptions/sub_live"] = plusSub("sub_live", "active");
  stripe["/customers/cus_1"] = { id: "cus_1", email: "owner@example.com" };
  const res = await post({ manage: "0123456789abcdef" });
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { status: "emailed" });
  const mail = JSON.parse(resendCalls()[0].opts.body);
  assert.deepEqual(mail.to, ["owner@example.com"]);
  const link = mail.text.match(/https:\/\/purplelink\.llc\/\.netlify\/functions\/vitae-license\/portal\/\S+/)[0];
  assert.equal(new URL(link).search, "", "the token is in the path, never the query");
  assert.equal(calls.filter((c) => c.url.endsWith("/billing_portal/sessions")).length, 0, "no portal until the link is used");

  // Opening the link creates a limited portal session and redirects to it.
  const opened = await get(new URL(link).pathname.replace("/.netlify/functions/vitae-license", ""));
  assert.equal(opened.status, 302);
  assert.equal(opened.headers.get("location"), "https://billing.stripe.com/p/session/test");
  const config = calls.find((c) => c.url.endsWith("/billing_portal/configurations"));
  const params = new URLSearchParams(config.opts.body);
  assert.equal(params.get("features[customer_update][enabled]"), "false");
  assert.equal(params.get("features[subscription_update][enabled]"), "false");
  assert.equal(params.get("features[subscription_cancel][mode]"), "at_period_end");
  const session = calls.find((c) => c.url.endsWith("/billing_portal/sessions"));
  assert.equal(new URLSearchParams(session.opts.body).get("configuration"), "bpc_limited");
  assert.equal(new URLSearchParams(session.opts.body).get("customer"), "cus_1");
});

test("portal tokens are bound to the customer, signed and expire", () => {
  const now = Math.floor(Date.now() / 1000);
  const t = portalToken("cus_ABC123", now + 60, PEM);
  assert.equal(verifyPortalToken(t, PEM, now), "cus_ABC123");
  assert.equal(verifyPortalToken(t, PEM, now + 61), null, "expired");
  const [c, e, sig] = t.split(".");
  assert.equal(verifyPortalToken(`cus_OTHER99.${e}.${sig}`, PEM, now), null, "other customer");
  assert.equal(verifyPortalToken(`${c}.${Number(e) + 1000}.${sig}`, PEM, now), null, "extended expiry");
  const otherPem = generateKeyPairSync("ed25519").privateKey.export({ type: "pkcs8", format: "pem" });
  assert.equal(verifyPortalToken(t, otherPem, now), null, "other secret");
  assert.equal(verifyPortalToken("garbage", PEM, now), null);
});

test("a bad or expired portal link goes to the help page and opens nothing", async () => {
  const res = await get("/portal/cus_ABC123.1000000000.bad");
  assert.equal(res.status, 302);
  assert.equal(res.headers.get("location"), "https://purplelink.llc/vitae/plus/manage/");
  assert.equal(calls.filter((c) => c.url.includes("billing_portal")).length, 0);
});

test("the portal refuses rather than opening an unrestricted session", async () => {
  const base = globalThis.fetch;
  globalThis.fetch = async (url, opts) =>
    String(url).endsWith("/billing_portal/configurations") ? new Response("{}", { status: 400 }) : base(url, opts);
  const token = portalToken("cus_ABC123", Math.floor(Date.now() / 1000) + 600, PEM);
  const res = await get(`/portal/${encodeURIComponent(token)}`);
  assert.equal(res.headers.get("location"), "https://purplelink.llc/vitae/plus/manage/");
  assert.equal(calls.filter((c) => c.url.endsWith("/billing_portal/sessions")).length, 0);
});

test("manage emails each subscriber at most 3 times a day", async () => {
  blobs.set("vitae-plus/0123456789abcdef", JSON.stringify({ subscription: "sub_live", plan: "monthly" }));
  stripe["/subscriptions/sub_live"] = plusSub("sub_live", "active");
  stripe["/customers/cus_1"] = { id: "cus_1", email: "owner@example.com" };
  for (let i = 0; i < 3; i++) assert.equal((await post({ manage: "0123456789abcdef" }, `198.51.100.${60 + i}`)).status, 200);
  assert.equal((await post({ manage: "0123456789abcdef" }, "198.51.100.70")).status, 429);
  assert.equal(resendCalls().length, 3);
});

// ---- Mac Suite: a one-time payment that carries a lifetime Vitae key ----

const suiteSession = (over = {}) => ({
  id: "cs_live_suite1234567890", mode: "payment", status: "complete", payment_status: "paid",
  metadata: { product: "app-suite" }, customer_details: { email: "buyer@example.com" }, subscription: null, ...over,
});

function decodeKey(key) {
  const [payload, sig] = key.slice(4).split(".");
  assert.ok(verify(null, Buffer.from(payload, "base64url"), publicKey, Buffer.from(sig, "base64url")), "signature verifies");
  return JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
}

test("a paid Mac Suite session issues a verifiable lifetime key in the app's v2 format", async () => {
  stripe["/checkout/sessions/cs_live_suite1234567890"] = suiteSession();
  const res = await get("?session_id=cs_live_suite1234567890");
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.plan, "lifetime");
  assert.equal(body.email, "buyer@example.com");
  const decoded = decodeKey(body.key);
  assert.deepEqual(Object.keys(decoded), ["exp", "iat", "id", "p", "plan", "v"]);
  assert.equal(decoded.p, "vitae-plus");
  assert.equal(decoded.v, 2);
  assert.equal(decoded.plan, "lifetime");
  assert.match(decoded.id, /^[0-9a-f]{16}$/);
  const years = (decoded.exp - decoded.iat) / (365 * 86400);
  assert.ok(years > 99 && years < 101, `expires in ${years} years`);
  // Same session, same id: opening the page again never mints a different identity.
  const again = decodeKey((await (await get("?session_id=cs_live_suite1234567890", "198.51.100.10")).json()).key);
  assert.equal(again.id, decoded.id);
});

test("an unpaid Mac Suite session is refused, and other one-time products get no key", async () => {
  stripe["/checkout/sessions/cs_live_unpaid1234567"] = suiteSession({ id: "cs_live_unpaid1234567", payment_status: "unpaid", status: "open" });
  assert.equal((await get("?session_id=cs_live_unpaid1234567")).status, 402);
  stripe["/checkout/sessions/cs_live_other12345678"] = suiteSession({ id: "cs_live_other12345678", metadata: { product: "moderntex" } });
  assert.equal((await get("?session_id=cs_live_other12345678")).status, 404);
});

test("a custom bundle that names Vitae Plus issues the lifetime key; one that does not gets none", async () => {
  stripe["/checkout/sessions/cs_live_bundle12345678"] = suiteSession({ id: "cs_live_bundle12345678", metadata: { product: "bundle-3", apps: "moderntex,legroom,vitae-plus" } });
  const res = await get("?session_id=cs_live_bundle12345678", "198.51.100.31");
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.plan, "lifetime");
  assert.equal(decodeKey(body.key).p, "vitae-plus");
  stripe["/checkout/sessions/cs_live_bundle87654321"] = suiteSession({ id: "cs_live_bundle87654321", metadata: { product: "bundle-2", apps: "moderntex,legroom" } });
  assert.equal((await get("?session_id=cs_live_bundle87654321", "198.51.100.32")).status, 404);
  // The pick count must match the product, or the apps list is ignored.
  stripe["/checkout/sessions/cs_live_bundlebad12345"] = suiteSession({ id: "cs_live_bundlebad12345", metadata: { product: "bundle-2", apps: "moderntex,legroom,vitae-plus" } });
  assert.equal((await get("?session_id=cs_live_bundlebad12345", "198.51.100.33")).status, 404);
});

test("a lifetime key has no refresh mapping and nothing to manage", async () => {
  stripe["/checkout/sessions/cs_live_suite1234567890"] = suiteSession();
  const { key } = await (await get("?session_id=cs_live_suite1234567890")).json();
  const { id } = decodeKey(key);
  assert.equal((await get(`?refresh=${id}`)).status, 404);
  assert.equal((await post({ manage: id })).status, 404);
});

test("recover includes lifetime keys for Mac Suite purchases made with that address", async () => {
  stripe["/customers?email="] = { data: [] };
  stripe["/checkout/sessions?customer_details"] = { data: [suiteSession(), suiteSession({ id: "cs_live_refunded12345", payment_status: "unpaid" })] };
  const res = await post({ recover: "buyer@example.com" });
  assert.equal(res.status, 200);
  const sent = resendCalls();
  assert.equal(sent.length, 1);
  const body = JSON.parse(sent[0].opts.body);
  assert.deepEqual(body.to, ["buyer@example.com"]);
  assert.match(body.text, /Vitae license key/);
  assert.match(body.text, /does not expire/);
  assert.doesNotMatch(body.text, /renews the key by itself/);
  const keys = body.text.match(/VP2-[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g);
  assert.equal(keys.length, 1);
  assert.equal(decodeKey(keys[0]).plan, "lifetime");
});

// ---- refunded or disputed Suite orders (netlify/lib/refunds.mjs) ----

test("a refunded Mac Suite session gets no lifetime key", async () => {
  stripe["/checkout/sessions/cs_live_suiterefund1234"] = suiteSession({ id: "cs_live_suiterefund1234", payment_intent: "pi_suiterefund" });
  blobs.set("refunds/pi:pi_suiterefund", JSON.stringify({ reason: "refund" }));
  const res = await get("?session_id=cs_live_suiterefund1234", "198.51.100.41");
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error, "refunded");
  assert.equal(body.key, undefined);
});

test("recover leaves out the lifetime key of a disputed Suite purchase", async () => {
  stripe["/customers?email="] = { data: [] };
  stripe["/checkout/sessions?customer_details"] = { data: [suiteSession({ payment_intent: "pi_suitedispute" })] };
  blobs.set("refunds/pi:pi_suitedispute", JSON.stringify({ reason: "dispute" }));
  await post({ recover: "buyer@example.com" });
  for (const c of resendCalls()) assert.doesNotMatch(JSON.parse(c.opts.body).text, /VP2-/);
});

// ---- Vitae bought alone: $24.99 once ("vitae", 2026-12-19) ----

const vitaeSession = (over = {}) => suiteSession({ id: "cs_live_vitae12345678", metadata: { product: "vitae" }, ...over });

test("a paid one-time Vitae session issues the same lifetime v2 key a Suite buyer gets", async () => {
  stripe["/checkout/sessions/cs_live_vitae12345678"] = vitaeSession();
  const res = await get("?session_id=cs_live_vitae12345678", "198.51.100.60");
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.plan, "lifetime");
  const decoded = decodeKey(body.key);
  assert.deepEqual(Object.keys(decoded), ["exp", "iat", "id", "p", "plan", "v"]);
  assert.equal(decoded.p, "vitae-plus");
  assert.equal(decoded.plan, "lifetime");
  assert.equal(decoded.v, 2);
  const years = (decoded.exp - decoded.iat) / (365 * 86400);
  assert.ok(years > 99 && years < 101, `expires in ${years} years`);
  assert.match(body.key, /^VP2-/);
});

test("an unpaid one-time Vitae session is refused with 402 and no key", async () => {
  stripe["/checkout/sessions/cs_live_vitaeunpaid1234"] = vitaeSession({ id: "cs_live_vitaeunpaid1234", payment_status: "unpaid", status: "open" });
  const res = await get("?session_id=cs_live_vitaeunpaid1234", "198.51.100.61");
  assert.equal(res.status, 402);
  assert.equal((await res.json()).key, undefined);
});

test("a 100%-off Vitae order (no_payment_required, $0) gets its key; a non-zero total with that status does not", async () => {
  stripe["/checkout/sessions/cs_live_vitaefree12345"] = vitaeSession({ id: "cs_live_vitaefree12345", payment_status: "no_payment_required", amount_total: 0 });
  const res = await get("?session_id=cs_live_vitaefree12345", "198.51.100.63");
  assert.equal(res.status, 200);
  assert.equal(decodeKey((await res.json()).key).plan, "lifetime");
  stripe["/checkout/sessions/cs_live_vitaeodd123456"] = vitaeSession({ id: "cs_live_vitaeodd123456", payment_status: "no_payment_required", amount_total: 2499 });
  assert.equal((await get("?session_id=cs_live_vitaeodd123456", "198.51.100.64")).status, 402);
  stripe["/checkout/sessions/cs_live_vitaefreeopen12"] = vitaeSession({ id: "cs_live_vitaefreeopen12", payment_status: "no_payment_required", amount_total: 0, status: "open" });
  assert.equal((await get("?session_id=cs_live_vitaefreeopen12", "198.51.100.65")).status, 402);
});

test("recover includes the key of a 100%-off Vitae order", async () => {
  stripe["/customers?email="] = { data: [] };
  stripe["/checkout/sessions?customer_details"] = { data: [vitaeSession({ id: "cs_live_vitaefree12345", payment_status: "no_payment_required", amount_total: 0 })] };
  assert.equal((await post({ recover: "buyer@example.com" })).status, 200);
  const keys = JSON.parse(resendCalls()[0].opts.body).text.match(/VP2-[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g);
  assert.equal(keys.length, 1);
});

test("a refunded one-time Vitae session gets no key, and recover leaves it out like a Suite refund", async () => {
  stripe["/checkout/sessions/cs_live_vitaerefund1234"] = vitaeSession({ id: "cs_live_vitaerefund1234", payment_intent: "pi_vitaerefund" });
  blobs.set("refunds/pi:pi_vitaerefund", JSON.stringify({ reason: "refund" }));
  const res = await get("?session_id=cs_live_vitaerefund1234", "198.51.100.62");
  assert.equal(res.status, 403);
  assert.equal((await res.json()).error, "refunded");
  stripe["/customers?email="] = { data: [] };
  stripe["/checkout/sessions?customer_details"] = { data: [vitaeSession({ id: "cs_live_vitaerefund1234", payment_intent: "pi_vitaerefund" })] };
  await post({ recover: "buyer@example.com" });
  for (const c of resendCalls()) assert.doesNotMatch(JSON.parse(c.opts.body).text, /VP2-/);
});

test("recover emails the key of a paid one-time Vitae purchase", async () => {
  stripe["/customers?email="] = { data: [] };
  stripe["/checkout/sessions?customer_details"] = { data: [vitaeSession()] };
  assert.equal((await post({ recover: "buyer@example.com" })).status, 200);
  const body = JSON.parse(resendCalls()[0].opts.body);
  assert.match(body.text, /Vitae license key/);
  assert.equal(body.text.match(/VP2-[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g).length, 1);
  assert.doesNotMatch(body.text, /renews the key by itself/);
});

test("recovery emails name the tab's old name too, for subscriptions alone and with a lifetime key, in text and HTML", async () => {
  for (const [i, sessions] of [[], [suiteSession()]].entries()) {
    calls = [];
    stripe["/customers?email="] = { data: [{ id: "cus_1" }] };
    stripe["/subscriptions?customer=cus_1"] = { data: [plusSub("sub_live", "active")] };
    stripe["/checkout/sessions?customer_details"] = { data: sessions };
    await post({ recover: `tab${i}@example.com` }, `198.51.100.${90 + i}`);
    const body = JSON.parse(resendCalls()[0].opts.body);
    assert.equal(new Set(body.text.match(/VP2-[\w.-]+/g)).size, 1 + sessions.length);
    for (const part of [body.text, body.html]) assert.match(part, /then License \(called Vitae Plus before version 1\.16\), paste the key and click Unlock/);
  }
});
