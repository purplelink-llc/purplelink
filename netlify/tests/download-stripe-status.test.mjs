// A Stripe 429 or 5xx on the session lookup is "try again" (502), never "that link is not valid" (403): a buyer with a
// good link must not be told it is wrong because Stripe had a bad minute. A real 404 still answers 403.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/download-stripe-status.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const blobsModule = {
  getStore: () => ({
    get: async () => null,
    set: async () => {},
    list: async () => ({ blobs: [] }),
    getWithMetadata: async () => null,
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
process.env.STRIPE_SECRET_KEY = "sk_test_dummy";

const DOORS = [
  "keyfeel", "kit", "lenscrib", "legroom", "lenses", "modernpaper", "nee", "moderntex", "outbound-veil", "panely",
  "photo", "summonly", "tapefolio",
].map((n) => [`${n}-download`, `https://purplelink.llc/.netlify/functions/${n}-download?session_id=cs_live_abcdefghij1234`]);
DOORS.push(["purchase-license", "https://purplelink.llc/.netlify/functions/purchase-license?session_id=cs_live_abcdefghij1234"]);

async function call(fn, url, status) {
  const handler = (await import(`../functions/${fn}.mjs`)).default;
  globalThis.fetch = async () => new Response(JSON.stringify({ error: { message: "x" } }), { status });
  const origErr = console.error;
  console.error = () => {};
  try {
    return await handler(new Request(url, { headers: { "x-nf-client-connection-ip": "203.0.113.9" } }));
  } finally { console.error = origErr; }
}

for (const [fn, url] of DOORS) {
  for (const status of [429, 500, 503]) {
    test(`${fn}: Stripe ${status} answers 502 try-again, not 403 not-valid`, async () => {
      const res = await call(fn, url, status);
      const body = await res.text();
      assert.equal(res.status, 502, body);
      assert.match(body, /stripe_unreachable/);
    });
  }
  test(`${fn}: Stripe 404 still answers 403 session_not_found`, async () => {
    const res = await call(fn, url, 404);
    const body = await res.text();
    assert.equal(res.status, 403, body);
    assert.match(body, /session_not_found/);
  });
}

test("stripeFetchAny passes a timeout signal, and a caller's own signal wins", async () => {
  const { stripeFetchAny, STRIPE_TIMEOUT_MS } = await import("../lib/stripe-account.mjs");
  assert.equal(STRIPE_TIMEOUT_MS, 8000);
  const seen = [];
  globalThis.fetch = async (_u, init) => { seen.push(init.signal); return new Response("{}", { status: 200 }); };
  await stripeFetchAny("https://api.stripe.com/v1/x");
  assert.ok(seen[0] instanceof AbortSignal);
  const own = new AbortController().signal;
  await stripeFetchAny("https://api.stripe.com/v1/x", { signal: own });
  assert.equal(seen[1], own);
});

test("two accounts: one says 404 and the other cannot be reached -> 502 try-again, not 403 not-valid", async () => {
  env.STRIPE_SECRET_KEY_NEW = "sk_test_new";
  try {
    const handler = (await import("../functions/moderntex-download.mjs")).default;
    globalThis.fetch = async (_u, init) => {
      if (init.headers.Authorization === "Bearer sk_test_new") throw new Error("TimeoutError");
      return new Response("{}", { status: 404 });
    };
    const origErr = console.error; console.error = () => {};
    let res;
    try {
      res = await handler(new Request("https://purplelink.llc/.netlify/functions/moderntex-download?session_id=cs_live_abcdefghij1234"));
    } finally { console.error = origErr; }
    assert.equal(res.status, 502, await res.clone().text());
    // Both accounts answering 404 is still a real "not found".
    globalThis.fetch = async () => new Response("{}", { status: 404 });
    const res2 = await handler(new Request("https://purplelink.llc/.netlify/functions/moderntex-download?session_id=cs_live_abcdefghij1234"));
    assert.equal(res2.status, 403);
  } finally { delete env.STRIPE_SECRET_KEY_NEW; }
});
