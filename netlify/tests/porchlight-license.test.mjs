// porchlight year keys: the bytes the app reads (Sources/ShieldCore/License.swift), the paid-year record, and the
// license endpoint. The seed is a throwaway made up for this file; the production key is never read.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/porchlight-license.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createPublicKey, createHmac, verify } from "node:crypto";
import { readFileSync } from "node:fs";

// Every call waits a turn, so two callers really do interleave. list() honours the prefix.
const stores = new Map();
let fault = null; // (op, key) => true makes that call throw
const tick = () => new Promise((r) => setImmediate(r));
const blobsModule = {
  getStore: (o) => {
    const name = typeof o === "string" ? o : o.name;
    const call = async (op, k) => { await tick(); if (fault?.(op, `${name}/${k}`)) throw new Error("blobs down"); };
    return {
      get: async (k) => { await call("get", k); return stores.get(`${name}/${k}`) ?? null; },
      set: async (k, v) => { await call("set", k); stores.set(`${name}/${k}`, v); },
      list: async ({ prefix = "" } = {}) => {
        await call("list", prefix);
        return { blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) };
      },
    };
  },
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const SEED = Buffer.from("porchlight test seed, not secret").toString("base64");
const SECRET = Buffer.from("porchlight test secret, thirty-two bytes+").toString("base64");
const env = { PORCHLIGHT_LICENSE_PRIVATE_KEY: SEED, PORCHLIGHT_PURCHASE_SECRET: SECRET };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const lib = await import("../lib/porchlight-license.mjs");
const { ed25519PrivateKeyFromSeed } = await import("../lib/ed25519-seed.mjs");
const { default: endpoint } = await import("../functions/porchlight-license.mjs");

const VECTOR = JSON.parse(readFileSync(new URL("./fixtures/porchlight-license-vector.json", import.meta.url), "utf8"));
const EMAIL = "buyer@example.com";
const at = (iso) => Math.floor(Date.parse(iso) / 1000);
const A = "cs_live_porch_aaaaaaaaaa", B = "cs_live_porch_bbbbbbbbbb";

beforeEach(() => { stores.clear(); fault = null; env.PORCHLIGHT_LICENSE_PRIVATE_KEY = SEED; env.PORCHLIGHT_PURCHASE_SECRET = SECRET; console.error = () => {}; });

// The app's decoder, byte for byte: no padding, and leftover bits must be zero.
function decode(text) {
  const letters = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
  let bits = 0, n = 0; const out = [];
  for (const c of text.replace(/^PCH1-/, "").replaceAll("-", "")) {
    const v = letters.indexOf(c);
    assert.ok(v >= 0, `bad letter ${c}`);
    bits = (bits << 5) | v; n += 5;
    if (n >= 8) { n -= 8; out.push((bits >> n) & 255); bits &= (1 << n) - 1; }
  }
  assert.ok(n < 5 && bits === 0, "leftover bits");
  return Buffer.from(out);
}
const publicKey = (b64) => createPublicKey({ key: Buffer.concat([Buffer.from("302a300506032b6570032100", "hex"), Buffer.from(b64, "base64")]), format: "der", type: "spki" });

test("the key matches the committed vector and reads the way the app reads it", () => {
  const purchase = lib.porchlightPurchase("  Buyer@Example.com ");
  assert.equal(purchase, createHmac("sha256", Buffer.from(SECRET, "base64")).update("porchlight-purchase|buyer@example.com").digest("hex").slice(0, 32));
  const text = lib.signPorchlightKey(VECTOR.purchaseHex, VECTOR.day);
  assert.equal(text, VECTOR.text);
  assert.match(text, /^PCH1-([0-9A-HJKMNP-TV-Z]{5}-){26}[0-9A-HJKMNP-TV-Z]{3}$/);
  const bytes = decode(text);
  assert.equal(bytes.length, 83);
  assert.equal(bytes[0], 1);
  assert.equal(bytes.subarray(1, 17).toString("hex"), VECTOR.purchaseHex);
  assert.equal(bytes.readUInt16BE(17), VECTOR.day);
  const signed = Buffer.concat([Buffer.from("PorchlightLicenseV1|"), bytes.subarray(0, 19)]);
  assert.ok(verify(null, signed, publicKey(VECTOR.publicKeyB64), bytes.subarray(19)));
});

test("days count from 1 January 2020 and the last paid day is the one shown", () => {
  assert.equal(lib.dayOfPayment(at("2020-01-01T00:00:00Z")), 0);
  assert.equal(lib.dayOfPayment(at("2020-01-01T23:59:59Z")), 0);
  assert.equal(lib.dayOfPayment(at("2020-01-02T00:00:00Z")), 1);
  assert.equal(lib.paidUntilText(0), "January 1, 2020");
});

test("no secret or no address gives nothing and records nothing", async () => {
  assert.equal(await lib.grantYear({ email: "", sessionId: A, paidAt: at("2027-01-05T10:00:00Z") }), null);
  for (const bad of ["", Buffer.from("too short").toString("base64")]) {
    env.PORCHLIGHT_PURCHASE_SECRET = bad;
    assert.equal(await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: at("2027-01-05T10:00:00Z") }), null);
  }
  assert.equal(stores.size, 0);
});

test("without the signing key the paid year is still recorded, and the key follows once it is back", async () => {
  env.PORCHLIGHT_LICENSE_PRIVATE_KEY = "";
  const { purchase, day } = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: at("2027-01-05T10:00:00Z") });
  assert.equal(lib.signPorchlightKey(purchase, day), null);
  env.PORCHLIGHT_LICENSE_PRIVATE_KEY = SEED;
  assert.equal(decode(lib.signPorchlightKey(purchase, await lib.paidThroughDay(purchase))).readUInt16BE(17), day);
});

test("a year is granted once per order, and the record holds no address", async () => {
  const paidAt = at("2027-01-05T10:00:00Z"), day = lib.dayOfPayment(paidAt) + 365;
  const first = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt, paymentIntent: "pi_a" });
  assert.equal(first.day, day);
  const again = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: paidAt + 999_999 });
  assert.deepEqual(again, first);
  assert.deepEqual([...stores.keys()], [`porchlight-licenses/p/${first.purchase}/${A}`]);
  assert.doesNotMatch(JSON.stringify([...stores]), /buyer|example/i);
});

test("a second year stacks on the first, and starts fresh after a gap", async () => {
  const one = at("2027-01-05T10:00:00Z");
  const first = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: one });
  const early = await lib.grantYear({ email: EMAIL, sessionId: B, paidAt: at("2027-12-01T10:00:00Z") });
  assert.equal(early.day, first.day + 365);
  stores.clear();
  await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: one });
  const late = at("2030-06-01T10:00:00Z");
  assert.equal((await lib.grantYear({ email: EMAIL, sessionId: B, paidAt: late })).day, lib.dayOfPayment(late) + 365);
});

test("the webhook and the success page at once add one year; two orders at once add two", async () => {
  const paidAt = at("2027-01-05T10:00:00Z"), one = lib.dayOfPayment(paidAt) + 365;
  const same = await Promise.all([1, 2].map(() => lib.grantYear({ email: EMAIL, sessionId: A, paidAt })));
  assert.deepEqual(same.map((r) => r.day), [one, one]);
  stores.clear();
  const [a, b] = await Promise.all([A, B].map((sessionId) => lib.grantYear({ email: EMAIL, sessionId, paidAt })));
  assert.equal(await lib.paidThroughDay(a.purchase), one + 365);
  assert.equal(b.purchase, a.purchase);
});

test("a refunded order adds no year", async () => {
  const paidAt = at("2027-01-05T10:00:00Z");
  const first = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt, paymentIntent: "pi_a" });
  await lib.grantYear({ email: EMAIL, sessionId: B, paidAt: paidAt + 60, paymentIntent: "pi_b" });
  stores.set("refunds/pi:pi_b", JSON.stringify({ reason: "refund" }));
  assert.equal(await lib.paidThroughDay(first.purchase), first.day);
  stores.set("refunds/pi:pi_a", JSON.stringify({ reason: "refund" }));
  assert.equal(await lib.paidThroughDay(first.purchase), null);
});

// ---- the endpoint ----

test("after a change of seed the old number still gets its year, signed with the new key", async () => {
  const { purchase, day } = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: at("2027-01-05T10:00:00Z") });
  env.PORCHLIGHT_LICENSE_PRIVATE_KEY = Buffer.from("a second throwaway porch seed 32").toString("base64");
  const bytes = decode((await answer(await post({ purchase }))).body.license);
  const spki = createPublicKey(ed25519PrivateKeyFromSeed(env.PORCHLIGHT_LICENSE_PRIVATE_KEY));
  assert.equal(bytes.readUInt16BE(17), day);
  assert.ok(verify(null, Buffer.concat([Buffer.from("PorchlightLicenseV1|"), bytes.subarray(0, 19)]), spki, bytes.subarray(19)));
  // The address still leads to the same record, so a second year stacks on the first.
  assert.equal(lib.porchlightPurchase(EMAIL), purchase);
  const next = await lib.grantYear({ email: EMAIL, sessionId: "cs_test_after_the_seed_change", paidAt: at("2027-06-05T10:00:00Z") });
  assert.deepEqual([next.purchase, next.day], [purchase, day + 365]);
});

const post = (body, method = "POST") => endpoint(new Request("https://purplelink.llc/.netlify/functions/porchlight-license", {
  method, ...(method === "POST" ? { body: typeof body === "string" ? body : JSON.stringify(body) } : {}) }));
const answer = async (res) => ({ status: res.status, cache: res.headers.get("cache-control"), body: await res.json() });

test("the endpoint gives the time and the current key, and only reads", async () => {
  const paidAt = at("2027-01-05T10:00:00Z");
  const { purchase, day } = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt });
  const before = stores.size;
  const r = await answer(await post({ purchase }));
  assert.equal(r.status, 200);
  assert.equal(r.cache, "no-store");
  assert.equal(typeof r.body.now, "number");
  assert.ok(Math.abs(r.body.now - Date.now() / 1000) < 5);
  assert.equal(r.body.license, lib.signPorchlightKey(purchase, day));
  assert.equal((await answer(await post({ purchase: purchase.toUpperCase() }))).body.license, r.body.license);
  assert.equal(stores.size, before);
});

test("an empty, malformed or unknown number gets the time and no key", async () => {
  for (const body of [{ purchase: "" }, { purchase: "zz" }, { purchase: "0".repeat(32) }, {}, "not json", "null", { purchase: ["a"] }]) {
    const r = await answer(await post(body));
    assert.equal(r.status, 200, JSON.stringify(body));
    assert.deepEqual(Object.keys(r.body), ["now"]);
  }
});

test("other methods, a large body, a storage fault and a missing key are refused", async () => {
  assert.equal((await post(null, "GET")).status, 405);
  assert.equal((await post({ purchase: "a".repeat(2000) })).status, 413);
  const { purchase } = await lib.grantYear({ email: EMAIL, sessionId: A, paidAt: at("2027-01-05T10:00:00Z") });
  env.PORCHLIGHT_LICENSE_PRIVATE_KEY = "";
  assert.equal((await post({ purchase })).status, 503);
  fault = (op) => op === "list";
  const r = await answer(await post({ purchase }));
  assert.equal(r.status, 503);
  assert.equal(r.cache, "no-store");
});
