// Selling porchlight: checkout (closed unless PORCHLIGHT_OPEN is "true"), the webhook's record and email, the
// download doors and "find a purchase". Stripe, Resend and Blobs are stubbed; the signing seed is a throwaway.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/porchlight-store.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";

const stores = new Map();
let fault = null;
const blobsModule = {
  getStore: (o) => {
    const name = typeof o === "string" ? o : o.name;
    return {
      get: async (k) => stores.get(`${name}/${k}`) ?? null,
      set: async (k, v) => { if (fault?.(`${name}/${k}`)) throw new Error("blobs down"); stores.set(`${name}/${k}`, v); },
      setJSON: async (k, v) => { stores.set(`${name}/${k}`, JSON.stringify(v)); },
      delete: async (k) => { stores.delete(`${name}/${k}`); },
      list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
      getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
    };
  },
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const SEED = Buffer.from("porchlight test seed, not secret").toString("base64");
const SECRET = Buffer.from("porchlight test secret, thirty-two bytes+").toString("base64");
const TOKEN = "channel-token-for-tests-0123456789";
const env = {};
const baseEnv = {
  STRIPE_SECRET_KEY: "sk_test_dummy", STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend",
  RESEND_API_KEY: "re_dummy", ALERT_EMAIL_TO: "ops@example.com",
  PORCHLIGHT_LICENSE_PRIVATE_KEY: SEED, PORCHLIGHT_PURCHASE_SECRET: SECRET, PORCHLIGHT_UPDATE_TOKEN: TOKEN,
};
globalThis.Netlify = { env: { get: (k) => env[k] } };

const { default: checkout } = await import("../functions/checkout.mjs");
const { default: webhook } = await import("../functions/stripe-webhook.mjs");
const { default: download } = await import("../functions/porchlight-download.mjs");
const { default: recover } = await import("../functions/purchases-recover.mjs");
const lib = await import("../lib/porchlight-license.mjs");
const { addonSuggestions } = await import("../lib/addons.mjs");
const { friendEligible } = await import("../lib/referrals.mjs");

const EMAIL = "buyer@example.com";
const SID = "cs_live_porch_abcdefghij";
const CREATED = Date.parse("2027-01-05T10:00:00Z") / 1000;
const DAY = lib.dayOfPayment(CREATED) + 365;
const session = (over = {}) => ({ id: SID, status: "complete", payment_status: "paid", mode: "payment", amount_total: 4900,
  created: CREATED, payment_intent: "pi_porch", customer_details: { email: EMAIL }, metadata: { product: "porchlight" }, ...over });

let mails, stripeSessions, stripeBody;
beforeEach(() => {
  stores.clear(); fault = null; mails = []; stripeSessions = [session()]; stripeBody = null;
  for (const k of Object.keys(env)) delete env[k];
  Object.assign(env, baseEnv);
  console.error = console.warn = console.log = () => {};
  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url);
    if (u.startsWith("https://api.resend.com/")) { mails.push(JSON.parse(opts.body)); return new Response("{}", { status: 200 }); }
    if (u.includes("api.stripe.com/v1/checkout/sessions")) {
      if (opts.method === "POST") { stripeBody = new URLSearchParams(opts.body); return new Response(JSON.stringify({ id: "cs_test_1", url: "https://checkout.stripe.com/pay/cs_test_1" }), { status: 200 }); }
      if (u.includes("/sessions?")) return new Response(JSON.stringify({ data: stripeSessions, has_more: false }), { status: 200 });
      return new Response(JSON.stringify(stripeSessions[0]), { status: 200 });
    }
    return new Response("{}", { status: 200 });
  };
});

const buy = (body = {}) => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": "203.0.113.20" },
  body: JSON.stringify({ product: "porchlight", ...body }) }));

const hook = (s = session(), id = "evt_porch_1") => {
  const body = JSON.stringify({ id, type: "checkout.session.completed", data: { object: s } });
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return webhook(new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", {
    method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body }));
};
const get = (query, headers = {}) => download(new Request(`https://purplelink.llc/.netlify/functions/porchlight-download?${query}`, {
  headers: { "x-nf-client-connection-ip": "198.51.100.9", ...headers } }));
const buyerMails = () => mails.filter((m) => m.to[0] === EMAIL);
const alerts = () => mails.filter((m) => m.to[0] === "ops@example.com");
const keyFor = () => lib.signPorchlightKey(lib.porchlightPurchase(EMAIL), DAY);
const count = (text, part) => text.split(part).length - 1;

// ---- checkout ----

test("checkout is closed unless PORCHLIGHT_OPEN is exactly \"true\"", async () => {
  for (const value of [undefined, "", "1", "yes"]) {
    env.PORCHLIGHT_OPEN = value;
    const res = await buy();
    assert.equal(res.status, 400, String(value));
    assert.equal((await res.json()).error, "not_for_sale");
    assert.equal(stripeBody, null);
  }
});

test("open, it sells one year at $49 once, with the refund line and the trial id", async () => {
  env.PORCHLIGHT_OPEN = "true";
  const tid = "3f2a9c1e-5b7d-4a21-9c3e-0d8f6a1b2c4d";
  assert.equal((await buy({ tid, amount: 1, ref: "a1b2c3d4e5", addons: ["keyfeel"] })).status, 200);
  assert.deepEqual(addonSuggestions("porchlight"), []);
  assert.equal(friendEligible("porchlight", { amount: 4900 }), false);
  assert.ok(![...stripeBody.keys()].some((k) => k.startsWith("discounts") || k.startsWith("optional_items")));
  assert.equal(stripeBody.get("mode"), "payment");
  assert.equal(stripeBody.get("line_items[0][price_data][unit_amount]"), "4900");
  assert.equal(stripeBody.get("line_items[0][price_data][product_data][name]"), "Porchlight Security: one year for your household");
  assert.equal(stripeBody.get("line_items[0][price_data][recurring][interval]"), null);
  assert.match(stripeBody.get("success_url"), /\/porchlight\/success\/\?session_id=/);
  assert.match(stripeBody.get("cancel_url"), /\/porchlight\/buy\/\?checkout=canceled$/);
  assert.match(stripeBody.get("custom_text[submit][message]"), /within 14 days.*\$49.*don't need to give a reason/s);
  assert.equal(stripeBody.get("metadata[tid]"), tid);
});

// ---- webhook ----

test("a paid order records the year and sends one email with the key and the app link", async () => {
  assert.equal((await (await hook()).json()).status, "delivered_by_blobs");
  await hook(); // Stripe delivers the same event again
  assert.equal(buyerMails().length, 1);
  assert.equal(alerts().length, 0);
  const mail = buyerMails()[0], key = keyFor();
  assert.equal(mail.subject, "Your Porchlight Security key");
  assert.equal(count(mail.text, `\n${key}\n`), 1);
  assert.equal(count(mail.text, `porchlight://key/${key}\n`), 1);
  assert.equal(count(mail.text, key), 2, "the key on its own line, and inside the link");
  assert.ok(mail.html.includes(`href="porchlight://key/${key}"`));
  assert.match(mail.text, /\/porchlight\/success\/\?session_id=cs_live_porch_abcdefghij/);
  assert.match(mail.text, /every Mac at home\. It is paid until [A-Z][a-z]+ \d{1,2}, 2028\. It is one payment\. It does not renew by itself\./);
  assert.doesNotMatch(mail.text + mail.html, /[—]|PL-[0-9A-Z]{8}|calendar|Paper Review/);
  assert.equal(await lib.paidThroughDay(lib.porchlightPurchase(EMAIL)), DAY);
});

test("without the private key the email goes out with no key and the operator is told", async () => {
  delete env.PORCHLIGHT_LICENSE_PRIVATE_KEY;
  await hook();
  assert.equal(buyerMails().length, 1);
  assert.doesNotMatch(buyerMails()[0].text + buyerMails()[0].html, /PCH1-|porchlight:\/\//);
  assert.match(buyerMails()[0].text, /not in this email/);
  assert.equal(alerts().length, 1);
  assert.match(alerts()[0].subject, /without its key/);
});

test("when the year cannot be recorded Stripe is asked to retry, and the retry delivers", async () => {
  fault = (k) => k.startsWith("porchlight-licenses/");
  const res = await hook();
  assert.equal(res.status, 502);
  assert.equal(buyerMails().length, 0);
  assert.equal(alerts().length, 1);
  fault = null;
  await hook();
  assert.equal(buyerMails().length, 1);
  assert.ok(buyerMails()[0].text.includes(keyFor()));
});

test("an order refunded before the webhook arrives records and sends nothing", async () => {
  stores.set("refunds/pi:pi_porch", JSON.stringify({ reason: "refund" }));
  assert.equal((await (await hook()).json()).status, "refunded_before_delivery");
  assert.equal(mails.length, 0);
  assert.ok(![...stores.keys()].some((k) => k.startsWith("porchlight-licenses/")));
});

// ---- download ----

function release() {
  stores.set("porchlight-files/Working-Title-1.0.0.dmg", "x");
  stores.set("porchlight-files/Working-Title-1.2.0.dmg", "x");
  stores.set("porchlight-files/appcast.xml", '<rss><channel><item><enclosure url="https://x.invalid/a/Working-Title-1.2.0.dmg" length="9"/></item></channel></rss>');
}

test("the public download serves the newest release", async () => {
  release();
  const res = await get("download=1");
  assert.equal(res.status, 200);
  assert.match(res.headers.get("content-disposition"), /Working-Title-1\.2\.0\.dmg/);
});

test("the update door needs the token in x-app-channel", async () => {
  release();
  for (const headers of [{}, { "x-app-channel": "wrong" }]) assert.equal((await get("feed=1", headers)).status, 403);
  delete env.PORCHLIGHT_UPDATE_TOKEN;
  assert.equal((await get("feed=1", { "x-app-channel": "" })).status, 403);
  env.PORCHLIGHT_UPDATE_TOKEN = TOKEN;
  const feed = await (await get("feed=1", { "x-app-channel": TOKEN })).text();
  assert.match(feed, /url="https:\/\/purplelink\.llc\/\.netlify\/functions\/porchlight-download\?update=Working-Title-1\.2\.0\.dmg"/);
  const dmg = await get("update=Working-Title-1.0.0.dmg", { "x-app-channel": TOKEN });
  assert.equal(dmg.status, 200);
  // The app's updater picks how to unpack by this name's ending; without it every automatic update fails silently.
  assert.match(dmg.headers.get("content-disposition") || "", /filename="Working-Title-1\.0\.0\.dmg"/);
  assert.equal((await get("update=Working-Title-9.9.9.dmg", { "x-app-channel": TOKEN })).status, 404);
  assert.equal((await get("update=appcast.xml", { "x-app-channel": TOKEN })).status, 400);
  assert.equal(stores.get("porchlight-stats/downloads:Working-Title-9.9.9.dmg"), undefined);
});

test("the purchase door returns the key and the file, and adds the year only once", async () => {
  release();
  const body = await (await get(`session_id=${SID}`)).json();
  assert.equal(body.license, keyFor());
  assert.match(body.paidUntil, /, 2028$/);
  assert.equal(body.files[0].key, "Working-Title-1.2.0.dmg");
  await hook();
  assert.equal((await (await get(`session_id=${SID}`)).json()).license, keyFor());
  assert.ok(buyerMails()[0].text.includes(keyFor()));
  assert.equal((await get(`session_id=${SID}&file=Working-Title-1.0.0.dmg`)).status, 200);
  assert.equal((await get(`session_id=${SID}&file=appcast.xml`)).status, 404);
});

test("unpaid, refunded and other products' sessions get nothing and add nothing", async () => {
  release();
  for (const s of [session({ payment_status: "unpaid" }), session({ metadata: { product: "summonly" } }), session({ metadata: { product: "app-suite" } })]) {
    stripeSessions = [s];
    assert.equal((await get(`session_id=${SID}`)).status, 403);
  }
  stripeSessions = [session()];
  stores.set("refunds/pi:pi_porch", JSON.stringify({ reason: "refund" }));
  assert.equal((await get(`session_id=${SID}`)).status, 403);
  assert.ok(![...stores.keys()].some((k) => k.startsWith("porchlight-licenses/")));
});

// ---- find a purchase ----

test("find a purchase sends the current key without adding time", async () => {
  await hook();
  stripeSessions = [session(), session({ id: "cs_live_porch_second0000", payment_intent: "pi_porch2" })];
  const before = [...stores.keys()].filter((k) => k.startsWith("porchlight-licenses/"));
  mails = [];
  const res = await recover(new Request("https://purplelink.llc/.netlify/functions/purchases-recover", {
    method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": "203.0.113.30" }, body: JSON.stringify({ email: EMAIL }) }));
  assert.equal(res.status, 200);
  assert.equal(buyerMails().length, 1);
  assert.equal(count(buyerMails()[0].text, `\n${keyFor()}\n`), 1, "one key however many orders");
  assert.ok(buyerMails()[0].html.includes(`porchlight://key/${keyFor()}`));
  assert.deepEqual([...stores.keys()].filter((k) => k.startsWith("porchlight-licenses/")), before);
});

test("find a purchase without a usable signing key leaves the key out and keeps the page link", async () => {
  await hook();
  delete env.PORCHLIGHT_LICENSE_PRIVATE_KEY;
  mails = [];
  const res = await recover(new Request("https://purplelink.llc/.netlify/functions/purchases-recover", {
    method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": "203.0.113.31" }, body: JSON.stringify({ email: EMAIL }) }));
  assert.equal(res.status, 200);
  const { text, html } = buyerMails()[0];
  for (const body of [text, html]) {
    assert.ok(!body.includes("porchlight://key/") && !/\bnull\b/.test(body), body);
    assert.ok(body.includes(`/porchlight/success/?session_id=${SID}`));
  }
});

// ---- anonymous trial counts ----

test("track accepts the app's counts under the porchlight slug", async () => {
  const { default: track } = await import("../functions/track.mjs");
  const res = await track(new Request("https://purplelink.llc/.netlify/functions/track", {
    method: "POST", headers: { "Content-Type": "application/json", "User-Agent": "MacApp", "x-nf-client-connection-ip": "198.51.100.40" },
    body: JSON.stringify({ t: "app_first_launch", m: "porchlight:1.0.0", h: "app", id: "9b1f0c2e-4d3a-4f7b-8a21-5c6d7e8f9a0b", at: new Date().toISOString().replace(/\.\d+Z$/, "Z"), sv: 2 }),
  }), {});
  assert.equal(res.status, 204);
  assert.ok([...stores.keys()].some((k) => k.startsWith("analytics/ev2/porchlight/")));
});
