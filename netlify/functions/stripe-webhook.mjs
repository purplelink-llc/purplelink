/**
 * Netlify Function — Paper Review Stripe webhook receiver.
 *
 * POST /.netlify/functions/stripe-webhook
 *
 * Stripe POSTs `checkout.session.completed` here when a Paper Review payment
 * succeeds. We verify the Stripe signature, extract session_id + customer
 * email + amount, then forward to the Modal backend's
 * /paper-review/register-token endpoint (authenticated by a shared secret
 * header) so the backend can mint a redemption token for that session.
 *
 * Required env vars:
 *   STRIPE_WEBHOOK_SECRET    — whsec_… signing secret from the Stripe webhook config
 *   BACKEND_WEBHOOK_SECRET   — same value as the Modal secret `paper-review-shared`
 *
 * Optional env vars:
 *   RESEND_API_KEY  — same Resend key used by backend/latextools/delivery.py.
 *                     If set (along with ALERT_EMAIL_TO), a best-effort alert
 *                     email is sent to the operator whenever forwarding to
 *                     Modal fails, so a fully-exhausted Stripe retry window
 *                     (Modal down for the full ~3 days) doesn't strand a paid
 *                     session with no token minted and nobody notified.
 *   ALERT_EMAIL_TO  — operator address to receive that alert.
 *
 * Webhook endpoint to register in the Stripe dashboard:
 *   https://purplelink.llc/.netlify/functions/stripe-webhook
 *   subscribed to events: checkout.session.completed, customer.subscription.deleted,
 *   charge.refunded, charge.dispute.created, charge.dispute.closed, checkout.session.expired,
 *   checkout.session.async_payment_succeeded (delayed payment methods; inert until the endpoint subscribes to it)
 *   (the last one for checkout recovery, netlify/lib/checkout-recovery.mjs),
 *   invoice.paid and customer.subscription.updated (the Paper Review annual plan, below)
 *
 * Paper Review annual plan ("paper-review-annual", $79 a year, auto-renewing): this function forwards
 * the subscription's lifecycle to Modal (/paper-review/annual-renew, -status, -revoke, -restore, same shared-secret header):
 *   checkout.session.completed  register-token, plus subscription_id, term end, customer, card fingerprint
 *   invoice.paid (subscription_cycle)  annual-renew
 *   customer.subscription.updated / .deleted  annual-status (cancel_at_period_end, status, period end)
 *   full refund or dispute on one of its invoices  annual-revoke (charge -> invoice -> subscription)
 *   dispute on one of its invoices closed as won     annual-restore
 * Only subscriptions whose metadata.product is paper-review-annual are forwarded; any other is ignored.
 * Modal also re-reads Stripe itself (reminder loop, plan page), so a missed event is caught later.
 * Needs STRIPE_SECRET_KEY here to read the subscription.
 *
 * Lab plans (lab-monthly, lab-annual, lab-plus-monthly, lab-plus-annual; a research group gets 20 or 40 Paper Review
 * credits each month) are subscriptions that Modal owns (/lab/register, /lab/sync, /lab/revoke, /lab/restore). Modal
 * reads the subscription from Stripe itself, so the events below only tell it when to look:
 *   checkout.session.completed  /lab/register {session_id, subscription_id, product, email, amounts, customer}. A failure
 *                               alerts the operator and answers 502 so Stripe retries. No buyer code, no referral.
 *   customer.subscription.updated / .deleted  /lab/sync (never reaches the Vitae Plus or digest "subscribers" logic)
 *   invoice.paid  product from the invoice's subscription metadata snapshot, else the subscription. subscription_cycle and
 *                 subscription_update -> /lab/sync. subscription_create -> ignored when a Checkout session exists (the
 *                 completed-session event registers it); with none (a Dashboard invoice or purchase-order plan) ->
 *                 /lab/register with no session id and no amounts.
 *   full refund or dispute on one of its invoices  /lab/revoke (charge -> invoice -> subscription); a dispute closed as
 *                 won -> /lab/restore. Same failure handling as the annual plan: 502 so Stripe retries.
 * One-time review orders (the PURPLELINK review products, publication-pack): a full refund or dispute on a charge that is
 * not for a subscription looks up its Checkout session (payment_intent) and, for those products, tells Modal
 * (/paper-review/revoke-order, and /paper-review/restore-order on a won dispute). A failure there is logged and alerted
 * but never blocks the refund bookkeeping (netlify/lib/refunds.mjs) or changes the answer the event gets.
 */

import { issueKeyfeelLicense } from "../lib/keyfeel-license.mjs";
import { issueTapefolioLicense } from "../lib/tapefolio-license.mjs";
import { issueLenscribLicense } from "../lib/lenscrib-license.mjs";
import { issuePanelyLicense } from "../lib/panely-license.mjs";
import { issueSummonlyLicense } from "../lib/summonly-license.mjs";
import { grantYear, paidUntilText, signPorchlightKey } from "../lib/porchlight-license.mjs";
import { PORCHLIGHT_NAME, PORCHLIGHT_ONE_TIME_LINE } from "../lib/porchlight-product.mjs";
import { createHmac, timingSafeEqual, randomBytes, sign as edSign } from "node:crypto";
import { ed25519PrivateKeyFromSeed } from "../lib/ed25519-seed.mjs";
import { getStore } from "@netlify/blobs";
import { isOrder, recordOrder } from "../lib/order-record.mjs";
import { issueLicense, licensedSlugsFor, LICENSED_PRODUCTS } from "../lib/license.mjs";
import { ADDON_SLUGS, addonPartsOf, bundlePartsOf, entitledParts, isBundleProduct, partsSentence } from "../lib/bundles.mjs";
import { SESSION_EXPAND, withAddons } from "../lib/addons.mjs";
import { recordRevocation, clearDispute, paymentIntentOf, revocationFor } from "../lib/refunds.mjs";
import { handleExpired, markBought, STORE as RECOVERY_STORE } from "../lib/checkout-recovery.mjs";
import { sendRedditPurchase } from "../lib/reddit-capi.mjs";
import { issueCode, markUsed, crossSellOffer, expiryText, STORE as BUYER_CODE_STORE } from "../lib/buyer-codes.mjs";
import { markUpgradeUsed, STORE as UPGRADE_STORE } from "../lib/suite-upgrade.mjs";
import { registerBuyer, saveReferral, referralText } from "../lib/referrals.mjs";
import { readBodyText } from "../lib/body.mjs";
import { currentSecretKey, runWithAccount, setRequestAccount, webhookSecrets } from "../lib/stripe-account.mjs";
import {
  enrollBuyer, FOLLOWUP_SUPPRESSED_STORE, NEWSLETTER_STORE, NEWSLETTER_UNSUB_STORE, newsletterOptinOffer,
} from "../lib/newsletter.mjs";

/**
 * Newsletter enrollment for a paid order (netlify/lib/newsletter.mjs decides who qualifies). Best effort: it never
 * throws, never changes the response, and logs the outcome code only, never the address. Returns that code ("error"
 * when it failed), so the purchase email can offer an opt-in link to a buyer the purchase did not add.
 */
async function newsletterEnroll(session, product) {
  try {
    const r = await enrollBuyer(session, product, {
      list: getStore(NEWSLETTER_STORE), unsub: getStore(NEWSLETTER_UNSUB_STORE), followup: getStore(FOLLOWUP_SUPPRESSED_STORE),
    }, { NEWSLETTER_BUYER_OPTOUT: Netlify.env.get("NEWSLETTER_BUYER_OPTOUT") });
    console.log("newsletter enroll", r);
    return r;
  } catch (_) {
    console.error("newsletter enroll failed");
    return "error";
  }
}

/**
 * Cross-sell code for a paid order (netlify/lib/buyer-codes.mjs): marks a code this order used, then issues the
 * buyer's own code. Never blocks delivery: any failure is logged and the email goes out without the code.
 */
async function buyerCodeFor(session, product, email) {
  let store;
  try { store = getStore(BUYER_CODE_STORE); } catch (_) { return null; }
  try { await markUsed(store, session); } catch (err) { console.warn("stripe-webhook: buyer code mark-used failed", err?.message); }
  const stripeKey = currentSecretKey();
  if (!stripeKey) return null;
  try {
    return await issueCode({
      store, stripeKey, secret: Netlify.env.get("STRIPE_WEBHOOK_SECRET"), session, product, email,
      fetchImpl: (url, opts) => fetch(url, { ...opts, signal: AbortSignal.timeout(5000) }),
    });
  } catch (err) {
    console.warn("stripe-webhook: buyer code not issued", err?.message);
    return null;
  }
}

/**
 * Referrals (netlify/lib/referrals.mjs): tell Modal about every paid order (the buyer ledger, a pending reward when
 * it came through someone's link) and keep the buyer's own link for the success page. Never blocks delivery.
 */
async function referralFor(session, product, email, backendSecret) {
  const reg = await registerBuyer({
    secret: backendSecret, sessionId: session.id, email, product,
    amountPaid: session.amount_total || 0, referralCode: session.metadata?.referral_code || "",
  });
  if (!reg) {
    console.warn("stripe-webhook: referral register failed", session.id);
    return null;
  }
  try { await saveReferral(getStore(BUYER_CODE_STORE), session.id, reg); } catch (_) { /* best effort */ }
  return reg;
}

const MODAL_REGISTER_URL =
  "https://ben-ampel--purplelink-latextools-web.modal.run/paper-review/register-token";
// Seeds the follow-up emails for a purchase this function delivers itself
// (ModernTex). Best effort: a failure here never fails the webhook.
const MODAL_LIFECYCLE_URL =
  "https://ben-ampel--purplelink-latextools-web.modal.run/lifecycle/register";
const LIFECYCLE_PRODUCTS = new Set(["moderntex"]);
const MODAL_BASE = "https://ben-ampel--purplelink-latextools-web.modal.run";
const ANNUAL_PRODUCT = "paper-review-annual";
export const MAX_WEBHOOK_BYTES = 1024 * 1024;
// Lab plans: subscriptions owned by Modal (backend lab routes). Checkout stamps metadata.product on the session and on
// the subscription (subscription_data[metadata][product]).
export const LAB_PRODUCTS = new Set(["lab-monthly", "lab-annual", "lab-plus-monthly", "lab-plus-annual"]);
// One-time products whose Modal order a refund or dispute must revoke (Modal answers unknown_order for one it never stored).
const ORDER_PRODUCTS = new Set([
  "paper-review-standard", "paper-review-journal", "paper-review-deep", "paper-review-pack-5", "paper-review-pack-20",
  "cover-letter", "anonymity-check", "journal-check", "citation-gap", "revision-review", "response-review",
  "response-draft", "publication-pack", "resume-review", "prose-review", "prose-review-long",
]);
const RESEND_API_URL = "https://api.resend.com/emails";
// The delivery dedupe key is written before the buyer's email goes out (a second send would mint a second license
// key). So a Resend call that hangs until the platform kills the function loses the email for good, with no alert.
// A timeout turns the hang into an ordinary failure, which alerts the operator with the link to send by hand.
const RESEND_TIMEOUT_MS = 6000;
const ALERT_TIMEOUT_MS = 3000;
// A Modal call that never answers would hold the function until the platform kills it: Stripe sees a bare timeout and
// no operator alert fires. Past this the call fails like any other Modal error (alert + 502, Stripe retries; Modal's
// register is idempotent per session). Under the 60 s function limit, over a Modal cold start.
const MODAL_TIMEOUT_MS = 25_000;
// Delivery marker states. The dedupe key holds "pending:<iso>" while a delivery runs and "done:<iso>" after it (older
// keys hold a bare ISO date and count as done). A function killed mid-delivery leaves "pending"; Stripe then retries
// (it got no 2xx), and the retry alerts the operator instead of silently answering "duplicate". Nothing is re-sent, so
// no second license key is minted. A "pending" younger than the 60 s function limit may still be running: answer 409
// so Stripe tries again later.
const DELIVERY_STALE_MS = 70_000;
async function claimDelivery(dedupeStore, dedupeKey, nowMs = Date.now()) {
  const prev = await dedupeStore.get(dedupeKey);
  if (!prev) {
    await dedupeStore.set(dedupeKey, `pending:${new Date(nowMs).toISOString()}`);
    return "claimed";
  }
  if (!String(prev).startsWith("pending:")) return "done";
  const since = Date.parse(String(prev).slice("pending:".length));
  return Number.isFinite(since) && nowMs - since < DELIVERY_STALE_MS ? "in_progress" : "interrupted";
}
async function finishDelivery(dedupeStore, dedupeKey) {
  try { await dedupeStore.set(dedupeKey, `done:${new Date().toISOString()}`); } catch (err) {
    console.error(`stripe-webhook: could not mark ${dedupeKey} done:`, String(err).slice(0, 200));
  }
}
// Resend verifies domains exactly: send from `purplelink.llc`, never a
// subdomain. RESEND_API_KEY is the "purplelink-netlify" key (sending access,
// purplelink.llc only); until 2026-09-04 the value in Netlify was a
// placeholder, so every alert before then failed silently.
const ALERT_FROM_ADDRESS = "Purplelink Alerts <alerts@purplelink.llc>";

const MAX_SIG_AGE_SECONDS = 5 * 60;   // reject replays older than 5 min

// Products whose delivery is a Modal redemption token. Anything else on this
// Stripe account (e.g. muscleonglp.com's guides) belongs to a different site's
// webhook and must not be forwarded to Modal. Keep in step with
// checkout.mjs's PRODUCT_CATALOG together with BLOB_DELIVERED_PRODUCTS below.
const PURPLELINK_PRODUCTS = new Set([
  "paper-review-standard",
  "paper-review-journal",
  "paper-review-deep",
  "paper-review-pack-5",
  "paper-review-pack-20",
  "paper-review-annual",
  "cover-letter",
  "anonymity-check",
  "journal-check",
  "citation-gap",
  "revision-review",
  "response-review",
  "response-draft",
  "publication-pack",
  "resume-review",
  "prose-review",
  "prose-review-long",
  "digest-monthly",
  "digest-annual",
]);

// Products this site sells whose delivery needs nothing from this webhook: the
// success page hands the buyer a file from a private Blobs store after checking
// the session is paid (kit-download.mjs, moderntex-download.mjs). They are
// listed so a ModernTex or kit sale reads as "delivered" in the function log
// rather than as a foreign product.
const ADDON_PRODUCTS = new Set(ADDON_SLUGS);
export const BLOB_DELIVERED_PRODUCTS = new Map([
  ["kit-faceless",      { name: "The Faceless Content Pipeline kit", successPath: "/kits/success/" }],
  ["kit-monetization",  { name: "The Monetization Stack kit",        successPath: "/kits/success/" }],
  ["kit-bundle",        { name: "the kit bundle",                    successPath: "/kits/success/" }],
  ["kit-clip",          { name: "The Clip Pipeline kit",             successPath: "/kits/success/" }],
  ["kit-social",        { name: "The Agent Posting Playbook kit",    successPath: "/kits/success/" }],
  ["moderntex",         { name: "ModernTex for macOS",               successPath: "/moderntex/success/" }],
  ["moderntex-seats",   { name: "ModernTex for macOS (license seats)",   successPath: "/moderntex/success/" }],
  ["outbound-veil",     { name: "Penpause for macOS",           successPath: "/penpause/success/" }],
  ["legroom",           { name: "Legroom for macOS",                 successPath: "/legroom/success/" }],
  ["keyfeel",           { name: "Keyfeel for macOS",                 successPath: "/keyfeel/success/" }],
  ["tapefolio",         { name: "Tapefolio for macOS",               successPath: "/tapefolio/success/" }],
  ["lenscrib",          { name: "Lenscrib for macOS",                successPath: "/lenscrib/success/" }],
  ["rubblefront",       { name: "RubbleFront",                       successPath: "/rubblefront/success/" }],
  ["lenses",            { name: "Lenses for macOS",                  successPath: "/lenses/success/" }],
  ["nee",          { name: "Née for macOS",                successPath: "/nee/success/" }],
  ["modernpaper",       { name: "ModernPaper for macOS",          successPath: "/modernpaper/success/" }],
  // Vitae for macOS: 7-day trial from first launch, then $24.99 once. Nothing is downloaded from here (the trial is the free
  // download at /vitae/download); the success page and this email deliver the lifetime key from vitae-license.mjs.
  ["vitae",             { name: "Vitae for macOS",                   successPath: "/vitae/plus/success/" }],
  ["panely",          { name: "Panely for macOS",                successPath: "/panely/success/" }],
  ["summonly",          { name: "Summonly for macOS",                successPath: "/summonly/success/" }],
  // One year for one household; its own email (emailPorchlightPurchase). Held back in checkout.mjs.
  ["porchlight",        { name: PORCHLIGHT_NAME,                     successPath: "/porchlight/success/" }],
  // Mac Suite: ModernTex + Penpause + Legroom + Keyfeel + Tapefolio + Panely + Summonly + Née + Lenses + ModernPaper + Vitae for life. /suite/success/
  // lists all eleven downloads and asks vitae-license.mjs for the lifetime Vitae key.
  ["app-suite",         { name: "the Purplelink Mac Suite",          successPath: "/suite/success/" }],
  // Custom bundles: any 2 or any 3 of the eleven Suite parts, one fixed price (netlify/lib/bundles.mjs). The same page
  // lists only the chosen parts; each download function and vitae-license.mjs read metadata.apps back.
  ["bundle-2",          { name: "the Purplelink Mac Suite custom bundle", successPath: "/suite/success/" }],
  ["bundle-3",          { name: "the Purplelink Mac Suite custom bundle", successPath: "/suite/success/" }],
  ["bundle-4",          { name: "the Purplelink Mac Suite custom bundle", successPath: "/suite/success/" }],
  ["sheet-submission",  { name: "the Journal Submission & R&R Tracker", successPath: "/sheets/success/" }],
  ["sheet-tenure",      { name: "the Tenure & Promotion Dossier Tracker", successPath: "/sheets/success/" }],
  ["sheet-jobmarket",   { name: "the Academic Job Market Tracker", successPath: "/sheets/success/" }],
  ["sheet-grantpipeline", { name: "the Grant Pipeline & PI Effort Tracker", successPath: "/sheets/success/" }],
  ["sheet-reviewmatrix", { name: "the Systematic Review Screening Matrix", successPath: "/sheets/success/" }],
  ["sheet-bundle",      { name: "the Researcher Spreadsheet Bundle",  successPath: "/sheets/success/" }],
  // Photograph licenses and calendars: photo-download.mjs streams the file
  // from the photo-files store once the session is paid.
  ["photo-license-web",        { name: "a photograph license (web and social)", successPath: "/photography/license/success/" }],
  ["photo-license-commercial", { name: "a photograph license (commercial)",     successPath: "/photography/license/success/" }],
  ["photo-license-extended",   { name: "a photograph license (extended)",       successPath: "/photography/license/success/" }],
  ["photo-calendar-iceland",         { name: "the 2027 Iceland calendar",         successPath: "/photography/calendars/success/" }],
  ["photo-calendar-japan",           { name: "the 2027 Japan calendar",           successPath: "/photography/calendars/success/" }],
  ["photo-calendar-switzerland",     { name: "the 2027 Switzerland calendar",     successPath: "/photography/calendars/success/" }],
  ["photo-calendar-european-cities", { name: "the 2027 European Cities calendar", successPath: "/photography/calendars/success/" }],
  ["photo-calendar-arizona-desert",  { name: "the 2027 Arizona Desert calendar",  successPath: "/photography/calendars/success/" }],
  ["photo-calendar-hawaii",          { name: "the 2027 Hawaii calendar",          successPath: "/photography/calendars/success/" }],
  ["photo-calendar-best-of",         { name: "the 2027 Best Of calendar",         successPath: "/photography/calendars/success/" }],
  ["photo-calendar-bundle",          { name: "the 2027 calendar bundle",          successPath: "/photography/calendars/success/" }],
]);

// Live-data sheets (checkout.mjs: live-scholar, live-funding). Yearly
// subscriptions with a 7-day trial; live-sheet.mjs checks the subscription's
// status itself on every feed refresh, so renewals and cancellations need no
// webhook action. On checkout the buyer is emailed the setup page, which turns
// the session into their private feed key, so closing the tab loses nothing.
export const LIVE_PRODUCTS = new Map([
  ["live-scholar", { name: "the Live Citation Dashboard", successPath: "/sheets/live/setup/" }],
  ["live-funding", { name: "the Live Funding Feed",       successPath: "/sheets/live/setup/" }],
]);

// Vitae Plus subscriptions (checkout.mjs: vitae-plus-monthly, vitae-plus-annual).
// The success page gets the key from vitae-license.mjs, and the app's refresh reads the
// subscription's live status from Stripe, so a renewal, failed payment or cancellation needs
// no webhook action. On checkout the buyer is emailed the success link (which issues a
// current key whenever it is opened) and the recovery page, so closing the tab loses nothing.
const VITAE_PLUS_PREFIX = "vitae-plus-";
const SITE_ORIGIN = "https://purplelink.llc";
const ORDER_FROM_ADDRESS = "Purplelink LLC <orders@purplelink.llc>";
const ORDER_REPLY_TO = "ben@purplelink.llc";

function jsonResponse(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/**
 * Verify a Stripe signature header against the raw body.
 * Stripe signs `${timestamp}.${rawBody}` with HMAC-SHA256 using the
 * webhook signing secret. The `Stripe-Signature` header looks like:
 *   t=1657123456,v1=abcdef…,v1=…   (multiple v1 entries allowed during rotation)
 */
function verifyStripeSignature(rawBody, header, secret) {
  if (!header || !secret) return false;
  const parts = header.split(",").map((p) => p.trim());
  let timestamp = null;
  const candidates = [];
  for (const part of parts) {
    const [k, v] = part.split("=");
    if (k === "t") timestamp = v;
    if (k === "v1") candidates.push(v);
  }
  if (!timestamp || candidates.length === 0) return false;

  const ts = parseInt(timestamp, 10);
  if (!Number.isFinite(ts)) return false;
  const ageSeconds = Math.floor(Date.now() / 1000) - ts;
  if (ageSeconds > MAX_SIG_AGE_SECONDS) return false;

  const signedPayload = `${timestamp}.${rawBody}`;
  const expected = createHmac("sha256", secret).update(signedPayload).digest("hex");
  const expectedBuf = Buffer.from(expected, "utf8");

  for (const sig of candidates) {
    const sigBuf = Buffer.from(sig, "utf8");
    if (sigBuf.length === expectedBuf.length && timingSafeEqual(sigBuf, expectedBuf)) {
      return true;
    }
  }
  return false;
}


// ---- Paper Review annual plan helpers ----------------------------------------------------------------------

/**
 * GET a Stripe object (read only). Returns {data, unreadable}: data is the parsed JSON or null. unreadable is true when
 * Stripe could not answer (network error, 5xx, 429, 401/403, bad JSON); a 404 is an answer ("no such object").
 */
async function stripeRead(path) {
  const key = currentSecretKey();
  if (!key) return { data: null, unreadable: true };
  try {
    const r = await fetch(`https://api.stripe.com${path}`, { headers: { Authorization: `Bearer ${key}` } });
    if (r.status === 404) return { data: null, unreadable: false };
    if (!r.ok) return { data: null, unreadable: true };
    return { data: await r.json(), unreadable: false };
  } catch (_) {
    return { data: null, unreadable: true };
  }
}

/** GET a Stripe object (read only). Returns the parsed JSON, or null when it cannot be read. */
async function stripeGet(path) {
  return (await stripeRead(path)).data;
}

/** True when Modal answered 2xx but said it did nothing ({"ok": false, ...}, e.g. unknown_plan or unknown_order). */
function modalRefused(res) {
  try { return JSON.parse(res.text)?.ok === false; } catch (_) { return false; }
}

/** POST JSON to a Modal path with the shared secret. Returns {ok, status, body} and never throws. */
async function postModal(path, body, backendSecret) {
  try {
    const r = await fetch(`${MODAL_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-webhook-secret": backendSecret },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(MODAL_TIMEOUT_MS),
    });
    const text = await r.text().catch(() => "");
    return { ok: r.ok, status: r.status, text };
  } catch (err) {
    return { ok: false, status: 0, text: String(err) };
  }
}

const idOf = (v) => (typeof v === "string" ? v : (v && typeof v.id === "string" ? v.id : ""));

/** The subscription id on an invoice, in either API shape. */
function subscriptionOfInvoice(inv) {
  return idOf(inv?.subscription) || idOf(inv?.parent?.subscription_details?.subscription) || "";
}

/** The end of the paid period: newer API versions put it on the item, older ones on the subscription. */
function periodEndOf(sub) {
  const item = sub?.items?.data?.[0];
  const v = item?.current_period_end ?? sub?.current_period_end;
  return Number.isInteger(v) ? v : null;
}

/**
 * Charge -> invoice -> subscription id. {subId: ""} when the charge is not on a subscription invoice; unreadable is true
 * when Stripe could not answer one of the reads, so the caller cannot tell.
 */
async function subscriptionOfCharge(charge) {
  let invoiceId = idOf(charge?.invoice);
  if (!invoiceId) {
    const pi = paymentIntentOf(charge);
    if (!pi) return { subId: "", unreadable: false };
    const found = await stripeRead(`/v1/invoice_payments?payment[type]=payment_intent&payment[payment_intent]=${encodeURIComponent(pi)}`);
    if (found.unreadable) return { subId: "", unreadable: true };
    invoiceId = idOf(found.data?.data?.[0]?.invoice);
    if (!invoiceId) return { subId: "", unreadable: false };
  }
  const inv = await stripeRead(`/v1/invoices/${encodeURIComponent(invoiceId)}`);
  return { subId: subscriptionOfInvoice(inv.data), unreadable: inv.unreadable };
}

/**
 * The subscription a charge was paid for and its product (metadata.product), or {subId: "", product: ""} when the charge
 * is not on a subscription invoice. unreadable is true when a Stripe read failed: the caller answers 502 so Stripe
 * retries, instead of treating a lab or annual plan as "not a plan" and leaving it live after a refund.
 */
async function planOfCharge(charge) {
  if (!charge || !currentSecretKey()) return { subId: "", product: "", unreadable: false };
  const { subId, unreadable } = await subscriptionOfCharge(charge);
  if (!subId) return { subId: "", product: "", unreadable };
  const sub = await stripeRead(`/v1/subscriptions/${encodeURIComponent(subId)}`);
  return { subId, product: sub.data?.metadata?.product || "", unreadable: sub.unreadable };
}

const isPlanProduct = (product) => product === ANNUAL_PRODUCT || LAB_PRODUCTS.has(product);

/**
 * A full refund or a dispute on a charge. If it belongs to a Paper Review annual or a lab subscription, tell Modal to
 * revoke the plan. Returns null when it is not such a charge, else {ok, status, subscription_id}.
 */
async function revokePlanForCharge(plan, reason, backendSecret, disputeId = "") {
  if (!isPlanProduct(plan.product)) return null;
  const subId = plan.subId;
  const lab = LAB_PRODUCTS.has(plan.product);
  const body = { subscription_id: subId, reason };
  if (disputeId) body.dispute_id = disputeId;
  const res = await postModal(lab ? "/lab/revoke" : "/paper-review/annual-revoke", body, backendSecret);
  // unknown_plan: the refund or dispute arrived before the plan was registered. Retried until the register lands.
  const ok = res.ok && !modalRefused(res);
  if (!ok) {
    await alertOperator(
      `${lab ? "Lab" : "Annual"} plan revoke failed after a refund or dispute`,
      `subscription_id=${subId}\nreason=${reason}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`
    );
  }
  return { ok, status: res.status, subscription_id: subId };
}

/**
 * A dispute on a plan invoice was closed as won: tell Modal to give the plan back. Modal restores only a plan
 * that disputes alone revoked (never one a refund revoked). Returns null when it is not a plan charge.
 */
async function restorePlanForCharge(plan, disputeId, backendSecret) {
  if (!isPlanProduct(plan.product)) return null;
  const subId = plan.subId;
  const lab = LAB_PRODUCTS.has(plan.product);
  const res = await postModal(lab ? "/lab/restore" : "/paper-review/annual-restore", { subscription_id: subId, dispute_id: disputeId || "" }, backendSecret);
  if (!res.ok) {
    await alertOperator(
      `${lab ? "Lab" : "Annual"} plan restore failed after a won dispute`,
      `subscription_id=${subId}\ndispute_id=${disputeId}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`
    );
  }
  return { ok: res.ok, status: res.status, subscription_id: subId };
}

/**
 * A full refund or dispute on a charge that is not for a subscription: find its Checkout session and, when it was a
 * one-time review product, tell Modal to revoke (or, for a won dispute, restore) that order. Never throws and never
 * blocks the caller: a failure is logged and the operator alerted, and the event is answered as before.
 */
async function orderRevokeOrRestore(pi, kind, reason, backendSecret, disputeId = "") {
  if (!pi || !currentSecretKey()) return;
  try {
    const found = await stripeGet(`/v1/checkout/sessions?payment_intent=${encodeURIComponent(pi)}&limit=1`);
    if (!found) {
      console.warn("stripe-webhook: order lookup failed", pi);
      await alertOperator("Could not look up the order behind a refund or dispute",
        `payment_intent=${pi}\nreason=${reason}\n\nIf this was a Paper Review order, revoke it by hand.`);
      return;
    }
    const session = found.data?.[0];
    if (!session?.id || !ORDER_PRODUCTS.has(session.metadata?.product || "")) return;
    const body = kind === "restore" ? { session_id: session.id, dispute_id: disputeId || "" } : { session_id: session.id, reason };
    if (kind !== "restore" && disputeId) body.dispute_id = disputeId;
    const res = await postModal(kind === "restore" ? "/paper-review/restore-order" : "/paper-review/revoke-order", body, backendSecret);
    if (res.ok && kind !== "restore" && modalRefused(res)) {
      // Modal has no entry yet (the refund beat the register). The refund record written by the caller makes the
      // later checkout.session.completed skip the register; this alert says so.
      await alertOperator(`Order revoke found an unknown order after a ${reason}`,
        `session_id=${session.id}\nproduct=${session.metadata.product}\ndetail=${res.text.slice(0, 300)}\n\nThe refund record was written, so a later register of this order is refused. Check that no review was delivered.`);
    }
    if (!res.ok) {
      console.warn("stripe-webhook: order call failed", kind, res.status);
      await alertOperator(`Order ${kind} failed after a ${reason}`,
        `session_id=${session.id}\nproduct=${session.metadata.product}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nThe refund record was still written. Revoke or restore this order by hand.`);
    }
  } catch (err) {
    console.warn("stripe-webhook: order call error", String(err));
  }
}

/**
 * Best-effort alert email so a paid session that can't be forwarded to Modal
 * doesn't go unnoticed. Never throws — a failure here must not affect the
 * webhook's response to Stripe (which controls retry behavior).
 */
async function alertOperator(subject, detail) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  const to = Netlify.env.get("ALERT_EMAIL_TO");
  if (!apiKey || !to) {
    console.error(`stripe-webhook: operator alert not sent (RESEND_API_KEY or ALERT_EMAIL_TO unset): ${subject}`);
    return;
  }

  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(ALERT_TIMEOUT_MS),
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiKey}`,
      },
      body: JSON.stringify({
        from: ALERT_FROM_ADDRESS,
        to: [to],
        subject: `[purplelink.llc] ${subject}`,
        text: detail,
      }),
    });
    if (!resp.ok) console.error(`stripe-webhook: operator alert failed (${resp.status}): ${subject}\n${detail}`);
  } catch (err) {
    // Never throws (alerting must not break the webhook), but the log keeps the detail when the email cannot.
    console.error(`stripe-webhook: operator alert errored (${String(err).slice(0, 120)}): ${subject}\n${detail}`);
  }
}

// ModernTex license keys: `MTX1-` + Crockford-Base32(4-byte nonce ‖ 64-byte Ed25519
// signature over "ModernTexLicenseV1" + nonce). Verified entirely offline in the app against
// the matching public key baked into LicenseKey.swift — this MUST stay byte-for-byte
// identical to that file's scheme, since it is the only issuer of a real key. The private key
// lives only in MODERNTEX_LICENSE_PRIVATE_KEY (Netlify production env) and this Mac's login
// Keychain; it is never logged, returned, or committed.
const MTX_LICENSE_PUBLIC_KEY_B64 = "2bJapUgUz0FhlnCVgEnPUGOdr6TE8swfvdqHkB/6cBM=";
const MTX_LICENSE_DOMAIN = Buffer.from("ModernTexLicenseV1", "utf8");
const CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

function crockfordBase32Encode(buf) {
  let bits = 0n, bitCount = 0, out = "";
  for (const byte of buf) {
    bits = (bits << 8n) | BigInt(byte);
    bitCount += 8;
    while (bitCount >= 5) {
      bitCount -= 5;
      out += CROCKFORD_ALPHABET[Number((bits >> BigInt(bitCount)) & 0x1fn)];
    }
  }
  if (bitCount > 0) out += CROCKFORD_ALPHABET[Number((bits << BigInt(5 - bitCount)) & 0x1fn)];
  return out;
}

/**
 * Signs one new, unique license key, or null if the private key isn't configured (never
 * throws — a signing failure must not break checkout delivery of the download itself).
 */
export function issueModernTexLicense(sessionId, index) {
  const privB64 = Netlify.env.get("MODERNTEX_LICENSE_PRIVATE_KEY");
  if (!privB64) return null;
  try {
    const privateKey = ed25519PrivateKeyFromSeed(privB64);
    // With a session id the nonce is derived from it, so the same purchase always yields the same key
    // (the success page, the email and recovery then all agree). Any nonce verifies in the app.
    const nonce = sessionId
      ? createHmac("sha256", Buffer.from(privB64, "base64")).update(index === undefined ? `nonce|moderntex|${sessionId}` : `nonce|moderntex|${sessionId}|${index}`).digest().subarray(0, 4)
      : randomBytes(4);
    const signature = edSign(null, Buffer.concat([MTX_LICENSE_DOMAIN, nonce]), privateKey);
    const body = crockfordBase32Encode(Buffer.concat([nonce, signature]));
    const groups = body.match(/.{1,5}/g) ?? [];
    return "MTX1-" + groups.join("-");
  } catch (err) {
    return null;
  }
}


/**
 * Every license key a paid session is entitled to, as [{ slug, label, key }]. ModernTex has its own scheme
 * (MTX1); Penpause and Legroom share PurplelinkLicenseV1 (netlify/lib/license.mjs). Keyfeel (KFL1) and
 * Tapefolio (TFL1), Panely (PNL1) and Summonly (SML1) each have their own scheme, keyed on the buyer's address, and are added by the caller. The Mac
 * Suite entitles all of them; a custom bundle (`apps` = its chosen parts, comma-separated) entitles only those. Keys are derived from the session id, so every caller gets the same key.
 * An entry is left out, never faked, when its signing secret is not configured.
 */
export function licenseKeysForSession(productKey, sessionId, { seats = 0, apps = "", addons = "" } = {}) {
  const out = [];
  // What the purchase entitles: the whole Suite, the chosen parts of a custom bundle, or the single app.
  const parts = entitledParts(productKey, { apps, addons });
  if (productKey === "moderntex-seats") {
    // One key per seat, each from its own index so the keys differ yet stay the same for a given purchase.
    // Slug "moderntex-seat" (not "moderntex") so the recovery email lists them with the other session keys.
    const n = Number.isInteger(seats) && seats > 0 ? Math.min(seats, 500) : 0;
    for (let i = 0; i < n; i++) {
      const key = issueModernTexLicense(sessionId, i);
      if (key) out.push({ slug: "moderntex-seat", label: `ModernTex seat ${i + 1}`, key });
    }
    return out;
  }
  if (productKey === "moderntex" || parts.has("moderntex")) {
    const key = issueModernTexLicense(sessionId);
    if (key) out.push({ slug: "moderntex", label: "ModernTex", key });
  }
  const seedB64 = Netlify.env.get("PURPLELINK_LICENSE_PRIVATE_KEY");
  // PURPLELINK_LICENSE_PUBLIC_KEY is only ever set by tests; production uses the key baked into license.mjs.
  const publicB64 = Netlify.env.get("PURPLELINK_LICENSE_PUBLIC_KEY") || undefined;
  const licensedSlugs = isBundleProduct(productKey) || addonPartsOf(productKey, { addons }).length ? Object.keys(LICENSED_PRODUCTS).filter((x) => parts.has(x)) : licensedSlugsFor(productKey);
  for (const slug of licensedSlugs) {
    const key = issueLicense(slug, { sessionId, seedB64, publicB64 });
    if (key) out.push({ slug, label: LICENSED_PRODUCTS[slug].label, key });
  }
  return out;
}

/**
 * ModernTex buyers write papers, so the purchase email carries one plain line about Paper Review and the
 * early-reviewer code PRSTART (Stripe: 100% off Standard and Standard + Journal Pack, first-time customers,
 * 20 uses, expires 2026-12-15). Single ModernTex copies only. The line drops out after the code expires.
 */
export const PRSTART_LAST_DAY_MS = Date.UTC(2026, 11, 15, 23, 59, 59);
export function paperReviewOffer(productKey, nowMs = Date.now()) {
  if (productKey !== "moderntex" || nowMs > PRSTART_LAST_DAY_MS) return { text: "", html: "" };
  const url = `${SITE_ORIGIN}/tools/paper-review/?utm_source=moderntex`;
  const line =
    "If you also want a second look at a manuscript before you submit it, Paper Review checks the references and the " +
    "claims and gives you a written report. The code PRSTART makes a first Standard review free at checkout " +
    "(20 codes in all, until December 15), and the free preview needs no code.";
  return { text: `${line}\n${url}\n\n`, html: `<p>${line} <a href="${url}">Open Paper Review</a>.</p>` };
}

// Holiday 2026: the app download emails carry one line about the printable 2027 photo calendars until January 15,
// when a calendar stops being a sensible gift. Ben approved this exact text on 2026-10-31 (photo-arm plan, idea 3).
// Stop rule: no calendar sale by December 10 means this line comes out early.
export const CALENDAR_LINE_LAST_DAY_MS = Date.UTC(2027, 0, 15, 23, 59, 59);
const CALENDAR_LINE_PRODUCTS = new Set(["moderntex", "moderntex-seats", "outbound-veil", "legroom", "keyfeel", "tapefolio", "lenscrib", "lenses", "nee",
  "panely", "summonly", "app-suite", "bundle-2", "bundle-3", "bundle-4"]);

export function calendarOffer(productKey, nowMs = Date.now()) {
  if (!CALENDAR_LINE_PRODUCTS.has(productKey) || nowMs > CALENDAR_LINE_LAST_DAY_MS) return { text: "", html: "" };
  const url = `${SITE_ORIGIN}/photography/calendars/?utm_source=app-email&utm_medium=email&utm_campaign=holiday-2026&utm_content=app-email-calendars`;
  const line =
    "If you need a small gift this season: I also make printable 2027 wall calendars from my travel photographs " +
    "(Iceland, Japan, Switzerland and four more), $7 each or all seven for $19.";
  return { text: `${line}\n${url}\n\n`, html: `<p>${line} <a href="${url}">See the calendars</a>.</p>` };
}

/**
 * Email the buyer the link that reopens their download page. Stripe's own
 * receipt carries no such link, so a buyer who closed the success tab before
 * it loaded would otherwise hold only a charge and no way back to the file.
 * The session id in the URL is the same bearer token the success page uses;
 * the download function re-checks payment on every request, so the link is
 * safe to keep. Returns true on send. Never throws — a failure here must not
 * change the response to Stripe — but it does alert the operator, because a
 * paid buyer with neither the page nor the email is exactly what the alert
 * exists for.
 */
async function emailDownloadLink(to, sessionId, productKey, { seats = 0, apps = "", addons = "", buyerCode = null, referralLink = "", newsletter = "", porchlight = null } = {}) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  const entry = BLOB_DELIVERED_PRODUCTS.get(productKey);
  if (!apiKey || !to || !entry) {
    if (!apiKey && to) console.error(`stripe-webhook: RESEND_API_KEY unset, download email not sent for session ${sessionId}`);
    return false;
  }
  if (productKey === "porchlight") return emailPorchlightPurchase(to, sessionId, apiKey, porchlight);
  if (productKey === "vitae") return emailVitaePurchase(to, sessionId, apiKey, { buyerCode, referralLink, newsletter });
  const link = `${SITE_ORIGIN}${entry.successPath}?session_id=${encodeURIComponent(sessionId)}`;
  // Every app that needs a key: each runs free for 7 days from first launch, then a license key unlocks it
  // for good, offline, no account. A signing failure (missing secret, transient error) must not block the
  // download email, so a missing key is simply left out and the buyer still gets the link.
  const isSuite = productKey === "app-suite";
  const isBundle = isBundleProduct(productKey);
  const parts = entitledParts(productKey, { apps, addons });
  const bundleParts = isBundle ? bundlePartsOf({ product: productKey, apps }) : [];
  const addonParts = addonPartsOf(productKey, { addons });
  const keys = licenseKeysForSession(productKey, sessionId, { seats, apps, addons });
  const isSeats = productKey === "moderntex-seats";
  const keyHint = (k) => (k.slug === "moderntex" ? `"Enter license key" (older trial copies say "Have a license key?")` : `"Enter license key"`);
  const licenseTextBlock = isSeats && keys.length
    ? `\nYour ${keys.length} ModernTex license keys. Give one key to each person (every copy runs free for 7 days, then asks for a key):\n` +
      keys.map((k, i) => `${i + 1}. ${k.key}`).join("\n") +
      `\n\nIn ModernTex choose "Enter license key" and paste one key. It unlocks that Mac for good, with no account. The same keys are on your download page.\n\n`
    : keys.length
    ? `\n${keys.length > 1 ? "Your license keys" : "Your license key"} (each app runs free for 7 days, then asks for its key):\n` +
      keys.map((k) => `${k.label}: ${k.key}`).join("\n") +
      `\n\nPaste a key into the matching app (${keys.map((k) => `${k.label}: ${keyHint(k)}`).join("; ")}). ` +
      `It unlocks that app for good, with no account. The same keys are on your download page.\n\n`
    : "";
  const licenseHtmlBlock = isSeats && keys.length
    ? `<p>Your ${keys.length} ModernTex license keys. Give one key to each person (every copy runs free for 7 days, then asks for a key):</p>` +
      `<ol>${keys.map((k) => `<li style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${k.key}</li>`).join("")}</ol>` +
      `<p>In ModernTex choose &quot;Enter license key&quot; and paste one key. It unlocks that Mac for good, with no account. The same keys are on your download page.</p>`
    : keys.length
    ? `<p>${keys.length > 1 ? "Your license keys" : "Your license key"} (each app runs free for 7 days, then asks for its key):</p>` +
      keys.map((k) => `<p>${k.label}<br><span style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${k.key}</span></p>`).join("") +
      `<p>Paste a key into the matching app (${keys.map((k) => `${k.label}: ${keyHint(k).replace(/"/g, "&quot;")}`).join("; ")}). ` +
      `It unlocks that app for good, with no account. The same keys are on your download page.</p>`
    : "";
  // ModernTex and Legroom: one plain request for a one-line review. No link, no tracking.
  const reviewApp = productKey === "moderntex" ? "ModernTex" : productKey === "legroom" ? "Legroom" : null;
  const reviewAsk = reviewApp
    ? `If ${reviewApp} is useful, reply to this email with one sentence about what you use it for. ` +
      "With your permission I may quote it on the product page, first name and field only."
    : "";
  const reviewTextBlock = reviewApp ? `${reviewAsk}\n\n` : "";
  const prOffer = paperReviewOffer(productKey);
  const calOffer = calendarOffer(productKey);
  const xsOffer = crossSellOffer(buyerCode);
  const refOffer = referralText(referralLink);
  if (refOffer.text) refOffer.text += "\n\n";
  // Buyers the purchase did not put on the newsletter (Managed Payments hides the notice; opt-out not allowed where
  // they live) get one line with a signed opt-in link. Never breaks the email.
  let nlOffer = { text: "", html: "" };
  try { nlOffer = newsletterOptinOffer(to, Netlify.env.get("SUBSCRIBE_SECRET"), newsletter); } catch (_) { /* no line */ }
  const reviewHtmlBlock = reviewApp ? `<p>${reviewAsk}</p>` : "";
  // Mac Suite: say what is on the page, since one link carries eleven things.
  const suiteText = isSuite
    ? `That page has eleven things: the ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses and ModernPaper downloads, and your Vitae key ` +
      `(for life; in Vitae open Settings, then License, paste it and click Unlock). The Vitae app is a download from the same page.\n\n`
    : "";
  const suiteHtml = isSuite
    ? `<p>That page has eleven things: the ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses and ModernPaper downloads, and your Vitae key ` +
      `(for life; in Vitae open Settings, then License, paste it and click Unlock). The Vitae app is a download from the same page.</p>`
    : "";
  // Custom bundle: name the chosen parts, and say that the page lists those and nothing else.
  const bundleVitae = bundleParts.includes("vitae-plus");
  const bundleApps = bundleParts.filter((x) => x !== "vitae-plus");
  const bundleLine = isBundle && bundleParts.length
    ? `Your bundle: ${partsSentence(bundleParts)}. That page has ` +
      (bundleApps.length ? `the ${partsSentence(bundleApps)} download${bundleApps.length > 1 ? "s" : ""}` : "") +
      (bundleVitae ? `${bundleApps.length ? " and " : ""}your lifetime Vitae key (in Vitae open Settings, then License, paste it and click Unlock; the Vitae app is a download from the same page)` : "") +
      "."
    : "";
  // A second app added at checkout (25% off): say so once, and that the page carries both.
  const addonLine = addonParts.length
    ? `Your order also includes ${partsSentence(addonParts)}, added at checkout. That page has the ${partsSentence([productKey, ...addonParts])} download${addonParts.length > 0 ? "s" : ""} and each app's license key below.`
    : "";
  const bundleText = bundleLine ? `${bundleLine}\n\n` : addonLine ? `${addonLine}\n\n` : "";
  const bundleHtml = bundleLine ? `<p>${bundleLine}</p>` : addonLine ? `<p>${addonLine}</p>` : "";
  // Penpause: the one step new users trip on is macOS Accessibility, so point at the setup guide.
  const startUrl = `${SITE_ORIGIN}/penpause/start/`;
  const startText = productKey === "outbound-veil"
    ? `New to it? The first ten minutes, including the macOS Accessibility permission:\n${startUrl}\n\n`
    : "";
  const startHtml = productKey === "outbound-veil"
    ? `<p>New to it? <a href="${startUrl}">The first ten minutes</a>, including the macOS Accessibility permission.</p>`
    : "";
  // Keyfeel: the one step new users trip on is the macOS Input Monitoring permission, so say what it is for
  // (and what the app does not read) in the email too. Also sent to Suite buyers, who get the app with it.
  const keyfeelLicense = parts.has("keyfeel") ? issueKeyfeelLicense(to) : null;
  const keyfeelLicenseText = keyfeelLicense
    ? `Your Keyfeel license key (in Keyfeel, choose Enter License Key and paste it):\n${keyfeelLicense}\n\n` +
      `It unlocks Keyfeel for good. No account, and it works offline.\n\n`
    : "";
  const keyfeelLicenseHtml = keyfeelLicense
    ? `<p>Your Keyfeel license key (in Keyfeel, choose Enter License Key and paste it):</p>` +
      `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${keyfeelLicense}</p>` +
      `<p>It unlocks Keyfeel for good. No account, and it works offline.</p>`
    : "";
  const keyfeelText = keyfeelLicenseText + (parts.has("keyfeel")
    ? `Keyfeel needs the macOS Input Monitoring permission, which is how it hears that a key was pressed. ` +
      `It reads which key, never the characters you type. macOS asks the first time you open it; ` +
      `the permission is under System Settings, Privacy & Security, Input Monitoring.\n\n`
    : "");
  const keyfeelHtml = keyfeelLicenseHtml + (parts.has("keyfeel")
    ? `<p>Keyfeel needs the macOS Input Monitoring permission, which is how it hears that a key was pressed. ` +
      `It reads which key, never the characters you type. macOS asks the first time you open it; ` +
      `the permission is under System Settings, Privacy &amp; Security, Input Monitoring.</p>`
    : "");
  // Tapefolio: its key is derived from the buyer's address (its own scheme, like Keyfeel's). The one thing new users
  // wonder about is the wait on the first run, so say it here too. Also sent to Suite buyers, who get the app with it.
  const tapefolioLicense = parts.has("tapefolio") ? issueTapefolioLicense(to) : null;
  const tapefolioLicenseText = tapefolioLicense
    ? `Your Tapefolio license key (in Tapefolio, choose Enter License Key and paste it):\n${tapefolioLicense}\n\n` +
      `It unlocks Tapefolio on up to two of your Macs. No account, and it works offline.\n\n`
    : "";
  const tapefolioLicenseHtml = tapefolioLicense
    ? `<p>Your Tapefolio license key (in Tapefolio, choose Enter License Key and paste it):</p>` +
      `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${tapefolioLicense}</p>` +
      `<p>It unlocks Tapefolio on up to two of your Macs. No account, and it works offline.</p>`
    : "";
  const tapefolioText = tapefolioLicenseText + (parts.has("tapefolio")
    ? `Tapefolio needs macOS 26 or later on an Apple silicon Mac. The first time each model runs on a Mac, it can take a few minutes ` +
      `while macOS prepares it for the Neural Engine; that wait happens once for each model. Your files stay on your Mac. Tapefolio will mishear ` +
      `some words and mislabel some speakers, so check any quoted text against the recording.\n\n`
    : "");
  const tapefolioHtml = tapefolioLicenseHtml + (parts.has("tapefolio")
    ? `<p>Tapefolio needs macOS 26 or later on an Apple silicon Mac. The first time each model runs on a Mac, it can take a few minutes ` +
      `while macOS prepares it for the Neural Engine; that wait happens once for each model. Your files stay on your Mac. Tapefolio will mishear ` +
      `some words and mislabel some speakers, so check any quoted text against the recording.</p>`
    : "");
  // Panely and Summonly: keys from the buyer's address (their own schemes, like Tapefolio's). Each app has one permission
  // new users meet first, so the email says what it is and why.
  const panelyLicense = parts.has("panely") ? issuePanelyLicense(to) : null;
  const summonlyLicense = parts.has("summonly") ? issueSummonlyLicense(to) : null;
  const keyBlock = (name, key) => ({
    text: `Your ${name} license key (in ${name}, choose Enter License Key and paste it):\n${key}\n\nIt unlocks ${name} on up to two of your Macs. No account, and it works offline.\n\n`,
    html: `<p>Your ${name} license key (in ${name}, choose Enter License Key and paste it):</p>` +
      `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${key}</p>` +
      `<p>It unlocks ${name} on up to two of your Macs. No account, and it works offline.</p>`,
  });
  const panelyNote = "Panely needs the macOS Accessibility permission, which is how it moves other apps' windows. macOS asks the first time you snap a window; " +
    "the permission is under System Settings, Privacy & Security, Accessibility. Panely reads window positions and titles, never what is inside a window.";
  const summonlyNote = "Summonly indexes file names and the start of text files in the folders you choose, on your Mac. macOS asks before Summonly can read Desktop, Documents and Downloads. " +
    "The first index takes a few minutes in the background. Nothing leaves your Mac, and clipboard history skips password managers.";
  const panelyText = (panelyLicense ? keyBlock("Panely", panelyLicense).text : "") + (parts.has("panely") ? panelyNote + "\n\n" : "");
  const panelyHtml = (panelyLicense ? keyBlock("Panely", panelyLicense).html : "") + (parts.has("panely") ? `<p>${panelyNote.replace(/&/g, "&amp;")}</p>` : "");
  const summonlyText = (summonlyLicense ? keyBlock("Summonly", summonlyLicense).text : "") + (parts.has("summonly") ? summonlyNote + "\n\n" : "");
  const summonlyHtml = (summonlyLicense ? keyBlock("Summonly", summonlyLicense).html : "") + (parts.has("summonly") ? `<p>${summonlyNote}</p>` : "");
  // Lenscrib is sold on its own (not in the Suite or a bundle), so it is keyed on the product, not on `parts`. Its key comes
  // from the buyer's address (its own scheme, like Tapefolio's). The model download is the first thing new users meet.
  const isLenscrib = productKey === "lenscrib";
  const lenscribLicense = isLenscrib ? issueLenscribLicense(to) : null;
  const lenscribKey = lenscribLicense ? keyBlock("Lenscrib", lenscribLicense) : { text: "", html: "" };
  const lenscribNote = "Lenscrib needs macOS 14 or later on an Apple silicon Mac. The first time you use it, it downloads its vision model from Hugging Face, " +
    "about 3 GB, so the first run waits for it; after that it runs on your Mac. Your photos stay on your Mac. The model can be wrong: it guesses species and places, " +
    "so read every field before you save.";
  const lenscribText = lenscribKey.text + (isLenscrib ? lenscribNote + "\n\n" : "");
  const lenscribHtml = lenscribKey.html + (isLenscrib ? `<p>${lenscribNote}</p>` : "");
  // Lenses: its key is in the generic keys block (shared PurplelinkLicenseV1 scheme, LN1), so this is the one practical note.
  // It goes to anyone whose purchase includes Lenses: the app itself, the Suite, or a custom bundle that has it.
  const isLenses = productKey === "lenses" || parts.has("lenses");
  const lensesNote = "Lenses needs macOS 14 or later on an Apple silicon Mac. It is a menu bar app. Settings, General has a switch to open it at login. " +
    "Lenses has no account and sends nothing about your displays; the only network request it makes is the update check.";
  const lensesText = isLenses ? lensesNote + "\n\n" : "";
  const lensesHtml = isLenses ? `<p>${lensesNote}</p>` : "";
  // Née's key is in the generic keys block above (shared PurplelinkLicenseV1 scheme), so this is only the one practical
  // note: how the ring opens and what it asks for. It goes to anyone whose purchase includes Née: the app itself, the
  // Suite, or a custom bundle that has it.
  const isNee = productKey === "nee" || parts.has("nee");
  const neeNote = "Née needs macOS 14 or later. Start dragging files in Finder, then hold Option: the ring opens at the pointer, and a drop on a slice saves the result next to the original. " +
    "It needs no Accessibility or Input Monitoring permission. Transcription asks for Speech Recognition permission the first time, and runs on your Mac. Your files are not uploaded.";
  const neeText = isNee ? neeNote + "\n\n" : "";
  const neeHtml = isNee ? `<p>${neeNote}</p>` : "";
  // ModernPaper: its key is in the generic keys block above (shared PurplelinkLicenseV1 scheme, MP1), so this is the one
  // practical note. It goes to anyone whose purchase includes ModernPaper: the app itself, the Suite, or a custom bundle that has it.
  const isModernPaper = productKey === "modernpaper" || parts.has("modernpaper");
  const mpNote = "ModernPaper needs macOS 14 or later. It runs free for 7 days from the first time you open it. After that, reading, searching and read-aloud stay free, " +
    "and saving annotations, forms, page tools, redaction and the Claude panel (which uses your own API key) need your key: choose Enter License Key and paste it.";
  const mpText = isModernPaper ? mpNote + "\n\n" : "";
  const mpHtml = isModernPaper ? `<p>${mpNote}</p>` : "";
  const text =
    `Thanks for buying ${entry.name}.\n\n` +
    `Your download page:\n${link}\n\n` +
    startText +
    suiteText +
    bundleText +
    keyfeelText +
    tapefolioText +
    lenscribText +
    lensesText +
    neeText +
    mpText +
    panelyText +
    summonlyText +
    licenseTextBlock +
    `Keep this email: the link keeps working and always hands you the newest version.\n\n` +
    `Questions or trouble downloading: reply to this email.\n\n` +
    `One question, if you have a moment: where did you first hear about ${entry.name}? A one-word reply is plenty.\n\n` +
    reviewTextBlock +
    prOffer.text +
    calOffer.text +
    xsOffer.text +
    refOffer.text +
    nlOffer.text +
    `Purplelink LLC, Atlanta, Georgia`;
  const html =
    `<p>Thanks for buying ${entry.name}.</p>` +
    `<p><a href="${link}">Open your download page</a></p>` +
    startHtml +
    suiteHtml +
    bundleHtml +
    keyfeelHtml +
    tapefolioHtml +
    lenscribHtml +
    lensesHtml +
    neeHtml +
    mpHtml +
    panelyHtml +
    summonlyHtml +
    licenseHtmlBlock +
    `<p>Keep this email: the link keeps working and always hands you the newest version.</p>` +
    `<p>Questions or trouble downloading: reply to this email.</p>` +
    `<p>One question, if you have a moment: where did you first hear about ${entry.name}? A one-word reply is plenty.</p>` +
    reviewHtmlBlock +
    prOffer.html +
    calOffer.html +
    xsOffer.html +
    refOffer.html +
    nlOffer.html +
    `<p>Purplelink LLC, Atlanta, Georgia</p>`;
  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(RESEND_TIMEOUT_MS),
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({
        from: ORDER_FROM_ADDRESS,
        reply_to: ORDER_REPLY_TO,
        to: [to],
        subject: `Your ${entry.name.replace(/^the\s+/i, "")} download`,
        text,
        html,
      }),
    });
    if (resp.ok) return true;
    await alertOperator(
      "Download email failed for a paid order",
      `session_id=${sessionId}\nproduct=${productKey}\nemail=${to}\nresend_status=${resp.status}\n` +
        `Send the buyer this link by hand: ${link}`,
    );
  } catch (err) {
    await alertOperator(
      "Download email failed for a paid order",
      `session_id=${sessionId}\nproduct=${productKey}\nemail=${to}\nerror=${String(err)}\n` +
        `Send the buyer this link by hand: ${link}`,
    );
  }
  return false;
}

/**
 * Email a porchlight buyer the key, a link that fills it into the app, and the download page. No offers of anything
 * else. Without a key (no signing secret) the email still goes, and the operator is told. Never throws.
 */
async function emailPorchlightPurchase(to, sessionId, apiKey, grant) {
  const link = `${SITE_ORIGIN}/porchlight/success/?session_id=${encodeURIComponent(sessionId)}`;
  const key = grant?.day != null ? signPorchlightKey(grant.purchase, grant.day) : null;
  if (!key) {
    await alertOperator("A paid order was emailed without its key",
      `session_id=${sessionId}\nproduct=porchlight\nemail=${to}\n\nCheck PORCHLIGHT_LICENSE_PRIVATE_KEY and PORCHLIGHT_PURCHASE_SECRET. ` +
        `Once it is fixed, the buyer's page records the year and shows the key: ${link}`);
  }
  const openLink = key ? `porchlight://key/${key}` : "";
  const steps = [
    "Open it. The first time, it asks you four short questions.",
    key ? "In the app, open Settings and privacy, press Your plan, then press Enter your key. Paste your key and press Use this key." : "Your key is not in this email. We will send it, or you can reply and ask.",
  ];
  const facts = key
    ? `Use the same key on every Mac at home. It is paid until ${paidUntilText(grant.day)}. ${PORCHLIGHT_ONE_TIME_LINE}`
    : PORCHLIGHT_ONE_TIME_LINE;
  const refund = "If you want your money back, reply within 14 days of purchase. You do not need to give a reason.";
  const text =
    `Thank you for buying ${PORCHLIGHT_NAME}.\n\n` +
    (key ? `Your key:\n${key}\n\nAfter you install the app, this link fills in the key for you:\n${openLink}\n\n` : "") +
    `1. Download ${PORCHLIGHT_NAME} from your page: ${link}\n` +
    steps.map((s, i) => `${i + 2}. ${s}`).join("\n") + `\n\n${facts}\n\n${refund}\nQuestions: reply to this email.\n\n` +
    `Purplelink LLC, Atlanta, Georgia`;
  const html =
    `<p>Thank you for buying ${PORCHLIGHT_NAME}.</p>` +
    (key ? `<p>Your key:<br><span style="font-family: ui-monospace, monospace; font-size: 16px; letter-spacing: 0.5px;">${key}</span></p>` +
      `<p>After you install the app, <a href="${openLink}">this link fills in the key for you</a>.</p>` : "") +
    `<ol><li><a href="${link}">Open your download page</a> and download ${PORCHLIGHT_NAME}.</li>` +
    steps.map((s) => `<li>${s}</li>`).join("") + `</ol>` +
    `<p>${facts}</p><p>${refund}</p><p>Questions: reply to this email.</p><p>Purplelink LLC, Atlanta, Georgia</p>`;
  const failed = (why) => alertOperator("Download email failed for a paid order",
    `session_id=${sessionId}\nproduct=porchlight\nemail=${to}\n${why}\nSend the buyer this link by hand: ${link}`);
  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(RESEND_TIMEOUT_MS),
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ from: ORDER_FROM_ADDRESS, reply_to: ORDER_REPLY_TO, to: [to], subject: `Your ${PORCHLIGHT_NAME} key`, text, html }),
    });
    if (resp.ok) return true;
    await failed(`resend_status=${resp.status}`);
  } catch (err) {
    await failed(`error=${String(err)}`);
  }
  return false;
}

/**
 * Email a Vitae Plus buyer the success link and the recovery page. The session id in the
 * link is the same bearer token the success page uses; vitae-license.mjs re-checks the
 * subscription every time it issues a key, so the link is safe to keep. Never throws.
 */
async function emailVitaePlusLink(to, sessionId) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  if (!apiKey || !to || !sessionId) {
    if (!apiKey && to) console.error(`stripe-webhook: RESEND_API_KEY unset, vitae plus email not sent for session ${sessionId}`);
    return false;
  }
  const link = `${SITE_ORIGIN}/vitae/plus/success/?session_id=${encodeURIComponent(sessionId)}`;
  const recover = `${SITE_ORIGIN}/vitae/plus/recover/`;
  const text =
    `Thanks for subscribing to Vitae Plus.\n\n` +
    `Your key is on this page, and the page gives you a current key whenever you open it:\n${link}\n\n` +
    `In Vitae, open Settings, then License (called Vitae Plus before version 1.16), paste the key and click Unlock. Vitae renews the key by itself while the subscription is active.\n\n` +
    `Lost the key later, or moving to a new Mac? Ask for it again at ${recover}\n\n` +
    `To cancel, use Manage Subscription in Settings > License (called Vitae Plus before version 1.16), or reply to this email.\n\n` +
    `Purplelink LLC, Atlanta, Georgia`;
  const html =
    `<p>Thanks for subscribing to Vitae Plus.</p>` +
    `<p><a href="${link}">Open the page with your key</a>. It gives you a current key whenever you open it.</p>` +
    `<p>In Vitae, open Settings, then License (called Vitae Plus before version 1.16), paste the key and click Unlock. Vitae renews the key by itself while the subscription is active.</p>` +
    `<p>Lost the key later, or moving to a new Mac? <a href="${recover}">Ask for it again</a>.</p>` +
    `<p>To cancel, use Manage Subscription in Settings &gt; License (called Vitae Plus before version 1.16), or reply to this email.</p>` +
    `<p>Purplelink LLC, Atlanta, Georgia</p>`;
  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(RESEND_TIMEOUT_MS),
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({
        from: ORDER_FROM_ADDRESS,
        reply_to: ORDER_REPLY_TO,
        to: [to],
        subject: "Your Vitae Plus key",
        text,
        html,
      }),
    });
    if (resp.ok) return true;
    await alertOperator("Vitae Plus email failed", `session_id=${sessionId}\nemail=${to}\nresend_status=${resp.status}\nSend the buyer: ${link}`);
  } catch (err) {
    await alertOperator("Vitae Plus email failed", `session_id=${sessionId}\nemail=${to}\nerror=${String(err)}\nSend the buyer: ${link}`);
  }
  return false;
}

/**
 * Email a Vitae buyer (one-time $24.99) the page with the lifetime key and the recovery page. Same bearer-token link as
 * the old Vitae Plus email: vitae-license.mjs re-checks payment and refunds every time the page asks for the key, so
 * the link is safe to keep. The key itself is not in the email (it is signed on request, like the Suite's Vitae key).
 * Never throws; a failed send alerts the operator, because a paid buyer with neither page nor email is what the alert is for.
 */
async function emailVitaePurchase(to, sessionId, apiKey, { buyerCode = null, referralLink = "", newsletter = "" } = {}) {
  const link = `${SITE_ORIGIN}/vitae/plus/success/?session_id=${encodeURIComponent(sessionId)}`;
  const recover = `${SITE_ORIGIN}/vitae/plus/recover/`;
  // The same closing offers every other purchase email carries (the buyer's cross-sell code was issued for this order, so it
  // must reach them), each of which never breaks the email.
  const xsOffer = crossSellOffer(buyerCode);
  const refOffer = referralText(referralLink);
  if (refOffer.text) refOffer.text += "\n\n";
  let nlOffer = { text: "", html: "" };
  try { nlOffer = newsletterOptinOffer(to, Netlify.env.get("SUBSCRIBE_SECRET"), newsletter); } catch (_) { /* no line */ }
  const text =
    `Thanks for buying Vitae.\n\n` +
    `Your license key is on this page, and the page gives you the key whenever you open it:\n${link}\n\n` +
    `In Vitae, open Settings, then License, paste the key and click Unlock. ` +
    `It unlocks Vitae for good, with all future updates. No account, and it works offline.\n\n` +
    `Don't have the app yet? Download it here: ${SITE_ORIGIN}/vitae/download\n\n` +
    `Lost the key later, or moving to a new Mac? Ask for it again at ${recover}\n\n` +
    `Questions: reply to this email.\n\n` +
    xsOffer.text +
    refOffer.text +
    nlOffer.text +
    `Purplelink LLC, Atlanta, Georgia`;
  const html =
    `<p>Thanks for buying Vitae.</p>` +
    `<p><a href="${link}">Open the page with your license key</a>. It gives you the key whenever you open it.</p>` +
    `<p>In Vitae, open Settings, then License, paste the key and click Unlock. ` +
    `It unlocks Vitae for good, with all future updates. No account, and it works offline.</p>` +
    `<p>Don't have the app yet? <a href="${SITE_ORIGIN}/vitae/download">Download it here</a>.</p>` +
    `<p>Lost the key later, or moving to a new Mac? <a href="${recover}">Ask for it again</a>.</p>` +
    `<p>Questions: reply to this email.</p>` +
    xsOffer.html +
    refOffer.html +
    nlOffer.html +
    `<p>Purplelink LLC, Atlanta, Georgia</p>`;
  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(RESEND_TIMEOUT_MS),
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ from: ORDER_FROM_ADDRESS, reply_to: ORDER_REPLY_TO, to: [to], subject: "Your Vitae license key", text, html }),
    });
    if (resp.ok) return true;
    await alertOperator("Download email failed for a paid order",
      `session_id=${sessionId}\nproduct=vitae\nemail=${to}\nresend_status=${resp.status}\nSend the buyer this link by hand: ${link}`);
  } catch (err) {
    await alertOperator("Download email failed for a paid order",
      `session_id=${sessionId}\nproduct=vitae\nemail=${to}\nerror=${String(err)}\nSend the buyer this link by hand: ${link}`);
  }
  return false;
}

/** Email a live-sheet subscriber their setup page. Same contract as the other senders. */
async function emailLiveSetupLink(to, sessionId, productKey) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  const entry = LIVE_PRODUCTS.get(productKey);
  if (!apiKey || !to || !entry) {
    if (!apiKey && to) console.error(`stripe-webhook: RESEND_API_KEY unset, live sheet email not sent for session ${sessionId}`);
    return false;
  }
  const link = `${SITE_ORIGIN}${entry.successPath}?session_id=${encodeURIComponent(sessionId)}`;
  const text =
    `Thanks for subscribing to ${entry.name}.\n\n` +
    `Set it up here (it takes a minute, and you can come back to change it):\n${link}\n\n` +
    `The page gives you one formula to paste into Google Sheets, or a link for Excel's From Web. ` +
    `The data refreshes on its own after that.\n\n` +
    `Your 7-day trial is free. The setup page also has a Manage or cancel button.\n\n` +
    `Questions: reply to this email.\n\nPurplelink LLC, Atlanta, Georgia`;
  const html =
    `<p>Thanks for subscribing to ${entry.name}.</p>` +
    `<p><a href="${link}">Open your setup page</a>. It takes a minute, and you can come back to change it.</p>` +
    `<p>The page gives you one formula to paste into Google Sheets, or a link for Excel's From Web. The data refreshes on its own after that.</p>` +
    `<p>Your 7-day trial is free. The setup page also has a Manage or cancel button.</p>` +
    `<p>Questions: reply to this email.</p><p>Purplelink LLC, Atlanta, Georgia</p>`;
  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(RESEND_TIMEOUT_MS),
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ from: ORDER_FROM_ADDRESS, reply_to: ORDER_REPLY_TO, to: [to],
        subject: `Set up ${entry.name}`, text, html }),
    });
    if (resp.ok) return true;
    await alertOperator("Live sheet setup email failed", `session_id=${sessionId}\nemail=${to}\nresend_status=${resp.status}\nSend the buyer: ${link}`);
  } catch (err) {
    await alertOperator("Live sheet setup email failed", `session_id=${sessionId}\nemail=${to}\nerror=${String(err)}\nSend the buyer: ${link}`);
  }
  return false;
}

export default function handler(request, context) {
  return runWithAccount(async () => {
    const trace = {};
    try {
      return await handleStripeEvent(request, context, trace);
    } catch (err) {
      // An unexpected throw (a Blobs write, a parse) used to end as a bare 500 with no alert. Stripe still retries, but a
      // paid buyer stuck behind a lasting fault must reach the operator. Only paid-checkout events, to keep this quiet.
      console.error("stripe-webhook: unhandled error:", String(err).slice(0, 200));
      if (trace.sessionId) {
        await alertOperator("Webhook error while delivering a paid session",
          `session_id=${trace.sessionId}\nproduct=${trace.product || ""}\nevent=${trace.type}\nerror=${String(err).slice(0, 200)}\n\n` +
            `Stripe will retry this webhook. If it keeps failing, this buyer must be delivered by hand.`);
      }
      return jsonResponse(500, { error: "internal_error" });
    }
  });
}

// A paid buyer with no email address cannot be emailed; say so instead of finishing silently.
async function alertNoBuyerEmail(sessionId, product, link = "") {
  await alertOperator("Paid order has no buyer email",
    `session_id=${sessionId}\nproduct=${product}\n\nStripe gave no email address, so nothing was sent.` +
      (link ? ` The buyer's page, to send by hand: ${link}` : " Find the address in the Stripe dashboard and deliver by hand."));
}

async function handleStripeEvent(request, context, trace = {}) {
  if (request.method !== "POST") {
    return jsonResponse(405, { error: "method_not_allowed" });
  }

  // The old account's endpoint secret, and the new account's once STRIPE_WEBHOOK_SECRET_NEW is set (netlify/lib/stripe-account.mjs).
  const stripeSecrets = webhookSecrets();
  const backendSecret = Netlify.env.get("BACKEND_WEBHOOK_SECRET");
  if (stripeSecrets.length === 0 || !backendSecret) {
    return jsonResponse(500, {
      error: "misconfigured",
      detail: "STRIPE_WEBHOOK_SECRET or BACKEND_WEBHOOK_SECRET not set.",
    });
  }

  // Stripe signature verification requires the raw request body.
  // Capped before the signature check so an unsigned caller cannot make this buffer a multi-megabyte body.
  // Real events are tens of KB; 1 MB leaves a wide margin. Stripe retries a 413, and the cap is logged.
  const rawBody = await readBodyText(request, MAX_WEBHOOK_BYTES);
  if (rawBody === null) {
    console.error("stripe-webhook: body over the size cap, refused");
    return jsonResponse(413, { error: "too_large" });
  }
  const signature = request.headers.get("stripe-signature");
  const verified = stripeSecrets.find((s) => verifyStripeSignature(rawBody, signature, s.secret));
  if (!verified) {
    return jsonResponse(400, { error: "invalid_signature" });
  }
  // Calls to Stripe below use the key of the account whose endpoint signed this event.
  setRequestAccount(verified.account);

  let event;
  try {
    event = JSON.parse(rawBody);
  } catch (_) {
    return jsonResponse(400, { error: "invalid_json" });
  }

  // Lab plans: any change to the subscription (a portal cancel, a status change, the end) is only a nudge. Modal reads
  // the subscription from Stripe itself and applies it. Before the annual and Vitae Plus / digest handling below, so a lab
  // subscription never reaches the digest "subscribers" store logic.
  if ((event.type === "customer.subscription.updated" || event.type === "customer.subscription.deleted") &&
      LAB_PRODUCTS.has(event.data?.object?.metadata?.product || "")) {
    const sub = event.data.object;
    const res = await postModal("/lab/sync", { subscription_id: sub.id }, backendSecret);
    if (!res.ok) {
      await alertOperator(
        "Lab plan status not synced",
        `subscription_id=${sub.id}\nevent=${event.type}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`
      );
      return jsonResponse(502, { error: "modal_sync_failed", modal_status: res.status });
    }
    return jsonResponse(200, { status: "lab_synced", type: event.type, subscription_id: sub.id });
  }

  // Paper Review annual plan: a portal cancel, an undo, a status change or the end of the subscription.
  // Modal only records it; it never grants anything from a status. A foreign product is ignored.
  if (event.type === "customer.subscription.updated" ||
      (event.type === "customer.subscription.deleted" && event.data?.object?.metadata?.product === ANNUAL_PRODUCT)) {
    const sub = event.data?.object || {};
    if (sub.metadata?.product !== ANNUAL_PRODUCT) {
      return jsonResponse(200, { status: "ignored_foreign_product", type: event.type });
    }
    const status = event.type === "customer.subscription.deleted" ? "canceled" : (sub.status || "");
    const res = await postModal("/paper-review/annual-status", {
      subscription_id: sub.id,
      status,
      cancel_at_period_end: event.type === "customer.subscription.deleted" ? true : sub.cancel_at_period_end === true,
      current_period_end: periodEndOf(sub),
    }, backendSecret);
    if (!res.ok) {
      await alertOperator(
        "Annual plan status not recorded",
        `subscription_id=${sub.id}\nevent=${event.type}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`
      );
      return jsonResponse(502, { error: "modal_status_failed", modal_status: res.status });
    }
    return jsonResponse(200, { status: "annual_status_recorded", type: event.type, subscription_id: sub.id });
  }

  // A subscription invoice. Annual plan: only subscription_cycle renews (the first payment was registered by
  // checkout.session.completed). Lab plans: a cycle or an update nudges Modal to sync (it issues any monthly batch that
  // is due); the first invoice registers a plan that has no Checkout session (an invoice or purchase-order plan made in
  // the Dashboard).
  if (event.type === "invoice.paid") {
    const inv = event.data?.object || {};
    const reason = inv.billing_reason;
    if (reason !== "subscription_cycle" && reason !== "subscription_update" && reason !== "subscription_create") {
      return jsonResponse(200, { status: "ignored", type: event.type, billing_reason: reason || null });
    }
    const subId = subscriptionOfInvoice(inv);
    if (!subId) return jsonResponse(200, { status: "ignored_no_subscription", type: event.type });
    // The product, from the metadata snapshot on the invoice when it has one, else from the subscription.
    let product = inv.parent?.subscription_details?.metadata?.product || inv.subscription_details?.metadata?.product || "";
    if (!product) {
      const sub = await stripeGet(`/v1/subscriptions/${encodeURIComponent(subId)}`);
      if (!sub) {
        if (reason === "subscription_create") return jsonResponse(200, { status: "ignored", type: event.type, billing_reason: reason });
        await alertOperator("Plan renewal could not read the subscription",
          `subscription_id=${subId}\ninvoice=${inv.id || ""}\n\nStripe will retry this webhook.`);
        return jsonResponse(502, { error: "stripe_unreadable" });
      }
      product = sub.metadata?.product || "";
    }
    if (LAB_PRODUCTS.has(product)) {
      if (reason === "subscription_create") {
        const found = await stripeGet(`/v1/checkout/sessions?subscription=${encodeURIComponent(subId)}&limit=1`);
        if (!found) {
          await alertOperator("Lab plan first invoice could not look up its Checkout session",
            `subscription_id=${subId}\ninvoice=${inv.id || ""}\n\nStripe will retry this webhook.`);
          return jsonResponse(502, { error: "stripe_unreadable" });
        }
        if (found.data?.length) return jsonResponse(200, { status: "ignored_checkout_plan", subscription_id: subId });
        const res = await postModal("/lab/register", {
          subscription_id: subId, product, email: inv.customer_email || "", customer: idOf(inv.customer),
        }, backendSecret);
        if (!res.ok) {
          await alertOperator("Lab plan registration failed (invoice plan)",
            `subscription_id=${subId}\ninvoice=${inv.id || ""}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`);
          return jsonResponse(502, { error: "modal_register_failed", modal_status: res.status });
        }
        return jsonResponse(200, { status: "lab_registered", subscription_id: subId });
      }
      const res = await postModal("/lab/sync", { subscription_id: subId }, backendSecret);
      if (!res.ok) {
        await alertOperator("Lab plan sync failed",
          `subscription_id=${subId}\ninvoice=${inv.id || ""}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`);
        return jsonResponse(502, { error: "modal_sync_failed", modal_status: res.status });
      }
      return jsonResponse(200, { status: "lab_synced", subscription_id: subId });
    }
    if (reason !== "subscription_cycle") {
      return jsonResponse(200, { status: "ignored", type: event.type, billing_reason: reason });
    }
    if (product !== ANNUAL_PRODUCT) {
      return jsonResponse(200, { status: "ignored_foreign_product", type: event.type });
    }
    const res = await postModal("/paper-review/annual-renew", { subscription_id: subId }, backendSecret);
    if (!res.ok) {
      await alertOperator("Annual plan renewal failed",
        `subscription_id=${subId}\ninvoice=${inv.id || ""}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook.`);
      return jsonResponse(502, { error: "modal_renew_failed", modal_status: res.status });
    }
    return jsonResponse(200, { status: "annual_renewed", subscription_id: subId });
  }

  if (event.type === "customer.subscription.deleted") {
    const deletedProduct = event.data?.object?.metadata?.product || "";
    if (deletedProduct.startsWith(VITAE_PLUS_PREFIX)) {
      console.log("stripe-webhook: vitae plus subscription ended", deletedProduct);
      return jsonResponse(200, { status: "vitae_plus_acknowledged", product: deletedProduct, type: event.type });
    }
    const store = getStore("subscribers");
    const subscriptionId = event.data && event.data.object && event.data.object.id;
    // store.list() pages results; following the cursor matters once the
    // subscriber count crosses one page, or a downgrade-on-cancel for anyone
    // past page 1 would silently never fire (found 2026-09-21 CSP/backend audit).
    let cursor;
    let downgraded = false;
    do {
      const { blobs, cursor: nextCursor } = await store.list({ cursor });
      for (const b of blobs) {
        const raw = await store.get(b.key);
        if (!raw) continue;
        const record = JSON.parse(raw);
        if (record.stripe_subscription_id === subscriptionId) {
          record.tier = "free";
          await store.set(b.key, JSON.stringify(record));
          downgraded = true;
          break;
        }
      }
      cursor = nextCursor;
    } while (cursor && !downgraded);
    return jsonResponse(200, { status: downgraded ? "processed" : "subscriber_not_found", type: event.type });
  }

  // Full refunds and disputes: stop re-issuing this purchase's links and keys (netlify/lib/refunds.mjs).
  // A partial refund leaves access as it was.
  if (event.type === "charge.refunded") {
    const charge = event.data?.object || {};
    const pi = paymentIntentOf(charge);
    const full = charge.refunded === true || (charge.amount > 0 && charge.amount_refunded >= charge.amount);
    if (!full) return jsonResponse(200, { status: "partial_refund_ignored", type: event.type });
    const plan = await planOfCharge(charge);
    if (plan.unreadable) {
      // Not knowing whether this was a plan is not "not a plan": record the refund (download doors and order
      // registers read it), alert, and let Stripe retry.
      if (pi) await recordRevocation(pi, { reason: "refund", chargeId: charge.id || null, eventId: event.id || null });
      await alertOperator("Could not read Stripe during a full refund",
        `charge=${charge.id || ""}\npayment_intent=${pi || ""}\n\nStripe will retry this webhook. If it keeps failing, check whether this was a lab or annual plan and revoke it by hand.`);
      // A one-time order is still revoked now: it is found through its Checkout session, not the plan lookup that
      // failed, so a lasting read error (a 403 on invoice_payments) cannot leave a refunded order live.
      await orderRevokeOrRestore(pi, "revoke", "refund", backendSecret);
      return jsonResponse(502, { error: "stripe_unreadable" });
    }
    const planRefund = await revokePlanForCharge(plan, "refund", backendSecret);
    if (planRefund && !planRefund.ok) {
      if (pi) await recordRevocation(pi, { reason: "refund", chargeId: charge.id || null, eventId: event.id || null });
      return jsonResponse(502, { error: "modal_revoke_failed" });
    }
    if (!plan.subId) await orderRevokeOrRestore(pi, "revoke", "refund", backendSecret);
    if (!pi) return jsonResponse(200, { status: "ignored_no_payment_intent", type: event.type });
    await recordRevocation(pi, { reason: "refund", chargeId: charge.id || null, eventId: event.id || null });
    return jsonResponse(200, { status: "refund_recorded", payment_intent: pi });
  }
  if (event.type === "charge.dispute.created" || event.type === "charge.dispute.closed") {
    const dispute = event.data?.object || {};
    const pi = paymentIntentOf(dispute);
    if (event.type === "charge.dispute.created" && dispute.charge && currentSecretKey()) {
      const chargeRead = await stripeRead(`/v1/charges/${encodeURIComponent(idOf(dispute.charge))}`);
      const chargeObj = chargeRead.data;
      const plan = await planOfCharge(chargeObj);
      if (chargeRead.unreadable || plan.unreadable) {
        if (pi) await recordRevocation(pi, { reason: "dispute", chargeId: idOf(dispute.charge) || null, disputeId: dispute.id || null, eventId: event.id || null });
        await alertOperator("Could not read Stripe during a dispute",
          `dispute=${dispute.id || ""}\ncharge=${idOf(dispute.charge)}\n\nStripe will retry this webhook. If it keeps failing, check whether this was a lab or annual plan and revoke it by hand.`);
        await orderRevokeOrRestore((chargeObj && paymentIntentOf(chargeObj)) || pi, "revoke", "dispute", backendSecret, dispute.id || "");
        return jsonResponse(502, { error: "stripe_unreadable" });
      }
      const planDispute = await revokePlanForCharge(plan, "dispute", backendSecret, dispute.id || "");
      if (planDispute && !planDispute.ok) return jsonResponse(502, { error: "modal_revoke_failed" });
      if (!plan.subId) await orderRevokeOrRestore(paymentIntentOf(chargeObj) || pi, "revoke", "dispute", backendSecret, dispute.id || "");
    }
    if (event.type === "charge.dispute.closed" && dispute.status === "won" && dispute.charge && currentSecretKey()) {
      const chargeRead = await stripeRead(`/v1/charges/${encodeURIComponent(idOf(dispute.charge))}`);
      const chargeObj = chargeRead.data;
      const plan = await planOfCharge(chargeObj);
      if (chargeRead.unreadable || plan.unreadable) {
        await alertOperator("Could not read Stripe for a won dispute",
          `dispute=${dispute.id || ""}\ncharge=${idOf(dispute.charge)}\n\nStripe will retry this webhook. If it keeps failing, restore the plan or order by hand.`);
        return jsonResponse(502, { error: "stripe_unreadable" });
      }
      const planWon = await restorePlanForCharge(plan, dispute.id || "", backendSecret);
      if (planWon && !planWon.ok) return jsonResponse(502, { error: "modal_restore_failed" });
      if (!plan.subId) await orderRevokeOrRestore(paymentIntentOf(chargeObj) || pi, "restore", "won dispute", backendSecret, dispute.id || "");
    }
    if (!pi) return jsonResponse(200, { status: "ignored_no_payment_intent", type: event.type });
    if (event.type === "charge.dispute.created") {
      await recordRevocation(pi, { reason: "dispute", chargeId: dispute.charge || null, disputeId: dispute.id || null, eventId: event.id || null });
      return jsonResponse(200, { status: "dispute_recorded", payment_intent: pi });
    }
    // Closed: a won dispute restores access; a lost one keeps the record.
    const cleared = dispute.status === "won" ? await clearDispute(pi) : false;
    return jsonResponse(200, { status: cleared ? "dispute_cleared" : "dispute_closed", payment_intent: pi });
  }

  // An unpaid checkout expired: one recovery email when the buyer consented (netlify/lib/checkout-recovery.mjs).
  // A failed send returns 502 so Stripe retries; the session key makes the retry safe.
  if (event.type === "checkout.session.expired") {
    const secret = Netlify.env.get("FOLLOWUP_UNSUBSCRIBE_SECRET") || Netlify.env.get("STRIPE_WEBHOOK_SECRET");
    const apiKey = Netlify.env.get("RESEND_API_KEY");
    const status = await handleExpired(event.data?.object, {
      store: getStore(RECOVERY_STORE),
      suppressed: getStore("followup-suppressed"),
      secret,
      enabled: Netlify.env.get("CHECKOUT_RECOVERY") !== "off" && !!apiKey,
      send: async (mail) => {
        try {
          const r = await fetch(RESEND_API_URL, {
            method: "POST",
            headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
            body: JSON.stringify(mail),
          });
          return r.ok;
        } catch (_) { return false; }
      },
    });
    if (status === "sent") console.log("stripe-webhook: checkout recovery email sent");
    return jsonResponse(status === "send_failed" ? 502 : 200, { status: `recovery_${status}`, type: event.type });
  }

  // We only care about a completed Checkout session beyond this point. A delayed payment method (bank debit) completes
  // the session unpaid ("not_paid" below) and is delivered by checkout.session.async_payment_succeeded, which carries the
  // same session, now paid.
  const asyncPaid = event.type === "checkout.session.async_payment_succeeded";
  if (event.type !== "checkout.session.completed" && !asyncPaid) {
    // 200-OK every other event type so Stripe doesn't retry indefinitely.
    return jsonResponse(200, { status: "ignored", type: event.type });
  }

  const session = event.data && event.data.object;
  if (!session || !session.id) {
    return jsonResponse(400, { error: "missing_session" });
  }
  // Checked before payment_status: a checkout that starts a free trial completes
  // with payment_status "no_payment_required", and it is still ours.
  const sessionProduct = (session.metadata && session.metadata.product) || "";
  trace.sessionId = session.id; trace.product = sessionProduct; trace.type = event.type;
  // Vitae Plus and live sheets return before the shared order record below, so theirs is written here: first, so neither the
  // async-payment answer nor the live-sheet dedupe can skip it on a retry. One key per session, so a repeat changes nothing.
  if ((sessionProduct.startsWith(VITAE_PLUS_PREFIX) || LIVE_PRODUCTS.has(sessionProduct)) && isOrder(session)) {
    await recordOrder(session, event.id || "");
  }
  // Vitae Plus and live sheets email on the completed event (status "complete" even when unpaid); never email twice.
  if (asyncPaid && (sessionProduct.startsWith(VITAE_PLUS_PREFIX) || LIVE_PRODUCTS.has(sessionProduct))) {
    return jsonResponse(200, { status: "async_payment_acknowledged", product: sessionProduct });
  }
  if (sessionProduct.startsWith(VITAE_PLUS_PREFIX)) {
    console.log("stripe-webhook: vitae plus checkout completed", sessionProduct, session.payment_status);
    const to = (session.customer_details && session.customer_details.email) || session.customer_email || "";
    const emailed = session.status === "complete" && to ? await emailVitaePlusLink(to, session.id) : false;
    if (session.status === "complete" && !to) await alertNoBuyerEmail(session.id, sessionProduct);
    return jsonResponse(200, { status: "vitae_plus_acknowledged", product: sessionProduct, emailed });
  }
  if (LIVE_PRODUCTS.has(sessionProduct)) {
    const to = (session.customer_details && session.customer_details.email) || session.customer_email || "";
    const dedupeStore = getStore("webhook-events");
    const dedupeKey = `live-setup:${event.id || session.id}`;
    if (await dedupeStore.get(dedupeKey)) {
      return jsonResponse(200, { status: "duplicate_event_ignored", product: sessionProduct });
    }
    await dedupeStore.set(dedupeKey, new Date().toISOString());
    const emailed = session.status === "complete" && to ? await emailLiveSetupLink(to, session.id, sessionProduct) : false;
    if (session.status === "complete" && !to) await alertNoBuyerEmail(session.id, sessionProduct);
    return jsonResponse(200, { status: "live_sheet_acknowledged", product: sessionProduct, emailed });
  }
  // A 100%-off promotion code (early-reviewer and test codes) completes the session with payment_status
  // "no_payment_required" and a $0 total. That order is owed its delivery like a paid one; before
  // 2026-10-23 it was answered "not_paid" and the buyer waited on the upload page forever.
  const freeOrder = session.payment_status === "no_payment_required" &&
    session.status === "complete" && (session.amount_total || 0) === 0;
  if (session.payment_status !== "paid" && !freeOrder) {
    return jsonResponse(200, { status: "not_paid", payment_status: session.payment_status });
  }

  // The order record for the funnel and the daily reconciliation (netlify/lib/order-record.mjs): one key per session, so a
  // Stripe retry changes nothing. A failed write is logged and counted but never holds back a paid buyer's delivery; the
  // reconciliation backfills any session that has Stripe's paid status and no record.
  await recordOrder(session, event.id || "");

  // A paid Suite upgrade uses up its ModernTex key or its single-app order (netlify/lib/suite-upgrade.mjs), before any delivery step can
  // return early. It never blocks delivery; a second paid use of one key, or a store failure, goes to the operator.
  if (session.metadata && session.metadata.upgrade_key_hash) {
    try {
      const r = await markUpgradeUsed(getStore(UPGRADE_STORE), session);
      if (r === "duplicate") {
        await alertOperator("Suite upgrade key paid twice", `session_id=${session.id}\nkey_hash=${session.metadata.upgrade_key_hash}\nThe same ${session.metadata.upgrade_from || "moderntex"} key or order already paid for an upgrade in another session. Refund this session if it was not intended.`);
      }
    } catch (err) {
      await alertOperator("Suite upgrade key not recorded", `session_id=${session.id}\nkey_hash=${session.metadata.upgrade_key_hash}\nerror=${String(err?.message || err).slice(0, 160)}\nThe key could be used again; record it by hand in Blobs store suite-upgrades.`);
    }
  }

  const sessionId = session.id;
  const email =
    (session.customer_details && session.customer_details.email) ||
    session.customer_email ||
    "";
  const amountPaid = session.amount_total || 0;   // in cents
  // Before discounts: the backend checks the product's list price against this, so a promotion code
  // does not read as a mismapped product.
  const amountSubtotal = Number.isInteger(session.amount_subtotal) ? session.amount_subtotal : amountPaid;
  // The checkout function stamps the product key into metadata so we can
  // dispatch on it here without needing a separate price_id → product map.
  const rawProduct = (session.metadata && session.metadata.product) || "";

  // This Stripe account also serves muscleonglp.com, whose webhook endpoint is
  // separate but which shares the account's event stream: Stripe fans every
  // checkout.session.completed out to BOTH endpoints, signing each with that
  // endpoint's own secret, so the signature check above passes for a purchase
  // that has nothing to do with Paper Review. Forwarding one of those to Modal
  // asks it to mint a redemption token for a product it has never heard of; it
  // fails, we return 502, and Stripe retries for ~3 days while alerting the
  // operator each time. Ignore anything that is not ours.

  // Lab plan: a subscription Modal owns. Register it; Modal reads the subscription from Stripe and issues the first batch.
  // No buyer code and no referral for a plan. A failure is retried (502) so a paid group is never left without its plan.
  if (LAB_PRODUCTS.has(rawProduct)) {
    const labSubId = idOf(session.subscription);
    if (!labSubId) {
      await alertOperator("Lab plan checkout has no subscription",
        `session_id=${sessionId}\nproduct=${rawProduct}\nemail=${email}\n\nStripe will retry this webhook.`);
      return jsonResponse(502, { error: "missing_subscription" });
    }
    const res = await postModal("/lab/register", {
      session_id: sessionId, subscription_id: labSubId, product: rawProduct, email,
      amount_paid: amountPaid, amount_subtotal: amountSubtotal, customer: idOf(session.customer),
    }, backendSecret);
    if (!res.ok) {
      await alertOperator("Modal lab register failed for a paid session",
        `session_id=${sessionId}\nsubscription_id=${labSubId}\nproduct=${rawProduct}\nemail=${email}\nmodal_status=${res.status}\ndetail=${res.text.slice(0, 300)}\n\nStripe will retry this webhook. If it keeps failing, this group's plan must be registered by hand.`);
      return jsonResponse(502, { error: "modal_register_failed", modal_status: res.status });
    }
    // A buyer who later lets another checkout expire must not get a "you did not finish" email.
    try { await markBought(getStore(RECOVERY_STORE), rawProduct, email); } catch (_) { /* best effort */ }
    await newsletterEnroll(session, rawProduct);
    return jsonResponse(200, { status: "registered", session_id: sessionId });
  }
  if (BLOB_DELIVERED_PRODUCTS.has(rawProduct)) {
    // A second app added at checkout is on the paid line items only: re-read the session with them expanded. If that
    // read fails, Stripe is asked to retry (502) rather than delivering one app of two to a buyer who paid for both.
    // Checkout stamps metadata.addon_offered only when it sent optional rows, so every other order keeps the event's own session.
    let deliverSession = session;
    if (ADDON_PRODUCTS.has(rawProduct) && session.metadata?.addon_offered) {
      const full = await stripeGet(`/v1/checkout/sessions/${encodeURIComponent(sessionId)}?${SESSION_EXPAND}`);
      if (!full) {
        await alertOperator("Could not read a paid order's line items",
          `session_id=${sessionId}\nproduct=${rawProduct}\n\nStripe will retry this webhook. If it keeps failing, a buyer may be owed a second app.`);
        return jsonResponse(502, { error: "line_items_unreadable" });
      }
      deliverSession = withAddons({ ...session, line_items: full.line_items });
    }
    // Stripe explicitly warns a webhook event can be delivered more than
    // once. Without a dedupe, a duplicate delivery here would call
    // emailDownloadLink() again, which for ModernTex mints and emails a
    // brand-new, permanently-valid license key with no link back to the
    // first — a confusing, untracked second key for one purchase (found
    // 2026-09-21 backend audit).
    // porchlight: record the paid year before claiming the delivery, so a storage fault is retried by Stripe
    // (recording one session twice changes nothing). A refunded order that arrives late records and sends nothing.
    let porchlight = null;
    if (rawProduct === "porchlight") {
      if (await revocationFor(session)) return jsonResponse(200, { status: "refunded_before_delivery", product: rawProduct });
      try {
        porchlight = await grantYear({ email, sessionId, paidAt: session.created, paymentIntent: paymentIntentOf(session) });
      } catch (err) {
        await alertOperator("A paid year could not be recorded",
          `session_id=${sessionId}\nproduct=${rawProduct}\nemail=${email}\nerror=${String(err?.name || "")}\n\nStripe will retry this webhook.`);
        return jsonResponse(502, { error: "license_record_failed" });
      }
    }
    const dedupeStore = getStore("webhook-events");
    const dedupeKey = `blob-delivery:${event.id || sessionId}`;
    const claim = await claimDelivery(dedupeStore, dedupeKey);
    if (claim === "in_progress") return jsonResponse(409, { status: "delivery_in_progress", product: rawProduct });
    if (claim === "interrupted") {
      const entry = BLOB_DELIVERED_PRODUCTS.get(rawProduct);
      const link = entry ? `${SITE_ORIGIN}${entry.successPath}?session_id=${encodeURIComponent(sessionId)}` : "(no page)";
      await alertOperator("A paid order's delivery was interrupted",
        `session_id=${sessionId}\nproduct=${rawProduct}\nemail=${email}\n\nThe webhook stopped after claiming this delivery ` +
          `and before finishing it, so the buyer may have no email. Nothing was re-sent (a second send would mint a ` +
          `second license key). Check Resend for this address and, if nothing went out, send the buyer: ${link}`);
      await finishDelivery(dedupeStore, dedupeKey);
      return jsonResponse(200, { status: "delivery_interrupted_alerted", product: rawProduct, event_id: event.id || null });
    }
    if (claim === "done") {
      return jsonResponse(200, { status: "duplicate_event_ignored", product: rawProduct, event_id: event.id || null });
    }
    const deliverMeta = deliverSession.metadata || {};
    // A buyer who later lets another checkout expire must not get a "you did not finish" email.
    try { await markBought(getStore(RECOVERY_STORE), rawProduct, email, entitledParts(rawProduct, deliverMeta)); } catch (_) { /* best effort */ }
    const enrolled = await newsletterEnroll(session, rawProduct);
    // No discount code or referral link is offered to porchlight buyers.
    const buyerCode = rawProduct === "porchlight" ? null : await buyerCodeFor(deliverSession, rawProduct, email);
    const ref = rawProduct === "porchlight" ? null : await referralFor(session, rawProduct, email, backendSecret);
    const emailed = await emailDownloadLink(email, sessionId, rawProduct, { seats: parseInt(session.metadata?.seats || "0", 10) || 0, apps: session.metadata?.apps || "", addons: deliverMeta.addons || "", buyerCode, referralLink: ref?.link || "", newsletter: enrolled, porchlight });
    if (!email) {
      const entry = BLOB_DELIVERED_PRODUCTS.get(rawProduct);
      await alertNoBuyerEmail(sessionId, rawProduct, entry ? `${SITE_ORIGIN}${entry.successPath}?session_id=${encodeURIComponent(sessionId)}` : "");
    }
    await finishDelivery(dedupeStore, dedupeKey);
    if (LIFECYCLE_PRODUCTS.has(rawProduct) && email) {
      // Day-3 tips and a day-21 note, sent by the backend's daily sweep with
      // an unsubscribe link. The buyer already has the key and download, so
      // a failure is logged, not alerted, and Stripe is not asked to retry.
      try {
        const r = await fetch(MODAL_LIFECYCLE_URL, {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-webhook-secret": backendSecret },
          body: JSON.stringify({ session_id: sessionId, email, product: rawProduct }),
          signal: AbortSignal.timeout(5000),
        });
        if (!r.ok) console.warn("stripe-webhook: lifecycle register failed", r.status);
      } catch (err) {
        console.warn("stripe-webhook: lifecycle register unreachable", String(err));
      }
    }
    // Reddit ad sale: tell Reddit's Conversions API. Runs after delivery, is not awaited, and never throws
    // (netlify/lib/reddit-capi.mjs); waitUntil keeps it alive after the response when the runtime offers it.
    try {
      const capi = sendRedditPurchase(session, { env: (k) => Netlify.env.get(k) }).catch(() => {});
      if (context && typeof context.waitUntil === "function") context.waitUntil(capi);
    } catch (_) { /* never affects delivery */ }
    return jsonResponse(200, { status: "delivered_by_blobs", product: rawProduct, emailed });
  }
  if (!PURPLELINK_PRODUCTS.has(rawProduct)) {
    // Covers both "unrecognized product key" and "no metadata.product at
    // all". The latter used to fall through and default to Paper Review, on
    // the assumption that a blank rawProduct meant an old, pre-metadata
    // Purplelink session — true only back when this Stripe account sold one
    // thing. It now also serves muscleonglp.com,
    // which shares this account's event stream but stamps no matching
    // metadata, so a blank rawProduct is the ordinary case for a foreign-site
    // sale landing on this webhook, not evidence of an old Purplelink order:
    // every real purchase through this site's own checkout.mjs has always
    // stamped metadata.product. Treating it as "not ours" instead of
    // guessing closes a silent misattribution (found 2026-09-21 backend
    // audit: a blank-metadata session was being forwarded to Modal and
    // credited as a Paper Review purchase nobody made).
    return jsonResponse(200, { status: "ignored_foreign_product", product: rawProduct || null });
  }

  if (rawProduct === "digest-monthly" || rawProduct === "digest-annual") {
    const store = getStore("subscribers");
    const digestEmail = email.toLowerCase().trim();
    if (!digestEmail) {
      // Stripe Checkout normally always populates customer_details.email for
      // a completed session, so this should be unreachable — but if it ever
      // happens, the buyer has paid and there is no subscriber record to
      // create from this event alone. Retrying won't help (Stripe resends
      // the same session with the same missing email), so alert instead of
      // returning a 200 that looks like success (found 2026-09-21 backend
      // audit).
      await alertOperator(
        "Paid digest subscription has no email to add",
        `session_id=${sessionId}\nproduct=${rawProduct}\ncustomer=${session.customer}\nsubscription=${session.subscription}\n\n` +
          `Stripe paid this session but customer_details.email was blank, so no subscriber record was created. ` +
          `Find the buyer's email from the Stripe dashboard for this session and add them manually.`,
      );
      return jsonResponse(200, { status: "digest_subscribe_failed_no_email", product: rawProduct });
    }
    const existing = await store.get(digestEmail);
    const record = existing ? JSON.parse(existing) : {
      email: digestEmail,
      subscribedAt: new Date().toISOString(),
    };
    record.tier = "paid";
    record.stripe_customer_id = session.customer;
    record.stripe_subscription_id = session.subscription;
    await store.set(digestEmail, JSON.stringify(record));
    return jsonResponse(200, { status: "digest_subscribed", product: rawProduct, email: digestEmail });
  }

  // Every remaining rawProduct is a confirmed PURPLELINK_PRODUCTS member at
  // this point (checked above) — digest and Blobs-delivered products already
  // returned earlier, so what's left is a genuine Paper Review price key.
  const product = rawProduct;
  // A full refund that reached us before this order was registered (Modal answered unknown_order then): never mint
  // review tokens for it. Only refunds count; a dispute may still be won, and its order registers as usual.
  if (ORDER_PRODUCTS.has(product) && (await revocationFor(session))?.reason === "refund") {
    await alertOperator("A refunded order's checkout arrived after the refund; not registered",
      `session_id=${sessionId}\nproduct=${product}\nemail=${email}\n\nNo review tokens were minted. Nothing to do unless the refund was a mistake.`);
    return jsonResponse(200, { status: "refunded_before_register", session_id: sessionId });
  }
  // A buyer who later lets another checkout expire must not get a "you did not finish" email.
  try { await markBought(getStore(RECOVERY_STORE), product, email); } catch (_) { /* best effort */ }
  await newsletterEnroll(session, product);
  // See checkout.mjs — passed through unchanged so the backend can credit
  // the referral loop (task: "co-author exposure referral loop"). Validated
  // server-side against referral_dict there, not trusted here.
  const referralCode = (session.metadata && session.metadata.referral_code) || "";
  // The buyer's cross-sell code, for the purchase email Modal sends (the annual plan is a subscription and earns none).
  const buyerCode = await buyerCodeFor(session, product, email);

  // The annual plan registers a subscription, not a one-off payment: read it so Modal can record the
  // subscription id, the end of the paid year and the card fingerprint (for the referral abuse check).
  const annualExtras = {};
  if (product === ANNUAL_PRODUCT) {
    const subId = idOf(session.subscription);
    const sub = subId ? await stripeGet(`/v1/subscriptions/${encodeURIComponent(subId)}?expand[]=latest_invoice`) : null;
    const termEnd = periodEndOf(sub);
    if (!subId || !sub || !termEnd) {
      await alertOperator("Annual plan checkout could not read the subscription",
        `session_id=${sessionId}\nsubscription_id=${subId}\n\nStripe will retry this webhook.`);
      return jsonResponse(502, { error: "stripe_unreadable" });
    }
    const invoice = sub.latest_invoice && typeof sub.latest_invoice === "object" ? sub.latest_invoice : null;
    let fingerprint = "";
    try {
      const ch = idOf(invoice?.charge);
      let chargeObj = ch ? await stripeGet(`/v1/charges/${encodeURIComponent(ch)}`) : null;
      if (!chargeObj) {
        const pi = idOf(invoice?.payment_intent);
        const piObj = pi ? await stripeGet(`/v1/payment_intents/${encodeURIComponent(pi)}`) : null;
        const lc = idOf(piObj?.latest_charge);
        chargeObj = lc ? await stripeGet(`/v1/charges/${encodeURIComponent(lc)}`) : null;
      }
      fingerprint = chargeObj?.payment_method_details?.card?.fingerprint || "";
    } catch (_) { /* best effort: the abuse check just has less to go on */ }
    Object.assign(annualExtras, {
      subscription_id: subId,
      term_ends_at: termEnd,
      customer: idOf(session.customer),
      card_fingerprint: fingerprint,
      invoice_id: invoice?.id || "",
    });
  }

  // Forward to the Modal backend so a redemption token is minted.
  let registerResp;
  try {
    registerResp = await fetch(MODAL_REGISTER_URL, {
      signal: AbortSignal.timeout(MODAL_TIMEOUT_MS),
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-webhook-secret": backendSecret,
      },
      body: JSON.stringify({
        session_id: sessionId,
        email,
        amount_paid: amountPaid,
        amount_subtotal: amountSubtotal,
        product,
        referral_code: referralCode,
        ...(buyerCode ? { buyer_code: buyerCode.code, buyer_code_expires: expiryText(buyerCode.expires) } : {}),
        ...annualExtras,
      }),
    });
  } catch (err) {
    await alertOperator(
      "Modal unreachable while registering a paid session",
      `session_id=${sessionId}\nemail=${email}\nerror=${String(err)}\n\n` +
        `Stripe will retry this webhook on its standard backoff schedule. ` +
        `If Modal stays down for the full retry window (~3 days), this ` +
        `session's token will never be minted and must be registered manually.`
    );
    // The operator alert above carries the reason; Stripe only needs the 502 to retry.
    return jsonResponse(502, { error: "modal_unreachable" });
  }

  if (!registerResp.ok) {
    const detail = await registerResp.text().catch(() => "");
    await alertOperator(
      "Modal register-token failed for a paid session",
      `session_id=${sessionId}\nemail=${email}\nmodal_status=${registerResp.status}\n` +
        `detail=${detail.slice(0, 300)}\n\n` +
        `Stripe will retry this webhook on its standard backoff schedule. ` +
        `If Modal stays down for the full retry window (~3 days), this ` +
        `session's token will never be minted and must be registered manually.`
    );
    return jsonResponse(502, {
      error: "modal_register_failed",
      modal_status: registerResp.status,
      detail: detail.slice(0, 300),
    });
  }

  // After the token exists (a retry above never records the order twice: Modal's ledger and rewards are per session).
  await referralFor(session, product, email, backendSecret);

  return jsonResponse(200, { status: "registered", session_id: sessionId });
}
