import { test, mock } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const stores = new Map();
let broken = false;
mock.module("@netlify/blobs", {
  namedExports: {
    getStore: (name) => {
      if (!stores.has(name)) stores.set(name, new Map());
      const m = stores.get(name);
      return {
        get: async (k) => m.get(k) ?? null,
        set: async (k, v) => { if (broken && name === "heard") throw new Error("down"); m.set(k, v); },
        delete: async (k) => { m.delete(k); },
        list: async () => ({ blobs: [...m.keys()].map((key) => ({ key })) }),
      };
    },
  },
});
const { default: handler } = await import("../functions/heard.mjs");
const { HEARD_CODES, HEARD_OPTIONS, heardAnswers } = await import("../lib/heard.mjs");
const { getStore } = await import("@netlify/blobs");

const ID = "cs_live_abcdefghij0123456789";
const post = (body, ip = "192.0.2.1") => handler(new Request("https://purplelink.llc/.netlify/functions/heard", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": ip }, body: JSON.stringify(body),
}));

test("answer codes never change: they are counted over time", () => {
  assert.deepEqual(HEARD_CODES,
    ["search", "ai", "reddit", "linkedin", "youtube", "macupdate", "directory", "email", "friend", "library", "other"]);
});

test("the thank-you page offers the same list as the server", () => {
  const src = readFileSync(new URL("../../site/heard.js", import.meta.url), "utf8");
  const list = [...src.matchAll(/^\s+\["([^"]+)", "([a-z]+)"\],$/gm)].map((m) => [m[1], m[2]]);
  assert.deepEqual(list, HEARD_OPTIONS);
});

test("an answer is stored once per order, and a second one replaces it", async () => {
  assert.equal((await post({ session_id: ID, answer: "reddit" })).status, 200);
  assert.equal((await post({ session_id: ID, answer: "friend" })).status, 200);
  assert.deepEqual([...stores.get("heard").keys()], [`friend/${ID}`]);
  assert.deepEqual([...(await heardAnswers(getStore("heard")))], [[ID, "friend"]]);
});

test("bad sessions, unknown answers and other methods are refused", async () => {
  const before = stores.get("heard").size;
  for (const body of [{ session_id: "cs_live_x/../y", answer: "ai" }, { session_id: ID, answer: "nope" }, { session_id: ID }, null, {}]) {
    assert.equal((await post(body)).status, 400);
  }
  assert.equal((await handler(new Request("https://purplelink.llc/x"))).status, 405);
  assert.equal(stores.get("heard").size, before);
});

test("one address gets 20 answers a day", async () => {
  for (let i = 0; i < 20; i++) assert.equal((await post({ session_id: `${ID}${i}`, answer: "ai" }, "192.0.2.9")).status, 200);
  assert.equal((await post({ session_id: ID, answer: "ai" }, "192.0.2.9")).status, 429);
});

test("a storage failure is reported, not hidden", async () => {
  broken = true;
  try { assert.equal((await post({ session_id: ID, answer: "ai" }, "192.0.2.3")).status, 503); } finally { broken = false; }
});

test("every one-time product's thank-you page asks the question, except photograph licenses", () => {
  const src = readFileSync(new URL("../functions/checkout.mjs", import.meta.url), "utf8");
  const paths = new Set([...src.matchAll(/successPath: "([^"]+)"/g)].map((m) => m[1]));
  assert.ok(paths.size > 20);
  const never = ["/photography/license/success/", "/sheets/live/setup/"]; // never asked: licenses and subscriptions
  const missing = [...paths].filter((p) => !never.includes(p)
    && !readFileSync(new URL(`../../site${p}index.html`, import.meta.url), "utf8").match(/src="\/heard\.js(\?v=[^"]*)?"/)); // CI stamps ?v= before the tests
  assert.deepEqual(missing, []);
});
