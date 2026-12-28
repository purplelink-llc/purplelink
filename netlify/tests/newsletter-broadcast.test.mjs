// The newsletter issue sender (netlify/functions/newsletter-broadcast.mjs): who gets an issue, that nobody gets it
// twice, and that every copy carries an unsubscribe link for this list only.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/newsletter-broadcast.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const m = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => m.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { m.set(`${name}/${k}`, v); },
    delete: async (k) => { m.delete(`${name}/${k}`); },
    list: async () => ({ blobs: [...m.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { RESEND_API_KEY: "re_dummy", NEWSLETTER_BROADCAST_SECRET: "bc-secret", SUBSCRIBE_SECRET: "sub-secret" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: broadcast, batchIdempotencyKey, BATCH_SIZE, FROM_ADDRESS, POSTAL_ADDRESS } =
  await import("../functions/newsletter-broadcast.mjs");
const nl = await import("../lib/newsletter.mjs");
const { emailHash, unsubscribeToken: followupToken } = await import("../lib/followup.mjs");

const put = (email, basis, country = "US") =>
  m.set(`${nl.NEWSLETTER_STORE}/${emailHash(email)}`, JSON.stringify({ email, basis, source: "t", country, createdAt: "2026-12-01" }));

let delivered, mails, keysSeen, fail, slowFirst;
beforeEach(() => {
  m.clear(); delivered = []; mails = []; keysSeen = new Set(); fail = 0; slowFirst = false;
  globalThis.fetch = async (_url, init = {}) => {
    if (fail > 0) { fail--; return new Response("{}", { status: 503 }); }
    const key = init.headers["Idempotency-Key"];
    if (!key || !keysSeen.has(key)) {
      if (key) keysSeen.add(key);
      const body = JSON.parse(init.body);
      for (const mail of Array.isArray(body) ? body : [body]) { delivered.push(mail.to[0]); mails.push(mail); }
    }
    if (slowFirst) { slowFirst = false; throw new DOMException("timed out", "TimeoutError"); }
    return Response.json({ data: [] });
  };
});

const call = (payload, token = "bc-secret") => broadcast(new Request("https://purplelink.llc/.netlify/functions/newsletter-broadcast", {
  method: "POST", headers: { authorization: `Bearer ${token}`, "content-type": "application/json" }, body: JSON.stringify(payload),
}));
const issue = { subject: "Purplelink in December", text: "Hello.", html: "<p>Hello.</p>" };
const send = (extra = {}) => call({ action: "send", issueId: "q-20261215-001", ...issue, ...extra });
const quiet = async (fn) => { const oe = console.error; console.error = () => {}; try { return await fn(); } finally { console.error = oe; } };

test("a wrong or missing secret is refused and nothing is sent", async () => {
  put("a@example.com", "confirmed");
  assert.equal((await call({ action: "count" }, "nope")).status, 401);
  assert.equal((await send()).status, 200);
  assert.equal((await call({ action: "send", issueId: "q-20261215-002", ...issue }, "")).status, 401);
  assert.deepEqual(delivered, ["a@example.com"]);
});

test("unsubscribed addresses are skipped, even if a record is still on the list", async () => {
  put("keep@example.com", "customer", "US");
  put("gone@example.com", "confirmed");
  m.set(`${nl.NEWSLETTER_UNSUB_STORE}/${emailHash("gone@example.com")}`, "2026-12-10T00:00:00Z");
  assert.deepEqual(await (await call({ action: "count" })).json(), { count: 1 });
  const r = await (await send()).json();
  assert.deepEqual([r.sent, r.remaining, r.total], [1, 0, 1]);
  assert.deepEqual(delivered, ["keep@example.com"]);
});

test("EU, UK, Swiss and unknown-country buyers never get an issue; confirmed signups anywhere do", async () => {
  put("us@example.com", "customer", "US");
  for (const [i, c] of ["DE", "FR", "GB", "UK", "CH", "NO", "", "ZZZ"].entries()) put(`buyer${i}@example.com`, "customer", c);
  m.set(`${nl.NEWSLETTER_STORE}/${emailHash("nocountry@example.com")}`, JSON.stringify({ email: "nocountry@example.com", basis: "customer" }));
  put("de-signup@example.com", "confirmed", "DE");
  put("odd@example.com", "something-else", "US");
  await send();
  assert.deepEqual(delivered.sort(), ["de-signup@example.com", "us@example.com"]);
});

test("EU and unknown-country buyers are never put on the list by a purchase", async () => {
  const stores = { list: new Map(), unsub: new Map(), followup: new Map() };
  const session = (country) => ({
    payment_status: "paid", amount_total: 1999, metadata: { nl_notice: "1" },
    customer_details: { email: "x@example.com", address: country === undefined ? undefined : { country } },
  });
  for (const c of [...nl.NO_OPTOUT_COUNTRIES, "", null, undefined, "usa", "1"]) {
    assert.equal(await nl.enrollBuyer(session(c), "moderntex", stores), "country", `country ${c}`);
  }
  assert.equal(stores.list.size, 0);
});

test("a second run of the same issue sends nothing", async () => {
  for (let i = 0; i < 3; i++) put(`r${i}@example.com`, "confirmed");
  const first = await (await send({ expect: 3 })).json();
  assert.deepEqual([first.sent, first.remaining], [3, 0]);
  const again = await (await send()).json();
  assert.deepEqual([again.sent, again.remaining], [0, 0]);
  assert.equal(delivered.length, 3);
  for (let i = 0; i < 3; i++) assert.ok(m.get(`newsletter-sent/q-20261215-001:${emailHash(`r${i}@example.com`)}`), "recorded per hash");
  // Another issue id is a different issue: everyone gets that one once.
  await call({ action: "send", issueId: "q-20270101-001", ...issue });
  assert.equal(delivered.length, 6);
});

test("a slow accept then a resume, with a new subscriber in between, sends each address exactly once", async () => {
  for (const e of ["a@example.com", "b@example.com"]) put(e, "confirmed");
  slowFirst = true;
  assert.equal((await quiet(send)).status, 502);
  put("late@example.com", "confirmed");
  const resumed = await (await send()).json();
  assert.equal(resumed.resumed, true);
  const last = await (await send()).json();
  assert.deepEqual([last.sent, last.remaining], [1, 0]);
  assert.deepEqual(delivered.sort(), ["a@example.com", "b@example.com", "late@example.com"]);
  assert.equal([...m.keys()].filter((k) => k.startsWith("newsletter-pending/")).length, 0);
});

test("a failed batch is not marked sent and is retried with the same key", async () => {
  put("a@example.com", "confirmed");
  fail = 1;
  assert.equal((await quiet(send)).status, 502);
  assert.equal(m.get(`newsletter-sent/q-20261215-001:${emailHash("a@example.com")}`), undefined);
  assert.equal((await send()).status, 200);
  assert.deepEqual(delivered, ["a@example.com"]);
});

test("a changed subject or body for an issue already started is refused", async () => {
  put("a@example.com", "confirmed");
  await send();
  const r = await send({ text: "Different text." });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, "issue_changed");
  assert.equal((await send({ subject: "Other" })).status, 409);
});

test("the count guard stops a send when the list changed since the dry run", async () => {
  put("a@example.com", "confirmed");
  const r = await send({ expect: 5 });
  assert.equal(r.status, 409);
  assert.equal(delivered.length, 0);
});

test("batches hold at most BATCH_SIZE and keys never contain an address", async () => {
  for (let i = 0; i < BATCH_SIZE + 3; i++) put(`p${i}@example.com`, "confirmed");
  const one = await (await send()).json();
  assert.deepEqual([one.sent, one.remaining], [BATCH_SIZE, 3]);
  const two = await (await send()).json();
  assert.deepEqual([two.sent, two.remaining], [3, 0]);
  const k = batchIdempotencyKey("q-20261215-001", ["a@example.com", "b@example.com"]);
  assert.equal(k, batchIdempotencyKey("q-20261215-001", ["b@example.com", "a@example.com"]));
  assert.ok(!/@/.test(k));
});

test("each copy has its own newsletter-only unsubscribe link, the headers, the sender and the postal address", async () => {
  put("a@example.com", "customer", "US");
  put("b@example.com", "confirmed");
  await send();
  for (const mail of mails) {
    const to = mail.to[0];
    assert.equal(mail.from, FROM_ADDRESS);
    assert.equal(FROM_ADDRESS, "Ben from Purplelink LLC <ben@purplelink.llc>");
    const url = mail.headers["List-Unsubscribe"].slice(1, -1);
    assert.equal(mail.headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click");
    assert.ok(mail.text.includes(url) && mail.html.includes(url.replace(/&/g, "&amp;")));
    assert.ok(mail.text.includes(POSTAL_ADDRESS) && mail.html.includes("8735 Dunwoody Place #12398, Atlanta, GA 30350"));
    const token = new URL(url).searchParams.get("u");
    assert.equal(nl.verifyNewsletterUnsubscribeToken(token, "sub-secret"), to, "the link names this reader");
    assert.equal(nl.verifyNewsletterUnsubscribeToken(token, "other-secret"), null);
  }
  assert.ok(mails.find((x) => x.to[0] === "a@example.com").text.includes("you bought something"));
  assert.ok(mails.find((x) => x.to[0] === "b@example.com").text.includes("you signed up"));
  // A follow-up-email token for the same address and secret does not unsubscribe anyone from the newsletter.
  assert.equal(nl.verifyNewsletterUnsubscribeToken(followupToken("a@example.com", "sub-secret"), "sub-secret"), null);
});

test("a test copy goes to one address only, marked, with an inert unsubscribe link, and records nothing", async () => {
  put("a@example.com", "confirmed");
  const r = await call({ action: "test", to: "Ben@Example.com", ...issue });
  assert.equal(r.status, 200);
  assert.deepEqual(delivered, ["ben@example.com"]);
  assert.ok(mails[0].subject.startsWith("[TEST] "));
  assert.equal(nl.verifyNewsletterUnsubscribeToken(new URL(mails[0].headers["List-Unsubscribe"].slice(1, -1)).searchParams.get("u"), "sub-secret"), null);
  assert.equal([...m.keys()].filter((k) => k.startsWith("newsletter-sent/") || k.startsWith("newsletter-issues/")).length, 0);
});
