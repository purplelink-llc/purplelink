// A click on /vitae/download is counted as a vt_trial_download event, the way the other apps' download links are.
// Before 2026-12-30 it sent nothing, and the dashboard compared Vitae's files served with the other apps' clicks.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/vitae-trial-event.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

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

// site/analytics.js in a stubbed page: what one click on a link with these attributes sends.
function clickEvents(attrs, page = "/vitae/") {
  const listeners = [];
  const beacons = [];
  const sb = {
    navigator: { sendBeacon: (_u, blob) => { beacons.push(JSON.parse(blob.parts[0])); return true; }, doNotTrack: "" },
    Blob: class { constructor(parts) { this.parts = parts; } },
    URL, URLSearchParams, Date, JSON, Math, String, RegExp, Object,
    document: { referrer: "", addEventListener: (t, f) => listeners.push([t, f]) },
    location: { search: "?utm_source=youtube", pathname: page, host: "purplelink.llc", hostname: "purplelink.llc", href: `https://purplelink.llc${page}?utm_source=youtube`, origin: "https://purplelink.llc" },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  };
  sb.window = sb;
  vm.runInNewContext(readFileSync(new URL("../../site/analytics.js", import.meta.url), "utf8"), sb);
  const a = { href: attrs.href.startsWith("http://[") ? attrs.href : new URL(attrs.href, sb.location.href).href, getAttribute: (k) => attrs[k] ?? null, setAttribute() {}, closest: () => a, hasAttribute: (k) => k in attrs };
  beacons.length = 0;
  for (const [t, f] of listeners) if (t === "click") f({ target: a });
  return beacons.filter((b) => /trial_download$/.test(b.t));
}

test("a click on Vitae's download link sends one vt_trial_download with the arrival channel, and other Vitae links send none", () => {
  for (const href of ["/vitae/download", "https://purplelink.llc/vitae/download", "/vitae/download?x=1", "/vitae/download/", "/vitae/download#x", "download", "/vitae/./download"]) {
    const sent = clickEvents({ href });
    assert.equal(sent.length, 1, href);
    assert.equal(sent[0].t, "vt_trial_download");
    assert.equal(sent[0].m, "vitae");
    assert.ok(sent[0].ft, "the event is in FUNNEL, so it carries how the visitor arrived");
  }
  for (const href of ["/vitae/", "/vitae/plus/", "/vitae/downloads-guide/", "https://example.org/vitae/download", "/go?next=/vitae/download", "/other/vitae/download", "http://[bad/vitae/download"]) assert.equal(clickEvents({ href }).length, 0, href);
});

test("a relative link is read from the page it is on, and a click the page marks as not from a Mac says so", () => {
  assert.equal(clickEvents({ href: "download" }, "/guides/track-academic-cv-tenure-case/").length, 0);
  assert.equal(clickEvents({ href: "/summonly/download" }).filter((b) => b.t === "vt_trial_download").length, 0);
  // The Send to my Mac script puts this attribute on download links when the visitor is not on a Mac.
  assert.deepEqual(clickEvents({ href: "/vitae/download", "data-s2m-intercept": "1" }).map((b) => [b.t, b.m]), [["vt_trial_download", "vitae-not-mac"]]);
});

test("every Vitae page that offers the download uses a link the click code knows", () => {
  for (const page of ["vitae/index.html", "vitae/plus/index.html", "guides/track-academic-cv-tenure-case/index.html"]) {
    const html = readFileSync(new URL(`../../site/${page}`, import.meta.url), "utf8");
    const links = [...html.matchAll(/<a\b[^>]*data-mac-download="Vitae"[^>]*>/g)].map((m) => m[0].match(/href="([^"]*)"/)[1]);
    assert.ok(links.length, page);
    for (const href of links) {
      const sent = clickEvents({ href }, `/${page.replace("index.html", "")}`);
      assert.deepEqual(sent.map((b) => [b.t, b.m]), [["vt_trial_download", "vitae"]], `${page}: ${href}`);
    }
  }
});

test("stats.mjs counts vt_trial_download in totals and byDay, apart from the other apps", async () => {
  await post({ t: "vt_trial_download", p: "/vitae/", h: "purplelink.llc", m: "vitae", dwell_ms: 5000, interacted: true });
  await post({ t: "sm_trial_download", p: "/summonly/", h: "purplelink.llc", m: "summonly", dwell_ms: 5000, interacted: true });
  const out = await read();
  assert.equal(out.totals.vtTrialDownloads, 1);
  assert.equal(out.totals.smTrialDownloads, 1);
  assert.equal(Object.values(out.byDay).reduce((s, d) => s + d.vtTrialDownloads, 0), 1);
});

// One click per case, each in an empty store, so a clean click counted as suspect cannot hide behind a suspect one counted as clean.
for (const [name, extra, suspect, notMac] of [
  ["a normal click on a Mac", {}, 0, 0],
  ["a click with no pause and no interaction", { dwell_ms: 200, interacted: false }, 1, 0],
  ["a click from Windows", { m: "vitae-not-mac" }, 0, 1],
]) test(`${name} is classed the way another app's is, and touches no other app's count`, async () => {
  await post({ t: "vt_trial_download", p: "/vitae/", h: "purplelink.llc", m: "vitae", ft: "youtube", dwell_ms: 5000, interacted: true, ...extra });
  const { totals, funnelByChannel } = await read();
  assert.deepEqual([totals.vtTrialDownloads, totals.trialSuspect, totals.trialNotMac], [1, suspect, notMac]);
  assert.deepEqual(funnelByChannel.youtube?.trialSuspect ?? {}, suspect ? { vitae: 1 } : {});
  for (const [k, v] of Object.entries(totals)) if (/rialDownloads$/.test(k) && k !== "vtTrialDownloads") assert.equal(v, 0, k);
});
