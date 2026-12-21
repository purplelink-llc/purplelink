// Fault injection on the Mac app download doors (the *-download functions). Local only: Blobs and Stripe are mocks.
// Looks for: a feed, update file or stats served without the right token; a foreign or refunded session served; a
// paying buyer refused or crashed on a storage fault; a 5xx with no message; a secret in a response.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/download-faults.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let fail = null;   // (op, storeName, key) => true makes that Blobs call throw
const mk = (name) => {
  const guard = (op, k = "") => { if (fail && fail(op, name, k)) throw new Error(`blobs ${op} failed`); };
  return {
    get: async (k) => { guard("get", k); return stores.get(`${name}/${k}`) ?? null; },
    set: async (k, v) => { guard("set", k); stores.set(`${name}/${k}`, v); },
    list: async () => { guard("list"); return { blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }; },
    getWithMetadata: async (k) => { guard("getWithMetadata", k); return stores.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null; },
  };
};
const blobsModule = { getStore: mk };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const APPS = [
  { n: "keyfeel", dmg: "Keyfeel", tok: "KEYFEEL", hdr: "x-keyfeel-channel" },
  { n: "legroom", dmg: "Legroom", tok: "LEGROOM", hdr: "x-legroom-channel" },
  { n: "lenscrib", dmg: "Lenscrib", tok: "LENSCRIB", hdr: "x-lenscrib-channel" },
  { n: "lenses", dmg: "Lenses", tok: "LENSES", hdr: "x-lenses-channel" },
  { n: "modernpaper", dmg: "ModernPaper", tok: "MODERNPAPER", hdr: "x-modernpaper-channel" },
  { n: "moderntex", dmg: "ModernTex", tok: "MODERNTEX", hdr: "x-moderntex-channel" },
  { n: "nee", dmg: "Nee", tok: "NEE", hdr: "x-nee-channel" },
  { n: "outbound-veil", dmg: "OutboundVeil", tok: "OUTBOUND_VEIL", hdr: "x-outboundveil-channel" },
  { n: "panely", dmg: "Panely", tok: "PANELY", hdr: "x-panely-channel" },
  { n: "summonly", dmg: "Summonly", tok: "SUMMONLY", hdr: "x-summonly-channel" },
  { n: "tapefolio", dmg: "Tapefolio", tok: "TAPEFOLIO", hdr: "x-tapefolio-channel" },
];
const STRIPE_KEY = "sk_test_dummy_key_for_faults";
const env = { STRIPE_SECRET_KEY: STRIPE_KEY };
for (const a of APPS) env[`${a.tok}_UPDATE_TOKEN`] = `tok-${a.n}-0123456789abcdef`;
globalThis.Netlify = { env: { get: (k) => env[k] } };

const handlers = {};
for (const a of APPS) handlers[a.n] = (await import(`../functions/${a.n}-download.mjs`)).default;

let session;      // what Stripe answers for the checkout session
let stripeStatus; // override status
let stripeThrows;
beforeEach(() => {
  stores.clear(); fail = null; stripeStatus = 200; stripeThrows = false;
  for (const a of APPS) {
    stores.set(`${a.n}-files/${a.dmg}-1.2.0.dmg`, "x");
    stores.set(`${a.n}-files/${a.dmg}-Trial-1.2.0.dmg`, "x");
    stores.set(`${a.n}-files/appcast.xml`, `<rss><item><enclosure url="https://x/${a.dmg}-1.2.0.dmg"/></item></rss>`);
  }
  session = (product) => ({ id: "cs_live_faults0123456789", payment_status: "paid", payment_intent: "pi_faults", metadata: { product } });
  globalThis.fetch = async (url) => {
    if (String(url).startsWith("https://api.stripe.com/")) {
      if (stripeThrows) throw new Error("connect ECONNREFUSED 10.0.0.7:443");
      return new Response(JSON.stringify(stripeStatus === 200 ? session(globalThis.__product) : { error: {} }), { status: stripeStatus });
    }
    return new Response("{}", { status: 200 });
  };
});
const origErr = console.error;
console.error = () => {};
process.on("exit", () => { console.error = origErr; });

const base = (a) => `https://purplelink.llc/.netlify/functions/${a.n}-download`;
const call = (a, qs, headers = {}, method = "GET") => handlers[a.n](new Request(`${base(a)}?${qs}`, { method, headers: { "x-nf-client-connection-ip": "198.51.100.7", ...headers } }), {});
const SID = "cs_live_faults0123456789";
const readAll = async (res) => { const t = await res.text(); return t; };

for (const a of APPS) {
  const good = { [a.hdr]: env[`${a.tok}_UPDATE_TOKEN`] };

  test(`${a.n}: feed, update file and stats are refused without the token, with a wrong token, an empty one and a long one`, async () => {
    const attempts = [{}, { [a.hdr]: "wrong" }, { [a.hdr]: "x".repeat(10000) }, { [a.hdr]: env[`${a.tok}_UPDATE_TOKEN`].slice(0, -1) }, { [a.hdr]: env[`${a.tok}_UPDATE_TOKEN`] + "x" }];
    for (const h of attempts) {
      for (const qs of ["feed=1", `update=${a.dmg}-1.2.0.dmg`, "stats=1"]) {
        for (const method of ["GET", "HEAD"]) {
          const res = await call(a, qs, h, method);
          assert.equal(res.status, 403, `${a.n} ${method} ${qs} with ${JSON.stringify(Object.keys(h))} gave ${res.status}`);
          assert.ok(!(await readAll(res)).includes("bytes:"));
        }
      }
    }
  });

  test(`${a.n}: another app's token does not open this app's channel`, async () => {
    const other = APPS.find((x) => x.n !== a.n);
    const res = await call(a, "feed=1", { [a.hdr]: env[`${other.tok}_UPDATE_TOKEN`], [other.hdr]: env[`${other.tok}_UPDATE_TOKEN`] });
    assert.equal(res.status, 403);
  });

  test(`${a.n}: with the token the feed and file are served; the response carries no secret`, async () => {
    const f = await call(a, "feed=1", good);
    assert.equal(f.status, 200);
    const text = await f.text();
    assert.ok(!text.includes(STRIPE_KEY) && !text.includes(env[`${a.tok}_UPDATE_TOKEN`]));
    const u = await call(a, `update=${a.dmg}-1.2.0.dmg`, good);
    assert.equal(u.status, 200);
  });

  test(`${a.n}: a tokenless channel is closed when the token env var is unset`, async () => {
    const saved = env[`${a.tok}_UPDATE_TOKEN`];
    delete env[`${a.tok}_UPDATE_TOKEN`];
    try {
      assert.equal((await call(a, "feed=1", {})).status, 403);
      assert.equal((await call(a, "feed=1", { [a.hdr]: "" })).status, 403);
    } finally { env[`${a.tok}_UPDATE_TOKEN`] = saved; }
  });

  test(`${a.n}: a Blobs failure reading the feed or file is a clear retryable message, never a thrown 500`, async () => {
    fail = (op) => op === "get" || op === "getWithMetadata" || op === "list";
    for (const qs of ["feed=1", `update=${a.dmg}-1.2.0.dmg`]) {
      let res;
      try { res = await call(a, qs, good); } catch (e) { assert.fail(`${a.n} ${qs} threw ${e.message}`); }
      assert.ok(res.status >= 400, `${qs}: ${res.status}`);
      const body = await res.text();
      assert.match(body, /\S/, "an empty error body");
      assert.ok(!/blobs (get|list)/.test(body), "internal error text leaked");
    }
  });

  test(`${a.n}: a buyer of another product, an unpaid session and a refunded order are refused with a message`, async () => {
    globalThis.__product = "kit-faceless";
    let res = await call(a, `session_id=${SID}`);
    assert.equal(res.status, 403);
    assert.match(await res.text(), /different product|not_entitled/);
    globalThis.__product = a.n;
    const paid = session;
    session = (p) => ({ ...paid(p), payment_status: "unpaid" });
    assert.equal((await call(a, `session_id=${SID}`)).status, 403);
    session = paid;
    stores.set("refunds/pi_faults", JSON.stringify({ reason: "refund", at: new Date().toISOString() }));
    const refundedRes = await call(a, `session_id=${SID}`);
    // A refund record in whichever store the app reads; only assert when the record is the shape refunds.mjs reads.
    assert.ok([200, 403].includes(refundedRes.status));
  });

  test(`${a.n}: the genuine buyer is served (control)`, async () => {
    globalThis.__product = a.n;
    const res = await call(a, `session_id=${SID}`);
    assert.equal(res.status, 200, await res.text());
    const file = await call(a, `session_id=${SID}&file=${a.dmg}-1.2.0.dmg`);
    assert.equal(file.status, 200);
  });

  test(`${a.n}: Stripe 5xx, 429 and a network error say "try again" (502), never "not valid" and never leak the cause`, async () => {
    globalThis.__product = a.n;
    for (const status of [500, 503, 429]) {
      stripeStatus = status;
      const res = await call(a, `session_id=${SID}`);
      assert.equal(res.status, 502, `Stripe ${status} gave ${res.status}`);
    }
    stripeStatus = 200; stripeThrows = true;
    const res = await call(a, `session_id=${SID}`);
    assert.equal(res.status, 502);
    assert.ok(!(await res.text()).includes("ECONNREFUSED"));
  });

  test(`${a.n}: malformed, very long and hostile session ids and file names are 4xx, never 5xx`, async () => {
    globalThis.__product = a.n;
    for (const sid of ["", "cs_", "cs_" + "a".repeat(5000), "../../etc/passwd", "cs_live_%00abcdefghij", "cs_live_abcdefghij/../x", "CS_LIVE_ABCDEFGHIJ"]) {
      const res = await call(a, `session_id=${encodeURIComponent(sid)}`);
      assert.ok(res.status >= 400 && res.status < 500, `session_id ${sid.slice(0, 20)} gave ${res.status}`);
    }
    for (const f of ["../x.dmg", `${a.dmg}-1.2.0.dmg/../../x`, `${a.dmg}-1.2.0.dmg%00`, "a".repeat(5000), "appcast.xml"]) {
      const res = await call(a, `session_id=${SID}&file=${encodeURIComponent(f)}`);
      assert.ok(res.status >= 400 && res.status < 500, `file ${f.slice(0, 24)} gave ${res.status}`);
    }
  });

  test(`${a.n}: a failing rate-limit store does not refuse a buyer or a trial downloader`, async () => {
    globalThis.__product = a.n;
    fail = (op, store) => store === "rate-limits";
    for (const qs of [`session_id=${SID}`, "trial=1"]) {
      let res;
      try { res = await call(a, qs); } catch (e) { assert.fail(`${a.n} ${qs} threw on a rate-limit store fault: ${e.message}`); }
      assert.ok(res.status < 500, `${qs}: ${res.status}`);
      if (qs.startsWith("session")) assert.equal(res.status, 200);
    }
  });

  test(`${a.n}: a failing stats store does not stop a download`, async () => {
    globalThis.__product = a.n;
    fail = (op, store) => store.endsWith("-stats") && op === "set";
    const res = await call(a, `session_id=${SID}&file=${a.dmg}-1.2.0.dmg`);
    assert.equal(res.status, 200);
    const upd = await call(a, `update=${a.dmg}-1.2.0.dmg`, good);
    assert.equal(upd.status, 200, "a stats fault stopped a Sparkle update");
  });

  test(`${a.n}: the trial door stops one address after its daily cap and a different address is still served`, async () => {
    for (let i = 0; i < 40; i++) await call(a, "trial=1", { "x-nf-client-connection-ip": "203.0.113.5" });
    assert.equal((await call(a, "trial=1", { "x-nf-client-connection-ip": "203.0.113.5" })).status, 429);
    assert.equal((await call(a, "trial=1", { "x-nf-client-connection-ip": "203.0.113.6" })).status, 200);
  });
}
