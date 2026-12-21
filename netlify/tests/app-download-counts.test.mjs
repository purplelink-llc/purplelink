// Served-download counters for every paid-app download function (netlify/lib/download-counts.mjs):
// trial downloads count under public:, purchase downloads under buyer:, both per UTC day under day:, and
// Sparkle updates only under downloads:, so an update never inflates the new-download numbers. A failing
// stats store must never block or break any door. Stripe and Netlify Blobs are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/app-download-counts.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let failStats = false;
const blobsModule = {
  getStore: (name) => {
    const broken = () => { if (failStats && name.endsWith("-stats")) throw new Error("stats store down"); };
    return {
      get: async (k) => { broken(); return stores.get(`${name}/${k}`) ?? null; },
      set: async (k, v) => { broken(); stores.set(`${name}/${k}`, v); },
      list: async (o = {}) => {
        broken();
        return { blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${o.prefix || ""}`)).map((k) => ({ key: k.slice(name.length + 1) })) };
      },
      getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
    };
  },
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const TOKEN = "channel-token-for-tests-0123456789";
const env = { STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };

// app key, DMG prefix, channel header, token env var, trial build prefix (null = the trial is the paid DMG),
// whether ?download=1 is a public door too, and whether the app has public and purchase doors at all.
const APPS = [
  { app: "keyfeel", dmg: "Keyfeel", header: "x-keyfeel-channel", tokenEnv: "KEYFEEL_UPDATE_TOKEN", download1: true },
  { app: "legroom", dmg: "Legroom", header: "x-legroom-channel", tokenEnv: "LEGROOM_UPDATE_TOKEN", trial: "Legroom-Trial" },
  { app: "lenscrib", dmg: "Lenscrib", header: "x-lenscrib-channel", tokenEnv: "LENSCRIB_UPDATE_TOKEN", download1: true },
  { app: "lenses", dmg: "Lenses", header: "x-lenses-channel", tokenEnv: "LENSES_UPDATE_TOKEN" },
  { app: "modernpaper", dmg: "ModernPaper", header: "x-modernpaper-channel", tokenEnv: "MODERNPAPER_UPDATE_TOKEN", download1: true },
  { app: "moderntex", dmg: "ModernTex", header: "x-moderntex-channel", tokenEnv: "MODERNTEX_UPDATE_TOKEN", trial: "ModernTex-Trial" },
  { app: "nee", dmg: "Nee", header: "x-nee-channel", tokenEnv: "NEE_UPDATE_TOKEN" },
  { app: "outbound-veil", dmg: "OutboundVeil", header: "x-outboundveil-channel", tokenEnv: "OUTBOUND_VEIL_UPDATE_TOKEN", trial: "OutboundVeil-Trial" },
  { app: "tapefolio", dmg: "Tapefolio", header: "x-tapefolio-channel", tokenEnv: "TAPEFOLIO_UPDATE_TOKEN", download1: true },
  { app: "barroom", dmg: "Barroom", header: "x-barroom-channel", tokenEnv: "BARROOM_UPDATE_TOKEN", updatesOnly: true },
];
for (const a of APPS) {
  env[a.tokenEnv] = TOKEN;
  a.handler = (await import(`../functions/${a.app}-download.mjs`)).default;
}

const SESSION = "cs_live_abcdefghij1234";
let session;
const today = () => new Date().toISOString().slice(0, 10);

beforeEach(() => {
  stores.clear();
  failStats = false;
  globalThis.fetch = async (url) => {
    if (String(url).startsWith("https://api.stripe.com/v1/checkout/sessions/")) return new Response(JSON.stringify(session), { status: 200 });
    throw new Error(`Unexpected fetch to ${url}`);
  };
});

function stage(a) {
  for (const v of ["1.0.0", "1.1.0", "1.10.0"]) stores.set(`${a.app}-files/${a.dmg}-${v}.dmg`, "x");
  if (a.trial) stores.set(`${a.app}-files/${a.trial}-1.2.0.dmg`, "x");
  session = { id: SESSION, payment_status: "paid", metadata: { product: a.app } };
}

const call = (a, query, headers = {}, method = "GET") =>
  a.handler(new Request(`https://purplelink.llc/.netlify/functions/${a.app}-download?${query}`, {
    method, headers: { "x-nf-client-connection-ip": "198.51.100.5", ...headers },
  }), {});

const statsKeys = (a) => [...stores.keys()].filter((k) => k.startsWith(`${a.app}-stats/`)).map((k) => k.slice(a.app.length + 7)).filter((k) => !/^(dl|dlp|dlsum)\//.test(k)).sort();   // the per-event keys are tested in download-events.test.mjs
// The trial door serves the newest DMG (apps with a separate trial build serve it only while the paid build is older
// than their unified version), so the counted name is read from what was actually served.
const served = async (res) => { const t = await res.text(); assert.match(t, /^bytes:[A-Za-z]+-/); return t.slice("bytes:".length); };

for (const a of APPS) {
  const s = (k) => stores.get(`${a.app}-stats/${k}`);

  if (!a.updatesOnly) {
    test(`${a.app}: a trial download counts under public, per file and per day, and nothing else`, async () => {
      stage(a);
      const res = await call(a, "trial=1");
      assert.equal(res.status, 200);
      const file = await served(res);
      if (a.download1) assert.equal((await call(a, "download=1")).status, 200);
      const n = a.download1 ? "2" : "1";
      assert.equal(s(`public:${file}`), n);
      assert.equal(s(`day:${today()}:public`), n);
      assert.deepEqual(statsKeys(a), [`day:${today()}:public`, `public:${file}`]);
    });

    test(`${a.app}: a purchase download counts under buyer; the buyer's file list and a missing file do not count`, async () => {
      stage(a);
      assert.equal((await call(a, `session_id=${SESSION}`)).status, 200);
      const missing = await call(a, `session_id=${SESSION}&file=${a.dmg}-9.9.9.dmg`);
      assert.notEqual(missing.status, 200);
      assert.deepEqual(statsKeys(a), []);
      const res = await call(a, `session_id=${SESSION}&file=${a.dmg}-1.0.0.dmg`);
      assert.equal(res.status, 200);
      assert.equal(s(`buyer:${a.dmg}-1.0.0.dmg`), "1");
      assert.equal(s(`day:${today()}:buyer`), "1");
      assert.deepEqual(statsKeys(a), [`buyer:${a.dmg}-1.0.0.dmg`, `day:${today()}:buyer`]);
    });

    test(`${a.app}: HEAD requests and crawlers are not counted`, async () => {
      stage(a);
      await call(a, "trial=1", {}, "HEAD");
      await call(a, "trial=1", { "user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1)" });
      await call(a, `session_id=${SESSION}&file=${a.dmg}-1.0.0.dmg`, {}, "HEAD");
      assert.deepEqual(statsKeys(a), []);
    });
  }

  test(`${a.app}: an update counts only under downloads:, never as a new download`, async () => {
    stage(a);
    const res = await call(a, `update=${a.dmg}-1.1.0.dmg`, { [a.header]: TOKEN });
    assert.equal(res.status, 200);
    assert.equal(await res.text(), `bytes:${a.dmg}-1.1.0.dmg`);
    assert.deepEqual(statsKeys(a), [`downloads:${a.dmg}-1.1.0.dmg`]);
  });

  test(`${a.app}: stats=1 reports updates, public and buyer downloads and the per-day series, behind the token`, async () => {
    stage(a);
    let file;
    if (!a.updatesOnly) {
      file = await served(await call(a, "trial=1"));
      await call(a, `session_id=${SESSION}&file=${a.dmg}-1.1.0.dmg`);
    }
    await call(a, `update=${a.dmg}-1.1.0.dmg`, { [a.header]: TOKEN });
    const res = await call(a, "stats=1", { [a.header]: TOKEN });
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.deepEqual(body.downloads, { [`${a.dmg}-1.1.0.dmg`]: 1 });
    if (a.updatesOnly) {
      assert.deepEqual([body.public, body.buyer, body.byDay], [{}, {}, {}]);
    } else {
      assert.deepEqual(body.public, { [file]: 1 });
      assert.deepEqual(body.buyer, { [`${a.dmg}-1.1.0.dmg`]: 1 });
      assert.deepEqual(body.byDay, { [today()]: { public: 1, buyer: 1 } });
    }
    assert.equal((await call(a, "stats=1")).status, 403, "still closed without the token");
  });

  test(`${a.app}: a failing stats store never blocks a download, and the failure is logged without the token`, async () => {
    stage(a);
    failStats = true;
    const logged = [];
    const orig = console.error;
    console.error = (...args) => { logged.push(args.join(" ")); };
    try {
      const up = await call(a, `update=${a.dmg}-1.1.0.dmg`, { [a.header]: TOKEN });
      assert.equal(up.status, 200);
      assert.equal(await up.text(), `bytes:${a.dmg}-1.1.0.dmg`);
      if (!a.updatesOnly) {
        const pub = await call(a, "trial=1");
        assert.equal(pub.status, 200);
        await served(pub);
        const buy = await call(a, `session_id=${SESSION}&file=${a.dmg}-1.0.0.dmg`);
        assert.equal(buy.status, 200);
        assert.equal(await buy.text(), `bytes:${a.dmg}-1.0.0.dmg`);
      }
    } finally {
      console.error = orig;
    }
    assert.ok(logged.some((l) => l.includes(`${a.app}-download`) && l.includes("counter failed")), logged.join("\n"));
    assert.ok(!logged.some((l) => l.includes(TOKEN)));
  });
}

// 2026-12-18: day:<date>:people counts a served trial only when it looks like a person on a Mac, once per address a day.
const SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15";
for (const a of APPS.filter((x) => !x.updatesOnly)) {
  test(`${a.app}: a Mac browser trial counts once a day under people; scripts, Windows and repeats do not`, async () => {
    stage(a);
    const door = a.download1 ? "download=1" : "trial=1";
    await served(await call(a, door, { "user-agent": SAFARI, "sec-fetch-mode": "navigate" }));
    await served(await call(a, door, { "user-agent": SAFARI, "sec-fetch-mode": "navigate" }));        // same address again
    // each of these from its own address, so the once-a-day rule cannot hide them
    await served(await call(a, door, { "user-agent": SAFARI, "sec-fetch-mode": "cors", "x-nf-client-connection-ip": "192.0.2.11" }));   // a script's fetch
    await served(await call(a, door, { "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0 Safari/537.36", "x-nf-client-connection-ip": "192.0.2.12" }));
    await served(await call(a, door, { "user-agent": "python-requests/2.32", "x-nf-client-connection-ip": "192.0.2.13" }));
    await served(await call(a, door, { "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) HeadlessChrome/150.0", "x-nf-client-connection-ip": "192.0.2.14" }));
    assert.equal(stores.get(`${a.app}-stats/day:${today()}:people`), "1");
    assert.equal(stores.get(`${a.app}-stats/day:${today()}:public`), "6");
    const other = a.handler(new Request(`https://purplelink.llc/.netlify/functions/${a.app}-download?${door}`, {
      headers: { "x-nf-client-connection-ip": "203.0.113.9", "user-agent": SAFARI } }), {});
    await served(await other);
    assert.equal(stores.get(`${a.app}-stats/day:${today()}:people`), "2");                      // a second address counts
    assert.ok(![...stores.keys()].some((k) => /198\.51|203\.0|192\.0/.test(k)));   // no raw address stored
  });
}
