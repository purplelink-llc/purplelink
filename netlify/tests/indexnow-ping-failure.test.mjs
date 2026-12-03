// A refused IndexNow ping is logged and answered 502 (it used to be 200 with 'failed' only in the body); a good ping
// is unchanged. Both outbound fetches carry a timeout.
//
// Run with: node --test netlify/tests/indexnow-ping-failure.test.mjs

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

process.env.INDEXNOW_WEBHOOK_TOKEN = "tok";
globalThis.Netlify = { env: { get: (k) => process.env[k] } };
const { default: handler } = await import("../functions/indexnow-ping.mjs");

const today = new Date().toISOString().slice(0, 10);
const sitemap = `<urlset><url><loc>https://purplelink.llc/a/</loc><lastmod>${today}</lastmod></url></urlset>`;
let errors, signals, indexnowStatus;
const orig = console.error;
beforeEach(() => {
  errors = []; signals = [];
  console.error = (...a) => errors.push(a.join(" "));
  globalThis.fetch = async (url, init = {}) => {
    signals.push(init.signal);
    if (String(url).endsWith("/sitemap.xml")) return new Response(sitemap, { status: 200 });
    return new Response("nope", { status: indexnowStatus });
  };
});
process.on("exit", () => { console.error = orig; });
const call = () => handler(new Request("https://purplelink.llc/.netlify/functions/indexnow-ping?token=tok", { method: "POST" }), {});

test("a refused ping is logged and answered 502", async () => {
  indexnowStatus = 422;
  const r = await call();
  assert.equal(r.status, 502);
  assert.equal((await r.json()).status, "failed");
  assert.ok(errors.some((e) => /IndexNow answered 422/.test(e)), errors.join("\n"));
});

test("a good ping is unchanged: 200 pinged, nothing logged", async () => {
  indexnowStatus = 200;
  const r = await call();
  assert.equal(r.status, 200);
  assert.equal((await r.json()).status, "pinged");
  assert.deepEqual(errors, []);
});

test("both fetches carry a timeout signal", async () => {
  indexnowStatus = 200;
  await call();
  assert.equal(signals.length, 2);
  for (const s of signals) assert.ok(s instanceof AbortSignal);
});
