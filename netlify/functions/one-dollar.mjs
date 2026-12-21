/**
 * Netlify Function: The One Dollar Experiment (/labs/one-dollar/).
 *
 * Strangers are asked for $1 and get nothing back. Every visit, payment and fee is counted in public.
 * Two payment routes, picked by ONE_DOLLAR_PROVIDER. Neither touches the store's Stripe account or env vars.
 *
 * "bmc" (default): Give $1 opens a Buy Me a Coffee page, and BMC's signed webhook reports each gift.
 *   ONE_DOLLAR_BMC_URL                the page, e.g. https://buymeacoffee.com/<handle>. Use a page that serves only this
 *                                     experiment: the webhook reports every coffee the page receives.
 *   ONE_DOLLAR_BMC_WEBHOOK_SECRET     the webhook's signing secret (events donation.created, donation.refunded)
 *   ONE_DOLLAR_LIVE                   "on" opens the button, once the URL and webhook secret are also set. BMC has no test checkout, so without it the page is closed;
 *                                     BMC's "Send test event" (live_mode false) still lands as a test gift.
 *   ONE_DOLLAR_BMC_EXTRA_ID           DORMANT, unset in production. Numeric id of a dedicated $1 Shop item. When set, only
 *                                     extra_purchase.created/refunded for that item count as gifts (one per order, id bmcx_<order>),
 *                                     and donation.* events are kept apart as tips (tip/<mode>/<id>, reported as otherTips).
 *                                     Unset: extra_purchase events are acknowledged and ignored; donations count as today.
 *
 * "stripe": our own $1 Stripe Checkout on a separate Stripe account.
 *   ONE_DOLLAR_STRIPE_SECRET_KEY      sk_test_… (or sk_live_… once real payments are open)
 *   ONE_DOLLAR_STRIPE_WEBHOOK_SECRET  whsec_… of the endpoint https://purplelink.llc/.netlify/functions/one-dollar
 *   ONE_DOLLAR_LIVE                   "on" allows a live key. Without it a live key is refused, so pasting the wrong
 *                                     key can never start taking real money.
 * Wallet button (Apple Pay / Google Pay on our own page, beside BMC). DORMANT until all of these are set; with
 * ONE_DOLLAR_WALLET unset every response is exactly as before. It reuses the Stripe keys above on the separate account.
 *   ONE_DOLLAR_WALLET                 "on" shows the wallet button. A test key shows it only to ?qa=1 browsers.
 *   ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY pk_test_… / pk_live_… of the same account (public; it is served in ?stats)
 *   Webhook events: payment_intent.succeeded and charge.refunded. Gifts are keyed by the payment intent (pi_…).
 *   Stripe must also have purplelink.llc registered as a payment method domain (Apple Pay needs it).
 * Emergency stop that needs no deploy (env changes only apply at the next build):
 *   netlify blobs:set one-dollar paused 1      checkout refuses at once; the page shows "closed"
 *   netlify blobs:delete one-dollar paused     opens it again
 *
 *   ONE_DOLLAR_SPEND_CENTS            what the owner has spent on distribution so far (whole cents), shown against the
 *                                     $100 test budget as cost per visitor and per gift. Unset means $0.
 *
 * Routes (all on /.netlify/functions/one-dollar):
 *   GET  ?stats              public dashboard numbers (cached 30 s)
 *   GET  ?receipt=<session>  contributor number for the thanks page (404 until the webhook lands)
 *   POST {action:"visit"}    count a unique visitor (random browser id, no IP or email stored)
 *   POST {action:"checkout"} create a $1 Stripe Checkout Session, answer {url}
 *   POST {action:"intent"}   wallet button: create a $1 PaymentIntent, answer {clientSecret}
 *   POST {action:"note"}     optional note from a giver (thanks page): see "Giver notes" below
 *   POST (Stripe-Signature)  Stripe webhook: checkout.session.completed / async_payment_succeeded /
 *                            payment_intent.succeeded (wallet only) / charge.refunded
 *
 * Storage (Blobs store "one-dollar"); counts come from key listings, so concurrent writes never lose a count:
 *   v/<vid>                       unique visitor          r/<vid>             visitor who came through a referral link
 *   g/<CC>/<vid>                  visitor's country (ISO code from Netlify geo; shown only in groups of 5 or more)
 *   k/<mode>/<vid>                visitor who opened checkout in that mode (abandonment = 1 - paid / opened)
 *   paid/<mode>/<ms13>.<session>  one paid contribution   rp/<mode>/<session> paid contribution that came by referral
 *   note/<mode>/<gift>            optional giver note {t, name, place, why, heard, other, consent, pn}. One per gift: a later
 *                                 submit replaces the earlier one (so a giver can fix it). Never holds an IP or an email.
 *   heard/<mode>/<channel>/<gift> "where did you see this" answer, one key per note (counts only; free text is never public)
 *   pn/<mode>/<ms13>.<gift>       a note whose giver ticked "you may show this"; the newest 20 are listed in ?stats
 *   s/<session>                   session record (idempotency, receipt)   pi/<payment_intent>  -> session id
 *   refund/<mode>/<session>       refunded contribution. Its paid/ key stays, so contributor numbers never change and
 *                                 Stripe's kept fee is still counted.
 *   u/<source>/<vid>              visitor's utm_source     pu/<mode>/<source>/<session>  gift from that source
 */

import { createHmac, timingSafeEqual } from "node:crypto";
import { getStore as blobsGetStore } from "@netlify/blobs";
import { readBodyText } from "../lib/body.mjs";
import { clientIp, overDailyLimit } from "../lib/ratelimit.mjs";

export const STORE = "one-dollar";
export const ORIGIN = "https://purplelink.llc";
export const PAGE = "/labs/one-dollar/";
export const AMOUNT_CENTS = 100;
// Stripe's standard US card price: 2.9% + 30 cents. International cards cost more, so the dashboard calls it an estimate.
export const FEE_CENTS = Math.round(AMOUNT_CENTS * 0.029 + 30);
export const GOAL_DOLLARS = 1_000_000;
const STATS_TTL_MS = 30_000;
const SIG_TOLERANCE_S = 300;
const CHECKOUTS_PER_IP_PER_DAY = 5;
const NOTES_PER_IP_PER_DAY = 10;
export const BUDGET_CENTS = 10_000;
// A country with fewer visitors than this is folded into "Other", so the breakdown cannot single anyone out.
export const MIN_GROUP = 5;

const VID = /^[a-f0-9]{16,32}$/;
const REF = /^[a-f0-9]{8}$/;
const UTM = /^[a-z0-9][a-z0-9_-]{0,31}$/;
const SESSION = /^cs_(test|live)_[A-Za-z0-9]{10,200}$/;
const INTENT = /^pi_[A-Za-z0-9]{10,200}$/;
const PUBLISHABLE = /^pk_(test|live)_[A-Za-z0-9]{10,200}$/;
const BMC_URL = /^https:\/\/(www\.)?buymeacoffee\.com\/[A-Za-z0-9_-]{1,64}\/?$/;
const MAX_GIFT_CENTS = 100_000;
// Giver notes. Every field is optional and capped by code points.
export const HEARD_CHANNELS = ["tiktok", "youtube", "instagram", "facebook", "linkedin", "bluesky", "threads", "mastodon", "reddit", "friend", "news", "search", "other"];
export const NOTE_CAPS = { name: 40, place: 60, why: 280, other: 80 };
const NOTES_PUBLIC_MAX = 20;
/** Plain text from untrusted input: control, line-separator and bidi-override characters become spaces, runs of
 * whitespace collapse, and the result is cut to `max` code points. */
export function cleanText(v, max) {
  if (typeof v !== "string") return "";
  const t = v.replace(/[\p{Cc}\u2028\u2029\u202a-\u202e\u2066-\u2069\u200b-\u200f\ufeff]/gu, " ").replace(/\s+/g, " ").trim();
  return Array.from(t).slice(0, max).join("").trim();
}
const BOT_UA = /bot|crawl|spider|slurp|headless|lighthouse|preview|curl|wget|python|node-fetch|go-http/i;

const json = (body, status = 200, extra = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store", ...extra } });

export const refOf = (vid) => vid.slice(0, 8);
export const utmOf = (v) => { const s = String(v || "").trim().toLowerCase(); return UTM.test(s) ? s : ""; };

/** Two-letter country code from Netlify's geo data (context in Functions v2, x-nf-geo header otherwise), or "". */
export function countryOf(request, context) {
  let code = context?.geo?.country?.code;
  if (code == null) {
    try { const h = request.headers.get("x-nf-geo"); if (h) code = JSON.parse(Buffer.from(h, "base64").toString("utf8"))?.country?.code; } catch { /* absent */ }
  }
  code = typeof code === "string" ? code.trim() : "";
  return /^[A-Za-z]{2}$/.test(code) ? code.toUpperCase() : "";
}

/** Count keys by their second path segment (g/<CC>/…, u/<source>/…). */
function countBy(keys, seg = 1) {
  const m = new Map();
  for (const k of keys) { const v = k.split("/")[seg]; m.set(v, (m.get(v) || 0) + 1); }
  return m;
}

/** Visitors per country, largest first, with every group under MIN_GROUP folded into "Other". */
export function countryGroups(keys) {
  const out = [];
  let other = 0;
  for (const [cc, n] of countBy(keys)) { if (n >= MIN_GROUP && cc !== "XX") out.push({ country: cc, visitors: n }); else other += n; }
  out.sort((a, b) => b.visitors - a.visitors || a.country.localeCompare(b.country));
  if (other) out.push({ country: "Other", visitors: other });
  return out;
}

/** Visitors and gifts per utm_source. Sources under MIN_GROUP visitors fold into "other", so nobody can write
 * arbitrary words onto the public dashboard with a crafted link. */
export function channelGroups(visitKeys, giftKeys) {
  const visits = countBy(visitKeys), gifts = countBy(giftKeys, 2);
  const out = [];
  const other = { channel: "other", visitors: 0, gifts: 0 };
  for (const [src, n] of visits) {
    if (n >= MIN_GROUP) out.push({ channel: src, visitors: n, gifts: gifts.get(src) || 0 });
    else { other.visitors += n; other.gifts += gifts.get(src) || 0; }
  }
  for (const [src, g] of gifts) if (!visits.has(src)) other.gifts += g;
  out.sort((a, b) => b.visitors - a.visitors || a.channel.localeCompare(b.channel));
  if (other.visitors || other.gifts) out.push(other);
  return out.map((c) => ({ ...c, conversion: c.visitors ? c.gifts / c.visitors : null }));
}

export const provider = (env) => (String(env("ONE_DOLLAR_PROVIDER") || "").trim().toLowerCase() === "stripe" ? "stripe" : "bmc");
/** Shop-item id for the dormant fixed-$1 route, digits only, or "". Only meaningful on the BMC provider. */
export const extraId = (env) => { const v = String(env("ONE_DOLLAR_BMC_EXTRA_ID") || "").trim(); return provider(env) === "bmc" && /^[0-9]{1,18}$/.test(v) ? v : ""; };
export const bmcUrl = (env) => { const u = String(env("ONE_DOLLAR_BMC_URL") || "").trim(); return BMC_URL.test(u) ? u : ""; };
const liveSwitch = (env) => String(env("ONE_DOLLAR_LIVE") || "").trim().toLowerCase() === "on";

/** Estimated fee in cents for one gift. Stripe direct: 2.9% + 30c. BMC: its 5% plus Stripe's 2.9% + 30c plus a 0.5%
 * payout fee. Fees are kept by the processor when a gift is refunded. */
export function feeFor(giftId, cents) {
  return /^bmcx?_/.test(giftId) ? Math.round(cents * 0.084 + 30) : Math.round(cents * 0.029 + 30);
}

/** Parse paid/<mode>/<ms13>.<gift>.c<cents> or refund/<mode>/<gift>.c<cents>. */
function giftOf(key) {
  const m = /([^/.]+)\.c(\d+)$/.exec(key);
  return m ? { id: m[1], cents: Number(m[2]) } : { id: "", cents: AMOUNT_CENTS };
}

/** Which mode checkout would run in. "off" when it cannot take a gift. */
export function checkoutMode(env) {
  // The webhook secret is required too: without it gifts would arrive at BMC but never reach the counts.
  if (provider(env) === "bmc") return bmcUrl(env) && liveSwitch(env) && String(env("ONE_DOLLAR_BMC_WEBHOOK_SECRET") || "").trim() ? "live" : "off";
  const key = String(env("ONE_DOLLAR_STRIPE_SECRET_KEY") || "").trim();
  if (!key) return "off";
  const live = /^(sk|rk)_live_/.test(key);
  if (!live) return "test";
  return liveSwitch(env) ? "live" : "off";
}

/** Verify BMC's x-signature-sha256: hex HMAC-SHA256 of the raw body with the webhook's signing secret. */
export function verifyBmcSignature(raw, header, secret) {
  if (!header || !secret) return false;
  const expected = Buffer.from(createHmac("sha256", secret).update(raw).digest("hex"));
  const got = Buffer.from(String(header).trim().toLowerCase());
  return got.length === expected.length && timingSafeEqual(got, expected);
}

/** Verify a Stripe-Signature header (t=…,v1=…) against the raw body. */
export function verifyStripeSignature(raw, header, secret, nowS) {
  if (!header || !secret) return false;
  const parts = Object.create(null);
  const sigs = [];
  for (const p of header.split(",")) {
    const [k, v] = p.split("=");
    if (k === "v1") sigs.push(v); else parts[k] = v;
  }
  const t = Number(parts.t);
  if (!Number.isFinite(t) || Math.abs(nowS - t) > SIG_TOLERANCE_S || sigs.length === 0) return false;
  const expected = Buffer.from(createHmac("sha256", secret).update(`${t}.${raw}`).digest("hex"));
  return sigs.some((s) => { const b = Buffer.from(String(s)); return b.length === expected.length && timingSafeEqual(b, expected); });
}

async function countPrefix(store, prefix) {
  let n = 0;
  const { blobs } = await store.list({ prefix });
  n += blobs.length;
  return n;
}

async function keysWith(store, prefix) {
  const { blobs } = await store.list({ prefix });
  return blobs.map((b) => b.key).sort();
}

export async function computeStats(store, mode, now, spendCents = 0, via = "stripe", isolated = false) {
  const giftMode = mode === "live" ? "live" : "test";
  const [visitors, referredVisitors, liveStarts, testStarts, livePaidKeys, testPaidAll, liveRef, testRef, liveRefundKeys, testRefunds, geoKeys, utmKeys, utmGiftKeys, otherTips, heardKeys, publicKeys, modeRefundKeys] = await Promise.all([
    countPrefix(store, "v/"), countPrefix(store, "r/"), countPrefix(store, "k/live/"), countPrefix(store, "k/test/"),
    keysWith(store, "paid/live/"), countPrefix(store, "paid/test/"),
    countPrefix(store, "rp/live/"), countPrefix(store, "rp/test/"), keysWith(store, "refund/live/"), countPrefix(store, "refund/test/"),
    keysWith(store, "g/"), keysWith(store, "u/"), keysWith(store, `pu/${giftMode}/`),
    isolated ? countPrefix(store, "tip/live/") : Promise.resolve(0),
    keysWith(store, `heard/${giftMode}/`), keysWith(store, `pn/${giftMode}/`), keysWith(store, `refund/${giftMode}/`),
  ]);
  const refunded = new Set(modeRefundKeys.map((k) => giftOf(k).id));
  const publicNotes = [];
  // Newest first. A refunded gift's note is dropped, and only notes whose giver ticked the consent box are ever listed.
  for (const k of publicKeys.slice().reverse().slice(0, NOTES_PUBLIC_MAX * 2)) {
    if (publicNotes.length >= NOTES_PUBLIC_MAX) break;
    const id = /^[0-9]+\.(.+)$/.exec(k.split("/")[2] || "")?.[1];
    if (!id || refunded.has(id)) continue;
    const n = await store.get(`note/${giftMode}/${id}`, { type: "json" }).catch(() => null);
    if (n && n.consent === true && n.why) publicNotes.push({ name: n.name || "", place: n.place || "", why: n.why });
  }
  const heardCounts = countBy(heardKeys, 2);
  const heardFrom = HEARD_CHANNELS.filter((c) => heardCounts.get(c)).map((c) => ({ channel: c, count: heardCounts.get(c) })).sort((a, b) => b.count - a.count || a.channel.localeCompare(b.channel));
  const livePaidAll = livePaidKeys.length, liveRefunds = liveRefundKeys.length;
  const livePaid = livePaidAll - liveRefunds;
  const testPaid = testPaidAll - testRefunds;
  const sum = (keys, f) => keys.reduce((a, k) => a + f(giftOf(k)), 0);
  // Gifts are counted at what was actually paid (a BMC supporter can buy more than one coffee).
  const gross = sum(livePaidKeys, (g) => g.cents) - sum(liveRefundKeys, (g) => g.cents);
  // The processor keeps its fee on a refunded payment, so fees count every payment ever made.
  const fees = sum(livePaidKeys, (g) => feeFor(g.id, g.cents));
  const net = gross - fees;
  const ratio = (a, b) => (b ? a / b : null);
  return {
    mode,
    provider: via,
    // BMC cannot carry our referral or channel tags through its checkout, so gifts there have no channel.
    giftAttribution: via === "stripe",
    goal: GOAL_DOLLARS,
    // True when only a dedicated $1 Shop item counts as a gift; other BMC supporters are then reported as otherTips.
    giftsIsolated: isolated,
    otherTips,
    visitors,
    referredVisitors,
    referralRate: ratio(referredVisitors, visitors),
    checkoutStarts: mode === "live" ? liveStarts : testStarts,
    live: {
      contributors: livePaid, referred: liveRef, refunds: liveRefunds, starts: liveStarts,
      grossCents: gross, feesCents: fees, netCents: net,
      abandonment: liveStarts ? Math.max(0, 1 - livePaidAll / liveStarts) : null,
      viral: ratio(referredVisitors, livePaid),
    },
    test: { contributors: testPaid, referred: testRef, refunds: testRefunds, starts: testStarts, abandonment: testStarts ? Math.max(0, 1 - testPaidAll / testStarts) : null },
    conversion: visitors ? livePaid / visitors : 0,
    netPerVisitorCents: ratio(net, visitors),
    spend: { cents: spendCents, budgetCents: BUDGET_CENTS, perVisitorCents: ratio(spendCents, visitors), perGiftCents: ratio(spendCents, livePaid), remainingCents: BUDGET_CENTS - spendCents, resultCents: net - spendCents },
    countries: countryGroups(geoKeys),
    channels: channelGroups(utmKeys, utmGiftKeys),
    channelGiftsMode: giftMode,
    heardFrom,
    notes: publicNotes,
    feePerDollarCents: feeFor(via === "bmc" ? "bmc_x" : "cs_x", AMOUNT_CENTS),
    updated: new Date(now).toISOString(),
  };
}

/** Which mode the wallet button would run in, or "off". Needs its switch, a matching key pair and the webhook
 * secret; a live pair also needs ONE_DOLLAR_LIVE=on, so a pasted live key alone never takes real money. */
export function walletMode(env) {
  if (String(env("ONE_DOLLAR_WALLET") || "").trim().toLowerCase() !== "on") return "off";
  const sk = String(env("ONE_DOLLAR_STRIPE_SECRET_KEY") || "").trim();
  const pk = String(env("ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY") || "").trim();
  if (!/^(sk|rk)_(test|live)_/.test(sk) || !PUBLISHABLE.test(pk) || !String(env("ONE_DOLLAR_STRIPE_WEBHOOK_SECRET") || "").trim()) return "off";
  const live = /^(sk|rk)_live_/.test(sk);
  if (live !== pk.startsWith("pk_live_")) return "off";
  if (!live) return "test";
  return liveSwitch(env) ? "live" : "off";
}

export function createHandler({ getStore = blobsGetStore, env = (k) => globalThis.Netlify?.env?.get(k) ?? process.env[k], fetchFn = fetch, now = () => Date.now(), overLimit = (ip) => overDailyLimit("one-dollar-checkout", ip, CHECKOUTS_PER_IP_PER_DAY), noteOverLimit = (ip) => overDailyLimit("one-dollar-note", ip, NOTES_PER_IP_PER_DAY) } = {}) {
  const store = () => getStore({ name: STORE, consistency: "strong" });

  async function stats() {
    const s = store();
    const cached = await s.get("stats-cache", { type: "json" }).catch(() => null);
    const mode = (await s.get("paused").catch(() => null)) ? "off" : checkoutMode(env);
    const paused = Boolean(await s.get("paused").catch(() => null));
    const wmode = paused ? "off" : walletMode(env);
    if (cached && now() - Date.parse(cached.updated) < STATS_TTL_MS && cached.mode === mode && cached.provider === provider(env) && Boolean(cached.giftsIsolated) === Boolean(extraId(env)) && (cached.wallet?.mode || "off") === wmode) return cached;
    const spend = Math.max(0, Number.parseInt(String(env("ONE_DOLLAR_SPEND_CENTS") || "0"), 10) || 0);
    const fresh = await computeStats(s, mode, now(), spend, provider(env), Boolean(extraId(env)));
    // Only present when the wallet button is on, so the response is unchanged while it is dormant.
    if (wmode !== "off") fresh.wallet = { mode: wmode, key: String(env("ONE_DOLLAR_STRIPE_PUBLISHABLE_KEY")).trim() };
    await s.setJSON("stats-cache", fresh).catch(() => {});
    return fresh;
  }

  async function receipt(session) {
    if (!SESSION.test(session) && !INTENT.test(session)) return json({ error: "Unknown session." }, 400);
    const s = store();
    const rec = await s.get(`s/${session}`, { type: "json" });
    if (!rec) return json({ pending: true }, 404);
    if (rec.refunded) return json({ refunded: true, mode: rec.mode });
    const keys = await keysWith(s, `paid/${rec.mode}/`);
    const idx = keys.findIndex((k) => k.includes(`.${session}.`));
    return json({ number: idx + 1, mode: rec.mode, ref: rec.vid ? refOf(rec.vid) : null });
  }

  /** Optional note from a giver. Accepted only for a recorded, unrefunded gift (same lookup as the receipt). One note per
   * gift: a later submit replaces the earlier one. Fields are cleaned and capped; no IP and no email is ever stored. */
  async function note(body, request) {
    const id = String(body.session_id || body.payment_intent || "");
    if (!SESSION.test(id) && !INTENT.test(id)) return json({ error: "Unknown gift." }, 400);
    if (await noteOverLimit(clientIp(request))) return json({ error: "Too many tries today. Try again tomorrow." }, 429);
    const s = store();
    const rec = await s.get(`s/${id}`, { type: "json" });
    if (!rec || rec.refunded || (rec.mode !== "live" && rec.mode !== "test")) return json({ error: "No recorded gift for this note." }, 404);
    const f = body.fields && typeof body.fields === "object" ? body.fields : {};
    const name = cleanText(f.name, NOTE_CAPS.name), place = cleanText(f.place, NOTE_CAPS.place), why = cleanText(f.why, NOTE_CAPS.why);
    const heard = HEARD_CHANNELS.includes(f.heard) ? f.heard : "";
    const other = heard === "other" ? cleanText(f.other, NOTE_CAPS.other) : "";
    // Nothing is shown unless the box is ticked and there is a reason to show.
    const consent = f.consent === true && Boolean(why);
    if (!name && !place && !why && !heard) return json({ error: "Nothing to save." }, 400);
    const key = `note/${rec.mode}/${id}`;
    const old = await s.get(key, { type: "json" }).catch(() => null);
    if (old?.pn) await s.delete(old.pn).catch(() => {});
    if (old?.heard) await s.delete(`heard/${rec.mode}/${old.heard}/${id}`).catch(() => {});
    const t = now();
    const pn = consent ? `pn/${rec.mode}/${String(t).padStart(13, "0")}.${id}` : "";
    await s.setJSON(key, { t, name, place, why, heard, other, consent, pn });
    if (heard) await s.set(`heard/${rec.mode}/${heard}/${id}`, "1");
    if (pn) await s.set(pn, "1");
    await s.delete("stats-cache").catch(() => {});
    return json({ saved: true, replaced: Boolean(old), public: consent });
  }

  async function visit(body, request, context) {
    const vid = String(body.vid || "");
    if (!VID.test(vid)) return json({ error: "Bad id." }, 400);
    if (body.qa || BOT_UA.test(request.headers.get("user-agent") || "")) return new Response(null, { status: 204 });
    const s = store();
    if (await s.get(`v/${vid}`)) return new Response(null, { status: 204 });
    const ref = REF.test(String(body.ref || "")) && body.ref !== refOf(vid) ? body.ref : "";
    await s.setJSON(`v/${vid}`, { t: now(), ref });
    if (ref) await s.setJSON(`r/${vid}`, { t: now(), ref });
    await s.set(`g/${countryOf(request, context) || "XX"}/${vid}`, "1");
    await s.set(`u/${utmOf(body.utm) || "direct"}/${vid}`, "1");
    return new Response(null, { status: 204 });
  }

  async function checkout(body, request) {
    const mode = checkoutMode(env);
    if (mode === "off") return json({ error: "Checkout is not open yet." }, 503);
    if (await store().get("paused")) return json({ error: "Checkout is paused." }, 503);
    const vid = String(body.vid || "");
    if (!VID.test(vid)) return json({ error: "Reload the page and try again." }, 400);
    if (await overLimit(clientIp(request))) return json({ error: "Too many tries today. Try again tomorrow." }, 429);
    if (provider(env) === "bmc") {
      if (!body.qa) await store().setJSON(`k/${mode}/${vid}`, { t: now() }).catch(() => {});
      return json({ url: bmcUrl(env) });
    }
    const ref = REF.test(String(body.ref || "")) && body.ref !== refOf(vid) ? body.ref : "";
    const form = new URLSearchParams({
      mode: "payment",
      // 30 minutes is Stripe's minimum. It bounds how long a session opened before a pause can still be paid.
      expires_at: String(Math.floor(now() / 1000) + 30 * 60),
      "line_items[0][quantity]": "1",
      "line_items[0][price_data][currency]": "usd",
      "line_items[0][price_data][unit_amount]": String(AMOUNT_CENTS),
      "line_items[0][price_data][product_data][name]": "One dollar (The One Dollar Experiment)",
      "line_items[0][price_data][product_data][description]": "A $1 gift to Purplelink LLC. You get nothing in return. Not a charity donation.",
      success_url: `${ORIGIN}${PAGE}thanks/?session_id={CHECKOUT_SESSION_ID}`,
      cancel_url: `${ORIGIN}${PAGE}?cancelled=1`,
      "metadata[experiment]": "one-dollar",
      "metadata[vid]": vid,
      "payment_intent_data[metadata][experiment]": "one-dollar",
    });
    if (ref) form.set("metadata[ref]", ref);
    if (utmOf(body.utm)) form.set("metadata[utm]", utmOf(body.utm));
    let resp;
    try {
      resp = await fetchFn("https://api.stripe.com/v1/checkout/sessions", {
        method: "POST",
        headers: { Authorization: `Bearer ${env("ONE_DOLLAR_STRIPE_SECRET_KEY").trim()}`, "content-type": "application/x-www-form-urlencoded", "Idempotency-Key": `od-${vid}-${Math.floor(now() / 60000)}` },
        body: form.toString(),
        signal: AbortSignal.timeout(8000),
      });
    } catch (err) {
      console.error("one-dollar: stripe unreachable", err?.message);
      return json({ error: "Stripe did not answer. Try again." }, 502);
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.url) {
      console.error("one-dollar: session create failed", resp.status, data?.error?.message);
      return json({ error: "Checkout could not start. Try again." }, 502);
    }
    if (!body.qa) await store().setJSON(`k/${mode}/${vid}`, { t: now() }).catch(() => {});
    return json({ url: data.url });
  }

  async function intent(body, request) {
    const mode = walletMode(env);
    if (mode === "off") return json({ error: "Wallet payments are not open." }, 503);
    if (await store().get("paused")) return json({ error: "Checkout is paused." }, 503);
    const vid = String(body.vid || "");
    if (!VID.test(vid)) return json({ error: "Reload the page and try again." }, 400);
    if (await overLimit(clientIp(request))) return json({ error: "Too many tries today. Try again tomorrow." }, 429);
    const ref = REF.test(String(body.ref || "")) && body.ref !== refOf(vid) ? body.ref : "";
    // The amount is fixed here, never taken from the page.
    const form = new URLSearchParams({
      amount: String(AMOUNT_CENTS),
      currency: "usd",
      "automatic_payment_methods[enabled]": "true",
      description: "A $1 gift to Purplelink LLC (The One Dollar Experiment). Nothing in return. Not a charity donation.",
      "metadata[experiment]": "one-dollar",
      // Marks wallet gifts, so intents made by the Checkout route (which carry experiment too) are never counted twice.
      "metadata[flow]": "wallet",
      "metadata[vid]": vid,
    });
    if (ref) form.set("metadata[ref]", ref);
    if (utmOf(body.utm)) form.set("metadata[utm]", utmOf(body.utm));
    let resp;
    try {
      resp = await fetchFn("https://api.stripe.com/v1/payment_intents", {
        method: "POST",
        // Same browser within one minute gets the same intent back, so a double tap cannot pay twice.
        headers: { Authorization: `Bearer ${env("ONE_DOLLAR_STRIPE_SECRET_KEY").trim()}`, "content-type": "application/x-www-form-urlencoded", "Idempotency-Key": `od-w-${vid}-${Math.floor(now() / 60000)}` },
        body: form.toString(),
        signal: AbortSignal.timeout(8000),
      });
    } catch (err) {
      console.error("one-dollar: stripe unreachable", err?.message);
      return json({ error: "Stripe did not answer. Try again." }, 502);
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.client_secret) {
      console.error("one-dollar: intent create failed", resp.status, data?.error?.message);
      return json({ error: "Payment could not start. Try again." }, 502);
    }
    if (!body.qa) await store().setJSON(`k/${mode}/${vid}`, { t: now() }).catch(() => {});
    return json({ clientSecret: data.client_secret });
  }

  async function webhook(raw, request) {
    if (!verifyStripeSignature(raw, request.headers.get("stripe-signature"), env("ONE_DOLLAR_STRIPE_WEBHOOK_SECRET"), Math.floor(now() / 1000))) {
      return json({ error: "Bad signature." }, 400);
    }
    let event;
    try { event = JSON.parse(raw); } catch { return json({ error: "Bad body." }, 400); }
    const mode = event.livemode ? "live" : "test";
    const s = store();
    const obj = event.data?.object || {};

    if (event.type === "checkout.session.completed" || event.type === "checkout.session.async_payment_succeeded") {
      if (obj.metadata?.experiment !== "one-dollar") return json({ ignored: "other product" });
      if (obj.payment_status !== "paid" || obj.amount_total !== AMOUNT_CENTS || obj.currency !== "usd") return json({ ignored: "not paid" });
      if (!SESSION.test(obj.id)) return json({ ignored: "bad id" });
      if (await s.get(`s/${obj.id}`)) return json({ duplicate: true });
      const t = now();
      const vid = VID.test(String(obj.metadata.vid || "")) ? obj.metadata.vid : "";
      const ref = REF.test(String(obj.metadata.ref || "")) ? obj.metadata.ref : "";
      await s.setJSON(`s/${obj.id}`, { mode, t, vid, ref, pi: obj.payment_intent || "" });
      await s.set(`paid/${mode}/${String(t).padStart(13, "0")}.${obj.id}.c${AMOUNT_CENTS}`, "1");
      if (ref) await s.set(`rp/${mode}/${obj.id}`, ref);
      await s.set(`pu/${mode}/${utmOf(obj.metadata.utm) || "direct"}/${obj.id}`, "1");
      if (obj.payment_intent) await s.set(`pi/${obj.payment_intent}`, obj.id);
      await s.delete("stats-cache").catch(() => {});
      return json({ recorded: true });
    }

    if (event.type === "payment_intent.succeeded") {
      if (obj.metadata?.experiment !== "one-dollar" || obj.metadata?.flow !== "wallet") return json({ ignored: "not a wallet gift" });
      if (obj.status !== "succeeded" || obj.amount_received !== AMOUNT_CENTS || obj.currency !== "usd") return json({ ignored: "not paid" });
      if (!INTENT.test(String(obj.id || ""))) return json({ ignored: "bad id" });
      if (await s.get(`s/${obj.id}`)) return json({ duplicate: true });
      const t = now();
      const vid = VID.test(String(obj.metadata.vid || "")) ? obj.metadata.vid : "";
      const ref = REF.test(String(obj.metadata.ref || "")) ? obj.metadata.ref : "";
      await s.setJSON(`s/${obj.id}`, { mode, t, vid, ref, pi: obj.id, via: "wallet" });
      await s.set(`paid/${mode}/${String(t).padStart(13, "0")}.${obj.id}.c${AMOUNT_CENTS}`, "1");
      if (ref) await s.set(`rp/${mode}/${obj.id}`, ref);
      await s.set(`pu/${mode}/${utmOf(obj.metadata.utm) || "direct"}/${obj.id}`, "1");
      // charge.refunded finds the gift through this key.
      await s.set(`pi/${obj.id}`, obj.id);
      await s.delete("stats-cache").catch(() => {});
      return json({ recorded: true });
    }

    if (event.type === "charge.refunded") {
      if (!obj.refunded || !obj.payment_intent) return json({ ignored: "partial or no intent" });
      const session = await s.get(`pi/${obj.payment_intent}`);
      if (!session) return json({ ignored: "unknown payment" });
      const rec = await s.get(`s/${session}`, { type: "json" });
      if (!rec || rec.refunded) return json({ duplicate: true });
      await s.delete(`rp/${rec.mode}/${session}`).catch(() => {});
      for (const k of await keysWith(s, `pu/${rec.mode}/`)) if (k.endsWith(`/${session}`)) await s.delete(k);
      await s.set(`refund/${rec.mode}/${session}.c${rec.cents || AMOUNT_CENTS}`, "1");
      await s.setJSON(`s/${session}`, { ...rec, refunded: true });
      await s.delete("stats-cache").catch(() => {});
      return json({ refunded: true });
    }

    return json({ ignored: event.type });
  }

  async function bmcWebhook(raw, header) {
    if (!verifyBmcSignature(raw, header, env("ONE_DOLLAR_BMC_WEBHOOK_SECRET"))) return json({ error: "Bad signature." }, 400);
    let event;
    try { event = JSON.parse(raw); } catch { return json({ error: "Bad body." }, 400); }
    const d = event.data || {};
    const mode = event.live_mode === false ? "test" : "live";
    if (!Number.isSafeInteger(Number(d.id)) || Number(d.id) <= 0) return json({ ignored: "no payment id" });
    const gid = `bmc_${Number(d.id)}`;
    const s = store();
    const xid = extraId(env);

    if (String(event.type).startsWith("extra_purchase.")) {
      if (!xid) return json({ ignored: "shop item route off" });
      const xgid = `bmcx_${Number(d.id)}`;
      if (event.type === "extra_purchase.created") {
        const entry = (Array.isArray(d.extras) ? d.extras : []).find((e) => e && String(e.id) === xid);
        if (!entry) return json({ ignored: "other item" });
        if (String(d.status).toLowerCase() !== "succeeded" || String(d.refunded) === "true") return json({ ignored: "not paid" });
        if (String(entry.currency || d.currency || "").toUpperCase() !== "USD") return json({ ignored: "not usd" });
        const qty = entry.quantity === undefined ? 1 : Number(entry.quantity);
        const unit = Math.round(Number(entry.amount) * 100);
        const cents = unit * qty;
        if (!Number.isSafeInteger(qty) || qty < 1 || !Number.isSafeInteger(cents) || unit <= 0 || cents > MAX_GIFT_CENTS) return json({ ignored: "bad amount" });
        if (await s.get(`s/${xgid}`)) return json({ duplicate: true });
        const t = now();
        await s.setJSON(`s/${xgid}`, { mode, t, cents, coffees: qty });
        await s.set(`paid/${mode}/${String(t).padStart(13, "0")}.${xgid}.c${cents}`, "1");
        await s.delete("stats-cache").catch(() => {});
        return json({ recorded: true });
      }
      if (event.type === "extra_purchase.refunded") {
        const rec = await s.get(`s/${xgid}`, { type: "json" });
        if (!rec) return json({ ignored: "unknown payment" });
        if (rec.refunded) return json({ duplicate: true });
        await s.set(`refund/${rec.mode}/${xgid}.c${rec.cents}`, "1");
        await s.setJSON(`s/${xgid}`, { ...rec, refunded: true });
        await s.delete("stats-cache").catch(() => {});
        return json({ refunded: true });
      }
      return json({ ignored: event.type });
    }

    // A donation counted as a gift before the route was switched on keeps its normal refund path.
    const countedEarlier = xid && event.type === "donation.refunded" ? await s.get(`s/${gid}`, { type: "json" }) : null;
    if (xid && !countedEarlier && (event.type === "donation.created" || event.type === "donation.refunded")) {
      // Shop-item route on: an ordinary donation is a tip, never an experiment gift.
      const tipKey = `tip/${mode}/${gid}`;
      if (event.type === "donation.refunded") {
        await s.delete(tipKey).catch(() => {});
      } else {
        if (d.status !== "succeeded" || String(d.refunded) === "true") return json({ ignored: "not paid" });
        if (await s.get(tipKey)) return json({ duplicate: true });
        await s.set(tipKey, "1");
      }
      await s.delete("stats-cache").catch(() => {});
      return json({ tip: true });
    }

    if (event.type === "donation.created") {
      if (d.status !== "succeeded" || String(d.refunded) === "true") return json({ ignored: "not paid" });
      if (String(d.currency || "").toUpperCase() !== "USD") return json({ ignored: "not usd" });
      const cents = Math.round(Number(d.amount) * 100);
      if (!Number.isSafeInteger(cents) || cents <= 0 || cents > MAX_GIFT_CENTS) return json({ ignored: "bad amount" });
      if (await s.get(`s/${gid}`)) return json({ duplicate: true });
      const t = now();
      await s.setJSON(`s/${gid}`, { mode, t, cents, coffees: Number(d.coffee_count) || 1 });
      await s.set(`paid/${mode}/${String(t).padStart(13, "0")}.${gid}.c${cents}`, "1");
      await s.delete("stats-cache").catch(() => {});
      return json({ recorded: true });
    }

    if (event.type === "donation.refunded") {
      const rec = await s.get(`s/${gid}`, { type: "json" });
      if (!rec) return json({ ignored: "unknown payment" });
      if (rec.refunded) return json({ duplicate: true });
      await s.set(`refund/${rec.mode}/${gid}.c${rec.cents}`, "1");
      await s.setJSON(`s/${gid}`, { ...rec, refunded: true });
      await s.delete("stats-cache").catch(() => {});
      return json({ refunded: true });
    }

    return json({ ignored: event.type });
  }

  return async function handler(request, context) {
    const url = new URL(request.url);
    try {
      if (request.method === "GET") {
        if (url.searchParams.has("stats")) return json(await stats(), 200, { "cache-control": "public, max-age=15" });
        if (url.searchParams.has("receipt")) return await receipt(url.searchParams.get("receipt") || "");
        return json({ error: "Not found." }, 404);
      }
      if (request.method !== "POST") return json({ error: "Method not allowed." }, 405);
      const raw = await readBodyText(request, 64 * 1024);
      if (raw === null) return json({ error: "Too large." }, 413);
      if (request.headers.get("stripe-signature")) return await webhook(raw, request);
      const bmcSig = request.headers.get("x-signature-sha256") || request.headers.get("x-bmc-signature");
      if (bmcSig) return await bmcWebhook(raw, bmcSig);
      let body = {};
      try { body = JSON.parse(raw || "{}"); } catch { return json({ error: "Bad body." }, 400); }
      if (body.action === "visit") return await visit(body, request, context);
      if (body.action === "checkout") return await checkout(body, request);
      if (body.action === "intent") return await intent(body, request);
      if (body.action === "note") return await note(body, request);
      return json({ error: "Unknown action." }, 400);
    } catch (err) {
      console.error("one-dollar: failed", err?.message);
      return json({ error: "Something went wrong. Try again." }, 500);
    }
  };
}

export default createHandler();
