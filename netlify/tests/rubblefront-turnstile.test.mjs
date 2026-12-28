// The spam check on the RubbleFront list. humanOk is stubbed; its own rules are in turnstile.test.mjs.
// Run with: node --experimental-test-module-mocks --test netlify/tests/rubblefront-turnstile.test.mjs
import { test, mock } from "node:test";
import assert from "node:assert/strict";

let ok = false;
const asked = [], writes = [], sent = [];
const stub = (path, m) => { try { mock.module(path, { exports: m }); } catch { mock.module(path, { namedExports: m }); } };
stub("../lib/turnstile.mjs", { humanOk: async (token, opts) => { asked.push([token, opts]); return ok; } });
stub("@netlify/blobs", { getStore: () => ({ get: async () => null, set: async (k) => void writes.push(k), delete: async () => {}, list: async () => ({ blobs: [] }) }) });
globalThis.Netlify = { env: { get: (k) => ({ RESEND_API_KEY: "re_dummy" })[k] } };
globalThis.fetch = async (url) => { sent.push(String(url)); return new Response("{}", { status: 200 }); };
const { default: subscribe, RUBBLEFRONT_SITE_KEY } = await import("../functions/rubblefront-subscribe.mjs");

const send = (type, body) => subscribe(new Request("https://purplelink.llc/.netlify/functions/rubblefront-subscribe", {
  method: "POST", headers: { "Content-Type": type, origin: "https://rubblefront.com", "x-nf-client-connection-ip": "203.0.113.9" }, body,
}));
const json = () => send("application/json", JSON.stringify({ email: "a@example.org", source: "hero", human: "tok" }));

test("a refused check is a 403 for the script and /thanks/?error=1 for a plain form, with nothing stored or sent", async () => {
  const r = await json();
  assert.equal(r.status, 403);
  assert.equal((await r.json()).error, "human_check");
  const f = await send("application/x-www-form-urlencoded", new URLSearchParams({ email: "a@example.org", "cf-turnstile-response": "native" }).toString());
  assert.equal(f.status, 303);
  assert.equal(f.headers.get("location"), "https://rubblefront.com/thanks/?error=1");
  assert.deepEqual([writes, sent], [[], []]);
  assert.deepEqual(asked.map((a) => a[0]), ["tok", "native"]);
  assert.deepEqual(asked[0][1], { action: "rubblefront", ip: "203.0.113.9", hosts: ["rubblefront.com", "www.rubblefront.com"], siteKey: RUBBLEFRONT_SITE_KEY });
});

test("a good check goes on to the confirmation email", async () => {
  ok = true;
  assert.equal((await json()).status, 200);
  assert.equal(sent.length, 1);
});

test("the site key is never a Cloudflare test key", () => assert.doesNotMatch(RUBBLEFRONT_SITE_KEY, /^[123]x0000/));
