// stats.mjs: the LinkedIn link checker (linkedinCheckerVids) is left out of every count, and real LinkedIn readers stay.
// Fixtures copy the shape of real checker visits from 2026-12-04 and 2026-12-15 (IP-free fields only).
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-linkedin-checker.test.mjs

import { test, mock } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ list: async () => ({ blobs: [] }), get: async () => null }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => "" } };
const { dayPartial, linkedinCheckerVids, linkedinTagDay } = await import("../functions/stats.mjs");

const DAY = "2026-12-04";
const TAG = "nih-common-form-biosketch-linkedin-261204";
const T0 = Date.parse(`${DAY}T15:36:43Z`);
const s = (n) => n * 1000;

function visit(vid, at, { fc = TAG, os = "windows", ft = "linkedin" } = {}) {
  const base = { host: "purplelink.llc", vid, path: "/guides/nih-common-form-biosketch/", os, cc: "US", ft, fc };
  return [{ ...base, type: "pageview", utm: "linkedin", ts: at }, { ...base, type: "promo_view", meta: "vitae", ts: at + s(1.2) }];
}
// The checker's later pages carry no LinkedIn label, only the same visitor id.
const extra = (vid, at, os = "windows") => ["/guides/", "/about/", "/vitae/"].map((path) => (
  { type: "pageview", host: "purplelink.llc", vid, path, os, cc: "US", ft: "direct", ts: at }));
const vids = (recs, day = DAY) => [...linkedinCheckerVids(day, recs)].sort();

test("the tag's date is read in every shape the posts use", () => {
  assert.equal(linkedinTagDay(TAG), "2026-12-04");
  assert.equal(linkedinTagDay("studio-note-261214-linkedin-2"), "2026-12-14");
  assert.equal(linkedinTagDay("blackfriday26-261127-linkedin"), "2026-11-27");
  for (const v of ["x-threads-261204", "x-linkedin", "x-linkedinish-261204", "", undefined]) assert.equal(linkedinTagDay(v), "", String(v));
});

test("the checker and the extra pages it opens are dropped from every count", () => {
  const p = dayPartial(DAY, [...visit("bot", T0), ...extra("bot", T0 + s(41))], null);
  assert.equal(p.totals.pageviews, 0);
  assert.equal(p.row.uniques, 0);
  assert.deepEqual(p.byPath, {});
  assert.deepEqual(p.funnelByContent, {});
  assert.deepEqual(p.excludedScanner, { pageview: 4, promo_view: 1 });
});

test("a post that goes out the day after its tag date is covered, an older tag is not", () => {
  assert.deepEqual(vids(visit("bot", T0, { fc: "studio-note-261203-linkedin" })), ["bot"]);
  assert.deepEqual(vids(visit("late", T0, { fc: "studio-note-261202-linkedin" })), []);
  assert.deepEqual(vids(visit("early", T0, { fc: "studio-note-261205-linkedin" })), []);
});

test("Mac, iPhone and unknown-system visitors are kept, even when first", () => {
  for (const os of ["mac", "ios", undefined]) assert.deepEqual(vids(visit("reader", T0).map((r) => ({ ...r, os }))), [], String(os));
});

test("only the first visitor is dropped, whatever order the records come in", () => {
  const recs = [...visit("reader", T0 + s(600)), ...visit("bot", T0)];
  assert.deepEqual(vids(recs), ["bot"]);
  assert.equal(dayPartial(DAY, recs, null).totals.pageviews, 1);
  // A Mac reader who comes first does not make the next Windows reader "first".
  assert.deepEqual(vids([...visit("mac", T0, { os: "mac" }), ...visit("win", T0 + s(60))]), []);
});

test("a first Windows visitor who does anything else is kept", () => {
  for (const type of ["trial_download", "checkout_click", "download", "promo_click", "scroll_depth", "tool_use"]) {
    const recs = [...visit("reader", T0), { ...visit("reader", T0)[0], type, meta: "vitae", ts: T0 + s(20) }];
    assert.deepEqual(vids(recs), [], type);
  }
});

test("an id seen on a second system is kept", () => {
  assert.deepEqual(vids([...visit("shared", T0), ...extra("shared", T0 + s(60), "mac")]), []);
});

test("untagged LinkedIn visits and other channels are not touched", () => {
  assert.deepEqual(vids(visit("plain", T0, { fc: "" })), []);
  assert.deepEqual(vids(visit("threads", T0, { ft: "threads", fc: "x-threads-261204" })), []);
});

test("the Eastern-date split drops the checker and keeps a reader who comes after midnight ET", () => {
  // 03:00 and 06:00 UTC fall on two ET dates; on its own, the later piece would call the reader "first".
  const recs = [...visit("bot", Date.parse(`${DAY}T03:00:00Z`)), ...visit("reader", Date.parse(`${DAY}T06:00:00Z`))];
  const p = dayPartial(DAY, recs, null);
  assert.equal(p.totals.pageviews, 1);
  assert.equal(p.et["2026-12-03"].row.pageviews, 0);
  assert.equal(p.et["2026-12-04"].row.pageviews, 1);
  assert.deepEqual(p.et["2026-12-04"].vids, ["reader"]);
});
