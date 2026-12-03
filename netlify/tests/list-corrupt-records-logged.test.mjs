// A subscriber record that does not parse is still left out of the digest list and the RubbleFront send (as before),
// but is now logged with a count instead of vanishing. A clean list logs nothing and is unchanged.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/list-corrupt-records-logged.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const m = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => m.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { m.set(`${name}/${k}`, v); },
    list: async () => ({ blobs: [...m.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
process.env.SUBSCRIBE_SECRET = "s3cret";
globalThis.Netlify = { env: { get: (k) => process.env[k] } };
const { default: subscribersList } = await import("../functions/subscribers-list.mjs");
const rf = await import("../lib/rubblefront-list.mjs");

let errors;
const orig = console.error;
beforeEach(() => { m.clear(); errors = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });
const list = async () => (await subscribersList(new Request("https://purplelink.llc/.netlify/functions/subscribers-list", { headers: { authorization: "Bearer s3cret" } }))).json();

test("subscribers-list: a corrupt record is left out and logged", async () => {
  m.set("subscribers/a@example.com", JSON.stringify({ email: "a@example.com" }));
  m.set("subscribers/b@example.com", "{not json");
  const b = await list();
  assert.equal(b.count, 1);
  assert.ok(errors.some((e) => /subscribers-list: 1 record\(s\) could not be parsed/.test(e)), errors.join("\n"));
});

test("subscribers-list: a clean list is unchanged and logs nothing", async () => {
  m.set("subscribers/a@example.com", JSON.stringify({ email: "a@example.com" }));
  const b = await list();
  assert.deepEqual(b, { subscribers: [{ email: "a@example.com" }], count: 1 });
  assert.deepEqual(errors, []);
});

test("rubblefront confirmedRecords: a corrupt record is left out and logged", async () => {
  const STORE = rf.STORE;
  m.set(`${STORE}/x`, JSON.stringify({ email: "x@example.com", status: "confirmed", unsubscribeToken: "t" }));
  m.set(`${STORE}/y`, "{broken");
  const out = await rf.confirmedRecords();
  assert.equal(out.length, 1);
  assert.ok(errors.some((e) => /rubblefront-list: 1 record\(s\) could not be parsed/.test(e)), errors.join("\n"));
});

test("rubblefront confirmedRecords: a clean list logs nothing", async () => {
  const STORE = rf.STORE;
  m.set(`${STORE}/x`, JSON.stringify({ email: "x@example.com", status: "confirmed", unsubscribeToken: "t" }));
  assert.equal((await rf.confirmedRecords()).length, 1);
  assert.deepEqual(errors, []);
});
