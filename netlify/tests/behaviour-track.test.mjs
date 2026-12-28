// Behaviour batches ("bx", netlify/lib/behaviour.mjs): track.mjs keeps only per-page, per-day counts, never an event
// record; names, paths and numbers are checked and clamped; cursor cells are dropped for the EEA, UK, Switzerland and
// Global Privacy Control; the stats section reads them back; records past the retention period are deleted.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/behaviour-track.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let n = 0;
const blobsModule = {
  getStore: (o) => { const name = typeof o === "string" ? o : o.name; return {
    get: async (k, o) => { const v = stores.get(`${name}/${k}`); return v === undefined ? null : (o && o.type === "json" && typeof v === "string" ? JSON.parse(v) : v); },
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, JSON.parse(JSON.stringify(v))); },
    delete: async (k) => { stores.delete(`${name}/${k}`); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }; },
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };

const B = await import("../lib/behaviour.mjs");
const { default: track } = await import("../functions/track.mjs");
const stats = (await import("../functions/stats.mjs")).default;
const { pruneBehaviour } = await import("../functions/behaviour-prune.mjs");

const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15";
const geo = (code) => Buffer.from(JSON.stringify({ country: { code } })).toString("base64");
const post = (body, headers = {}) => {
  const raw = typeof body === "string" ? body : JSON.stringify(body);
  return track(new Request("https://purplelink.llc/.netlify/functions/track", {
    method: "POST", headers: { "user-agent": UA, "x-nf-client-connection-ip": `198.51.100.${++n}`, ...headers }, body: raw,
  }));
};
const TODAY = new Date().toISOString().slice(0, 10);
const rec = (path = "/moderntex/") => stores.get(`behaviour/${B.pageKey(TODAY, path)}`);
const events = () => [...stores.keys()].filter((k) => k.startsWith("analytics/"));

const batch = (v = {}) => ({ t: "bx", p: "/moderntex/", h: "purplelink.llc", v: { n: 1, ...v } });

beforeEach(() => { stores.clear(); n = 0; });

test("a batch becomes counts for the page and day, and no event record, visitor code, country or time", async () => {
  const res = await post(batch({
    s: [25, 50], c: [["#checkout-btn", 4, 37], ["dt:home_cta:moderntex", 0, 5]], r: ["#checkout-btn"], d: ["main>section:2>img"],
    w: { pricing: 4200, buy: 3000 }, f: { buy: 12000 }, hv: { buy: [1, 0] }, m: "a:3,b:2",
  }), { "x-nf-geo": geo("US") });
  assert.equal(res.status, 204);
  assert.deepEqual(events(), []);
  const a = rec();
  assert.equal(a.v, 1);
  assert.deepEqual(a.s, [1, 1, 0, 0]);
  assert.deepEqual(a.c["#checkout-btn"], [1, 0, 0, 0, 0, 1, 0, 0, 0, 0]);
  assert.equal(a.cg[37], 1);
  assert.equal(a.r["#checkout-btn"], 1);
  assert.equal(a.d["main>section:2>img"], 1);
  assert.equal(a.w.pricing, 4200);
  assert.deepEqual(a.f.buy, [0, 1, 0, 0, 0, 0, 0]);
  assert.deepEqual(a.hv.buy, [1, 1]);
  assert.deepEqual(a.m, { n: 1, g: { 10: 3, 11: 2 } });
  const json = JSON.stringify(a);
  for (const bad of ["198.51.100", "US", "Macintosh", "vid", "ts"]) assert.ok(!json.includes(bad), bad);
});

test("element names that could carry text, links or values are dropped", () => {
  const bad = ["Buy now for $19", "a[href='https://x.y']", "jane@example.com", "input=secret", "div>#late-id", "x".repeat(81), "", 7];
  const out = B.sanitizeBatch({ n: 1, c: bad.map((t) => [t, 0, 0]), r: bad, d: bad });
  assert.deepEqual(out.c, []);
  assert.deepEqual(out.r, []);
  assert.deepEqual(out.d, []);
  assert.ok(B.TARGET_RE.test("#pricing>div:2>button"));
  assert.ok(B.TARGET_RE.test("dt:trial_download"));
});

test("numbers are clamped: no thousands from one forged beacon", () => {
  const out = B.sanitizeBatch({
    n: 99, s: [25, 25, 25, 60], c: Array.from({ length: 500 }, () => ["body", 99, 9999]),
    w: { pricing: 1e12, other: 5 }, f: { buy: -4, trial: "9" }, m: "0:zz,1:zz,2:zz,3:zz,4:zz,5:zz,6:zz,7:zz,8:zz,9:zz,a:zz,b:zz,c:zz,zz:1",
  });
  assert.equal(out.n, 0);
  assert.deepEqual(out.s, [25]);
  assert.equal(out.c.length, B.MAX_CLICKS);
  assert.deepEqual(out.c[0], ["body", null, null]);
  assert.equal(out.w.pricing, B.MAX_DWELL_MS);
  assert.equal(out.w.other, undefined);
  assert.deepEqual(out.f, {});
  const total = Object.values(out.m).reduce((x, y) => x + y, 0);
  assert.ok(total <= B.MAX_CURSOR_SAMPLES);
  assert.ok(Object.values(out.m).every((v) => v <= B.MAX_CURSOR_PER_CELL));
  assert.equal(out.m[parseInt("zz", 36)], undefined);
});

test("cursor cells are dropped for the EEA, UK and Switzerland and under Global Privacy Control; clicks still count", async () => {
  for (const cc of ["DE", "GB", "CH", "FR", "NO"]) {
    await post(batch({ c: [["body", 0, 0]], m: "a:3" }), { "x-nf-geo": geo(cc) });
  }
  await post(batch({ c: [["body", 0, 0]], m: "a:3" }), { "x-nf-geo": geo("US"), "sec-gpc": "1" });
  const a = rec();
  assert.equal(a.v, 6);
  assert.equal(a.c.body[0], 6);
  assert.deepEqual(a.m, { n: 0, g: {} });
  await post(batch({ m: "a:3" }), { "x-nf-geo": geo("US") });
  assert.deepEqual(rec().m, { n: 1, g: { 10: 3 } });
});

test("only purplelink.llc site paths are counted", async () => {
  await post({ ...batch(), h: "evil.example" });
  await post({ ...batch(), p: "/search?q=jane@example.com" });
  await post({ ...batch(), p: "/<script>/" });
  await post({ ...batch(), p: "/Moderntex/index.html" });
  const keys = [...stores.keys()].filter((k) => k.startsWith("behaviour/"));
  assert.deepEqual(keys, [`behaviour/${B.pageKey(TODAY, "/search")}`, `behaviour/${B.pageKey(TODAY, "/moderntex/")}`]);
  assert.equal(B.normalizePath("/a b/"), "");
  assert.equal(B.pathFromKey(B.pageKey(TODAY, "/tools/latex-diff/")), "/tools/latex-diff/");
});

test("per-record caps: element names past MAX_TARGETS count as (other); new pages stop at MAX_PAGES_PER_DAY", async () => {
  let a = null;
  for (let i = 0; i < B.MAX_TARGETS + 5; i++) a = B.mergeBatch(a, B.sanitizeBatch({ c: [[`#t${i}`, 0, 0]] }));
  assert.equal(Object.keys(a.c).length, B.MAX_TARGETS + 1);
  assert.equal(a.c[B.OVERFLOW][0], 5);
  const store = blobsModule.getStore("behaviour");
  for (let i = 0; i < B.MAX_PAGES_PER_DAY; i++) stores.set(`behaviour/${B.pageKey(TODAY, `/p${i}/`)}`, B.emptyAgg());
  assert.equal(await B.recordBatch(store, TODAY, "/new-page/", B.sanitizeBatch({ n: 1 })), false);
  assert.equal(await B.recordBatch(store, TODAY, "/p1/", B.sanitizeBatch({ n: 1 })), true);
});

test("size: a batch may be up to MAX_BX_BYTES; every other beacon keeps the 2048-byte limit", async () => {
  const big = batch({ c: Array.from({ length: 40 }, (_, i) => [`#section-with-a-long-name-${i}>div:2>ul>li:4>a:12`, 4, 100]) });
  const raw = JSON.stringify(big);
  assert.ok(raw.length > 2048 && raw.length <= B.MAX_BX_BYTES, String(raw.length));
  await post(raw);
  assert.equal(rec().v, 1);
  await post({ t: "pageview", p: "/", h: "purplelink.llc", m: "x".repeat(2100) });
  assert.deepEqual(events(), []);
  stores.clear();
  await post(JSON.stringify(batch({ m: "x".repeat(B.MAX_BX_BYTES) })));
  assert.equal(rec(), undefined);
});

test("crawlers and Do Not Track send nothing", async () => {
  await post(batch(), { "user-agent": "Googlebot/2.1" });
  await post(batch(), { "user-agent": "Mozilla/5.0 HeadlessChrome/120" });
  await post(batch(), { dnt: "1" });
  assert.equal(rec(), undefined);
});

test("stats ?section=behaviour returns per-page heatmap, scroll curve and hesitation rate", async () => {
  await post(batch({ s: [25, 50, 75], c: [["#checkout-btn", 4, 37]], hv: { buy: [1, 0] }, m: "a:3" }), { "x-nf-geo": geo("US") });
  await post(batch({ s: [25], hv: { buy: [1, 1] } }));
  await post({ ...batch(), p: "/lenscrib/" });
  const res = await stats(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&section=behaviour&days=3"));
  assert.equal(res.status, 200);
  const d = await res.json();
  assert.deepEqual(d.grid, { cols: 10, rows: 25 });
  const p = d.pages[0];
  assert.equal(p.page, "/moderntex/");
  assert.equal(p.views, 2);
  assert.deepEqual(p.scrollPct, [100, 50, 50, 0]);
  assert.equal(p.clickGrid[37], 1);
  assert.deepEqual(p.hesitation.buy, { hovered: 2, noClick: 1, rate: 50 });
  assert.equal(p.cursor.sampledViews, 1);
  assert.equal(d.pages[1].page, "/lenscrib/");
  const unauth = await stats(new Request("https://purplelink.llc/.netlify/functions/stats?token=nope&section=behaviour"));
  assert.equal(unauth.status, 401);
});

test("records older than the retention period are deleted, newer ones kept", async () => {
  const now = Date.parse("2026-12-08T12:00:00Z");
  const old = new Date(now - (B.RETENTION_DAYS + 1) * 864e5).toISOString().slice(0, 10);
  const keep = new Date(now - (B.RETENTION_DAYS - 1) * 864e5).toISOString().slice(0, 10);
  stores.set(`behaviour/${B.pageKey(old, "/")}`, B.emptyAgg());
  stores.set(`behaviour/${B.pageKey(keep, "/")}`, B.emptyAgg());
  assert.equal(await pruneBehaviour(blobsModule.getStore("behaviour"), now), 1);
  assert.deepEqual([...stores.keys()], [`behaviour/${B.pageKey(keep, "/")}`]);
});

test("buttons, order of moves and input type: counted per page and day, read back by the stats section", async () => {
  const v = { pl: [["b", "dt:buy", 1, 3000, 1, 0, 0], ["b", "dt:buy:2", 1, 500, 1, 1, 1], ["t", "dt:trial", 1, 200, 0, 0, 0]], sq: ["pricing>faq", "pricing>faq>pricing"], dv: "mouse-l" };
  const us = { "x-nf-geo": geo("US") };
  await post(batch(v), us);
  await post(batch({ n: 0, pl: [["b", "dt:buy", 0, 1000, 0, 1, 1]] }), us);
  await post(batch({ dv: "touch-s", pl: [["b", "dt:buy", 1, 1000, 0, 0, 0]] }), us);
  await post(batch(), us);   // an older analytics.js
  assert.deepEqual(events(), []);
  const res = await stats(new Request("https://purplelink.llc/.netlify/functions/stats?section=behaviour&days=1", { headers: { authorization: "Bearer tok" } }));
  const page = (await res.json()).pages.find((x) => x.page === "/moderntex/" || x.path === "/moderntex/");
  assert.equal(page.views, 3);
  assert.equal(page.measuredViews, 2, "views from the older script are outside the denominator");
  assert.deepEqual(page.placements[0], { kind: "buy", name: "dt:buy", exposed: 2, msPerExposure: 2500, rested: 1, clicked: 1, restedNoClick: 0 });
  assert.deepEqual(page.sequences, [{ steps: "pricing>faq", n: 1 }, { steps: "pricing>faq>pricing", n: 1 }]);
  assert.deepEqual(page.devices, { "mouse-l": 1, "touch-s": 1 });
});

test("buttons, order and input type are dropped for the EEA, UK, Switzerland and Global Privacy Control, and when malformed", () => {
  const v = { n: 1, pl: [["b", "dt:buy", 1, 10, 0, 0, 0]], sq: ["pricing>faq"], dv: "mouse-l" };
  for (const o of [{ country: "DE" }, { country: "GB" }, { country: "CH" }, { country: "US", gpc: true }]) {
    const out = B.sanitizeBatch(v, o);
    assert.deepEqual([out.n, out.pl, out.sq, out.dv], [1, [], [], ""]);
  }
  const bad = B.sanitizeBatch({ n: 1, pl: [["b", "jane@example.com", 1, 1, 0, 0, 0], ["x", "dt:a", 1, 1, 0, 0, 0], ["b", "dt:ok", 9, -5, "1", 0, 1], "b"], sq: ["pricing>pricing", "faq", "buy>secret", 7], dv: "mouse-1440" }, { country: "US" });
  assert.deepEqual(bad.pl, [["b|dt:ok", [0, 0, 0, 0, 1]]]);
  assert.deepEqual([bad.sq, bad.dv], [[], ""]);
});

test("one past day can be read on its own; a bad day is refused", async () => {
  const get = (q) => stats(new Request(`https://purplelink.llc/.netlify/functions/stats?section=behaviour&${q}`, { headers: { authorization: "Bearer tok" } }));
  await post(batch(), { "x-nf-geo": geo("US") });
  assert.equal((await (await get(`day=${TODAY}`)).json()).pages.length, 1);
  assert.equal((await (await get("day=2026-12-09")).json()).pages.length, 0);
  assert.equal((await get("day=2026-13-09")).status, 400);
});
