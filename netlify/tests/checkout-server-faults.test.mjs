// Three checkout faults found in the 2026-12-21 audit: a Suite upgrade pressed again after Back, the Vitae part slug in
// owned-parts checks, and a storage outage in the rate limiter. The Stripe stub here enforces idempotency the way Stripe
// documents it (same key and same parameters: the first session again; same key, other parameters: an error).
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/checkout-server-faults.test.mjs

import { test, mock, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync, sign as edSign } from "node:crypto";

const store = new Map();
let down = () => false;   // (storeName) => true while that Blobs store is failing
const guard = (name) => { if (down(name)) throw new Error("Blobs 503"); };
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => { guard(name); return store.get(`${name}/${k}`) ?? null; },
    set: async (k, v) => { guard(name); store.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { guard(name); store.set(`${name}/${k}`, JSON.stringify(v)); },
    delete: async (k) => { guard(name); store.delete(`${name}/${k}`); },
    list: async () => { guard(name); return { blobs: [] }; },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const env = {
  STRIPE_SECRET_KEY: "sk_test_dummy",
  MODERNTEX_LICENSE_PUBLIC_KEY: Buffer.from(publicKey.export({ format: "jwk" }).x, "base64url").toString("base64"),
};
globalThis.Netlify = { env: { get: (k) => env[k] } };

const up = await import("../lib/suite-upgrade.mjs");
const { crockfordEncode } = await import("../lib/license.mjs");
const { entitledParts, ownedProducts } = await import("../lib/bundles.mjs");
const { checkCode } = await import("../lib/buyer-codes.mjs");
const { suggestionsFor } = await import("../lib/upsell.mjs");
const { markBought } = await import("../lib/checkout-recovery.mjs");
const { emailHash } = await import("../lib/followup.mjs");
const { default: checkout } = await import("../functions/checkout.mjs");

function mtxKey(nonceByte) {
  const nonce = Buffer.alloc(4, nonceByte);
  const sig = edSign(null, Buffer.concat([Buffer.from("ModernTexLicenseV1", "utf8"), nonce]), privateKey);
  return "MTX1-" + crockfordEncode(Buffer.concat([nonce, sig]));
}

const BUCKET = 5 * 60 * 1000;
const START = Math.ceil(1797900000000 / BUCKET) * BUCKET;   // the first moment of an idempotency bucket
let sessions, seen;
beforeEach(() => {
  store.clear();
  sessions = [];
  seen = new Map();
  down = () => false;
  mock.timers.enable({ apis: ["Date"], now: START });
  globalThis.fetch = async (url, opts = {}) => {
    if (!String(url).includes("/v1/checkout/sessions") || opts.method !== "POST") return new Response(JSON.stringify({ data: [] }), { status: 200 });
    const key = opts.headers["Idempotency-Key"], body = String(opts.body), past = seen.get(key);
    if (past && past.body !== body) {
      return new Response(JSON.stringify({ error: { type: "idempotency_error", message: "Keys for idempotent requests can only be used with the same parameters they were first used with." } }), { status: 400 });
    }
    if (past) return new Response(JSON.stringify(past.session), { status: 200 });
    const expires = Number(new URLSearchParams(body).get("expires_at")) || null;
    if (expires && expires * 1000 < Date.now() + 30 * 60 * 1000) {
      return new Response(JSON.stringify({ error: { message: "expires_at must be at least 30 minutes from now" } }), { status: 400 });
    }
    const id = `cs_test_${sessions.length + 1}`;
    const session = { id, url: `https://checkout.stripe.com/c/pay/${id}`, expires_at: expires };
    sessions.push(session);
    seen.set(key, { body, session });
    return new Response(JSON.stringify(session), { status: 200 });
  };
});
afterEach(() => mock.timers.reset());

const press = async (body, ip = "203.0.113.9") => {
  const r = await checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
    method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": ip }, body: JSON.stringify(body) }));
  return { status: r.status, ...(await r.json()) };
};
const at = (ms) => mock.timers.setTime(START + ms);

// ---- the Suite upgrade after Back ----

test("Buy, Back, Buy a few seconds later opens the same upgrade checkout", async () => {
  const body = { product: "app-suite", upgrade_key: mtxKey(1) };
  const first = await press(body);
  assert.equal(first.status, 200);
  at(7000);
  const again = await press(body);
  assert.equal(again.status, 200, again.detail);
  assert.equal(again.url, first.url);
  assert.equal(sessions.length, 1);
});

test("the same press works when the reservation was never written: Stripe sees identical parameters", async () => {
  const body = { product: "app-suite", upgrade_key: mtxKey(2) };
  const first = await press(body);
  store.delete(`suite-upgrades/key/${up.keyHash(body.upgrade_key)}`);
  at(BUCKET - 1000);
  const again = await press(body);
  assert.equal(again.status, 200, again.detail);
  assert.equal(again.url, first.url);
});

test("a later press, or one from another network, resumes the open checkout instead of being refused", async () => {
  const body = { product: "app-suite", upgrade_key: mtxKey(3) };
  const first = await press(body);
  for (const [ms, ip] of [[BUCKET + 1000, "203.0.113.9"], [20 * 60 * 1000, "198.51.100.4"]]) {
    at(ms);
    const again = await press(body, ip);
    assert.equal(again.status, 200, again.detail);
    assert.equal(again.url, first.url);
  }
  assert.equal(sessions.length, 1, "never two open upgrade checkouts for one key");
});

test("the reservation outlives its session wherever in the bucket the press lands, and a new checkout opens after it", async () => {
  for (const [i, ms] of [0, 150000, BUCKET - 1000].entries()) {
    at(ms);
    const body = { product: "app-suite", upgrade_key: mtxKey(10 + i) };
    assert.equal((await press(body)).status, 200);
    const session = sessions.at(-1), rec = JSON.parse(store.get(`suite-upgrades/key/${up.keyHash(body.upgrade_key)}`));
    assert.ok(rec.until > session.expires_at * 1000, "the reservation ends after the session");
    mock.timers.setTime(session.expires_at * 1000 - 1000);
    assert.equal((await press(body, "198.51.100.5")).id, session.id, "resumed up to the last second");
    mock.timers.setTime(session.expires_at * 1000 + 1000);
    assert.equal((await press(body, "198.51.100.5")).status, 409, "an expired link is never handed out");
    mock.timers.setTime(rec.until + 1);
    const fresh = await press(body, "198.51.100.5");
    assert.equal(fresh.status, 200);
    assert.notEqual(fresh.id, session.id);
  }
});

test("a used key is still refused, and a reservation from before this change (no link) still answers 409", async () => {
  const body = { product: "app-suite", upgrade_key: mtxKey(20) }, k = `suite-upgrades/key/${up.keyHash(body.upgrade_key)}`;
  store.set(k, JSON.stringify({ paid: false, request: "older", session: "cs_old", until: START + 60000 }));
  assert.equal((await press(body)).status, 409);
  store.set(k, JSON.stringify({ paid: true, session: "cs_old" }));
  assert.equal((await press(body)).error, "upgrade_used");
  assert.equal(sessions.length, 0);
});

// ---- Vitae is the part "vitae-plus" and the product "vitae" ----

test("a purchase that includes the Vitae part counts as owning Vitae, for codes already issued too", async () => {
  assert.deepEqual(ownedProducts(["keyfeel", "vitae-plus"]), ["keyfeel", "vitae-plus", "vitae"]);
  assert.deepEqual(ownedProducts(["vitae-plus-monthly"]), ["vitae-plus-monthly"], "the retired subscription is another product");
  assert.deepEqual(ownedProducts(undefined), []);
  assert.ok(!entitledParts("app-suite").has("vitae"), "licence delivery still sees the part slug only");

  const rec = { source_product: "bundle-2", family: "bundle-2", owned_parts: ["keyfeel", "vitae-plus"], coupon: "xs-pl-abcdefgh", expires: START / 1000 + 86400 };
  store.set("buyer-codes/code/PL-ABCDEFGH", JSON.stringify(rec));
  const codes = blobsModule.getStore("buyer-codes");
  const vitae = await checkCode(codes, "PL-ABCDEFGH", "vitae", { mode: "payment", amount: 2499 }, START);
  assert.equal(vitae.ok, false);
  assert.match(vitae.detail, /already own Vitae/);

  for (const source of ["bundle-2", "bundle-3", "moderntex", "modernpaper", "tapefolio"]) {
    const names = (owned_parts) => suggestionsFor({ source_product: source, family: source, owned_parts }).map((s) => s.product);
    assert.ok(!names(["vitae-plus"]).includes("vitae"), source);
  }
});

test("buying a bundle with Vitae stops the reminder for an unfinished Vitae checkout", async () => {
  const s = blobsModule.getStore("checkout-recovery");
  await markBought(s, "bundle-2", "buyer@example.com", entitledParts("bundle-2", { apps: "keyfeel,vitae-plus" }));
  assert.ok(store.has(`checkout-recovery/bought:vitae:${emailHash("buyer@example.com")}`));
});

// ---- a storage outage ----

test("with every store down a plain purchase still reaches Stripe", async () => {
  down = () => true;
  for (const product of ["moderntex", "app-suite", "vitae", "sheet-tenure"]) {
    const r = await press({ product });
    assert.equal(r.status, 200, `${product}: ${r.error}`);
  }
  const referred = await press({ product: "moderntex", ref: "0123456789" });
  assert.equal(referred.status, 200, "a referral link that cannot be checked means the full price, not a refusal");
});

test("the daily limit still holds when storage works, and an upgrade still needs its one-use record", async () => {
  for (let i = 0; i < 25; i++) assert.equal((await press({ product: "moderntex" })).status, 200);
  assert.equal((await press({ product: "moderntex" })).status, 429);
  down = (name) => name === "suite-upgrades";
  assert.equal((await press({ product: "app-suite", upgrade_key: mtxKey(30) }, "198.51.100.9")).error, "upgrade_check_failed");
});
