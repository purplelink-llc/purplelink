// stats.mjs: the YouTube link scanner (youtubeScannerVids) is left out of every count, and real YouTube readers stay.
// Fixtures copy the shape of real scanner sequences from 2026-11-12 and 2026-11-18 (IP-free fields only).
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-youtube-scanner.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ list: async () => ({ blobs: [] }), get: async () => null }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => "" } };
const { dayPartial, youtubeScannerVids } = await import("../functions/stats.mjs");

const DAY = "2026-11-12";
const T0 = Date.parse(`${DAY}T14:00:00Z`);
const s = (n) => n * 1000;

// One scanner visit: a pageview, two promo views, the -not-mac pointer at 6 s and the trial at 9 s.
function scannerVisit(vid, at, { fc = "howto-bbbk-already-defined-new", os = "windows", path = "/moderntex/" } = {}) {
  const base = { host: "purplelink.llc", vid, path, os, cc: "IT", ft: "youtube", fc };
  return [
    { ...base, type: "pageview", ts: at },
    { ...base, type: "promo_view", meta: "bf26", ts: at + s(0.3) },
    { ...base, type: "promo_view", meta: "keyfeel", ts: at + s(1) },
    { ...base, type: "trial_download", meta: "moderntex-not-mac", dwell_ms: 6283, interacted: true, ts: at + s(6) },
    { ...base, type: "trial_download", meta: "moderntex", dwell_ms: 9491, interacted: true, suspect: true, ts: at + s(9) },
  ];
}
const youtube = (p) => p.funnelByChannel.youtube || { pageviews: 0, trial: {}, trialSuspect: {} };
const sum = (o) => Object.values(o).reduce((a, b) => a + b, 0);

test("a cluster of scanner visits from one video is dropped from every count", () => {
  // Four visits within about four minutes, two from the long video's link and two from the Short's.
  const recs = [
    ...scannerVisit("a", T0), ...scannerVisit("b", T0 + s(60), { fc: "howto-bbbk-already-defined-new-short" }),
    ...scannerVisit("c", T0 + s(150)), ...scannerVisit("d", T0 + s(240), { fc: "howto-bbbk-already-defined-new-short" }),
  ];
  assert.deepEqual([...youtubeScannerVids(recs)].sort(), ["a", "b", "c", "d"]);
  const p = dayPartial(DAY, recs, null);
  assert.equal(p.totals.pageviews, 0);
  assert.equal(p.totals.trialDownloads + p.totals.trialNotMac + p.totals.trialSuspect, 0);
  assert.equal(youtube(p).pageviews, 0);
  assert.equal(p.excludedScanner.pageview, 4);
  assert.equal(p.excludedScanner.trial_download, 8);
});

test("a lone Windows reader from YouTube is kept, trial click included", () => {
  const p = dayPartial(DAY, scannerVisit("solo", T0), null);
  assert.equal(youtube(p).pageviews, 1);
  assert.equal(sum(youtube(p).trial) + sum(youtube(p).trialSuspect), 2);
  assert.deepEqual(p.excludedScanner, {});
});

test("two Mac readers of the same video within minutes are kept", () => {
  const recs = [...scannerVisit("m1", T0, { os: "mac" }), ...scannerVisit("m2", T0 + s(90), { os: "mac" })];
  assert.equal(youtubeScannerVids(recs).size, 0);
  assert.equal(youtube(dayPartial(DAY, recs, null)).pageviews, 2);
});

test("a clustered Windows reader who opens a second page or stays past 30 s is kept", () => {
  const second = scannerVisit("nav", T0 + s(30));
  second.push({ ...second[0], type: "pageview", path: "/moderntex/buy/", ts: T0 + s(50) });
  const long = scannerVisit("long", T0 + s(60));
  long.push({ ...long[0], type: "promo_view", meta: "vitae", ts: T0 + s(60) + s(45) });
  const recs = [...scannerVisit("scan", T0), ...second, ...long];
  // "scan" alone is left with no partner, so nobody is dropped.
  assert.equal(youtubeScannerVids(recs).size, 0);
  assert.equal(youtube(dayPartial(DAY, recs, null)).pageviews, 4);
});

test("visits more than ten minutes apart are not a cluster", () => {
  const recs = [...scannerVisit("early", T0), ...scannerVisit("late", T0 + s(11 * 60))];
  assert.equal(youtubeScannerVids(recs).size, 0);
});

test("the same pattern from another channel is not touched", () => {
  const recs = [...scannerVisit("g1", T0), ...scannerVisit("g2", T0 + s(60))].map((r) => ({ ...r, ft: "google" }));
  assert.equal(youtubeScannerVids(recs).size, 0);
  assert.equal(dayPartial(DAY, recs, null).totals.pageviews, 2);
});
