// games-api: an unexpected error still answers the plain 500 server_error, and is now logged.
// games-reminder: a refused or unreachable Resend send is counted (`failed`) and logged instead of vanishing; the
// account is not marked reminded, so the next run retries it. A clean run's result is unchanged.
//
// Run with: node --test netlify/tests/games-failures-logged.test.mjs

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHandler } from "../functions/games-api.mjs";
import { createReminder } from "../functions/games-reminder.mjs";
import { dayIndexUTC } from "../lib/games-logic.mjs";

let errors;
const orig = console.error;
beforeEach(() => { errors = []; console.error = (...a) => errors.push(a.join(" ")); });
process.on("exit", () => { console.error = orig; });

test("games-api: a store failure answers 500 server_error and is logged", async () => {
  const broken = { get: async () => { throw new Error("blobs 503"); }, set: async () => { throw new Error("blobs 503"); },
    setJSON: async () => { throw new Error("blobs 503"); }, delete: async () => {}, list: async () => { throw new Error("blobs 503"); } };
  const handler = createHandler({ getStore: () => broken, env: () => "re_test", fetchFn: async () => new Response("{}"), now: () => Date.UTC(2026, 9, 6, 12) });
  const r = await handler(new Request("https://purplelink.llc/.netlify/functions/games-api", {
    method: "POST", headers: { "content-type": "application/json", "x-nf-client-connection-ip": "1.2.3.4" },
    body: JSON.stringify({ action: "login_request", email: "a@example.com" }),
  }));
  assert.equal(r.status, 500);
  assert.equal((await r.json()).error, "server_error");
  assert.ok(errors.some((e) => /games-api: request failed: .*blobs 503/.test(e)), errors.join("\n"));
});

function reminderSetup(fetchFn) {
  const now = Date.UTC(2026, 9, 6, 0, 5);
  const idxNow = dayIndexUTC(new Date(now - 6 * 3600 * 1000));
  const key = "acct:" + "a".repeat(64);
  const accounts = { [key]: { email: "yes@example.com", remind: true, remindToken: "b".repeat(32), data: { linkle: { stats: { streak: 4, last: idxNow - 1 } } } } };
  const getStore = () => ({
    list: async () => ({ blobs: Object.keys(accounts).map((k) => ({ key: k })) }),
    get: async (k) => accounts[k] ?? null,
    setJSON: async (k, v) => { accounts[k] = v; },
  });
  return { run: createReminder({ getStore, env: () => "re_test", fetchFn, now: () => now }), accounts, key };
}

test("games-reminder: a refused send is counted and logged, and not marked reminded", async () => {
  const { run, accounts, key } = reminderSetup(async () => new Response("{}", { status: 429 }));
  const r = await run();
  assert.equal(r.sent, 0);
  assert.equal(r.failed, 1);
  assert.equal(accounts[key].lastRemind, undefined);
  assert.ok(errors.some((e) => /games-reminder: Resend answered 429/.test(e)));
});

test("games-reminder: an unreachable Resend is counted and logged", async () => {
  const { run } = reminderSetup(async () => { throw new Error("ECONNRESET"); });
  assert.equal((await run()).failed, 1);
  assert.ok(errors.some((e) => /games-reminder: Resend unreachable/.test(e)));
});

test("games-reminder: a clean run's result has no failed field, and the send carries a timeout", async () => {
  let signal;
  const { run } = reminderSetup(async (_u, o) => { signal = o.signal; return new Response("{}"); });
  const r = await run();
  assert.equal(r.sent, 1);
  assert.equal("failed" in r, false);
  assert.ok(signal instanceof AbortSignal);
  assert.deepEqual(errors, []);
});
