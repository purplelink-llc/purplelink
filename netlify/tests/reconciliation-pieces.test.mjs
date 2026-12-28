// The Netlify side of the daily reconciliation: the synthetic probe (written, read back, deleted, never counted, inert without
// its secret), the collector heartbeat and its dead man's switch (silent until a first heartbeat, one email a day when stale),
// and the order ledger (read, idempotent backfill from Stripe).
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/reconciliation-pieces.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
const reads = [];   // [key, consistency] of every single-record read
const blobsModule = {
  getStore: (arg, name = typeof arg === "string" ? arg : arg.name) => ({
    get: async (k) => { reads.push([`${name}/${k}`, arg.consistency || "eventual"]); return stores.get(`${name}/${k}`) ?? null; },
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, structuredClone(v)); },
    delete: async (k) => { stores.delete(`${name}/${k}`); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { STATS_TOKEN: "tok-123", PL_SYNTHETIC_SECRET: "probe-secret-0123456789", RESEND_API_KEY: "re_x", ALERT_EMAIL_TO: "ops@example.com", STRIPE_SECRET_KEY: "sk_test_x" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: track } = await import("../functions/track.mjs");
const stats = (await import("../functions/stats.mjs")).default;
const { default: heartbeat } = await import("../functions/heartbeat.mjs");
const { checkHeartbeat } = await import("../functions/heartbeat-watch.mjs");
const { default: ledger } = await import("../functions/order-ledger.mjs");

const ID = "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";
const TODAY = new Date().toISOString().slice(0, 10);
let emails, n = 0, stripeSession;
beforeEach(() => {
  stores.clear(); emails = []; n = 0; stripeSession = null; env.PL_SYNTHETIC_SECRET = "probe-secret-0123456789";
  globalThis.fetch = async (url, init = {}) => {
    const u = String(url);
    if (u.startsWith("https://api.resend.com/")) { emails.push(JSON.parse(init.body)); return new Response("{}", { status: 200 }); }
    if (u.startsWith("https://api.stripe.com/v1/checkout/sessions/")) return stripeSession ? Response.json(stripeSession) : new Response("{}", { status: 404 });
    throw new Error(`unexpected fetch ${u}`);
  };
});
const trackReq = (method, { query = "", body, secret = "probe-secret-0123456789" } = {}) => track(new Request(`https://purplelink.llc/.netlify/functions/track${query}`, {
  method, headers: { "user-agent": "ModernPaper/1.3.0", "x-nf-client-connection-ip": `198.51.100.${++n}`, ...(secret ? { "x-pl-synthetic": secret } : {}) }, body: body ? JSON.stringify(body) : undefined,
}));
const ev = { t: "app_first_launch", m: "modernpaper:1.3.0", h: "app", id: ID, at: Math.floor(Date.now() / 1000) };
const key = `analytics/ev2/modernpaper/${TODAY}/${ID}`;

test("probe: written marked synthetic, never counted by stats, read back, then deleted", async () => {
  assert.equal((await trackReq("POST", { body: ev })).status, 204);
  assert.equal(stores.get(key).synthetic, true);
  const out = await (await stats(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok-123&days=2"))).json();
  assert.deepEqual(out.appEvents, {});
  const back = await trackReq("GET", { query: `?app=modernpaper&day=${TODAY}&id=${ID}` });
  assert.equal(back.status, 200);
  assert.equal((await back.json()).id, ID);
  assert.deepEqual(reads.filter(([k]) => k === key).at(-1), [key, "strong"], "an eventual read can miss a record written a moment ago");
  assert.equal((await trackReq("DELETE", { query: `?app=modernpaper&day=${TODAY}&id=${ID}` })).status, 204);
  assert.equal(stores.has(key), false);
});

test("probe: a real (non-synthetic) record can never be read or deleted through it", async () => {
  stores.set(key, { type: "app_first_launch", id: ID });
  assert.equal((await trackReq("GET", { query: `?app=modernpaper&day=${TODAY}&id=${ID}` })).status, 404);
  assert.equal((await trackReq("DELETE", { query: `?app=modernpaper&day=${TODAY}&id=${ID}` })).status, 404);
  assert.equal(stores.has(key), true);
});

test("probe: a wrong or missing secret, or no secret configured, is just a normal request (405 for GET and DELETE)", async () => {
  assert.equal((await trackReq("GET", { secret: "wrong", query: `?app=modernpaper&day=${TODAY}&id=${ID}` })).status, 405);
  assert.equal((await trackReq("DELETE", { secret: "", query: `?app=modernpaper&day=${TODAY}&id=${ID}` })).status, 405);
  env.PL_SYNTHETIC_SECRET = "";
  assert.equal((await trackReq("GET", { secret: "", query: `?app=modernpaper&day=${TODAY}&id=${ID}` })).status, 405);
  // with the secret unset, a request that sends any header value is NOT synthetic: it is stored and counted as a real event
  await trackReq("POST", { body: ev, secret: "anything-at-all-123456" });
  assert.equal(stores.get(key).synthetic, undefined);
});

test("probe: a synthetic web event is dropped, and bad probe parameters are 400", async () => {
  await trackReq("POST", { body: { t: "pageview", p: "/", h: "purplelink.llc" } });
  assert.equal([...stores.keys()].filter((k) => k.startsWith("analytics/ev/")).length, 0);
  assert.equal((await trackReq("GET", { query: "?app=nope&day=x&id=y" })).status, 400);
});

const hb = (method, token = "tok-123") => heartbeat(new Request("https://purplelink.llc/.netlify/functions/heartbeat", { method, headers: { "x-stats-token": token } }));

test("heartbeat: the token is required, POST stores the time, GET reports the age", async () => {
  assert.equal((await hb("POST", "bad")).status, 401);
  assert.equal((await hb("POST")).status, 204);
  const got = await (await hb("GET")).json();
  assert.ok(got.ts > 0 && got.ageHours < 0.1);
});

test("dead man's switch: silent with no heartbeat yet, silent when fresh, one email when 36 h stale, not again within a day", async () => {
  const now = Date.now();
  assert.equal(await checkHeartbeat(now), "no-heartbeat-yet");
  stores.set("analytics-health/collector-heartbeat", { ts: now - 35 * 3600000 });
  assert.equal(await checkHeartbeat(now), "fresh");
  stores.set("analytics-health/collector-heartbeat", { ts: now - 37 * 3600000 });
  assert.equal(await checkHeartbeat(now), "alerted");
  assert.equal(emails.length, 1);
  assert.match(emails[0].subject, /collector has gone quiet/);
  assert.equal(await checkHeartbeat(now + 3600000), "already-alerted");
  assert.equal(emails.length, 1);
  assert.equal(await checkHeartbeat(now + 25 * 3600000), "alerted");
  assert.equal(emails.length, 2);
});

const led = (method, { query = "", body, token = "tok-123" } = {}) => ledger(new Request(`https://purplelink.llc/.netlify/functions/order-ledger${query}`, {
  method, headers: { "x-stats-token": token }, body: body ? JSON.stringify(body) : undefined,
}));
const SID = "cs_live_abcdefghij1234567890";

test("ledger: token required; GET lists orders since a day with the write-failure count", async () => {
  assert.equal((await led("GET", { query: `?since=${TODAY}`, token: "x" })).status, 401);
  assert.equal((await led("GET", { query: "?since=nope" })).status, 400);
  stores.set(`orders/order/${SID}`, { session: SID, created: Date.now() });
  stores.set(`orders/order/cs_live_old`, { session: "cs_live_old", created: Date.parse("2020-01-01") });
  stores.set(`analytics-health/wf/${TODAY}/1-a`, "order record");
  const out = await (await led("GET", { query: `?since=${TODAY}` })).json();
  assert.deepEqual(out.orders.map((o) => o.session), [SID]);
  assert.equal(out.writeFailures, 1);
});

test("ledger: POST backfills a paid session once, skips unpaid ones and bad ids, and never overwrites", async () => {
  stripeSession = { id: SID, payment_status: "paid", status: "complete", amount_total: 900, currency: "usd", livemode: true, created: 1766300000, metadata: { product: "moderntex" } };
  const first = await (await led("POST", { body: { sessions: [SID, "nope"] } })).json();
  assert.deepEqual(first.written, [SID]);
  assert.equal(stores.get(`orders/order/${SID}`).event, "backfill");
  const again = await (await led("POST", { body: { sessions: [SID] } })).json();
  assert.deepEqual(again.exists, [SID]);
  stripeSession = { ...stripeSession, id: "cs_live_unpaid0123456789", payment_status: "unpaid" };
  const unpaid = await (await led("POST", { body: { sessions: ["cs_live_unpaid0123456789"] } })).json();
  assert.deepEqual(unpaid.skipped, ["cs_live_unpaid0123456789"]);
});
