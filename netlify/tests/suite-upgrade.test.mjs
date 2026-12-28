// ModernTex owners upgrade to the Mac Suite (netlify/lib/suite-upgrade.mjs) and the fixed-price Research Suite
// (netlify/lib/bundles.mjs). Keys are signed with a throwaway Ed25519 key; Stripe, Resend and Blobs are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/suite-upgrade.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac, generateKeyPairSync, sign as edSign } from "node:crypto";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    list: async () => ({ blobs: [...store.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
    getWithMetadata: async (k) => (store.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const jwk = privateKey.export({ format: "jwk" });
const pubB64 = Buffer.from(publicKey.export({ format: "jwk" }).x, "base64url").toString("base64");
const b64 = (s) => Buffer.from(s.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString("base64");
const env = {
  STRIPE_SECRET_KEY: "sk_test_dummy", STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", RESEND_API_KEY: "re_dummy",
  MODERNTEX_LICENSE_PRIVATE_KEY: Buffer.from(jwk.d, "base64url").toString("base64"), MODERNTEX_LICENSE_PUBLIC_KEY: pubB64,
  PURPLELINK_LICENSE_PRIVATE_KEY: b64(jwk.d), PURPLELINK_LICENSE_PUBLIC_KEY: b64(jwk.x),
  KEYFEEL_LICENSE_PRIVATE_KEY: Buffer.alloc(32, 9).toString("base64"),
};
globalThis.Netlify = { env: { get: (k) => env[k] } };

const up = await import("../lib/suite-upgrade.mjs");
const lib = await import("../lib/bundles.mjs");
const { crockfordEncode } = await import("../lib/license.mjs");
const { default: checkout } = await import("../functions/checkout.mjs");
const { default: webhook } = await import("../functions/stripe-webhook.mjs");

/** A real-format MTX1 key signed by the throwaway key (same domain and layout as the issuer). */
function mtxKey(nonceByte = 7, key = privateKey) {
  const nonce = Buffer.alloc(4, nonceByte);
  const sig = edSign(null, Buffer.concat([Buffer.from("ModernTexLicenseV1", "utf8"), nonce]), key);
  const body = crockfordEncode(Buffer.concat([nonce, sig]));
  return "MTX1-" + (body.match(/.{1,5}/g) ?? []).join("-");
}

let calls;
beforeEach(() => {
  store.clear();
  calls = [];
  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url);
    calls.push({ url: u, opts });
    if (u.startsWith("https://api.stripe.com/v1/prices")) return new Response(JSON.stringify({ data: [] }), { status: 200 });
    if (u.includes("api.stripe.com/v1/checkout/sessions") && opts.method === "POST") {
      return new Response(JSON.stringify({ id: "cs_test_up", url: "https://checkout.stripe.com/pay/cs_test_up" }), { status: 200 });
    }
    return new Response("{}", { status: 200 });
  };
});
let ipN = 0;
const post = (body) => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": `203.0.113.${10 + (ipN++ % 200)}` }, body: JSON.stringify(body),
}));
const sessionPosts = () => calls.filter((c) => c.url.includes("/checkout/sessions") && c.opts.method === "POST");
const params = () => new URLSearchParams(sessionPosts()[0].opts.body);

// ---- the key check ----

test("a signed MTX1 key verifies in any spacing or case; a forged, other-product or malformed key does not", () => {
  const k = mtxKey();
  assert.equal(up.verifyModernTexKey(k, { publicB64: pubB64 }), true);
  assert.equal(up.verifyModernTexKey(` ${k.toLowerCase().replace(/-/g, " ")} `, { publicB64: pubB64 }), true);
  const other = generateKeyPairSync("ed25519").privateKey;
  assert.equal(up.verifyModernTexKey(mtxKey(7, other), { publicB64: pubB64 }), false, "signed by someone else");
  assert.equal(up.verifyModernTexKey(k.replace(/^MTX1/, "OV1"), { publicB64: pubB64 }), false);
  assert.equal(up.verifyModernTexKey("MTX1-ABCDE", { publicB64: pubB64 }), false);
  assert.equal(up.verifyModernTexKey(k, {}), false, "the real public key rejects a throwaway signature");
  assert.equal(up.verifyModernTexKey(null), false);
});

test("the hash is of the decoded key: spacing, case, O/0, I/L/1 and the unused last bit all give one hash", () => {
  const a = mtxKey(1), b = mtxKey(2);
  assert.equal(up.keyHash(a), up.keyHash(a.toLowerCase().replace(/-/g, "")));
  const lookalike = a.replace(/0/g, "O").replace(/1(?!$)/g, "L").replace(/^MTXL/, "MTX1");
  assert.equal(up.verifyModernTexKey(lookalike, { publicB64: pubB64 }), true);
  assert.equal(up.keyHash(lookalike), up.keyHash(a), "O for 0 and L for 1 are the same key");
  // the 109th character carries one unused bit: flipping it keeps the signature valid, so it must keep the hash
  const ALPH = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
  const flat = a.replace(/-/g, ""), last = flat.at(-1);
  const twin = flat.slice(0, -1) + ALPH[ALPH.indexOf(last) ^ 1];
  assert.equal(up.verifyModernTexKey(twin, { publicB64: pubB64 }), true);
  assert.equal(up.keyHash(twin), up.keyHash(a), "the spare bit does not make a second key");
  assert.notEqual(up.keyHash(a), up.keyHash(b));
  assert.match(up.keyHash(a), /^[0-9a-f]{32}$/);
  assert.equal(up.UPGRADE_CENTS, lib.SUITE_CENTS - 3000);
  assert.equal(up.UPGRADE_CENTS, 6999);
});

// ---- checkout ----

test("an owner's key opens a Suite checkout at $69.99, product still app-suite, no promotion box, key not sent to Stripe", async () => {
  const k = mtxKey(3);
  const res = await post({ product: "app-suite", upgrade_key: k });
  assert.equal(res.status, 200);
  const p = params();
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "6999");
  assert.equal(p.get("metadata[product]"), "app-suite");
  assert.equal(p.get("metadata[upgrade_from]"), "moderntex");
  assert.equal(p.get("metadata[upgrade_key_hash]"), up.keyHash(k));
  assert.equal(p.get("allow_promotion_codes"), null);
  assert.equal(p.get("discounts[0][coupon]"), null);
  const exp = Number(p.get("expires_at"));
  assert.ok(exp - Math.floor(Date.now() / 1000) >= 30 * 60 && exp - Math.floor(Date.now() / 1000) <= 36 * 60, "31 minutes from the end of the 5-minute window");
  assert.equal(JSON.parse(store.get(`suite-upgrades/key/${up.keyHash(k)}`)).paid, false, "the key is reserved");
  assert.ok(!String(sessionPosts()[0].opts.body).toUpperCase().includes(k.replace(/-/g, "").slice(4, 30)), "the key is not in the Stripe request");
});

test("a bad key, a used key, a code alongside, and a key on another product", async () => {
  let res = await post({ product: "app-suite", upgrade_key: "MTX1-NOT-A-KEY" });
  assert.equal(res.status, 400);
  assert.equal((await res.json()).error, "upgrade_key_not_valid");
  const k = mtxKey(4);
  store.set(`suite-upgrades/key/${up.keyHash(k)}`, JSON.stringify({ paid: true, session: "cs_old" }));
  res = await post({ product: "app-suite", upgrade_key: k });
  assert.equal((await res.json()).error, "upgrade_used");
  res = await post({ product: "app-suite", upgrade_key: mtxKey(5), code: "PL-ABCDEFGH" });
  assert.equal((await res.json()).error, "upgrade_no_code");
  assert.equal(sessionPosts().length, 0, "no session was made");
  res = await post({ product: "moderntex", upgrade_key: mtxKey(6) });
  assert.equal(res.status, 200);
  assert.equal(params().get("metadata[upgrade_key_hash]"), null, "the key means nothing outside the Suite");
});

test("a second press for the same key gets the open checkout back, from any network; a new one opens once it has run out", async () => {
  const k = mtxKey(11);
  const body = JSON.stringify({ product: "app-suite", upgrade_key: k });
  const req = () => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
    method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": "203.0.113.250" }, body }));
  assert.equal((await req()).status, 200);
  assert.equal((await req()).status, 200, "the same request again (a double click) reuses its reservation");
  const other = await checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
    method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": "198.51.100.77" }, body }));
  assert.equal(other.status, 200);
  assert.equal((await other.json()).url, "https://checkout.stripe.com/pay/cs_test_up");
  assert.equal(sessionPosts().length, 1, "Stripe was asked for one session only");
  // once the reservation has run out, a new checkout is allowed
  const h = up.keyHash(k), rec = JSON.parse(store.get(`suite-upgrades/key/${h}`));
  store.set(`suite-upgrades/key/${h}`, JSON.stringify({ ...rec, expires: Date.now() - 60001, until: Date.now() - 1 }));
  const later = await checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
    method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": "198.51.100.78" }, body }));
  assert.equal(later.status, 200);
});

test("the throwaway public key is ignored with a live Stripe key", async () => {
  const live = env.STRIPE_SECRET_KEY;
  env.STRIPE_SECRET_KEY = "sk_live_dummy";
  try {
    const res = await post({ product: "app-suite", upgrade_key: mtxKey(12) });
    assert.equal((await res.json()).error, "upgrade_key_not_valid", "only the built-in public key counts in live mode");
  } finally { env.STRIPE_SECRET_KEY = live; }
});

test("the plain Suite is unchanged at $99.99 with the promotion box", async () => {
  const res = await post({ product: "app-suite" });
  assert.equal(res.status, 200);
  const p = params();
  assert.notEqual(p.get("line_items[0][price_data][unit_amount]"), "6999");
  assert.equal(p.get("allow_promotion_codes"), "true");
  assert.equal(p.get("metadata[upgrade_key_hash]"), null);
});

// ---- the webhook uses up the key ----

test("markUpgradeUsed records a paid session once, says when the same key paid twice, and skips unpaid ones", async () => {
  const s = blobsModule.getStore("suite-upgrades");
  const h = up.keyHash(mtxKey(8));
  assert.equal(await up.markUpgradeUsed(s, { id: "cs_u", payment_status: "unpaid", metadata: { upgrade_key_hash: h } }), "skipped");
  assert.equal(await up.markUpgradeUsed(s, { id: "cs_u", payment_status: "paid", metadata: {} }), "skipped");
  assert.equal(await up.markUpgradeUsed(s, { id: "cs_u", payment_status: "paid", metadata: { upgrade_key_hash: h } }), "recorded");
  assert.equal(await up.markUpgradeUsed(s, { id: "cs_u", payment_status: "paid", metadata: { upgrade_key_hash: h } }), "already");
  assert.equal(await up.markUpgradeUsed(s, { id: "cs_v", payment_status: "paid", metadata: { upgrade_key_hash: h } }), "duplicate");
  assert.equal(JSON.parse(store.get(`suite-upgrades/key/${h}`)).session, "cs_u");
  assert.equal((await up.upgradeState(s, h, "any")).state, "used");
});

test("a paid upgrade's webhook delivers the Suite and records the key, so it cannot upgrade again", async () => {
  const k = mtxKey(9);
  const h = up.keyHash(k);
  const session = { id: "cs_live_upgrade_0123456789", status: "complete", payment_status: "paid", amount_total: 6999, customer_details: { email: "owner@example.com" },
    metadata: { product: "app-suite", upgrade_from: "moderntex", upgrade_key_hash: h }, line_items: { data: [{ price: null, quantity: 1 }] } };
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, opts = {}) => (String(url).startsWith("https://api.stripe.com/v1/checkout/sessions/") ? new Response(JSON.stringify(session), { status: 200 }) : prev(url, opts));
  const body = JSON.stringify({ id: "evt_up1", type: "checkout.session.completed", data: { object: { ...session, line_items: undefined } } });
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  const res = await webhook(new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body }));
  assert.ok(res.status < 300, `webhook status ${res.status}`);
  assert.ok(store.get(`suite-upgrades/key/${h}`), "the key hash was recorded");
  globalThis.fetch = prev;
  const again = await post({ product: "app-suite", upgrade_key: k });
  assert.equal((await again.json()).error, "upgrade_used");
});

// ---- the Research Suite ----

test("ModernTex + ModernPaper + Vitae is $59.99 in any order; other trios keep the 30% rule; the page shows the same", async () => {
  assert.equal(lib.bundleCents(["moderntex", "modernpaper", "vitae-plus"]), 5999);
  assert.equal(lib.bundleCents(["vitae-plus", "moderntex", "modernpaper"]), 5999);
  assert.equal(lib.bundleCents(["moderntex", "modernpaper", "keyfeel"]), Math.round((1999 + 4900 + 999) * 0.7));
  assert.ok(lib.RESEARCH_SUITE_CENTS < Math.round((1999 + 4900 + 2499) * 0.7) && lib.RESEARCH_SUITE_CENTS > 4900, "below the rule, above ModernPaper alone");
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("../../site/suite/bundle.js", import.meta.url), "utf8");
  assert.equal(Number(src.match(/var RESEARCH_SUITE_CENTS = (\d+);/)[1]), lib.RESEARCH_SUITE_CENTS);
  assert.deepEqual(JSON.parse(src.match(/var RESEARCH_SUITE_PARTS = (\[.*?\]);/)[1]), [...lib.RESEARCH_SUITE_PARTS]);
  const res = await post({ product: "bundle-3", apps: ["moderntex", "modernpaper", "vitae-plus"] });
  assert.equal(res.status, 200);
  assert.equal(params().get("line_items[0][price_data][unit_amount]"), "5999");
});
