// stats.mjs: trialSuspect and extensionPageviews, the counts a reader subtracts to get human trials and site traffic
// without the Scholar Belt install and uninstall pages. The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-suspect-extension.test.mjs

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
const { default: handler, isExtensionPage } = await import("../functions/stats.mjs");

const TODAY = new Date().toISOString().slice(0, 10);
let n = 0;
const ev = (type, path, meta = "", extra = {}) =>
  store.set(`ev/${TODAY}/${String(++n).padStart(6, "0")}`, { type, path, meta, host: "purplelink.llc", vid: "v" + n, ts: 1000 + n, ...extra });
const call = async () =>
  (await handler(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=1"))).json();

beforeEach(() => { store.clear(); n = 0; });

test("only the extension's own install and uninstall pages count", () => {
  for (const p of ["/scholar-utility-belt/start/", "/scholar-utility-belt/uninstalled/", "/scholar-utility-belt/start"]) assert.ok(isExtensionPage(p), p);
  for (const p of ["/scholar-utility-belt/", "/scholar-utility-belt/pro/", "/moderntex/", "", null]) assert.ok(!isExtensionPage(p), String(p));
});

test("suspect trials and extension pageviews are counted apart, totals unchanged", async () => {
  ev("pageview", "/scholar-utility-belt/start/");
  ev("pageview", "/scholar-utility-belt/uninstalled/");
  ev("pageview", "/moderntex/");
  ev("trial_download", "/moderntex/", "moderntex");                          // a person
  ev("trial_download", "/moderntex/", "moderntex", { suspect: true });       // a bot-speed click
  ev("lg_trial_download", "/legroom/", "legroom", { suspect: true });
  ev("trial_download", "/moderntex/", "moderntex-not-mac", { suspect: true }); // pointer click: trialNotMac only
  const out = await call();
  assert.equal(out.totals.pageviews, 3);
  assert.equal(out.totals.extensionPageviews, 2);
  assert.equal(out.byDay[TODAY].extensionPageviews, 2);
  assert.equal(out.totals.trialDownloads, 3);
  assert.equal(out.totals.trialNotMac, 1);
  assert.equal(out.totals.trialSuspect, 2);
  assert.equal(out.byDay[TODAY].trialSuspect, 2);
});
