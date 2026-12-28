// Fault injection on purchase-license.mjs and vitae-download.mjs: a storage fault in the rate-limit or stats store
// must not refuse a buyer's key or a free download. Local only; Stripe and Blobs are mocks.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/purchase-license-faults.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let fail = null;
const mk = (name) => ({
  get: async (k) => { if (fail?.("get", name)) throw new Error("blobs get failed"); return stores.get(`${name}/${k}`) ?? null; },
  set: async (k, v) => { if (fail?.("set", name)) throw new Error("blobs set failed"); stores.set(`${name}/${k}`, v); },
  setJSON: async (k, v) => { if (fail?.("set", name)) throw new Error("blobs set failed"); stores.set(`${name}/${k}`, JSON.stringify(v)); },
  list: async () => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
});
try { mock.module("@netlify/blobs", { exports: { getStore: mk } }); } catch { mock.module("@netlify/blobs", { namedExports: { getStore: mk } }); }
const env = { STRIPE_SECRET_KEY: "sk_test_dummy_faults" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const purchase = (await import("../functions/purchase-license.mjs")).default;
const vitae = (await import("../functions/vitae-download.mjs")).default;

let product;
const origErr = console.error;
beforeEach(() => {
  stores.clear(); fail = null; product = "legroom";
  console.error = () => {};
  stores.set("vitae-files/Vitae-1.2.0.dmg", "x");
  globalThis.fetch = async (url) => String(url).startsWith("https://api.stripe.com/")
    ? new Response(JSON.stringify({ id: "cs_live_pl0123456789ab", payment_status: "paid", metadata: { product } }), { status: 200 })
    : new Response("{}", { status: 200 });
});
process.on("exit", () => { console.error = origErr; });

const keys = (qs) => purchase(new Request(`https://purplelink.llc/.netlify/functions/purchase-license?${qs}`, { headers: { "x-nf-client-connection-ip": "198.51.100.9" } }));

test("a buyer's keys are served when the rate-limit store is down", async () => {
  fail = (op, store) => store === "rate-limits";
  const res = await keys("session_id=cs_live_pl0123456789ab");
  assert.equal(res.status, 200);
});

test("a foreign product has no key (403) and a malformed or very long session id is 400", async () => {
  product = "kit-faceless";
  assert.equal((await keys("session_id=cs_live_pl0123456789ab")).status, 403);
  for (const sid of ["", "cs_", "cs_" + "a".repeat(5000), "../x"]) assert.equal((await keys(`session_id=${encodeURIComponent(sid)}`)).status, 400);
});

test("the free Vitae download is served when the rate-limit or stats store is down", async () => {
  for (const f of [(op, s) => s === "rate-limits", (op, s) => s !== "vitae-files"]) {
    fail = f;
    const res = await vitae(new Request("https://purplelink.llc/.netlify/functions/vitae-download", { headers: { "user-agent": "Mozilla/5.0", "x-nf-client-connection-ip": "198.51.100.9" } }), {});
    assert.equal(res.status, 200, `status ${res.status}`);
  }
});

test("a Vitae update is served when the stats store is down", async () => {
  fail = (op, s) => s !== "vitae-files";
  const res = await vitae(new Request("https://purplelink.llc/.netlify/functions/vitae-download?update=Vitae-1.2.0.dmg", { headers: { "user-agent": "Sparkle/2", "x-nf-client-connection-ip": "198.51.100.9" } }), {});
  assert.equal(res.status, 200);
});
