// Vitae new-user downloads: counters, the per-download event (daily visitor hash + client class) and the own-IP
// exclusion. Netlify Blobs and Netlify.env are stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/vitae-download.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

const stores = new Map();
const store0 = (name) => ({
  get: async (k) => { const v = stores.get(`${name}/${k}`); return v === undefined ? null : v; },
  set: async (k, v) => { stores.set(`${name}/${k}`, v); },
  setJSON: async (k, v) => { stores.set(`${name}/${k}`, JSON.stringify(v)); },
  list: async () => ({
    blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })),
  }),
  getMetadata: async (k) => (stores.has(`${name}/${k}`) ? {} : null),
  getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: stores.get(`${name}/${k}`), metadata: {} } : null),
});
let stuckStats = null;   // a test's replacement for the stats store
let statsBroken = false;
const store = (name) => {
  if (name === "vitae-stats" && statsBroken) throw new Error("no store");
  return (name === "vitae-stats" && stuckStats) || store0(name);
};
const blobsModule = { getStore: store };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = {};
globalThis.Netlify = { env: { get: (k) => env[k] } };

const handler = (await import("../functions/vitae-download.mjs")).default;
const { clientClass, isOwnIp, visitorId } = await import("../lib/visitor.mjs");
const { isRangeContinuation, looksLikeMacPerson } = await import("../lib/download-counts.mjs");

const SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";
const day = () => new Date().toISOString().slice(0, 10);

// A fixed clock: no test can straddle UTC midnight. Only Date is replaced; setTimeout stays real.
beforeEach(() => {
  mock.timers.reset();
  mock.timers.enable({ apis: ["Date"], now: Date.UTC(2027, 0, 5, 12) });
  stores.clear();
  for (const k of Object.keys(env)) delete env[k];
  stores.set("vitae-files/Vitae-1.8.2.dmg", "dmg");
});

/** The handler, then everything it handed to waitUntil, so a test can read the counters. */
const run = async (request) => {
  const pending = [];
  const res = await handler(request, { waitUntil: (p) => pending.push(p) });
  await Promise.all(pending);
  return res;
};
const download = (ip, ua = SAFARI) =>
  run(new Request("https://purplelink.llc/.netlify/functions/vitae-download", {
    headers: { "user-agent": ua, "x-nf-client-connection-ip": ip },
  }));

const events = () =>
  [...stores.entries()].filter(([k]) => k.startsWith(`vitae-stats/ev:${day()}:`)).map(([, v]) => JSON.parse(v));

test("a browser download is counted and writes one event with the beacon's visitor hash", async () => {
  const res = await download("203.0.113.7");
  assert.equal(res.status, 200);
  assert.equal(stores.get(`vitae-stats/day:${day()}`), "1");
  assert.equal(stores.get("vitae-stats/downloads:Vitae-1.8.2.dmg"), "1");
  const ev = events();
  assert.equal(ev.length, 1);
  const beaconVid = createHash("sha256").update(`${day()}|pl|203.0.113.7`).digest("hex").slice(0, 16);
  assert.deepEqual({ ...ev[0], ts: 0 }, { ts: 0, file: "Vitae-1.8.2.dmg", vid: beaconVid, cls: "browser", mac: true, counted: true, own: false });
});

test("a crawler is served, not counted, and recorded as a crawler", async () => {
  const res = await download("198.51.100.1", "Googlebot/2.1 (+http://www.google.com/bot.html)");
  assert.equal(res.status, 200);
  assert.equal(stores.get(`vitae-stats/day:${day()}`), undefined);
  assert.equal(events()[0].cls, "crawler");
  assert.equal(events()[0].counted, false);
});

test("our own IPv4 and IPv6 /64 are served but not counted", async () => {
  env.PURPLELINK_OWN_IPS = "192.0.2.10, 2001:db8:2c93:f880::/64";
  for (const ip of ["192.0.2.10", "2001:db8:2c93:f880:bc:d39c:157b:7639", "2001:DB8:2C93:F880::1"]) {
    assert.equal((await download(ip)).status, 200, ip);
  }
  assert.equal(stores.get(`vitae-stats/day:${day()}`), undefined);
  const ev = events();
  assert.equal(ev.length, 3);
  assert.ok(ev.every((e) => e.own === true && e.counted === false));
});

test("an address outside the own list still counts", async () => {
  env.PURPLELINK_OWN_IPS = "192.0.2.10,2001:db8:2c93:f880::/64";
  await download("192.0.2.11");
  await download("2001:db8:2c93:f881::1");
  assert.equal(stores.get(`vitae-stats/day:${day()}`), "2");
});

test("HEAD and update downloads write no event", async () => {
  await run(new Request("https://purplelink.llc/.netlify/functions/vitae-download", { method: "HEAD", headers: { "user-agent": SAFARI } }));
  await run(new Request("https://purplelink.llc/.netlify/functions/vitae-download?update=Vitae-1.8.2.dmg", { headers: { "user-agent": "Vitae/28 Sparkle/2.6" } }));
  assert.equal(events().length, 0);
});

test("a failing event write never blocks the download", async () => {
  const realSet = Map.prototype.set;
  stores.set = function (k, v) {
    if (String(k).startsWith("vitae-stats/ev:")) throw new Error("blobs down");
    return realSet.call(this, k, v);
  };
  try {
    const res = await download("203.0.113.9");
    assert.equal(res.status, 200);
    assert.equal(stores.get(`vitae-stats/day:${day()}`), "1");
  } finally {
    delete stores.set;
  }
});

test("helpers: class buckets, own-IP edge cases and the hash", () => {
  assert.equal(clientClass(SAFARI), "browser");
  assert.equal(clientClass(""), "crawler");
  assert.equal(clientClass("curl/8.7.1"), "crawler");
  assert.equal(clientClass("Go-http-client/2.0"), "other");
  assert.equal(clientClass("Vitae/28 CFNetwork/1568 Darwin/25.0.0"), "other");
  assert.equal(isOwnIp("unknown", "unknown"), false);
  assert.equal(isOwnIp("192.0.2.10", ""), false);
  assert.equal(isOwnIp("192.0.2.10", "2001:db8::/64"), false);
  assert.equal(isOwnIp("2001:db8:0:0::5", "2001:db8::/64"), true);
  assert.equal(visitorId("2026-10-25", "203.0.113.7").length, 16);
});

// --- People on a Mac (2026-12-30) ---
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1";
const WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36";
const URL_ = "https://purplelink.llc/.netlify/functions/vitae-download";
const get = (headers, query = "") => run(new Request(URL_ + query, { headers }));
const turns = async (n = 20) => { for (let i = 0; i < n; i++) await new Promise((done) => setImmediate(done)); };
const marker = (d, ip) => `vitae-stats/dlp/vitae-stats/${d}/${createHash("sha256").update(`vitae-stats|${d}|${ip}`).digest("hex").slice(0, 16)}`;
const markers = () => [...stores.keys()].filter((k) => k.startsWith("vitae-stats/dlp/")).sort();

test("looksLikeMacPerson and isRangeContinuation, case by case", () => {
  const req = (h) => new Request(URL_, { headers: h });
  const chrome = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36";
  const firefox = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) Gecko/20100101 Firefox/140.0";
  for (const [ua, mode, want] of [
    [SAFARI, null, true], [chrome, "navigate", true], [firefox, "navigate", true],
    [chrome, "cors", false], [chrome, "no-cors", false], [chrome, "same-origin", false],
    [IPHONE, null, false], [IPHONE, "navigate", false], [WINDOWS, "navigate", false],
    [chrome.replace("Chrome/", "HeadlessChrome/"), null, false], ["curl/8.7.1", null, false], ["", null, false],
  ]) assert.equal(looksLikeMacPerson(req({ "user-agent": ua, ...(mode ? { "sec-fetch-mode": mode } : {}) })), want, `${ua} ${mode}`);
  for (const [range, want] of [["bytes=1000-", true], ["Bytes=1000-2000", true], ["bytes=0-", false], ["bytes=0-99", false], [null, false],
    ["bytes=1000-garbage", false], ["bytes=1000-999", false], ["bytes=1000-1999,0-999", false], ["bytes=-500", false],
    ["bytes=9007199254740993-9007199254740992", false], ["bytes=9007199254740992-9007199254740993", true]])
    assert.equal(isRangeContinuation(req(range ? { range } : {})), want, String(range));
});

test("a Mac browser is one person a day however often it downloads; scripts and other systems are not people", async () => {
  const seen = new Set();
  for (const [ip, ua, mac, counted] of [
    ["203.0.113.7", SAFARI, true, true], ["203.0.113.7", SAFARI, true, true], ["203.0.113.8", SAFARI, true, true],
    ["203.0.113.9", WINDOWS, false, true], ["203.0.113.10", "SomeFetcher/1.0", false, true], ["203.0.113.12", IPHONE, false, true],
    ["203.0.113.13", "Googlebot/2.1 (Macintosh; +http://www.google.com/bot.html)", false, false],
  ]) {
    await download(ip, ua);
    const fresh = [...stores.entries()].filter(([k]) => k.startsWith("vitae-stats/ev:") && !seen.has(k));
    assert.equal(fresh.length, 1, ip);
    seen.add(fresh[0][0]);
    const e = JSON.parse(fresh[0][1]);
    assert.deepEqual([e.vid, e.mac, e.counted], [visitorId(day(), ip), mac, counted], ua);
  }
  assert.deepEqual(markers(), [marker(day(), "203.0.113.7"), marker(day(), "203.0.113.8")].sort());
  assert.equal(stores.get(`vitae-stats/day:${day()}`), "6");   // scripts, Windows and phones stay in the older series
});

test("the same address counts again on the next UTC day", async () => {
  mock.timers.setTime(Date.UTC(2027, 0, 5, 23, 59, 58));
  await download("203.0.113.7");
  await download("203.0.113.7");
  mock.timers.setTime(Date.UTC(2027, 0, 6, 0, 0, 1));
  await download("203.0.113.7");
  assert.deepEqual(markers(), [marker("2027-01-05", "203.0.113.7"), marker("2027-01-06", "203.0.113.7")].sort());
});

test("our own Mac, an unknown address, HEAD and an update leave no person", async () => {
  env.PURPLELINK_OWN_IPS = "192.0.2.10";
  await download("192.0.2.10");
  assert.equal(stores.get(`vitae-stats/day:${day()}`), undefined);
  await get({ "user-agent": SAFARI });   // no address header
  assert.equal(stores.get(`vitae-stats/day:${day()}`), "1");
  await get({ "user-agent": SAFARI, "x-nf-client-connection-ip": "203.0.113.7" }, "?update=Vitae-1.8.2.dmg");
  await run(new Request(URL_, { method: "HEAD", headers: { "user-agent": SAFARI, "x-nf-client-connection-ip": "203.0.113.7" } }));
  assert.deepEqual(markers(), []);
});

test("a download and its resumed parts count once", async () => {
  const h = { "user-agent": SAFARI, "x-nf-client-connection-ip": "203.0.113.7" };
  for (const range of ["bytes=0-", "bytes=1000-", "Bytes=5000-"]) {
    const res = await get({ ...h, range });
    assert.equal(res.status, 200);
    assert.equal(await res.text(), "dmg");
  }
  assert.equal(stores.get(`vitae-stats/day:${day()}`), "1");
  assert.equal(stores.get("vitae-stats/downloads:Vitae-1.8.2.dmg"), "1");
  assert.deepEqual(events().map((e) => e.counted).sort(), [false, false, true]);
  assert.equal(markers().length, 1);
});

test("a continuation from an address not seen before leaves no count and no person", async () => {
  assert.equal((await get({ "user-agent": SAFARI, "x-nf-client-connection-ip": "203.0.113.20", range: "bytes=1000-" })).status, 200);
  assert.deepEqual(markers(), []);
  assert.equal(stores.get(`vitae-stats/day:${day()}`), undefined);
  assert.deepEqual(events().map((e) => [e.mac, e.counted]), [[true, false]]);
});

test("the download is answered while a write is still pending, and waitUntil holds that write", async () => {
  const good = store0("vitae-stats");
  let release;
  const gate = new Promise((done) => { release = done; });
  const held = marker(day(), "203.0.113.7").slice("vitae-stats/".length);
  const hold = (write) => async (k, v) => { if (k === held) await gate; return write(k, v); };
  stuckStats = { ...good, set: hold(good.set), setJSON: hold(good.setJSON) };
  const pending = [];
  let done = false;
  try {
    const res = await handler(new Request(URL_, { headers: { "user-agent": SAFARI, "x-nf-client-connection-ip": "203.0.113.7" } }),
      { waitUntil: (p) => pending.push(p) });
    assert.equal(res.status, 200);
    assert.equal(await res.text(), "dmg");
    assert.equal(pending.length, 1);
    pending[0].then(() => { done = true; });
    await turns();
    assert.equal(done, false);
    assert.deepEqual(markers(), []);
    release();
    await pending[0];
    assert.deepEqual(markers(), [marker(day(), "203.0.113.7")]);
  } finally { stuckStats = null; }
});

test("no waitUntil, or one that throws, still serves the download at once from a store that never answers", async () => {
  const never = () => new Promise(() => {});
  stuckStats = { ...store0("vitae-stats"), get: never, set: never, setJSON: never };
  const h = { "user-agent": SAFARI, "x-nf-client-connection-ip": "203.0.113.7" };
  try {
    for (const context of [undefined, {}, { waitUntil: () => { throw new Error("too late"); } }]) {
      let res;
      handler(new Request(URL_, { headers: h }), context).then((x) => { res = x; });
      await turns();
      assert.equal(res?.status, 200);
      assert.equal(await res.text(), "dmg");
    }
  } finally { stuckStats = null; }
});

test("one failing write does not stop the others", async () => {
  const good = store0("vitae-stats");
  stuckStats = { ...good, set: async (k, v) => { if (k.startsWith("downloads:")) throw new Error("down"); return good.set(k, v); } };
  try { assert.equal((await download("203.0.113.7")).status, 200); } finally { stuckStats = null; }
  assert.equal(stores.get(`vitae-stats/day:${day()}`), "1");
  assert.equal(markers().length, 1);
  assert.equal(events().length, 1);
});

test("stats: people by day beside the older counts, which survive a failed people list", async () => {
  env.VITAE_STATS_TOKEN = "tok";
  await download("203.0.113.7");
  stores.set("vitae-stats/dlp/vitae-stats/2026-01-01/aa", "1");
  stores.set("vitae-stats/dlp/vitae-stats/2026-01-01/bb", "1");
  const good = store0("vitae-stats");
  const list = async ({ prefix }) => ({ blobs: (await good.list()).blobs.filter((b) => b.key.startsWith(prefix)) });
  const read = async () => (await get({ "x-vitae-stats": "tok" }, "?stats=1")).json();
  const older = { downloads: { "Vitae-1.8.2.dmg": 1 }, byDay: { [day()]: 1 }, updates: {}, updatesByDay: {} };
  try {
    stuckStats = { ...good, list };
    assert.deepEqual(await read(), { ...older, peopleByDay: { "2026-01-01": 2, [day()]: 1 } });
    stuckStats = { ...good, list: async (o) => { if (o.prefix.startsWith("dlp/")) throw new Error("down"); return list(o); } };
    assert.deepEqual(await read(), { ...older, peopleByDay: null });
    stuckStats = { ...good, list: (o) => (o.prefix.startsWith("dlp/") ? new Promise(() => {}) : list(o)) };
    mock.timers.reset();
    mock.timers.enable({ apis: ["Date", "setTimeout"], now: Date.UTC(2027, 0, 5, 12) });
    let body;
    read().then((x) => { body = x; });
    await turns();
    mock.timers.tick(4999);
    await turns();
    assert.equal(body, undefined);
    mock.timers.tick(1);
    await turns();
    assert.deepEqual(body, { ...older, peopleByDay: null });
  } finally { stuckStats = null; }
});

test("the user agent is never stored", async () => {
  await download("203.0.113.7", SAFARI + " sentinel-ua");
  assert.ok(![...stores.entries()].some(([k, v]) => `${k} ${v}`.includes("sentinel-ua")));
});

test("a stats store that cannot be opened does not fail the download", async () => {
  statsBroken = true;
  try { assert.equal((await download("203.0.113.7")).status, 200); } finally { statsBroken = false; }
});
