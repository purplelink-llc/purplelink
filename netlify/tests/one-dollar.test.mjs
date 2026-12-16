// Tests for one-dollar.mjs (The One Dollar Experiment). Blobs and Stripe are in-memory stand-ins.
// Run with: node --test netlify/tests/one-dollar.test.mjs

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { createHandler, checkoutMode, walletMode, verifyStripeSignature, verifyBmcSignature, FEE_CENTS, cleanText } from "../functions/one-dollar.mjs";

function memoryStore() {
  const data = new Map();
  return {
    data,
    getStore: () => ({
      get: async (k, o) => { const v = data.get(k); return v === undefined ? null : o?.type === "json" ? JSON.parse(v) : v; },
      set: async (k, v) => { data.set(k, String(v)); },
      setJSON: async (k, v) => { data.set(k, JSON.stringify(v)); },
      delete: async (k) => { data.delete(k); },
      list: async ({ prefix = "" } = {}) => ({ blobs: [...data.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })) }),
    }),
  };
}

const WHSEC = "whsec_test_secret";
let mem, envVars, stripeCalls, clock, handler, limited, noteLimited, checkoutLimiterCalls;
beforeEach(() => {
  mem = memoryStore();
  envVars = { ONE_DOLLAR_PROVIDER: "stripe", ONE_DOLLAR_STRIPE_SECRET_KEY: "sk_test_abc", ONE_DOLLAR_STRIPE_WEBHOOK_SECRET: WHSEC };
  stripeCalls = [];
  clock = Date.UTC(2026, 11, 15, 12);
  limited = false;
  noteLimited = false;
  checkoutLimiterCalls = 0;
  const fetchFn = async (url, opts) => { stripeCalls.push({ url, opts }); return new Response(JSON.stringify({ id: "cs_test_x", url: "https://checkout.stripe.com/c/pay/cs_test_x" }), { status: 200 }); };
  handler = createHandler({ getStore: mem.getStore, env: (k) => envVars[k], fetchFn, now: () => clock, overLimit: async () => { checkoutLimiterCalls++; return limited; }, noteOverLimit: async () => noteLimited });
});

const BASE = "https://purplelink.llc/.netlify/functions/one-dollar";
const post = (body, headers = {}) => handler(new Request(BASE, { method: "POST", headers: { "content-type": "application/json", "user-agent": "Mozilla/5.0", ...headers }, body: JSON.stringify(body) }));
const get = (q) => handler(new Request(`${BASE}?${q}`));
const VID_A = "aaaaaaaa11112222", VID_B = "bbbbbbbb33334444";

function signed(event, secret = WHSEC, t = Math.floor(clock / 1000)) {
  const raw = JSON.stringify(event);
  const sig = createHmac("sha256", secret).update(`${t}.${raw}`).digest("hex");
  return handler(new Request(BASE, { method: "POST", headers: { "stripe-signature": `t=${t},v1=${sig}` }, body: raw }));
}
const paidEvent = (id, extra = {}, livemode = false) => ({
  type: "checkout.session.completed", livemode,
  data: { object: { id, payment_status: "paid", amount_total: 100, currency: "usd", payment_intent: `pi_${id.slice(-6)}`, metadata: { experiment: "one-dollar", vid: VID_B, ...extra } } },
});

test("stripe mode: no key is off, test key is test, live key needs the switch", () => {
  const m = (e) => checkoutMode((k) => ({ ONE_DOLLAR_PROVIDER: "stripe", ...e })[k]);
  assert.equal(m({}), "off");
  assert.equal(m({ ONE_DOLLAR_STRIPE_SECRET_KEY: "sk_test_1" }), "test");
  assert.equal(m({ ONE_DOLLAR_STRIPE_SECRET_KEY: "sk_live_1" }), "off");
  assert.equal(m({ ONE_DOLLAR_STRIPE_SECRET_KEY: "sk_live_1", ONE_DOLLAR_LIVE: "on" }), "live");
});

test("bmc is the default route and opens only with a valid page URL and the switch", () => {
  const m = (e) => checkoutMode((k) => e[k]);
  assert.equal(m({}), "off");
  assert.equal(m({ ONE_DOLLAR_BMC_URL: "https://buymeacoffee.com/onedollar" }), "off");
  assert.equal(m({ ONE_DOLLAR_BMC_URL: "https://evil.example/x", ONE_DOLLAR_LIVE: "on" }), "off");
  assert.equal(m({ ONE_DOLLAR_BMC_URL: "https://buymeacoffee.com/onedollar", ONE_DOLLAR_LIVE: "on" }), "off", "no webhook secret, no button");
  assert.equal(m({ ONE_DOLLAR_BMC_URL: "https://buymeacoffee.com/onedollar", ONE_DOLLAR_LIVE: "on", ONE_DOLLAR_BMC_WEBHOOK_SECRET: "s" }), "live");
});

test("a live key without ONE_DOLLAR_LIVE never reaches Stripe", async () => {
  envVars.ONE_DOLLAR_STRIPE_SECRET_KEY = "sk_live_real";
  const r = await post({ action: "checkout", vid: VID_A });
  assert.equal(r.status, 503);
  assert.equal(stripeCalls.length, 0);
});

test("checkout creates a $1 session on the experiment's own key with the referral attached", async () => {
  const r = await post({ action: "checkout", vid: VID_B, ref: "aaaaaaaa" });
  assert.equal(r.status, 200);
  assert.equal((await r.json()).url, "https://checkout.stripe.com/c/pay/cs_test_x");
  const { opts } = stripeCalls[0];
  assert.equal(opts.headers.Authorization, "Bearer sk_test_abc");
  const form = new URLSearchParams(opts.body);
  assert.equal(form.get("line_items[0][price_data][unit_amount]"), "100");
  assert.equal(form.get("mode"), "payment");
  assert.equal(form.get("metadata[ref]"), "aaaaaaaa");
  assert.match(form.get("success_url"), /\/labs\/one-dollar\/thanks\/\?session_id=\{CHECKOUT_SESSION_ID\}$/);
  assert.ok(mem.data.has(`k/test/${VID_B}`));
  assert.equal(Number(form.get("expires_at")), Math.floor(clock / 1000) + 1800);
  await post({ action: "checkout", vid: VID_A, qa: true });
  assert.ok(!mem.data.has(`k/test/${VID_A}`), "QA checkouts are not counted");
});

test("self-referral is dropped and rate limit is honoured", async () => {
  await post({ action: "checkout", vid: VID_A, ref: "aaaaaaaa" });
  assert.equal(new URLSearchParams(stripeCalls[0].opts.body).get("metadata[ref]"), null);
  limited = true;
  assert.equal((await post({ action: "checkout", vid: VID_A })).status, 429);
});

test("visits count once per browser; bots and QA are not counted; referrals are tracked", async () => {
  await post({ action: "visit", vid: VID_A });
  await post({ action: "visit", vid: VID_A });
  await post({ action: "visit", vid: VID_B, ref: "aaaaaaaa" });
  await post({ action: "visit", vid: "cccccccc55556666", qa: true });
  await post({ action: "visit", vid: "dddddddd77778888" }, { "user-agent": "Googlebot/2.1" });
  const s = await (await get("stats")).json();
  assert.equal(s.visitors, 2);
  assert.equal(s.referredVisitors, 1);
});

test("webhook records a paid test contribution once, gives a receipt number, and counts it apart from live", async () => {
  assert.equal((await signed(paidEvent("cs_test_aaaaaaaaaaaa", { ref: "aaaaaaaa" }))).status, 200);
  assert.deepEqual(await (await signed(paidEvent("cs_test_aaaaaaaaaaaa"))).json(), { duplicate: true });
  clock += 1000;
  await signed(paidEvent("cs_test_bbbbbbbbbbbb"));
  const r = await (await get("receipt=cs_test_bbbbbbbbbbbb")).json();
  assert.equal(r.number, 2);
  assert.equal(r.mode, "test");
  const s = await (await get("stats")).json();
  assert.equal(s.test.contributors, 2);
  assert.equal(s.test.referred, 1);
  assert.equal(s.live.contributors, 0);
  assert.equal(s.live.grossCents, 0);
});

test("live contributions produce gross, fee and net figures", async () => {
  await signed(paidEvent("cs_live_aaaaaaaaaaaa", {}, true));
  const s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 1);
  assert.equal(s.live.grossCents, 100);
  assert.equal(s.live.feesCents, FEE_CENTS);
  assert.equal(s.live.netCents, 100 - FEE_CENTS);
});

test("bad signatures, stale timestamps, other products and unpaid sessions are not recorded", async () => {
  assert.equal((await signed(paidEvent("cs_test_aaaaaaaaaaaa"), "whsec_wrong")).status, 400);
  assert.equal((await signed(paidEvent("cs_test_aaaaaaaaaaaa"), WHSEC, Math.floor(clock / 1000) - 3600)).status, 400);
  const other = paidEvent("cs_test_cccccccccccc"); other.data.object.metadata.experiment = "store";
  await signed(other);
  const unpaid = paidEvent("cs_test_dddddddddddd"); unpaid.data.object.payment_status = "unpaid";
  await signed(unpaid);
  const wrongAmount = paidEvent("cs_test_eeeeeeeeeeee"); wrongAmount.data.object.amount_total = 50;
  await signed(wrongAmount);
  assert.equal([...mem.data.keys()].filter((k) => k.startsWith("paid/")).length, 0);
});

test("a full refund removes the contribution from the totals", async () => {
  await signed(paidEvent("cs_live_aaaaaaaaaaaa", { ref: "aaaaaaaa" }, true));
  await signed({ type: "charge.refunded", livemode: true, data: { object: { refunded: true, payment_intent: "pi_aaaaaa" } } });
  const s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 0);
  assert.equal(s.live.refunds, 1);
  assert.equal(s.live.grossCents, 0);
  assert.equal(s.live.feesCents, FEE_CENTS, "Stripe keeps the fee on a refund");
  assert.equal(s.live.referred, 0);
  assert.equal((await (await get("receipt=cs_live_aaaaaaaaaaaa")).json()).refunded, true);
});

test("receipt is pending (404) until the webhook lands, and rejects junk ids", async () => {
  assert.equal((await get("receipt=cs_test_zzzzzzzzzzzz")).status, 404);
  assert.equal((await get("receipt=../../etc")).status, 400);
});

test("signature helper accepts any matching v1 among several", () => {
  const raw = "{}", t = 1000;
  const good = createHmac("sha256", "k").update(`${t}.${raw}`).digest("hex");
  assert.equal(verifyStripeSignature(raw, `t=${t},v1=deadbeef,v1=${good}`, "k", t), true);
  assert.equal(verifyStripeSignature(raw, `t=${t},v1=deadbeef`, "k", t), false);
});

test("countries are shown only in groups of five or more; the rest fold into Other", async () => {
  const geo = (cc) => ({ "x-nf-geo": Buffer.from(JSON.stringify({ country: { code: cc } })).toString("base64") });
  for (let i = 0; i < 6; i++) await post({ action: "visit", vid: `a${i}`.padEnd(16, "0") }, geo("US"));
  for (let i = 0; i < 2; i++) await post({ action: "visit", vid: `b${i}`.padEnd(16, "0") }, geo("DE"));
  await post({ action: "visit", vid: "c0".padEnd(16, "0") });
  const s = await (await get("stats")).json();
  assert.deepEqual(s.countries, [{ country: "US", visitors: 6 }, { country: "Other", visitors: 3 }]);
});

test("abandonment, net per visitor and spend against the $100 budget", async () => {
  envVars.ONE_DOLLAR_STRIPE_SECRET_KEY = "sk_live_x"; envVars.ONE_DOLLAR_LIVE = "on"; envVars.ONE_DOLLAR_SPEND_CENTS = "500";
  for (const v of [VID_A, VID_B]) { await post({ action: "visit", vid: v }); await post({ action: "checkout", vid: v }); }
  await signed(paidEvent("cs_live_aaaaaaaaaaaa", {}, true));
  const s = await (await get("stats")).json();
  assert.equal(s.live.starts, 2);
  assert.equal(s.live.abandonment, 0.5);
  assert.equal(s.netPerVisitorCents, (100 - FEE_CENTS) / 2);
  assert.deepEqual(s.spend, { cents: 500, budgetCents: 10000, perVisitorCents: 250, perGiftCents: 500, remainingCents: 9500, resultCents: 100 - FEE_CENTS - 500 });
});

test("contributor numbers never change after an earlier gift is refunded", async () => {
  await signed(paidEvent("cs_test_aaaaaaaaaaaa"));
  clock += 1000;
  await signed(paidEvent("cs_test_bbbbbbbbbbbb"));
  await signed({ type: "charge.refunded", livemode: false, data: { object: { refunded: true, payment_intent: "pi_aaaaaa" } } });
  assert.equal((await (await get("receipt=cs_test_bbbbbbbbbbbb")).json()).number, 2);
  assert.equal((await (await get("stats")).json()).test.contributors, 1);
});

test("channels: conversion by utm_source, small or junk sources fold into other, gifts attributed", async () => {
  for (let i = 0; i < 5; i++) await post({ action: "visit", vid: `a${i}`.padEnd(16, "0"), utm: "Bluesky" });
  await post({ action: "visit", vid: "b0".padEnd(16, "0"), utm: "<script>" });
  await post({ action: "visit", vid: "b1".padEnd(16, "0"), utm: "rude-word" });
  await post({ action: "checkout", vid: "a0".padEnd(16, "0"), utm: "bluesky" });
  assert.equal(new URLSearchParams(stripeCalls[0].opts.body).get("metadata[utm]"), "bluesky");
  await signed(paidEvent("cs_test_aaaaaaaaaaaa", { utm: "bluesky" }));
  const s = await (await get("stats")).json();
  assert.deepEqual(s.channels, [
    { channel: "bluesky", visitors: 5, gifts: 1, conversion: 0.2 },
    { channel: "other", visitors: 2, gifts: 0, conversion: 0 },
  ]);
});

test("the paused flag in Blobs stops checkout at once and shows the page as closed", async () => {
  mem.data.set("paused", "1");
  assert.equal((await post({ action: "checkout", vid: VID_A })).status, 503);
  assert.equal(stripeCalls.length, 0);
  assert.equal((await (await get("stats")).json()).mode, "off");
});

// ---- Buy Me a Coffee route ----
const BMC_SECRET = "bmc_signing_secret";
function bmcEnv() {
  envVars = { ONE_DOLLAR_BMC_URL: "https://buymeacoffee.com/onedollar", ONE_DOLLAR_LIVE: "on", ONE_DOLLAR_BMC_WEBHOOK_SECRET: BMC_SECRET };
}
function bmcSigned(event, secret = BMC_SECRET, header = "x-signature-sha256") {
  const raw = JSON.stringify(event);
  const sig = createHmac("sha256", secret).update(raw).digest("hex");
  return handler(new Request(BASE, { method: "POST", headers: { [header]: sig, "content-type": "application/json" }, body: raw }));
}
const donation = (id, amount = 1, extra = {}, live = true) => ({
  event_id: id * 10, type: "donation.created", live_mode: live, created: 1719825600, attempt: 1,
  data: { id, object: "payment", status: "succeeded", refunded: "false", amount, coffee_count: Math.max(1, Math.round(amount)), coffee_price: 1, currency: "USD", ...extra },
});

test("bmc: Give $1 returns the BMC page, counts the checkout open, never calls Stripe", async () => {
  bmcEnv();
  const r = await post({ action: "checkout", vid: VID_A });
  assert.equal((await r.json()).url, "https://buymeacoffee.com/onedollar");
  assert.equal(stripeCalls.length, 0);
  assert.ok(mem.data.has(`k/live/${VID_A}`));
});

test("bmc: signed donation.created is recorded once at the amount paid, with BMC's fees", async () => {
  bmcEnv();
  assert.deepEqual(await (await bmcSigned(donation(501, 1))).json(), { recorded: true });
  assert.deepEqual(await (await bmcSigned(donation(501, 1))).json(), { duplicate: true });
  clock += 1000;
  await bmcSigned(donation(502, 3), BMC_SECRET, "x-bmc-signature");
  const s = await (await get("stats")).json();
  assert.equal(s.provider, "bmc");
  assert.equal(s.giftAttribution, false);
  assert.equal(s.live.contributors, 2);
  assert.equal(s.live.grossCents, 400);
  assert.equal(s.live.feesCents, Math.round(100 * 0.084 + 30) + Math.round(300 * 0.084 + 30));
});

test("bmc: bad signatures, test events, non-USD and unpaid donations", async () => {
  bmcEnv();
  assert.equal((await bmcSigned(donation(601), "wrong")).status, 400);
  await bmcSigned(donation(602, 1, { currency: "EUR" }));
  await bmcSigned(donation(603, 1, { status: "refunded", refunded: "true" }));
  await bmcSigned(donation(604, 1, {}, false));
  const s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 0);
  assert.equal(s.test.contributors, 1, "BMC's Send test event lands as a test gift");
});

test("bmc: donation.refunded takes the gift out of the totals and keeps the fee", async () => {
  bmcEnv();
  await bmcSigned(donation(701, 1));
  await bmcSigned({ ...donation(701, 1), type: "donation.refunded", data: { ...donation(701, 1).data, status: "refunded", refunded: "true" } });
  const s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 0);
  assert.equal(s.live.refunds, 1);
  assert.equal(s.live.grossCents, 0);
  assert.equal(s.live.feesCents, Math.round(100 * 0.084 + 30));
});

test("bmc signature helper", () => {
  const sig = createHmac("sha256", "k").update("{}").digest("hex");
  assert.equal(verifyBmcSignature("{}", sig, "k"), true);
  assert.equal(verifyBmcSignature("{}", sig.toUpperCase(), "k"), true);
  assert.equal(verifyBmcSignature("{}", "00", "k"), false);
});

// ---- Dormant Shop-item route (ONE_DOLLAR_BMC_EXTRA_ID) ----
const extraEvent = (id, extras, type = "extra_purchase.created", extra = {}, live = true) => ({
  event_id: id * 10, type, live_mode: live, created: 1719825600, attempt: 1,
  data: { id, status: "succeeded", refunded: "false", amount: 1, currency: "USD", total_amount_charged: 1, support_type: "Extra", extras, ...extra },
});
const item = (id = 777, amount = 1, quantity = 1, currency = "USD") => ({ id, title: "One dollar", amount, quantity, currency });

test("shop item: with the id unset, extra_purchase events are acknowledged and ignored; donations count as before", async () => {
  bmcEnv();
  const r = await bmcSigned(extraEvent(801, [item()]));
  assert.equal(r.status, 200);
  assert.deepEqual(await r.json(), { ignored: "shop item route off" });
  await bmcSigned(donation(802, 1));
  const s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 1);
  assert.equal(s.giftsIsolated, false);
  assert.equal(s.otherTips, 0);
});

test("shop item: a matching item counts once per order at amount times quantity; other items and bad data are ignored", async () => {
  bmcEnv();
  envVars.ONE_DOLLAR_BMC_EXTRA_ID = "777";
  assert.deepEqual(await (await bmcSigned(extraEvent(811, [item("777", 1, 1)]))).json(), { recorded: true });
  assert.deepEqual(await (await bmcSigned(extraEvent(811, [item(777)]))).json(), { duplicate: true });
  clock += 1000;
  assert.deepEqual(await (await bmcSigned(extraEvent(812, [item(777, 1, 3)]))).json(), { recorded: true });
  assert.deepEqual(await (await bmcSigned(extraEvent(813, [item(999)]))).json(), { ignored: "other item" });
  assert.deepEqual(await (await bmcSigned(extraEvent(814, [item(777, 1, 1, "EUR")]))).json(), { ignored: "not usd" });
  assert.deepEqual(await (await bmcSigned(extraEvent(815, [item(777)], "extra_purchase.created", { status: "pending" }))).json(), { ignored: "not paid" });
  assert.deepEqual(await (await bmcSigned(extraEvent(816, [item(777, 1, 0)]))).json(), { ignored: "bad amount" });
  assert.deepEqual(await (await bmcSigned(extraEvent(817, [item(777, 5000, 1)]))).json(), { ignored: "bad amount" });
  assert.equal((await bmcSigned(extraEvent(818, [item(777)]), "wrong")).status, 400);
  const s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 2);
  assert.equal(s.live.grossCents, 400);
  assert.equal(s.live.feesCents, Math.round(100 * 0.084 + 30) + Math.round(300 * 0.084 + 30));
  assert.equal(s.giftsIsolated, true);
  assert.ok([...mem.data.keys()].some((k) => k.includes(".bmcx_811.c100")));
});

test("shop item: test events land as test gifts and extra_purchase.refunded writes the refund marker", async () => {
  bmcEnv();
  envVars.ONE_DOLLAR_BMC_EXTRA_ID = "777";
  await bmcSigned(extraEvent(821, [item()], "extra_purchase.created", {}, false));
  await bmcSigned(extraEvent(822, [item()]));
  assert.deepEqual(await (await bmcSigned(extraEvent(822, [item()], "extra_purchase.refunded", { refunded: "true" }))).json(), { refunded: true });
  assert.deepEqual(await (await bmcSigned(extraEvent(822, [item()], "extra_purchase.refunded", { refunded: "true" }))).json(), { duplicate: true });
  assert.deepEqual(await (await bmcSigned(extraEvent(823, [item()], "extra_purchase.refunded"))).json(), { ignored: "unknown payment" });
  assert.deepEqual(await (await bmcSigned(extraEvent(824, [item()], "extra_purchase.updated"))).json(), { ignored: "extra_purchase.updated" });
  assert.ok(mem.data.has("refund/live/bmcx_822.c100"));
  const s = await (await get("stats")).json();
  assert.equal(s.test.contributors, 1);
  assert.equal(s.live.contributors, 0);
  assert.equal(s.live.refunds, 1);
  assert.equal(s.live.feesCents, Math.round(100 * 0.084 + 30));
});

test("shop item: while the id is set, donations are tips, not gifts, and are reported as otherTips", async () => {
  bmcEnv();
  envVars.ONE_DOLLAR_BMC_EXTRA_ID = "777";
  assert.deepEqual(await (await bmcSigned(donation(831, 5))).json(), { tip: true });
  assert.deepEqual(await (await bmcSigned(donation(831, 5))).json(), { duplicate: true });
  await bmcSigned(donation(832, 3));
  await bmcSigned(donation(833, 1, {}, false));
  let s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 0);
  assert.equal(s.live.grossCents, 0);
  assert.equal(s.test.contributors, 0);
  assert.equal(s.otherTips, 2);
  assert.ok(mem.data.has("tip/live/bmc_831"));
  await bmcSigned({ ...donation(832, 3), type: "donation.refunded" });
  clock += 60_000;
  s = await (await get("stats")).json();
  assert.equal(s.otherTips, 1);
  assert.equal(s.live.refunds, 0);
});

test("shop item: a gift counted before the route was switched on keeps its normal refund path", async () => {
  bmcEnv();
  assert.deepEqual(await (await bmcSigned(donation(851, 1))).json(), { recorded: true });
  envVars.ONE_DOLLAR_BMC_EXTRA_ID = "777";
  assert.deepEqual(await (await bmcSigned({ ...donation(851, 1), type: "donation.refunded" })).json(), { refunded: true });
  clock += 60_000;
  const s = await (await get("stats")).json();
  assert.equal(s.live.refunds, 1);
  assert.equal(s.otherTips, 0);
});

test("shop item: the id is ignored on the stripe provider and when not digits", async () => {
  bmcEnv();
  envVars.ONE_DOLLAR_BMC_EXTRA_ID = "abc";
  assert.deepEqual(await (await bmcSigned(extraEvent(841, [item()]))).json(), { ignored: "shop item route off" });
  assert.equal((await (await get("stats")).json()).giftsIsolated, false);
  envVars.ONE_DOLLAR_BMC_EXTRA_ID = "777";
  envVars.ONE_DOLLAR_PROVIDER = "stripe";
  assert.equal((await (await get("stats")).json()).giftsIsolated, false);
});

// ---- Wallet button (Apple Pay / Google Pay beside BMC) ----

const BMC_LIVE = { ONE_DOLLAR_BMC_URL: "https://buymeacoffee.com/bampel", ONE_DOLLAR_LIVE: "on", ONE_DOLLAR_BMC_WEBHOOK_SECRET: "bmcsec" };
const WALLET_TEST = { ONE_DOLLAR_WALLET: "on", ONE_DOLLAR_STRIPE_SECRET_KEY: "sk_test_abc", ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY: "pk_test_abcdefghijkl", ONE_DOLLAR_STRIPE_WEBHOOK_SECRET: WHSEC };
const intentEvent = (id, extra = {}, livemode = false, obj = {}) => ({
  type: "payment_intent.succeeded", livemode,
  data: { object: { id, status: "succeeded", amount_received: 100, currency: "usd", metadata: { experiment: "one-dollar", flow: "wallet", vid: VID_B, ...extra }, ...obj } },
});

test("wallet: needs its switch, a matching key pair and the webhook secret; live needs ONE_DOLLAR_LIVE", () => {
  const m = (e) => walletMode((k) => e[k]);
  assert.equal(m({}), "off");
  assert.equal(m({ ...WALLET_TEST, ONE_DOLLAR_WALLET: "" }), "off");
  assert.equal(m(WALLET_TEST), "test");
  assert.equal(m({ ...WALLET_TEST, ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY: "" }), "off");
  assert.equal(m({ ...WALLET_TEST, ONE_DOLLAR_STRIPE_WEBHOOK_SECRET: "" }), "off");
  assert.equal(m({ ...WALLET_TEST, ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY: "pk_live_abcdefghijkl" }), "off", "mixed pair");
  const live = { ...WALLET_TEST, ONE_DOLLAR_STRIPE_SECRET_KEY: "sk_live_x", ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY: "pk_live_abcdefghijkl" };
  assert.equal(m(live), "off");
  assert.equal(m({ ...live, ONE_DOLLAR_LIVE: "on" }), "live");
});

test("wallet off: stats carry no wallet field and the intent action is refused without calling Stripe", async () => {
  envVars = { ...BMC_LIVE };
  const s = await (await get("stats")).json();
  assert.equal("wallet" in s, false);
  assert.equal(s.mode, "live");
  const r = await post({ action: "intent", vid: VID_A });
  assert.equal(r.status, 503);
  assert.equal(stripeCalls.length, 0);
});

test("wallet on beside BMC: stats expose mode and publishable key, BMC stays the provider", async () => {
  envVars = { ...BMC_LIVE, ...WALLET_TEST };
  const s = await (await get("stats")).json();
  assert.deepEqual(s.wallet, { mode: "test", key: "pk_test_abcdefghijkl" });
  assert.equal(s.provider, "bmc");
  assert.equal(s.mode, "live");
  await mem.getStore().set("paused", "1");
  await mem.getStore().delete("stats-cache");
  assert.equal("wallet" in (await (await get("stats")).json()), false, "paused hides the wallet");
});

test("wallet intent: fixed $1, wallet flow marker, referral attached, idempotent per browser and minute", async () => {
  envVars = { ...BMC_LIVE, ...WALLET_TEST };
  const fetchFn = async (url, opts) => { stripeCalls.push({ url, opts }); return new Response(JSON.stringify({ id: "pi_test_123", client_secret: "pi_test_123_secret_x" }), { status: 200 }); };
  handler = createHandler({ getStore: mem.getStore, env: (k) => envVars[k], fetchFn, now: () => clock, overLimit: async () => limited });
  const r = await post({ action: "intent", vid: VID_B, ref: "aaaaaaaa", utm: "reddit", amount: 9999 });
  assert.equal(r.status, 200);
  assert.equal((await r.json()).clientSecret, "pi_test_123_secret_x");
  const { url, opts } = stripeCalls[0];
  assert.equal(url, "https://api.stripe.com/v1/payment_intents");
  const form = new URLSearchParams(opts.body);
  assert.equal(form.get("amount"), "100", "page cannot set the amount");
  assert.equal(form.get("currency"), "usd");
  assert.equal(form.get("metadata[flow]"), "wallet");
  assert.equal(form.get("metadata[ref]"), "aaaaaaaa");
  assert.equal(form.get("metadata[utm]"), "reddit");
  assert.match(opts.headers["Idempotency-Key"], /^od-w-bbbbbbbb33334444-\d+$/);
  assert.ok(mem.data.has(`k/test/${VID_B}`));
  limited = true;
  assert.equal((await post({ action: "intent", vid: VID_A })).status, 429);
});

test("wallet webhook: payment_intent.succeeded records once, gives a receipt, and refunds through charge.refunded", async () => {
  envVars = { ...BMC_LIVE, ...WALLET_TEST };
  const id = "pi_3WalletGift0001";
  assert.equal((await (await signed(intentEvent(id, {}, true))).json()).recorded, true);
  assert.equal((await (await signed(intentEvent(id, {}, true))).json()).duplicate, true);
  const rc = await (await get(`receipt=${id}`)).json();
  assert.equal(rc.number, 1);
  assert.equal(rc.mode, "live");
  let s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 1);
  assert.equal(s.live.feesCents, 33, "Stripe direct fee, not BMC's");
  const refund = { type: "charge.refunded", livemode: true, data: { object: { refunded: true, payment_intent: id } } };
  assert.equal((await (await signed(refund)).json()).refunded, true);
  s = await (await get("stats")).json();
  assert.equal(s.live.contributors, 0);
  assert.equal(s.live.refunds, 1);
});

test("wallet webhook ignores Checkout-route intents, other products, wrong amounts and unpaid intents", async () => {
  envVars = { ...BMC_LIVE, ...WALLET_TEST };
  const j = async (e) => (await signed(e)).json();
  assert.equal((await j(intentEvent("pi_3CheckoutRoute01", { flow: undefined }))).ignored, "not a wallet gift");
  assert.equal((await j(intentEvent("pi_3OtherProduct001", { experiment: "store" }))).ignored, "not a wallet gift");
  assert.equal((await j(intentEvent("pi_3WrongAmount0001", {}, false, { amount_received: 500 }))).ignored, "not paid");
  assert.equal((await j(intentEvent("pi_3NotDoneYet00001", {}, false, { status: "processing" }))).ignored, "not paid");
  assert.equal([...mem.data.keys()].some((k) => k.startsWith("paid/")), false);
});

// ---- Giver notes -----------------------------------------------------------------------------------------------
const noteOf = (id, fields, extra = {}) => post({ action: "note", session_id: id, fields, ...extra });
const GIFT = "cs_test_bbbbbbbbbbbb", LIVE_GIFT = "cs_live_aaaaaaaaaaaa";

test("note: refused without a recorded gift, junk ids and refunded gifts", async () => {
  assert.equal((await noteOf(GIFT, { why: "hi" })).status, 404);
  assert.equal((await noteOf("../../etc", { why: "hi" })).status, 400);
  assert.equal([...mem.data.keys()].filter((k) => k.startsWith("note/")).length, 0);
  await signed(paidEvent(LIVE_GIFT, {}, true));
  await signed({ type: "charge.refunded", livemode: true, data: { object: { refunded: true, payment_intent: "pi_aaaaaa" } } });
  assert.equal((await noteOf(LIVE_GIFT, { why: "hi" })).status, 404);
});

test("note: accepted for a recorded gift, stored with a timestamp, replaced by a later submit, nothing to save is refused", async () => {
  await signed(paidEvent(GIFT));
  const r = await noteOf(GIFT, { name: "Sam", place: "Lyon", why: "Curious.", heard: "reddit", consent: false });
  assert.equal(r.status, 200);
  assert.deepEqual(await r.json(), { saved: true, replaced: false, public: false });
  const rec = JSON.parse(mem.data.get(`note/test/${GIFT}`));
  assert.equal(rec.t, clock);
  assert.equal(rec.name, "Sam");
  assert.equal(mem.data.has(`heard/test/reddit/${GIFT}`), true);
  const r2 = await noteOf(GIFT, { name: "Sam", why: "Changed my mind.", heard: "friend", consent: true });
  assert.equal((await r2.json()).replaced, true);
  assert.equal(mem.data.has(`heard/test/reddit/${GIFT}`), false, "old channel key is removed");
  assert.equal(mem.data.has(`heard/test/friend/${GIFT}`), true);
  assert.equal([...mem.data.keys()].filter((k) => k.startsWith(`note/`)).length, 1, "one note per gift");
  assert.equal((await noteOf(GIFT, { name: "  ", why: "", heard: "nonsense" })).status, 400);
});

test("note: every field is cleaned and capped, unknown channels are dropped, rate limit is honoured", async () => {
  await signed(paidEvent(GIFT));
  const long = "x".repeat(500);
  await noteOf(GIFT, { name: `A\u0000B\u202eC${long}`, place: long, why: `line1\nline2\u0007${long}`, heard: "other", other: long, consent: true });
  const rec = JSON.parse(mem.data.get(`note/test/${GIFT}`));
  assert.ok(Array.from(rec.name).length <= 40 && !/[\u0000\u202e]/.test(rec.name) && rec.name.startsWith("A B C"));
  assert.equal(Array.from(rec.place).length, 60);
  assert.equal(Array.from(rec.why).length, 280);
  assert.ok(rec.why.startsWith("line1 line2 "));
  assert.equal(Array.from(rec.other).length, 80);
  assert.equal(cleanText(12, 5), "");
  assert.equal(cleanText("😀".repeat(10), 3), "😀😀😀");
  noteLimited = true;
  assert.equal((await noteOf(GIFT, { why: "again" })).status, 429);
});

test("note: stats list only consented notes (newest first), count channels without text, and hide refunded gifts", async () => {
  envVars.ONE_DOLLAR_STRIPE_SECRET_KEY = "sk_live_real"; envVars.ONE_DOLLAR_LIVE = "on";
  const ids = ["cs_live_aaaaaaaaaaaa", "cs_live_bbbbbbbbbbbb", "cs_live_cccccccccccc", "cs_live_dddddddddddd"];
  for (const id of ids) { clock += 1000; await signed(paidEvent(id, {}, true)); }
  clock += 1000; await noteOf(ids[0], { name: "Ann", place: "Oslo", why: "First one.", heard: "tiktok", consent: true });
  clock += 1000; await noteOf(ids[1], { name: "Private", place: "Hidden", why: "Do not show.", heard: "tiktok", consent: false });
  clock += 1000; await noteOf(ids[2], { name: "Cy", place: "Perth", why: "<img src=x onerror=alert(1)>", heard: "other", other: "a podcast", consent: true });
  clock += 1000; await noteOf(ids[3], { name: "Dee", why: "Refunded soon.", consent: true });
  clock += 1000; await signed({ type: "charge.refunded", livemode: true, data: { object: { refunded: true, payment_intent: `pi_${ids[3].slice(-6)}` } } });
  const s = await (await get("stats")).json();
  assert.deepEqual(s.notes.map((n) => n.name), ["Cy", "Ann"]);
  assert.equal(s.notes[0].why, "<img src=x onerror=alert(1)>", "stored as plain text; the page uses textContent");
  assert.deepEqual(Object.keys(s.notes[0]).sort(), ["name", "place", "why"]);
  assert.deepEqual(s.heardFrom, [{ channel: "tiktok", count: 2 }, { channel: "other", count: 1 }]);
  const text = JSON.stringify(s);
  assert.ok(!text.includes("Do not show") && !text.includes("Private") && !text.includes("a podcast"));
});

test("note: stats keep at most 20 public notes", async () => {
  for (let i = 0; i < 23; i++) {
    const id = `cs_test_n${String(i).padStart(11, "0")}`;
    clock += 1000; await signed(paidEvent(id));
    clock += 1000; await noteOf(id, { name: `N${i}`, why: `why ${i}`, consent: true });
  }
  const s = await (await get("stats")).json();
  assert.equal(s.notes.length, 20);
  assert.equal(s.notes[0].name, "N22");
});

test("note: no IP address or other request detail is stored anywhere", async () => {
  await signed(paidEvent(GIFT));
  await post({ action: "note", session_id: GIFT, fields: { why: "ok", consent: true } }, { "x-nf-client-connection-ip": "203.0.113.77", "x-forwarded-for": "203.0.113.77", "user-agent": "UniqueAgent/9.9" });
  for (const [k, v] of mem.data) assert.ok(!/203\.0\.113\.77|UniqueAgent/.test(k + v), `leaked in ${k}`);
});

test("note: has its own limiter; checkout's is never called by a note, and a checkout block does not stop a note", async () => {
  await signed(paidEvent(GIFT));
  limited = true;
  assert.equal((await noteOf(GIFT, { why: "still fine" })).status, 200);
  assert.equal(checkoutLimiterCalls, 0);
  noteLimited = true;
  limited = false;
  assert.equal((await noteOf(GIFT, { why: "blocked" })).status, 429);
  assert.equal((await post({ action: "checkout", vid: VID_A })).status, 200, "checkout is not blocked by the note limiter");
});
