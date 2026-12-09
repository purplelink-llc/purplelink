// stats.mjs: in-app Buy presses in ModernTex, read from the tagged landing pages they open (appTrialBuy,
// appTrialBuyExpired, appTrialCheckouts). The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-app-trial-buy.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: () => ({
    list: async ({ prefix }) => ({ blobs: [...store.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })) }),
    get: async (k) => store.get(k) ?? null,
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

globalThis.Netlify = { env: { get: (k) => ({ STATS_TOKEN: "tok" })[k] } };
const { default: handler, appTrialSource } = await import("../functions/stats.mjs");

const TODAY = new Date().toISOString().slice(0, 10);
let n = 0;
const ev = (type, path, utm = "", meta = "", extra = {}) =>
  store.set(`ev/${TODAY}/${String(++n).padStart(6, "0")}`, { type, path, utm, meta, host: "purplelink.llc", vid: "v" + n, ts: Date.now(), ...extra });
const call = async (q = "") =>
  (await handler(new Request(`https://purplelink.llc/.netlify/functions/stats?token=tok&days=1${q}`))).json();

beforeEach(() => { store.clear(); n = 0; });

test("appTrialSource reads the app's two link tags on the two landing pages only", () => {
  assert.equal(appTrialSource({ path: "/moderntex/buy/", utm: "moderntex-app" }), "expired");
  assert.equal(appTrialSource({ path: "/moderntex/", utm: "from:trial" }), "bar");
  assert.equal(appTrialSource({ path: "/moderntex/buy/", utm: "from:trial" }), "bar");
  assert.equal(appTrialSource({ path: "/moderntex/", utm: "google" }), "");
  assert.equal(appTrialSource({ path: "/guides/x/", utm: "from:trial" }), "");
  assert.equal(appTrialSource({ path: "/moderntex/success/", utm: "moderntex-app" }), "");
  assert.equal(appTrialSource({ path: "/moderntex/buy/", utm: "moderntex-app", meta: "__selftest" }), "");
  assert.equal(appTrialSource(null), "");
});

test("buy presses, the expired-screen share and the checkouts they start are counted per day", async () => {
  ev("pageview", "/moderntex/buy/", "moderntex-app");      // expired screen: a press...
  ev("checkout_click", "/moderntex/buy/", "moderntex-app", "moderntex+moderntex-app"); // ...whose page starts checkout
  ev("pageview", "/moderntex/", "from:trial");              // trial bar: a press
  ev("checkout_click", "/moderntex/", "from:trial", "moderntex"); // ...then Buy on the page
  ev("pageview", "/moderntex/", "from:trial");              // trial bar press, no checkout
  ev("pageview", "/moderntex/", "google");                  // an ordinary visit
  ev("checkout_click", "/moderntex/", "", "moderntex");     // an ordinary buy click
  const out = await call();
  const row = out.byDay[TODAY];
  assert.equal(row.appTrialBuy, 3);
  assert.equal(row.appTrialBuyExpired, 1);
  assert.equal(row.appTrialCheckouts, 2);
  assert.equal(out.totals.appTrialBuy, 3);
  assert.equal(out.totals.appTrialCheckouts, 2);
  // Nothing else moves: the landings stay ordinary pageviews and checkout clicks.
  assert.equal(out.totals.pageviews, 4);
  assert.equal(out.totals.checkoutClicks, 3);
});

test("other hosts are not read for app presses", async () => {
  ev("pageview", "/moderntex/", "from:trial", "", { host: "rubblefront.com" });
  const out = await call("&host=rubblefront.com");
  assert.equal(out.byDay[TODAY].appTrialBuy, 0);
});
