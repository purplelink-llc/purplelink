// A Blobs failure while reading a day must not pass for "no events". readDay skips a day whose listing fails and a
// record whose read fails, and the report used to come back 200 with lower totals and nothing saying so. It now says
// how many days and records it could not read (`readErrors`), and only then: a clean read is unchanged.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-read-errors.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const m = new Map();
const io = { failList: new Set(), failGet: new Set() };
const blobsModule = {
  getStore: (name) => ({
    list: async ({ prefix }) => {
      if (name === "analytics" && io.failList.has(prefix)) throw new Error("injected list failure");
      return { blobs: [...m.keys()].filter((k) => k.startsWith(`${name}:${prefix}`)).sort().map((k) => ({ key: k.slice(name.length + 1) })) };
    },
    get: async (k) => {
      if (name === "analytics" && io.failGet.has(k)) throw new Error("injected read failure");
      const v = m.get(`${name}:${k}`); return v === undefined ? null : JSON.parse(JSON.stringify(v));
    },
    setJSON: async (k, v) => { m.set(`${name}:${k}`, JSON.parse(JSON.stringify(v))); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };
const { default: handler } = await import("../functions/stats.mjs");

const day = (i) => new Date(Date.now() - i * 86400000).toISOString().slice(0, 10);
const key = (i, n) => `ev/${day(i)}/${String(n).padStart(6, "0")}`;
const call = async () => {
  const r = await handler(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=3"));
  assert.equal(r.status, 200);
  const b = await r.json(); delete b.generatedAt; return b;
};

beforeEach(() => {
  m.clear(); io.failList.clear(); io.failGet.clear();
  let n = 0;
  for (let i = 0; i < 3; i++) for (let k = 0; k < 4; k++) {
    m.set(`analytics:${key(i, ++n)}`, { type: "pageview", path: "/", host: "purplelink.llc", vid: `v${n}`, ts: 1000 + n });
  }
});

test("a clean read carries no readErrors field", async () => {
  assert.equal("readErrors" in (await call()), false);
});

test("a day whose listing fails and a record whose read fails are both reported", async () => {
  io.failList.add(`ev/${day(1)}/`);
  io.failGet.add(key(0, 2));
  const b = await call();
  assert.deepEqual(b.readErrors, { days: 1, records: 1 });
});
