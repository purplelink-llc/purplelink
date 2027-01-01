// A Legroom buyer upgrades to the Mac Suite for its price less what the order paid (netlify/lib/suite-upgrade.mjs).
// Run with: node --experimental-test-module-mocks --test netlify/tests/suite-upgrade-session.test.mjs
import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const store = new Map();
const blobs = { getStore: (n) => ({ get: async (k) => store.get(`${n}/${k}`) ?? null, set: async (k, v) => { store.set(`${n}/${k}`, v); } }) };
try { mock.module("@netlify/blobs", { exports: blobs }); } catch { mock.module("@netlify/blobs", { namedExports: blobs }); }
const env = { STRIPE_SECRET_KEY: "sk_test_dummy" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const up = await import("../lib/suite-upgrade.mjs");
const { default: checkout } = await import("../functions/checkout.mjs");
const { default: offer } = await import("../functions/suite-upgrade-offer.mjs");

const ID = "cs_live_legroomorder0123456789";
const order = (o = {}) => ({
  id: ID, mode: "payment", status: "complete", payment_status: "paid", currency: "usd", amount_total: 999,
  total_details: { amount_tax: 0 }, metadata: { product: "legroom" }, line_items: { data: [{ price: null, quantity: 1 }] },
  payment_intent: { id: "pi_legroom1", latest_charge: { id: "ch_1", amount: 999, amount_refunded: 0, disputed: false } }, ...o,
});
const charge = (o) => ({ id: "pi_legroom1", latest_charge: { amount_refunded: 0, disputed: false, ...o } });

let posts, current, lookupStatus;
beforeEach(() => {
  store.clear(); posts = []; current = order(); lookupStatus = 200;
  globalThis.fetch = async (url, opts = {}) => {
    const u = String(url);
    if (u.startsWith("https://api.stripe.com/v1/checkout/sessions/")) return new Response(JSON.stringify(current), { status: lookupStatus });
    if (u.startsWith("https://api.stripe.com/v1/checkout/sessions") && opts.method === "POST") {
      posts.push(new URLSearchParams(opts.body));
      return new Response(JSON.stringify({ id: "cs_test_up", url: "https://checkout.stripe.com/pay/cs_test_up" }), { status: 200 });
    }
    return new Response(JSON.stringify({ data: [] }), { status: 200 });
  };
});
let ip = 0;
const post = (body) => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": `203.0.113.${++ip}` }, body: JSON.stringify(body) }));
const buy = (more = {}) => post({ product: "app-suite", upgrade_session: ID, ...more });
const ask = async (id = ID) => offer(new Request(`https://purplelink.llc/.netlify/functions/suite-upgrade-offer?session_id=${id}`));

test("a $9.99 order is offered, and charged, $90.00; the session stays app-suite and nothing stacks", async () => {
  assert.deepEqual(await (await ask()).json(), { offer: { app: "Legroom", paid: "$9.99", suite: "$99.99", price: "$90.00" } });
  const res = await buy({ referral_code: "0123456789" });
  assert.equal(res.status, 200);
  const p = posts[0];
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "9000");
  assert.equal(p.get("metadata[product]"), "app-suite");
  assert.equal(p.get("metadata[upgrade_from]"), "legroom");
  assert.equal(p.get("metadata[upgrade_key_hash]"), up.sessionHash(ID));
  assert.match(p.get("line_items[0][price_data][product_data][name]"), /upgrade for Legroom owners/);
  assert.equal(p.get("allow_promotion_codes"), null);
  assert.equal(p.get("discounts[0][coupon]"), null);
  assert.ok(!p.toString().includes(ID), "the order's session id is not sent on");
});

test("the credit is what was really paid: discount, tax and partial refund; never above the app's price", () => {
  const cents = (o) => up.sessionCredit(order(o))?.cents;
  assert.equal(cents({ amount_total: 699 }), 9300);
  assert.equal(cents({ amount_total: 1079, total_details: { amount_tax: 80 } }), 9000);
  assert.equal(cents({ payment_intent: charge({ amount_refunded: 300 }) }), 9300);
  assert.equal(cents({ amount_total: 5000 }), 9000);
});

const bad = {
  "free": { amount_total: 0, payment_status: "no_payment_required", payment_intent: null },
  "unpaid": { payment_status: "unpaid" },
  "fully refunded": { payment_intent: charge({ amount_refunded: 999 }) },
  "disputed": { payment_intent: charge({ disputed: true }) },
  "another app": { metadata: { product: "keyfeel" } },
  "already the Suite": { metadata: { product: "app-suite" }, amount_total: 9999 },
  "another currency": { currency: "eur" },
  "a second app added": { line_items: { data: [{ price: { lookup_key: "x", metadata: { addon_slug: "keyfeel" } } }] } },
};
for (const [name, o] of Object.entries(bad)) {
  test(`no upgrade: ${name}`, async () => {
    current = order(o);
    assert.deepEqual(await (await ask()).json(), { offer: null });
    const res = await buy();
    assert.equal(res.status, 400);
    assert.equal((await res.json()).error, "upgrade_order_not_valid");
    assert.equal(posts.length, 0, "never a silent full-price session");
  });
}

test("malformed ids, a recorded refund, and a code alongside are refused", async () => {
  assert.equal((await ask("cs_live_x")).status, 400);
  for (const v of ["cs_live_../../charges", 42, { a: 1 }]) assert.equal((await post({ product: "app-suite", upgrade_session: v })).status, 400);
  assert.equal((await (await buy({ code: "PL-ABCDEFGH" })).json()).error, "upgrade_no_code");
  store.set("refunds/pi:pi_legroom1", JSON.stringify({ reason: "refund" }));
  assert.equal((await buy()).status, 400);
  assert.equal(posts.length, 0);
});

test("one order upgrades once: an open checkout is resumed, a paid one is used up", async () => {
  await buy();
  const again = await buy();
  assert.equal((await again.json()).url, "https://checkout.stripe.com/pay/cs_test_up");
  assert.equal(posts.length, 1);
  assert.ok((await (await ask()).json()).offer, "still offered while unpaid");
  await up.markUpgradeUsed(blobs.getStore("suite-upgrades"), { id: "cs_test_up", payment_status: "paid", metadata: { upgrade_key_hash: up.sessionHash(ID) } });
  assert.deepEqual(await (await ask()).json(), { offer: null });
  const used = await (await buy()).json();
  assert.equal(used.error, "upgrade_used");
  assert.match(used.detail, /Legroom order/);
});

test("Stripe down: ask to retry, never a wrong answer or a full-price session", async () => {
  lookupStatus = 500;
  assert.equal((await ask()).status, 502);
  const res = await buy();
  assert.equal(res.status, 503);
  assert.match((await res.json()).detail, /your order/);
  assert.equal(posts.length, 0);
});

test("upgrade_session means nothing outside the Suite, and the page carries the slot and script", async () => {
  assert.equal((await post({ product: "keyfeel", upgrade_session: ID })).status, 200);
  assert.equal(posts[0].get("metadata[upgrade_key_hash]"), null);
  for (const slug of Object.keys(up.SESSION_UPGRADES)) {
    const html = readFileSync(new URL(`../../site/${slug}/success/index.html`, import.meta.url), "utf8");
    assert.ok(html.includes("data-suite-upgrade") && html.includes("/suite-upgrade-offer.js"));
  }
});
