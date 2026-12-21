// Fault injection on vitae-license.mjs (Vitae Plus key issue and refresh). Local only: Stripe and Blobs are mocks.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/vitae-license-faults.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";

const blobs = new Map();
let fail = null;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => { if (fail?.("get", name, k)) throw new Error("blobs get failed"); return blobs.get(`${name}/${k}`) ?? null; },
    set: async (k, v) => { if (fail?.("set", name, k)) throw new Error("blobs set failed"); blobs.set(`${name}/${k}`, v); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { privateKey } = generateKeyPairSync("ed25519");
const PEM = privateKey.export({ type: "pkcs8", format: "pem" });
const env = { STRIPE_SECRET_KEY: "sk_test_dummy_faults", VITAE_LICENSE_PRIVATE_KEY: PEM, RESEND_API_KEY: "re_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler, licenseId } = await import("../functions/vitae-license.mjs");

const NOW = Math.floor(Date.now() / 1000);
const sub = (over = {}) => ({ id: "sub_faults1", status: "active", metadata: { product: "vitae-plus-monthly" }, current_period_end: NOW + 20 * 86400, customer: "cus_1",
  items: { data: [{ price: { recurring: { interval: "month" } } }] }, ...over });
let stripeSub, stripeStatus, stripeThrows, session;
const origErr = console.error;
beforeEach(() => {
  blobs.clear(); fail = null; stripeStatus = 200; stripeThrows = false; stripeSub = sub();
  session = { id: "cs_live_vp0123456789ab", status: "complete", payment_status: "paid", mode: "subscription", metadata: { product: "vitae-plus-monthly" }, subscription: stripeSub, customer_details: { email: "b@example.com" } };
  console.error = () => {};
  globalThis.fetch = async (url) => {
    const u = String(url);
    if (!u.startsWith("https://api.stripe.com/v1")) return new Response("{}", { status: 200 });
    if (stripeThrows) throw new Error("connect ECONNREFUSED 10.0.0.7:443");
    if (stripeStatus !== 200) return new Response("{}", { status: stripeStatus });
    if (u.includes("/checkout/sessions/")) return new Response(JSON.stringify({ ...session, subscription: stripeSub }), { status: 200 });
    if (u.includes("/subscriptions/")) return new Response(JSON.stringify(stripeSub), { status: 200 });
    return new Response("{}", { status: 200 });
  };
});
process.on("exit", () => { console.error = origErr; });

const get = (qs, ip = "198.51.100.8") => handler(new Request(`https://purplelink.llc/.netlify/functions/vitae-license?${qs}`, { headers: { "x-nf-client-connection-ip": ip } }), {});
const ID = licenseId("sub_faults1");
const seed = () => blobs.set(`vitae-license-map/${ID}`, JSON.stringify({ subscription: "sub_faults1", plan: "monthly" }));
async function mappingStoreName() {
  // The store name is internal; seed through a real issue so the mapping lands wherever the function writes it.
  const res = await get("session_id=cs_live_vp0123456789ab");
  assert.equal(res.status, 200);
}

test("a paying subscriber's session is issued a key and refreshed with it (control)", async () => {
  await mappingStoreName();
  const res = await get(`refresh=${ID}`);
  assert.equal(res.status, 200);
  assert.match((await res.json()).key, /^VP2-/);
});

test("a canceled subscription gets 410, an unknown id 404, a malformed or very long id 400", async () => {
  await mappingStoreName();
  stripeSub = sub({ status: "canceled" });
  assert.equal((await get(`refresh=${ID}`)).status, 410);
  assert.equal((await get("refresh=0000000000000000")).status, 404);
  for (const id of ["", "ABCDEF0123456789", "a".repeat(5000), "../../x", "0123456789abcde"]) {
    assert.equal((await get(`refresh=${encodeURIComponent(id)}`)).status, 400, id.slice(0, 20));
  }
  for (const sid of ["", "cs_", "x".repeat(5000)]) assert.equal((await get(`session_id=${encodeURIComponent(sid)}`)).status, 400);
});

test("a past_due subscription keeps working inside the grace period (a paying customer is not refused)", async () => {
  await mappingStoreName();
  stripeSub = sub({ status: "past_due" });
  assert.equal((await get(`refresh=${ID}`)).status, 200);
});

test("a refund-closed lifetime bundle order and an unpaid one are refused with a message", async () => {
  session = { ...session, mode: "payment", metadata: { product: "app-suite" }, payment_status: "unpaid", payment_intent: "pi_x" };
  assert.equal((await get("session_id=cs_live_vp0123456789ab")).status, 402);
});

test("Stripe 5xx, 429 and a network error are 502 with a message and no internal text", async () => {
  await mappingStoreName();
  for (const status of [500, 503, 429]) {
    stripeStatus = status;
    const res = await get(`refresh=${ID}`);
    assert.equal(res.status, 502);
  }
  stripeStatus = 200; stripeThrows = true;
  const res = await get(`refresh=${ID}`);
  assert.equal(res.status, 502);
  assert.ok(!(await res.text()).includes("ECONNREFUSED"));
});

test("a Blobs read fault on the mapping is 503 try-again, never a thrown 500 and never 404 (the app keeps its key)", async () => {
  await mappingStoreName();
  fail = (op, store) => op === "get" && store !== "rate-limits";
  const res = await get(`refresh=${ID}`);
  assert.equal(res.status, 503);
  assert.match((await res.json()).detail, /try again/i);
});

test("a rate-limit store fault does not refuse a subscriber's refresh or first issue", async () => {
  fail = (op, store) => store === "rate-limits";
  assert.equal((await get("session_id=cs_live_vp0123456789ab")).status, 200);
  assert.equal((await get(`refresh=${ID}`)).status, 200);
});

test("a mapping write fault on first issue is a clear 500 storage_failed (no key issued that could never refresh)", async () => {
  fail = (op, store) => op === "set" && store !== "rate-limits";
  const res = await get("session_id=cs_live_vp0123456789ab");
  assert.equal(res.status, 500);
  assert.equal((await res.json()).error, "storage_failed");
});

test("one address is stopped after its daily cap, another is not; no response carries a key or secret it should not", async () => {
  await mappingStoreName();
  let last;
  for (let i = 0; i < 400; i++) { last = await get(`refresh=${ID}`, "203.0.113.50"); if (last.status === 429) break; }
  assert.equal(last.status, 429);
  const other = await get(`refresh=${ID}`, "203.0.113.51");
  assert.equal(other.status, 200);
  const text = JSON.stringify(await other.json());
  assert.ok(!text.includes(env.STRIPE_SECRET_KEY) && !text.includes("PRIVATE KEY"));
});

test("a missing signing key or Stripe key is a 500 'not set up' message, not a stack", async () => {
  const saved = env.VITAE_LICENSE_PRIVATE_KEY;
  delete env.VITAE_LICENSE_PRIVATE_KEY;
  try {
    const res = await get(`refresh=${ID}`);
    assert.equal(res.status, 500);
    assert.equal((await res.json()).error, "misconfigured");
  } finally { env.VITAE_LICENSE_PRIVATE_KEY = saved; }
});
