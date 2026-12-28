// RubbleFront delivery: paid session only, zips served in parts. Stripe and Netlify Blobs are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/rubblefront-download.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k, o) => {
      const v = stores.get(`${name}/${k}`) ?? null;
      return v !== null && o?.type === "json" ? JSON.parse(v) : v;
    },
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    list: async () => ({ blobs: [] }),
    getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: new Response(stores.get(`${name}/${k}`)).body, metadata: {} } : null),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const handler = (await import("../functions/rubblefront-download.mjs")).default;

const SESSION = "cs_live_abcdefghij1234";
const WIN = "RubbleFront-0.6.1-windows.zip";
let session;

const put = (key, value) => stores.set(`rubblefront-files/${key}`, value);

beforeEach(() => {
  stores.clear();
  put("windows.json", JSON.stringify({ version: "0.6.1", file: WIN, size: 10, partSize: 4, parts: 3 }));
  put(`${WIN}.part00`, "0123");
  put(`${WIN}.part01`, "4567");
  put(`${WIN}.part02`, "89");
  session = { id: SESSION, payment_status: "paid", payment_intent: "pi_test_1", metadata: { product: "rubblefront" } };
  globalThis.fetch = async (url) => {
    if (String(url).startsWith("https://api.stripe.com/v1/checkout/sessions/")) {
      return new Response(JSON.stringify(session), { status: 200 });
    }
    throw new Error(`Unexpected fetch to ${url}`);
  };
});

const call = (query, method = "GET") =>
  handler(new Request(`https://purplelink.llc/.netlify/functions/rubblefront-download?${query}`, {
    method, headers: { "x-nf-client-connection-ip": "198.51.100.5" },
  }), {});

test("a paid session lists the platforms that have a manifest", async () => {
  const res = await call(`session_id=${SESSION}`);
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.files.length, 1);
  assert.equal(body.files[0].name, WIN);
  assert.equal(body.files[0].parts, 3);
  assert.equal(body.files[0].size, 10);
  assert.match(body.files[0].url, /rubblefront-download\?session_id=cs_live_abcdefghij1234&file=RubbleFront-0\.6\.1-windows\.zip$/);
});

test("the parts join back into the whole file", async () => {
  let joined = "";
  for (let i = 0; i < 3; i++) {
    const res = await call(`session_id=${SESSION}&file=${WIN}&part=${i}`);
    assert.equal(res.status, 200);
    joined += await res.text();
  }
  assert.equal(joined, "0123456789");
});

test("a download is counted once, on its first part", async () => {
  const counted = () => [...stores.keys()].filter((k) => k.startsWith("rubblefront-stats/")).length;
  await call(`session_id=${SESSION}&file=${WIN}&part=1`);
  assert.equal(counted(), 0);
  await call(`session_id=${SESSION}&file=${WIN}&part=0`);
  assert.ok(counted() > 0);
});

test("a missing part is a 404, never an empty success", async () => {
  const res = await call(`session_id=${SESSION}&file=${WIN}&part=7`);
  assert.equal(res.status, 404);
});

test("only well-formed game file names and part numbers are read", async () => {
  for (const q of ["file=windows.json&part=0", `file=${WIN}`, `file=${WIN}&part=abc`, `file=${WIN}&part=100`]) {
    assert.equal((await call(`session_id=${SESSION}&${q}`)).status, 400, q);
  }
  assert.equal((await call("session_id=nope")).status, 400);
  assert.equal((await call(`session_id=${SESSION}`, "POST")).status, 405);
});

test("an unpaid session and another product's session are refused", async () => {
  session.payment_status = "unpaid";
  assert.equal((await call(`session_id=${SESSION}&file=${WIN}&part=0`)).status, 403);
  session.payment_status = "paid";
  session.metadata.product = "app-suite";
  const res = await call(`session_id=${SESSION}&file=${WIN}&part=0`);
  assert.equal(res.status, 403);
  assert.equal((await res.json()).error, "not_entitled");
});

test("with no manifest uploaded the list says so", async () => {
  stores.clear();
  assert.equal((await call(`session_id=${SESSION}`)).status, 404);
});
