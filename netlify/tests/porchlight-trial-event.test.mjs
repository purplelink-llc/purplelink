// A click on a Porchlight Security trial button is counted as a porch_trial_download event, the way the other apps' are.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/porchlight-trial-event.test.mjs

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
function clickEvents(attrs, page = "/porchlight/") {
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

test("every trial button on the site sends one porch_trial_download", () => {
  const html = readFileSync(new URL("../../site/porchlight/index.html", import.meta.url), "utf8");
  const links = [...html.matchAll(/<a\b[^>]*data-mac-download="Porchlight Security"[^>]*>/g)].map((m) => m[0].match(/href="([^"]*)"/)[1]);
  assert.equal(links.length, 2);
  for (const href of links) {
    const sent = clickEvents({ href });
    assert.deepEqual(sent.map((b) => [b.t, b.m]), [["porch_trial_download", "porchlight"]]);
    assert.ok(sent[0].ft, "the event is in FUNNEL, so it carries how the visitor arrived");
  }
  assert.equal(clickEvents({ href: links[0] + "#mac" }).length, 1);
  // The Send to my Mac script puts this attribute on download links when the visitor is not on a Mac.
  assert.deepEqual(clickEvents({ href: links[0], "data-s2m-intercept": "1" }).map((b) => b.m), ["porchlight-not-mac"]);
});

test("the buy link, a customer's own download link and another app's link do not count as a trial", () => {
  for (const href of ["/porchlight/buy/", "/.netlify/functions/porchlight-download?session_id=cs_test_1", "/.netlify/functions/porchlight-download?download=10"]) assert.equal(clickEvents({ href }).length, 0, href);
  assert.deepEqual(clickEvents({ href: "/.netlify/functions/lenscrib-download?download=1" }).map((b) => b.t), ["lcb_trial_download"]);
});

test("stats.mjs counts it in totals and byDay, and touches no other app's count", async () => {
  await post({ t: "porch_trial_download", p: "/porchlight/", h: "purplelink.llc", m: "porchlight", dwell_ms: 5000, interacted: true });
  const out = await read();
  assert.equal(out.totals.porchTrialDownloads, 1);
  assert.equal(Object.values(out.byDay).reduce((s, d) => s + d.porchTrialDownloads, 0), 1);
  for (const [k, v] of Object.entries(out.totals)) if (/rialDownloads$/.test(k) && k !== "porchTrialDownloads") assert.equal(v, 0, k);
});
