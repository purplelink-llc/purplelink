// Summonly delivery: buyer door (paid session of summonly or app-suite), public trial with a daily
// cap, and the token-gated update channel. Stripe and Netlify Blobs are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/summonly-download.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let stuck = false;   // the stats store never answers
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { if (stuck && name.endsWith("-stats")) await new Promise(() => {}); stores.set(`${name}/${k}`, v); },
    list: async (o = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${o.prefix || ""}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
    getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const TOKEN = "channel-token-for-tests-0123456789";
const env = { STRIPE_SECRET_KEY: "sk_test_dummy", SUMMONLY_UPDATE_TOKEN: TOKEN };
globalThis.Netlify = { env: { get: (k) => env[k] } };

const handler = (await import("../functions/summonly-download.mjs")).default;
const { issueSummonlyLicense } = await import("../lib/summonly-license.mjs");

const SESSION = "cs_live_abcdefghij1234";
let session;
let stripeCalls;
const APPCAST = `<rss><channel><item><enclosure url="https://example.invalid/some/path/Summonly-1.0.0.dmg" sparkle:edSignature="sig" length="9"/></item></channel></rss>`;

beforeEach(() => {
  stores.clear();
  stripeCalls = 0;
  stores.set("summonly-files/Summonly-1.0.0.dmg", "x");
  stores.set("summonly-files/Summonly-1.1.0.dmg", "x");
  stores.set("summonly-files/Summonly-1.10.0.dmg", "x");
  stores.set("summonly-files/appcast.xml", APPCAST);
  env.SUMMONLY_UPDATE_TOKEN = TOKEN;
  session = { id: SESSION, payment_status: "paid", metadata: { product: "summonly" } };
  globalThis.fetch = async (url) => {
    if (String(url).startsWith("https://api.stripe.com/v1/checkout/sessions/")) {
      stripeCalls++;
      return new Response(JSON.stringify(session), { status: 200 });
    }
    throw new Error(`Unexpected fetch to ${url}`);
  };
});

// The handler, then the counting it left to waitUntil, so a test can read the counters.
const call = async (query, headers = {}, method = "GET") => {
  const pending = [];
  const res = await handler(new Request(`https://purplelink.llc/.netlify/functions/summonly-download?${query}`, {
    method, headers: { "x-nf-client-connection-ip": "198.51.100.5", ...headers },
  }), { waitUntil: (p) => pending.push(p) });
  await Promise.all(pending);
  return res;
};

// --- buyer door ---------------------------------------------------------------------

test("a paid Summonly session lists the newest paid DMG, never the trial build", async () => {
  const res = await call(`session_id=${SESSION}`);
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.files.length, 1);
  assert.equal(body.files[0].key, "Summonly-1.10.0.dmg");
  assert.match(body.files[0].label, /Summonly 1\.10\.0 for macOS/);
  assert.ok(!body.files.some((f) => /Trial/.test(f.key)));
  assert.match(body.files[0].url, /summonly-download\?session_id=cs_live_abcdefghij1234&file=Summonly-1\.10\.0\.dmg/);
});

test("a paid session streams a named DMG, including an older release", async () => {
  const res = await call(`session_id=${SESSION}&file=Summonly-1.0.0.dmg`);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "application/x-apple-diskimage");
  assert.match(res.headers.get("content-disposition"), /attachment; filename="Summonly-1\.0\.0\.dmg"/);
  assert.equal(await res.text(), "bytes:Summonly-1.0.0.dmg");
});

test("an unpaid session is refused", async () => {
  session.payment_status = "unpaid";
  const res = await call(`session_id=${SESSION}`);
  assert.equal(res.status, 403);
  assert.equal((await res.json()).error, "not_paid");
});

test("a paid session for another product is refused", async () => {
  for (const product of ["moderntex", "outbound-veil", "legroom", "keyfeel", "kit-bundle", ""]) {
    session.metadata = product ? { product } : {};
    const res = await call(`session_id=${SESSION}`);
    assert.equal(res.status, 403, product);
    assert.equal((await res.json()).error, "not_entitled");
  }
});

test("a paid Mac Suite session is accepted, so existing Suite buyers get Summonly", async () => {
  session.metadata.product = "app-suite";
  const list = await call(`session_id=${SESSION}`);
  assert.equal(list.status, 200);
  assert.equal((await list.json()).files[0].key, "Summonly-1.10.0.dmg");
  assert.equal((await call(`session_id=${SESSION}&file=Summonly-1.0.0.dmg`)).status, 200);
});

test("a session Stripe does not know is refused", async () => {
  globalThis.fetch = async () => new Response("{}", { status: 404 });
  const res = await call(`session_id=${SESSION}`);
  assert.equal(res.status, 403);
  assert.equal((await res.json()).error, "session_not_found");
});

test("a malformed or missing session id never reaches Stripe", async () => {
  for (const q of ["", "session_id=", "session_id=abc", "session_id=cs_x", `session_id=${SESSION}%2F..%2F`]) {
    const res = await call(q);
    assert.equal(res.status, 400, q);
  }
  assert.equal(stripeCalls, 0);
});

test("path traversal and trial or channel names in file= are not served", async () => {
  for (const file of ["../Summonly-1.0.0.dmg", "..%2Fsummonly-files%2FSummonly-1.0.0.dmg", "appcast.xml", "Summonly-Trial-1.2.0.dmg", "Summonly-1.0.0.dmg.bak", "Summonly-1.0.dmg", "summonly-1.0.0.dmg", "KeyFeel-1.0.0.dmg"]) {
    const res = await call(`session_id=${SESSION}&file=${file}`);
    assert.equal(res.status, 404, file);
    assert.equal((await res.json()).error, "unknown_file");
  }
});

test("a well-formed file name that is not in the store is a plain 404, not a crash", async () => {
  const res = await call(`session_id=${SESSION}&file=Summonly-9.9.9.dmg`);
  assert.equal(res.status, 404);
  assert.equal((await res.json()).error, "file_unavailable");
});

test("with no release staged the buyer list says so rather than listing nothing", async () => {
  stores.clear();
  const res = await call(`session_id=${SESSION}`);
  assert.equal(res.status, 500);
  assert.equal((await res.json()).error, "file_unavailable");
});

test("methods other than GET and HEAD are refused", async () => {
  assert.equal((await call(`session_id=${SESSION}`, {}, "POST")).status, 405);
});

// --- trial door ---------------------------------------------------------------------

test("the public download streams the newest DMG without asking Stripe anything", async () => {
  for (const q of ["download=1", "trial=1"]) {
    const res = await call(q);
    assert.equal(res.status, 200, q);
    assert.match(res.headers.get("content-disposition"), /filename="Summonly-1\.10\.0\.dmg"/);
    assert.equal(await res.text(), "bytes:Summonly-1.10.0.dmg");
  }
  assert.equal(stripeCalls, 0);
});

test("the public download is 404 when nothing is staged", async () => {
  for (const k of [...stores.keys()]) if (/\.dmg$/.test(k)) stores.delete(k);
  const res = await call("download=1");
  assert.equal(res.status, 404);
  assert.equal((await res.json()).error, "no_release");
});

test("the public download allows 20 per address per day, then 429; another address is unaffected", async () => {
  for (let i = 0; i < 20; i++) assert.equal((await call("download=1")).status, 200, `download ${i + 1}`);
  const blocked = await call("download=1");
  assert.equal(blocked.status, 429);
  assert.equal((await blocked.json()).error, "rate_limited");
  const other = await call("download=1", { "x-nf-client-connection-ip": "198.51.100.77" });
  assert.equal(other.status, 200);
});

// The handler signs with the production public key compiled into the module, so these tests can only sign with a
// seed that Node accepts next to that key. Node 24 does; a version that checks the pair would return null, and the
// key tests are skipped there rather than failing. The signing itself is covered in summonly-license.test.mjs.
const TEST_SEED = Buffer.alloc(32, 7).toString("base64");
const canSign = issueSummonlyLicense("probe@example.org", (k) => (k === "SUMMONLY_LICENSE_PRIVATE_KEY" ? TEST_SEED : undefined)) !== null;
const KEY_SHAPE = /^SML1-([0-9A-Z]{5}-){21}[0-9A-Z]{4}$/;

test("a purchase returns the buyer's license key, the same every time, and null when signing is not configured", { skip: !canSign && "this Node rejects a seed that does not match the production public key" }, async () => {
  session.customer_details = { email: "Buyer@Example.com" };
  assert.equal((await (await call(`session_id=${SESSION}`)).json()).license, null);
  env.SUMMONLY_LICENSE_PRIVATE_KEY = TEST_SEED;
  const a = (await (await call(`session_id=${SESSION}`)).json()).license;
  session.customer_details = { email: " buyer@example.com " };
  const b = (await (await call(`session_id=${SESSION}`)).json()).license;
  delete env.SUMMONLY_LICENSE_PRIVATE_KEY;
  assert.match(a ?? "", KEY_SHAPE);
  assert.equal(a, b);
});

test("a Mac Suite buyer gets a Summonly key too, the same one as a Summonly-only buyer with that address", { skip: !canSign && "this Node rejects a seed that does not match the production public key" }, async () => {
  env.SUMMONLY_LICENSE_PRIVATE_KEY = TEST_SEED;
  session.customer_details = { email: "suite@example.com" };
  const alone = (await (await call(`session_id=${SESSION}`)).json()).license;
  session.metadata.product = "app-suite";
  const suite = (await (await call(`session_id=${SESSION}`)).json()).license;
  delete env.SUMMONLY_LICENSE_PRIVATE_KEY;
  assert.match(suite ?? "", KEY_SHAPE);
  assert.equal(alone, suite);
});

test("the Keyfeel signing secret does not make a Summonly key", async () => {
  session.customer_details = { email: "buyer@example.com" };
  env.KEYFEEL_LICENSE_PRIVATE_KEY = TEST_SEED;
  const body = await (await call(`session_id=${SESSION}`)).json();
  delete env.KEYFEEL_LICENSE_PRIVATE_KEY;
  assert.equal(body.license, null);
});

test("the key is never returned by the public download or the update door", async () => {
  env.SUMMONLY_LICENSE_PRIVATE_KEY = TEST_SEED;
  const dl = await (await call("download=1")).text();
  const feed = await (await call("feed=1", { "x-summonly-channel": TOKEN })).text();
  delete env.SUMMONLY_LICENSE_PRIVATE_KEY;
  for (const body of [dl, feed]) assert.doesNotMatch(body, /SML1-/);
});

// --- update channel -----------------------------------------------------------------

test("the feed and the update download refuse a missing token", async () => {
  for (const q of ["feed=1", "update=Summonly-1.0.0.dmg", "stats=1"]) {
    const res = await call(q);
    assert.equal(res.status, 403, q);
    assert.equal((await res.json()).error, "forbidden");
  }
});

test("the feed and the update download refuse a wrong token, of any length", async () => {
  for (const bad of ["wrong", TOKEN.slice(0, -1), `${TOKEN}x`, TOKEN.toUpperCase(), "x".repeat(TOKEN.length)]) {
    for (const q of ["feed=1", "update=Summonly-1.0.0.dmg"]) {
      assert.equal((await call(q, { "x-summonly-channel": bad })).status, 403, `${q} with ${bad}`);
    }
  }
});

test("another product's channel header does not open the Summonly channel", async () => {
  assert.equal((await call("feed=1", { "x-outboundveil-channel": TOKEN })).status, 403);
  assert.equal((await call("feed=1", { "x-legroom-channel": TOKEN })).status, 403);
  assert.equal((await call("feed=1", { "x-keyfeel-channel": TOKEN })).status, 403);
});

test("the channel stays closed when the token is not configured, even for an empty header", async () => {
  env.SUMMONLY_UPDATE_TOKEN = "";
  assert.equal((await call("feed=1", { "x-summonly-channel": "" })).status, 403);
  delete env.SUMMONLY_UPDATE_TOKEN;
  assert.equal((await call("feed=1", { "x-summonly-channel": "" })).status, 403);
});

test("the right token serves the appcast with every enclosure pointed at the update door", async () => {
  const res = await call("feed=1", { "x-summonly-channel": TOKEN });
  assert.equal(res.status, 200);
  assert.match(res.headers.get("content-type"), /rss\+xml/);
  const xml = await res.text();
  assert.match(xml, /url="https:\/\/purplelink\.llc\/\.netlify\/functions\/summonly-download\?update=Summonly-1\.0\.0\.dmg"/);
  assert.doesNotMatch(xml, /example\.invalid/);
  assert.match(xml, /sparkle:edSignature="sig"/, "the signature is left untouched");
});

test("the feed is a 404 when no appcast is staged", async () => {
  stores.delete("summonly-files/appcast.xml");
  assert.equal((await call("feed=1", { "x-summonly-channel": TOKEN })).status, 404);
});

test("the right token streams a DMG by name and counts the download", async () => {
  const res = await call("update=Summonly-1.1.0.dmg", { "x-summonly-channel": TOKEN });
  assert.equal(res.status, 200);
  assert.equal(await res.text(), "bytes:Summonly-1.1.0.dmg");
  assert.equal(stores.get("summonly-stats/downloads:Summonly-1.1.0.dmg"), "1");
  await call("update=Summonly-1.1.0.dmg", { "x-summonly-channel": TOKEN });
  assert.equal(stores.get("summonly-stats/downloads:Summonly-1.1.0.dmg"), "2");
});

test("the update door rejects traversal, trial builds and unknown names even with the right token", async () => {
  for (const file of ["../Summonly-1.0.0.dmg", "appcast.xml", "Summonly-Trial-1.2.0.dmg", "Summonly-1.0.dmg", "other.dmg"]) {
    const res = await call(`update=${file}`, { "x-summonly-channel": TOKEN });
    assert.equal(res.status, 400, file);
    assert.equal((await res.json()).error, "bad_file");
  }
  const missing = await call("update=Summonly-9.9.9.dmg", { "x-summonly-channel": TOKEN });
  assert.equal(missing.status, 404);
});

test("the token is never echoed in a response or written to the log", async () => {
  const logged = [];
  const orig = { log: console.log, error: console.error, warn: console.warn };
  console.log = console.error = console.warn = (...a) => logged.push(a.join(" "));
  try {
    const bodies = [];
    for (const [q, h] of [["feed=1", {}], ["feed=1", { "x-summonly-channel": "nope" }], ["feed=1", { "x-summonly-channel": TOKEN }], ["stats=1", { "x-summonly-channel": TOKEN }]]) {
      const r = await call(q, h);
      bodies.push(await r.text());
    }
    assert.ok(!bodies.slice(0, 2).some((b) => b.includes(TOKEN)));
  } finally {
    Object.assign(console, orig);
  }
  assert.ok(!logged.some((l) => l.includes(TOKEN)));
});

// --- served-download counters (installs on the dashboard) -----------------------------

const today = () => new Date().toISOString().slice(0, 10);

test("a public download counts once per file and per day under public, a buyer download under buyer", async () => {
  assert.equal((await call("download=1")).status, 200);
  assert.equal((await call("trial=1")).status, 200);
  assert.equal(stores.get("summonly-stats/public:Summonly-1.10.0.dmg"), "2");
  assert.equal(stores.get(`summonly-stats/day:${today()}:public`), "2");
  const bought = await call(`session_id=${SESSION}&file=Summonly-1.0.0.dmg`);
  assert.equal(bought.status, 200);
  assert.equal(stores.get("summonly-stats/buyer:Summonly-1.0.0.dmg"), "1");
  assert.equal(stores.get(`summonly-stats/day:${today()}:buyer`), "1");
});

test("HEAD requests and crawlers are not counted, and the buyer list call is not a download", async () => {
  await call("download=1", {}, "HEAD");
  await call("download=1", { "user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1)" });
  await call(`session_id=${SESSION}`);
  assert.equal([...stores.keys()].filter((k) => k.startsWith("summonly-stats/")).length, 0);
});

test("stats=1 reports updates, public and buyer downloads and the per-day series behind the token", async () => {
  await call("download=1");
  await call(`session_id=${SESSION}&file=Summonly-1.1.0.dmg`);
  await call("update=Summonly-1.1.0.dmg", { "x-summonly-channel": TOKEN });
  const res = await call("stats=1", { "x-summonly-channel": TOKEN });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.deepEqual(body.downloads, { "Summonly-1.1.0.dmg": 1 });
  assert.deepEqual(body.public, { "Summonly-1.10.0.dmg": 1 });
  assert.deepEqual(body.buyer, { "Summonly-1.1.0.dmg": 1 });
  assert.deepEqual(body.byDay[today()], { public: 1, buyer: 1 });
  assert.equal((await call("stats=1")).status, 403, "still closed without the token");
});

const MAC_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Safari/605.1.15";

test("the people count: one per address a day, browsers on a Mac only, trial downloads only, and stats=1 reports it", async () => {
  await call("download=1", { "user-agent": MAC_UA });
  await call("download=1", { "user-agent": MAC_UA });
  await call("download=1", { "user-agent": MAC_UA, "x-nf-client-connection-ip": "198.51.100.6" });
  await call("download=1", { "user-agent": "curl/8.7.1", "x-nf-client-connection-ip": "198.51.100.7" });
  await call(`session_id=${SESSION}&file=Summonly-1.1.0.dmg`, { "user-agent": MAC_UA, "x-nf-client-connection-ip": "198.51.100.8" });
  const body = await (await call("stats=1", { "x-summonly-channel": TOKEN })).json();
  assert.deepEqual(body.byDay[today()], { public: 4, buyer: 1, people: 2 });
  assert.equal(body.byDayV2[today()].people, 2);
  assert.equal(body.byDayV2[today()].public, 4);
});

test("a stats store that never answers does not hold up any download", { timeout: 5000 }, async () => {
  stuck = true;
  try {
    for (const q of ["download=1", `session_id=${SESSION}&file=Summonly-1.1.0.dmg`, "update=Summonly-1.1.0.dmg"]) {
      const handed = [];
      const res = await handler(new Request(`https://purplelink.llc/.netlify/functions/summonly-download?${q}`, {
        headers: { "x-nf-client-connection-ip": "198.51.100.5", "x-summonly-channel": TOKEN } }), { waitUntil: (p) => handed.push(p) });
      assert.equal(res.status, 200, q);
      assert.equal(handed.length, 1, `${q}: the count is handed to waitUntil`);
    }
  } finally { stuck = false; }
});

test("a file that could not be served is not counted, for the update door too", async () => {
  assert.equal((await call("update=Summonly-9.9.9.dmg", { "x-summonly-channel": TOKEN })).status, 404);
  assert.equal((await call(`session_id=${SESSION}&file=Summonly-9.9.9.dmg`)).status, 404);
  assert.equal([...stores.keys()].filter((k) => k.startsWith("summonly-stats/")).length, 0);
});

test("a failing stats store never breaks a download", async () => {
  const original = stores.set.bind(stores);
  stores.set = (k, v) => { if (String(k).startsWith("summonly-stats/")) throw new Error("store down"); return original(k, v); };
  try {
    const res = await call("download=1");
    assert.equal(res.status, 200);
    assert.equal(await res.text(), "bytes:Summonly-1.10.0.dmg");
  } finally { stores.set = original; }
});
