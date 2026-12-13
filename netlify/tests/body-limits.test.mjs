// body.mjs and the public handlers that read through it: an over-size body is refused, normal bodies still work.
// A request with no Content-Length (chunked) is the case a header-only check misses, so it is tested too.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/body-limits.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => undefined } };

const { readBodyText, readJson, readForm, MAX_JSON_BYTES } = await import("../lib/body.mjs");
const { default: checkout } = await import("../functions/checkout.mjs");
const { default: unsubscribe } = await import("../functions/unsubscribe.mjs");

const URL_ = "https://purplelink.llc/x";

// Chunked body: a stream with no Content-Length header.
function chunked(parts, headers = {}) {
  const enc = new TextEncoder();
  const body = new ReadableStream({
    start(c) { for (const p of parts) c.enqueue(enc.encode(p)); c.close(); },
  });
  return new Request(URL_, { method: "POST", body, duplex: "half", headers });
}
const post = (body, headers = {}) => new Request(URL_, { method: "POST", body, headers });

test("readBodyText returns the text of a small body", async () => {
  assert.equal(await readBodyText(post("hello")), "hello");
  assert.equal(await readBodyText(new Request(URL_, { method: "POST" })), "");
});

test("readBodyText refuses a body over the cap by declared length", async () => {
  assert.equal(await readBodyText(post("x".repeat(101)), 100), null);
  assert.equal(await readBodyText(post("x".repeat(100)), 100), "x".repeat(100));
});

test("readBodyText refuses an over-size chunked body with no Content-Length", async () => {
  const req = chunked(["x".repeat(60), "x".repeat(60)]);
  assert.equal(req.headers.get("content-length"), null);
  assert.equal(await readBodyText(req, 100), null);
});

test("readBodyText refuses when the declared length is a lie in the other direction", async () => {
  const req = chunked(["x".repeat(500)], { "content-length": "5" });
  assert.equal(await readBodyText(req, 100), null);
});

test("readBodyText keeps multi-byte characters that straddle chunks", async () => {
  const enc = new TextEncoder().encode("é");
  const body = new ReadableStream({ start(c) { c.enqueue(enc.slice(0, 1)); c.enqueue(enc.slice(1)); c.close(); } });
  const req = new Request(URL_, { method: "POST", body, duplex: "half" });
  assert.equal(await readBodyText(req, 100), "é");
});

test("readJson parses small JSON and returns null for too large or malformed", async () => {
  assert.deepEqual(await readJson(post('{"a":1}')), { a: 1 });
  assert.equal(await readJson(post("{nope")), null);
  assert.equal(await readJson(post(JSON.stringify({ pad: "x".repeat(MAX_JSON_BYTES) }))), null);
  assert.equal(await readJson(chunked(['{"pad":"', "x".repeat(MAX_JSON_BYTES), '"}'])), null);
});

test("readForm parses a form and gives {} when too large", async () => {
  assert.deepEqual(await readForm(post("a=1&b=two")), { a: "1", b: "two" });
  assert.deepEqual(await readForm(post("a=" + "x".repeat(200)), 100), {});
});

test("checkout refuses an over-size JSON body before looking at it", async () => {
  const big = JSON.stringify({ product: "moderntex", pad: "x".repeat(40 * 1024) });
  const res = await checkout(post(big, { "content-type": "application/json", origin: "https://purplelink.llc" }), {});
  assert.equal(res.status, 400);
  assert.equal((await res.json()).error, "invalid_request");
});

test("unsubscribe ignores the fields of an over-size form body", async () => {
  const body = "email=a%40b.co&token=t&pad=" + "x".repeat(40 * 1024);
  const res = await unsubscribe(new Request(URL_, {
    method: "POST", body, headers: { "content-type": "application/x-www-form-urlencoded" },
  }), {});
  // The fields were dropped, so it behaves as a request with no email or token, never as one that carried them.
  assert.notEqual(res.status, 500);
  assert.ok(!(await res.text()).includes("a@b.co"));
});
