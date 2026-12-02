// Trial-button clicks for Lenscrib and ModernPaper are counted like the other apps': analytics.js fires
// lcb_trial_download / mp_trial_download for their ?download=1 (or old ?trial=1) links and lists both in FUNNEL;
// track.mjs stores them; stats.mjs counts each in totals and byDay.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/lenscrib-modernpaper-trial-event.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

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

const track = (await import("../functions/track.mjs")).default;
const stats = (await import("../functions/stats.mjs")).default;

const post = (body) => track(new Request("https://purplelink.llc/.netlify/functions/track", {
  method: "POST", headers: { "user-agent": "Mozilla/5.0", "x-nf-client-connection-ip": `198.51.100.${++n}` }, body: JSON.stringify(body),
}));
const read = async () => (await stats(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=2"))).json();

beforeEach(() => { stores.clear(); n = 0; });

test("analytics.js fires lcb_trial_download and mp_trial_download for their download links and lists both in FUNNEL", () => {
  const js = readFileSync(new URL("../../site/analytics.js", import.meta.url), "utf8");
  assert.match(js, /lenscrib-download\\\?\(download\|trial\)=1[\s\S]{0,120}lcb_trial_download/);
  assert.match(js, /modernpaper-download\\\?\(download\|trial\)=1[\s\S]{0,120}mp_trial_download/);
  assert.match(js, /\|lcb_trial_download\|/);
  assert.match(js, /\|mp_trial_download\|/);
});

test("the live trial buttons use the hrefs the beacon matches", () => {
  const lcb = readFileSync(new URL("../../site/lenscrib/index.html", import.meta.url), "utf8");
  const mp = readFileSync(new URL("../../site/modernpaper/index.html", import.meta.url), "utf8");
  assert.match(lcb, /lenscrib-download\?(download|trial)=1/);
  assert.match(mp, /modernpaper-download\?(download|trial)=1/);
});

test("stats.mjs counts lcb and mp trial downloads in totals and byDay, apart from the other apps", async () => {
  await post({ t: "lcb_trial_download", p: "/lenscrib/", h: "purplelink.llc", m: "lenscrib", dwell_ms: 5000, interacted: true });
  await post({ t: "mp_trial_download", p: "/modernpaper/", h: "purplelink.llc", m: "modernpaper", dwell_ms: 5000, interacted: true });
  await post({ t: "mp_trial_download", p: "/modernpaper/", h: "purplelink.llc", m: "modernpaper-s2m", dwell_ms: 5000, interacted: true });
  await post({ t: "lenses_trial_download", p: "/lenses/", h: "purplelink.llc", m: "lenses", dwell_ms: 5000, interacted: true });
  const out = await read();
  assert.equal(out.totals.lcbTrialDownloads, 1);
  assert.equal(out.totals.mpTrialDownloads, 2);
  assert.equal(out.totals.lensesTrialDownloads, 1);
  assert.equal(Object.values(out.byDay).reduce((s, d) => s + d.mpTrialDownloads, 0), 2);
  assert.equal(Object.values(out.byDay).reduce((s, d) => s + d.lcbTrialDownloads, 0), 1);
});
