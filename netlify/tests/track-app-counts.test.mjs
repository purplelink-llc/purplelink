// The two anonymous counts a trial copy of ModernTex sends (app_first_launch, app_trial_screen): track.mjs keeps only
// the event, the version and the time, and stats.mjs counts them per day apart from every site series.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/track-app-counts.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let n = 0;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, v); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };

const { default: track, appRecord } = await import("../functions/track.mjs");
const stats = (await import("../functions/stats.mjs")).default;

const APP_UA = "ModernTex/702 CFNetwork/3826.400.120 Darwin/25.2.0";
const post = (body, headers = {}) => track(new Request("https://purplelink.llc/.netlify/functions/track", {
  method: "POST", headers: { "user-agent": APP_UA, "x-nf-client-connection-ip": `198.51.100.${++n}`, ...headers }, body: JSON.stringify(body),
}));
const read = async (q = "") => (await stats(new Request(`https://purplelink.llc/.netlify/functions/stats?token=tok&days=2${q}`))).json();
const events = () => [...stores.entries()].filter(([k]) => k.startsWith("analytics/ev/")).map(([, v]) => v);
const TODAY = new Date().toISOString().slice(0, 10);

beforeEach(() => { stores.clear(); n = 0; });

test("an app count keeps the event, the version and the time, and a legacy flag, and nothing else", async () => {
  const res = await post({ t: "app_first_launch", m: "moderntex:3.6.0", h: "app", p: "/secret", r: "x.com", u: "ad", ft: "google" },
    { "x-nf-geo": Buffer.from(JSON.stringify({ country: { code: "DE" } })).toString("base64") });
  assert.equal(res.status, 204);
  const [rec] = events();
  assert.deepEqual(Object.keys(rec).sort(), ["host", "legacy", "meta", "path", "ts", "type"]);
  assert.equal(rec.type, "app_first_launch");
  assert.equal(rec.meta, "moderntex:3.6.0");
  assert.equal(rec.host, "app");
  assert.equal(rec.path, "");
});

test("unknown app events and malformed versions are dropped", async () => {
  await post({ t: "app_secret", m: "moderntex:3.6.0" });
  await post({ t: "app_first_launch", m: "moderntex:3.6.0 user@example.com" });
  await post({ t: "app_first_launch", m: "other:3.6.0" });
  await post({ t: "app_trial_screen" });
  assert.equal(events().length, 0);
  assert.equal(appRecord({ t: "app_trial_screen", m: "moderntex:" + "9".repeat(25) }), null);
  assert.ok(appRecord({ t: "app_trial_screen", m: "moderntex:3.6.0-beta.1" }));
});

test("stats count launches and screen views per day and leave every site series alone", async () => {
  await post({ t: "app_first_launch", m: "moderntex:3.6.0" });
  await post({ t: "app_first_launch", m: "moderntex:3.6.0" });
  await post({ t: "app_trial_screen", m: "moderntex:3.6.0" });
  await post({ t: "app_first_launch", m: "moderntex:0.0.0" });   // the post-deploy self-test: stored, not counted
  // A web beacon posing as the app (host "purplelink.llc") is not counted as an app event.
  stores.set(`analytics/ev/${TODAY}/zz-fake`, { type: "app_first_launch", meta: "moderntex:3.6.0", host: "purplelink.llc", path: "/", vid: "v", ts: Date.now() });
  const out = await read();
  assert.equal(out.byDay[TODAY].appFirstLaunches, 2);
  assert.equal(out.byDay[TODAY].appTrialScreen, 1);
  assert.equal(out.totals.appFirstLaunches, 2);
  assert.equal(out.totals.events, 0);
  assert.equal(out.totals.pageviews, 0);
  assert.equal(out.byDay[TODAY].uniques, 0);
  assert.deepEqual(out.otherEvents ?? [], Array.isArray(out.otherEvents) ? [] : {});
});

// Every Purplelink Mac app (Ben 2026-12-18): five events, per app and day, apart from the ModernTex-only fields.
test("every listed app may send the five events; others are dropped", async () => {
  for (const t of ["app_first_launch", "app_trial_end", "app_trial_screen", "app_locked", "app_buy_click"]) {
    assert.ok(appRecord({ t, m: "modernpaper:1.3.0" }), t);
  }
  for (const m of ["tapefolio:2.0", "outbound-veil:1.4.1", "nee:1.0.2", "batterymeter:1.0", "lenses:1.1"]) assert.ok(appRecord({ t: "app_first_launch", m }), m);
  assert.equal(appRecord({ t: "app_launch", m: "modernpaper:1.3.0" }), null);
  assert.equal(appRecord({ t: "app_locked", m: "rubblefront:1.0" }), null);
  assert.equal(appRecord({ t: "app_locked", m: "ModernPaper:1.3.0" }), null);
});

test("stats count each app's events per day and keep ModernTex's old fields to ModernTex", async () => {
  await post({ t: "app_first_launch", m: "modernpaper:1.3.0" });
  await post({ t: "app_first_launch", m: "modernpaper:1.3.0" });
  await post({ t: "app_trial_end", m: "modernpaper:1.3.0" });
  await post({ t: "app_locked", m: "modernpaper:1.3.0" });
  await post({ t: "app_buy_click", m: "keyfeel:1.2" });
  await post({ t: "app_first_launch", m: "moderntex:3.6.0" });
  await post({ t: "app_first_launch", m: "tapefolio:0.0.0" });   // self-test version: stored, not counted
  const out = await read();
  assert.deepEqual(out.appEvents, {
    "keyfeel:app_buy_click": 1, "moderntex:app_first_launch": 1, "modernpaper:app_first_launch": 2,
    "modernpaper:app_locked": 1, "modernpaper:app_trial_end": 1,
  });
  assert.equal(out.appEventsByDay[TODAY]["modernpaper:app_first_launch"], 2);
  assert.equal(out.byDay[TODAY].appFirstLaunches, 1);
  assert.equal(out.totals.pageviews, 0);
  assert.equal(out.totals.events, 0);
});
