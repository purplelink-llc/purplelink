// ?section=tools must not show a day it could not read as zero use. Tool-count and event days or records whose read
// failed are reported as readErrors (only then: a clean read is unchanged), and logged.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-tools-read-errors.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const m = new Map();
const io = { failList: new Set(), failGet: new Set() };
const blobsModule = {
  getStore: (name) => ({
    list: async ({ prefix }) => {
      if (io.failList.has(`${name}:${prefix}`)) throw new Error("injected list failure");
      return { blobs: [...m.keys()].filter((k) => k.startsWith(`${name}:${prefix}`)).sort().map((k) => ({ key: k.slice(name.length + 1) })) };
    },
    get: async (k) => {
      if (io.failGet.has(`${name}:${k}`)) throw new Error("injected read failure");
      const v = m.get(`${name}:${k}`); return v === undefined ? null : JSON.parse(JSON.stringify(v));
    },
    setJSON: async (k, v) => { m.set(`${name}:${k}`, JSON.parse(JSON.stringify(v))); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => (k === "STATS_TOKEN" ? "tok" : undefined) } };
const { default: handler } = await import("../functions/stats.mjs");

const today = new Date().toISOString().slice(0, 10);
const TC = `tool-counts:d/${today}/bib-validator`;
let errors;
const orig = console.error;
beforeEach(() => {
  m.clear(); io.failList.clear(); io.failGet.clear(); errors = [];
  console.error = (...a) => errors.push(a.join(" "));
  m.set(TC, { runs: 3, ok: 2, error: 1, limit: 0, offerViews: 0, offerClicks: 0 });
});
process.on("exit", () => { console.error = orig; });
const call = async () => {
  const r = await handler(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&section=tools&weeks=1"));
  assert.equal(r.status, 200);
  return r.json();
};

test("a clean read: counts shown, no readErrors field, nothing logged", async () => {
  const b = await call();
  assert.equal("readErrors" in b, false);
  const week = b.weeks[0];
  assert.equal(b.tools[week]["bib-validator"].runs, 3);
  assert.deepEqual(errors, []);
});

test("a tool-count day whose listing fails is reported, not shown as zero use", async () => {
  io.failList.add(`tool-counts:d/${today}/`);
  const b = await call();
  assert.ok(b.readErrors && b.readErrors.days >= 1, JSON.stringify(b.readErrors));
  assert.ok(errors.some((e) => /tools section could not read/.test(e)));
});

test("a tool-count record whose read fails is reported", async () => {
  io.failGet.add(TC);
  const b = await call();
  assert.equal(b.readErrors.records, 1);
});

test("an events day whose listing fails is reported", async () => {
  io.failList.add(`analytics:ev/${today}/`);
  const b = await call();
  assert.ok(b.readErrors.days >= 1);
});
