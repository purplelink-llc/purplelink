// When the buyer check cannot be made (Stripe 5xx or unreachable), the reminder is deferred as before (a buyer is never
// nudged), but now logged: an outage lasting past the keep time used to age records out unsent with nothing in the
// log. Shared lib (Keyfeel stands in for Legroom, Lenscrib, Nee, Tapefolio) and Outbound Veil's own copy.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/trial-reminder-buyer-check-logged.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    delete: async (k) => { store.delete(`${name}/${k}`); },
    list: async () => ({ blobs: [...store.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: (k) => ({ RESEND_API_KEY: "re_dummy", STRIPE_SECRET_KEY: "sk_test_dummy" })[k] } };

const keyfeel = await import("../functions/keyfeel-reminder.mjs");
const ov = await import("../functions/outbound-veil-reminder.mjs");
const DAY = 86400000;
const CASES = [
  { name: "keyfeel (shared lib)", mod: keyfeel, records: "kf-trial-reminders", fn: "keyfeel-reminder" },
  { name: "outbound-veil", mod: ov, records: "ov-trial-reminders", fn: "outbound-veil-reminder" },
];

let errors, stripe, signals;
const orig = console.error;
beforeEach(() => {
  store.clear(); errors = []; signals = [];
  console.error = (...a) => errors.push(a.join(" "));
  globalThis.fetch = async (url, opts = {}) => {
    signals.push(opts.signal);
    if (String(url).startsWith("https://api.stripe.com/")) return stripe();
    return new Response("{}", { status: 200 });
  };
});
process.on("exit", () => { console.error = orig; });
const seed = (c) => {
  const created = Date.now() - 6 * DAY;
  store.set(`${c.records}/a@example.com`, JSON.stringify({ email: "a@example.com", createdAt: new Date(created).toISOString(),
    remindAt: new Date(created + c.mod.REMIND_AFTER_DAYS * DAY).toISOString(), unsubscribeToken: "t".repeat(48) }));
};

for (const c of CASES) {
  test(`${c.name}: a Stripe 503 on the buyer check defers and is logged`, async () => {
    seed(c);
    stripe = () => new Response("{}", { status: 503 });
    const r = await c.mod.sendDueReminders();
    assert.equal(r.deferred, 1);
    assert.equal(r.sent, 0);
    assert.ok(errors.some((e) => e.includes(`${c.fn}: buyer check answered 503`)), errors.join("\n"));
  });

  test(`${c.name}: an unreachable Stripe defers and is logged`, async () => {
    seed(c);
    stripe = () => { throw new Error("ECONNRESET"); };
    const r = await c.mod.sendDueReminders();
    assert.equal(r.deferred, 1);
    assert.ok(errors.some((e) => e.includes(`${c.fn}: buyer check unreachable`)), errors.join("\n"));
  });

  test(`${c.name}: a clean run sends, logs nothing, and every call carries a timeout`, async () => {
    seed(c);
    stripe = () => Response.json({ data: [] });
    const r = await c.mod.sendDueReminders();
    assert.equal(r.sent, 1);
    assert.deepEqual(errors, []);
    assert.ok(signals.length >= 2);
    for (const s of signals) assert.ok(s instanceof AbortSignal);
  });
}
