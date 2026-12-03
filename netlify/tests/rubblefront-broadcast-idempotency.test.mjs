// A broadcast batch that Resend accepts but answers after the timeout must not be sent twice when the broadcast is
// resumed. The batch call carries an Idempotency-Key from the broadcast id and that batch's recipients (order does not
// matter), so the resume reuses it and Resend (which dedupes keys for 24 h) does not send again.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/rubblefront-broadcast-idempotency.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const m = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => m.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { m.set(`${name}/${k}`, v); },
    delete: async (k) => { m.delete(`${name}/${k}`); },
    list: async () => ({ blobs: [...m.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { RESEND_API_KEY: "re_dummy", RUBBLEFRONT_BROADCAST_SECRET: "test-secret" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: broadcast, batchIdempotencyKey, BATCH_TIMEOUT_MS } = await import("../functions/rubblefront-broadcast.mjs");
const rf = await import("../lib/rubblefront-list.mjs");

// A fake Resend that honours Idempotency-Key the way Resend does: a repeated key sends nothing new.
let delivered, keysSeen, slowFirst;
beforeEach(() => {
  m.clear(); delivered = []; keysSeen = new Set(); slowFirst = true;
  for (const e of ["a@example.com", "b@example.com", "c@example.com"]) {
    m.set(`${rf.STORE}/${e}`, JSON.stringify({ email: e, status: "confirmed", unsubscribeToken: "t".repeat(48) }));
  }
  globalThis.fetch = async (_url, init = {}) => {
    const key = init.headers["Idempotency-Key"];
    if (!key || !keysSeen.has(key)) {
      if (key) keysSeen.add(key);
      for (const mail of JSON.parse(init.body)) delivered.push(mail.to[0]);
    }
    if (slowFirst) {
      slowFirst = false;
      // Accepted and sent, but the answer arrives after our timeout.
      throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
    }
    return Response.json({ data: [] });
  };
});
const send = () => broadcast(new Request("https://purplelink.llc/.netlify/functions/rubblefront-broadcast", {
  method: "POST", headers: { authorization: "Bearer test-secret", "content-type": "application/json" },
  body: JSON.stringify({ action: "send", broadcastId: "devlog-0007", subject: "s", text: "t", html: "<p>h</p>" }),
}));

test("a slow success then a resume sends each recipient exactly once", async () => {
  const oe = console.error; console.error = () => {};
  let first;
  try { first = await send(); } finally { console.error = oe; }
  assert.equal(first.status, 502);                // timed out: not marked sent
  const second = await send();                    // the operator resumes
  assert.equal(second.status, 200);
  assert.deepEqual(delivered.sort(), ["a@example.com", "b@example.com", "c@example.com"]);
});

test("the key depends on the broadcast and the recipients, not their order", () => {
  const k1 = batchIdempotencyKey("devlog-0007", ["a@example.com", "b@example.com"]);
  assert.equal(k1, batchIdempotencyKey("devlog-0007", ["b@example.com", "a@example.com"]));
  assert.notEqual(k1, batchIdempotencyKey("devlog-0008", ["a@example.com", "b@example.com"]));
  assert.notEqual(k1, batchIdempotencyKey("devlog-0007", ["a@example.com", "c@example.com"]));
  assert.ok(k1.length <= 256 && !/@/.test(k1), "short, and no address in the key");
});

test("the batch timeout is long enough for a slow accept and under the 60 s function limit", () => {
  assert.ok(BATCH_TIMEOUT_MS >= 20000 && BATCH_TIMEOUT_MS < 60000);
});

test("a subscriber added between a slow batch and its resume does not make anyone get two copies", async () => {
  const oe = console.error; console.error = () => {};
  let first;
  try { first = await send(); } finally { console.error = oe; }
  assert.equal(first.status, 502);                // a, b, c accepted by Resend, but we timed out
  // Someone confirms before the operator resumes. Without the pending batch this reshaped the batch, changed its
  // key, and Resend sent a, b and c a second copy.
  m.set(`${rf.STORE}/aa@example.com`, JSON.stringify({ email: "aa@example.com", status: "confirmed", unsubscribeToken: "u".repeat(48) }));
  const resumed = await (await send()).json();
  assert.equal(resumed.resumed, true);
  assert.equal(resumed.remaining, 1);
  const last = await (await send()).json();
  assert.deepEqual([last.sent, last.remaining], [1, 0]);
  assert.deepEqual(delivered.sort(), ["a@example.com", "aa@example.com", "b@example.com", "c@example.com"]);
  assert.equal([...m.keys()].filter((k) => k.startsWith("rf-broadcast-pending/")).length, 0, "pending batch cleared");
});

test("a batch that keeps failing stays pending and is re-sent unchanged, with the same key", async () => {
  const bodies = [];
  globalThis.fetch = async (_url, init = {}) => {
    bodies.push([init.headers["Idempotency-Key"], init.body]);
    return new Response("{}", { status: 503 });
  };
  const oe = console.error; console.error = () => {};
  try {
    assert.equal((await send()).status, 502);
    m.set(`${rf.STORE}/aa@example.com`, JSON.stringify({ email: "aa@example.com", status: "confirmed", unsubscribeToken: "u".repeat(48) }));
    assert.equal((await send()).status, 502);
  } finally { console.error = oe; }
  assert.equal(bodies.length, 2);
  assert.deepEqual(bodies[1], bodies[0]);
});
