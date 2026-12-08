// Student discount (netlify/functions/student-discount.mjs, netlify/lib/student-discount.mjs): the university-address
// rule, the student box, no email while the coupon is missing, the fail-closed limits, a GET that changes nothing,
// one code per address reused until used or near expiry, a race that finds the code Stripe already has, the yearly cap,
// no address kept, and the second (Mac Suite) code with its own list and cap. Blobs, Resend and Stripe are stubbed; nothing reaches a real service.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/student-discount.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const store = new Map();
let storeDown = false;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => { if (storeDown) throw new Error("down"); return store.get(`${name}/${k}`) ?? null; },
    set: async (k, v) => { if (storeDown) throw new Error("down"); store.set(`${name}/${k}`, v); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { RESEND_API_KEY: "re_dummy", SUBSCRIBE_SECRET: "test-secret", STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const mod = await import("../functions/student-discount.mjs");
const { default: handler, resetCouponCache, PER_EMAIL_DAILY } = mod;
const lib = await import("../lib/student-discount.mjs");
const { isAcademicEmail, codeForAddress, recordKey, codeFor, MAX_CODES_PER_YEAR } = lib;
const { signConfirmToken } = await import("../lib/confirm-token.mjs");

// A small Stripe: one coupon, promotion codes by id and code.
let calls, couponExists, suiteExists, promos, nextId;
beforeEach(() => {
  store.clear();
  storeDown = false;
  calls = [];
  couponExists = true;
  suiteExists = false; // the Suite coupon is off unless a test turns it on
  promos = new Map();
  nextId = 1;
  resetCouponCache();
  console.error = () => {};
  globalThis.fetch = async (url, opts = {}) => {
    const u = new URL(String(url));
    calls.push({ url: u, opts });
    if (u.host === "api.resend.com") return new Response("{}", { status: 200 });
    const path = u.pathname.replace(/^\/v1/, "");
    const method = opts.method || "GET";
    if (path === "/coupons/STUDENT_SUITE_50") {
      return suiteExists ? Response.json({ id: "STUDENT_SUITE_50", valid: true, amount_off: 5000 }) : Response.json({ error: { message: "No such coupon" } }, { status: 404 });
    }
    if (path === "/coupons/STUDENT_30") {
      return couponExists ? Response.json({ id: "STUDENT_30", valid: true, percent_off: 30 }) : Response.json({ error: { message: "No such coupon" } }, { status: 404 });
    }
    if (path === "/promotion_codes" && method === "POST") {
      const f = new URLSearchParams(opts.body);
      const code = f.get("code");
      if ([...promos.values()].some((p) => p.code === code && p.active)) {
        return Response.json({ error: { param: "code", message: "An active promotion code with `code: X` already exists." } }, { status: 400 });
      }
      const p = { id: `promo_${nextId++}`, code, active: true, times_redeemed: 0, expires_at: Number(f.get("expires_at")),
        max_redemptions: Number(f.get("max_redemptions")), coupon: f.get("promotion[coupon]") };
      promos.set(p.id, p);
      return Response.json(p);
    }
    if (path === "/promotion_codes" && method === "GET") {
      return Response.json({ data: [...promos.values()].filter((p) => p.code === u.searchParams.get("code")) });
    }
    const m = /^\/promotion_codes\/(.+)$/.exec(path);
    if (m) return promos.has(m[1]) ? Response.json(promos.get(m[1])) : Response.json({}, { status: 404 });
    return Response.json({}, { status: 500 });
  };
});

let ipN = 0;
const post = (body) => new Request("https://purplelink.llc/.netlify/functions/student-discount", {
  method: "POST",
  headers: { "Content-Type": "application/json", Origin: "https://purplelink.llc", "x-nf-client-connection-ip": `198.51.100.${(ipN++ % 250) + 1}` },
  body: JSON.stringify(body),
});
const press = (t) => new Request("https://purplelink.llc/.netlify/functions/student-discount", {
  method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ t }).toString(),
});
const mails = () => calls.filter((c) => c.url.host === "api.resend.com").map((c) => JSON.parse(c.opts.body));
const promoPosts = () => calls.filter((c) => c.url.pathname === "/v1/promotion_codes" && c.opts.method === "POST");
const tokenFor = (e) => signConfirmToken("student-discount", { e }, "test-secret");
const codeIn = async (res) => /<code class="student-code">([^<]+)<\/code>/.exec(await res.text())?.[1];
const codesIn = async (res) => [...(await res.text()).matchAll(/<code class="student-code">([^<]+)<\/code>/g)].map((m) => m[1]);

test("university rule: .edu, .edu.<cc> and .ac.<cc> pass; look-alikes do not", () => {
  for (const ok of ["a@duke.edu", "a@g.harvard.edu", "a@unsw.edu.au", "a@ox.ac.uk", "a@u-tokyo.ac.jp", "A@WFU.EDU"]) assert.ok(isAcademicEmail(ok), ok);
  for (const no of ["a@gmail.com", "a@edu.com", "a@duke.edu.evil.com", "a@fake-edu", "a@notedu", "a@ac.uk.com", "a@x.education", "a@ethz.ch"]) assert.ok(!isAcademicEmail(no), no);
});

test("a university address with the student box gets one email with a link, and nothing is kept", async () => {
  const res = await handler(post({ email: "Student@Duke.edu", student: true }));
  assert.equal(res.status, 200);
  const [mail, ...rest] = mails();
  assert.equal(rest.length, 0);
  assert.deepEqual(mail.to, ["Student@Duke.edu"]);
  assert.match(mail.text, /https:\/\/purplelink\.llc\/\.netlify\/functions\/student-discount\?t=/);
  assert.equal(promoPosts().length, 0, "asking for the link makes no code");
  assert.deepEqual([...store.keys()].filter((k) => !k.startsWith("rate-limits/")), []);
  for (const k of store.keys()) assert.ok(!/duke/i.test(k), "no address in any key");
});

test("refusals: not a university address, no student box, honeypot", async () => {
  assert.deepEqual(await (await handler(post({ email: "a@gmail.com", student: true }))).json(), { error: "not_academic" });
  assert.deepEqual(await (await handler(post({ email: "a@duke.edu" }))).json(), { error: "not_student" });
  assert.deepEqual(await (await handler(post({ email: "a@duke.edu", student: "yes" }))).json(), { error: "not_student" });
  const bot = await handler(post({ email: "a@duke.edu", student: true, website: "x" }));
  assert.equal(bot.status, 200);
  assert.equal(mails().length, 0);
});

test("no email goes out while the coupon does not exist", async () => {
  couponExists = false;
  const res = await handler(post({ email: "a@duke.edu", student: true }));
  assert.equal(res.status, 503);
  assert.equal(mails().length, 0);
});

test("the limits fail closed, and the per-address limit answers as if sent", async () => {
  storeDown = true;
  assert.equal((await handler(post({ email: "a@duke.edu", student: true }))).status, 503);
  storeDown = false;
  for (let i = 0; i < PER_EMAIL_DAILY + 2; i++) assert.equal((await handler(post({ email: "b@duke.edu", student: true }))).status, 200);
  assert.equal(mails().length, PER_EMAIL_DAILY);
});

test("opening the link shows a button and makes nothing (mail scanners)", async () => {
  const res = await handler(new Request(`https://purplelink.llc/.netlify/functions/student-discount?t=${encodeURIComponent(tokenFor("a@duke.edu"))}`));
  assert.equal(res.status, 200);
  assert.match(await res.text(), /Show my code/);
  assert.equal(promoPosts().length, 0);
  const bad = await handler(new Request("https://purplelink.llc/.netlify/functions/student-discount?t=nope"));
  assert.equal(bad.status, 400);
});

test("the button shows a one-use, 7-day code on STUDENT_30; pressing again shows the same code", async () => {
  const t = tokenFor("a@duke.edu");
  const first = await codeIn(await handler(press(t)));
  assert.match(first, /^STUDENT-[A-Z2-9]{10}$/);
  const [made] = promos.values();
  assert.equal(made.max_redemptions, 1);
  assert.equal(made.coupon, "STUDENT_30");
  const days = (made.expires_at - Date.now() / 1000) / 86400;
  assert.ok(days > 6.9 && days < 7.1, `expires in ${days} days`);
  assert.equal(await codeIn(await handler(press(t))), first);
  assert.equal(promos.size, 1);
});

test("a used code is replaced by a new one, up to three a year", async () => {
  const t = tokenFor("a@duke.edu");
  const seen = new Set();
  for (let i = 0; i < MAX_CODES_PER_YEAR; i++) {
    const code = await codeIn(await handler(press(t)));
    assert.ok(code && !seen.has(code));
    seen.add(code);
    for (const p of promos.values()) { p.times_redeemed = 1; p.active = false; }
  }
  const capped = await handler(press(t));
  assert.equal(capped.status, 429);
  assert.equal(promos.size, MAX_CODES_PER_YEAR);
});

test("a press that lost its record finds the code Stripe already has instead of failing", async () => {
  const t = tokenFor("a@duke.edu");
  const first = await codeIn(await handler(press(t)));
  store.clear(); // the record write was lost
  assert.equal(await codeIn(await handler(press(t))), first);
  assert.equal(promos.size, 1);
});

test("codes are per address and not guessable from the address alone", () => {
  const k1 = recordKey("a@duke.edu", "test-secret");
  assert.equal(k1, recordKey(" A@Duke.EDU ", "test-secret"));
  assert.notEqual(codeFor(k1, 0, "test-secret"), codeFor(k1, 0, "other-secret"));
  assert.notEqual(codeFor(k1, 0, "test-secret"), codeFor(k1, 1, "test-secret"));
});

test("a token for a non-university address (old or forged payload) shows the expired page", async () => {
  const res = await handler(press(tokenFor("a@gmail.com")));
  assert.equal(res.status, 400);
  assert.equal(promoPosts().length, 0);
});

test("the paused page when the coupon is gone, and an error page when Stripe fails", async () => {
  couponExists = false;
  assert.equal((await handler(press(tokenFor("a@duke.edu")))).status, 503);
  couponExists = true;
  const orig = globalThis.fetch;
  globalThis.fetch = async (url, opts) => (String(url).includes("/promotion_codes") ? new Response("{}", { status: 500 }) : orig(url, opts));
  assert.equal((await handler(press(tokenFor("c@duke.edu")))).status, 502);
});

test("codeForAddress reports a store failure instead of making a code", async () => {
  const r = await codeForAddress({ email: "a@duke.edu", secret: "s", store: { get: async () => { throw new Error("x"); } }, stripe: async () => ({ ok: true }) });
  assert.equal(r.status, "error");
});

test("with the Suite coupon on, one press shows an app code and a Suite code; each kind reuses its own", async () => {
  suiteExists = true;
  const t = tokenFor("a@duke.edu");
  const res = await handler(press(t));
  assert.equal(res.status, 200);
  const [app, suite] = await codesIn(res);
  assert.match(app, /^STUDENT-[A-Z2-9]{10}$/);
  assert.match(suite, /^SUITE-[A-Z2-9]{10}$/);
  const byCoupon = Object.fromEntries([...promos.values()].map((p) => [p.coupon, p]));
  assert.equal(byCoupon.STUDENT_30.code, app);
  assert.equal(byCoupon.STUDENT_SUITE_50.code, suite);
  assert.equal(byCoupon.STUDENT_SUITE_50.max_redemptions, 1);
  assert.deepEqual(await codesIn(await handler(press(t))), [app, suite]);
  assert.equal(promos.size, 2);
  const record = JSON.parse(store.get(`student-discount/${recordKey("a@duke.edu", "test-secret")}`));
  assert.equal(record.codes.length, 1);
  assert.equal(record.suite.length, 1);
});

test("app codes keep the namespace they had before the Suite code existed", () => {
  const key = recordKey("a@duke.edu", "test-secret");
  const bytes = createHmac("sha256", "test-secret").update(`student-code:${key}:0`).digest();
  const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
  const old = "STUDENT-" + [...bytes.subarray(0, 10)].map((b) => ALPHABET[b % ALPHABET.length]).join("");
  assert.equal(codeFor(key, 0, "test-secret"), old);
  assert.notEqual(codeFor(key, 0, "test-secret", "suite").slice(6), old.slice(8));
});

test("the caps are per kind: three used app codes still leave the Suite code", async () => {
  suiteExists = true;
  const t = tokenFor("a@duke.edu");
  for (let i = 0; i < MAX_CODES_PER_YEAR; i++) {
    await handler(press(t));
    for (const p of promos.values()) if (p.coupon === "STUDENT_30") { p.times_redeemed = 1; p.active = false; }
  }
  const res = await handler(press(t));
  assert.equal(res.status, 200);
  const codes = await codesIn(res);
  assert.equal(codes.length, 1);
  assert.match(codes[0], /^SUITE-/);
  assert.equal([...promos.values()].filter((p) => p.coupon === "STUDENT_SUITE_50").length, 1);
});

test("the code page lists ModernPaper and the Suite at half price, and drops the old exclusions", async () => {
  const html = await mod.codePage("STUDENT-AAAAAAAAAA", 2e9, { code: "SUITE-BBBBBBBBBB", expiresAt: 2e9 }).text();
  assert.match(html, /ModernPaper<\/a>: \$34\.30 instead of \$49\.00/);
  assert.match(html, /for \$49\.99 instead of \$99\.99/);
  assert.doesNotMatch(html, /does not work on[^<]*(Suite|ModernPaper)/);
  const appOnly = await mod.codePage("STUDENT-AAAAAAAAAA", 2e9, null).text();
  assert.doesNotMatch(appOnly, /SUITE-|half off/);
});
