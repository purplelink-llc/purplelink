/**
 * Netlify Function — Stripe Checkout session creator (all paid products).
 *
 * POST /.netlify/functions/checkout
 *   body: { product: "paper-review-standard" | "paper-review-deep" | ... }
 *
 * Maps the product key to a Stripe price_id via per-product env vars, then
 * creates a Checkout Session (one-time payment, or a subscription for the
 * entries marked mode: "subscription"). Returns the hosted URL.
 *
 * The Stripe success URL routes the user to the right post-payment page
 * based on the product category (paper-review goes to /upload/, cover-letter
 * to /tools/cover-letter/compose/, etc.).
 *
 * Required env vars per product key — each is the corresponding price_id.
 * These dollar amounts are the source of truth; the Stripe Price objects
 * created at launch must match them exactly, and so must the visible copy
 * on each tool's landing page. Repriced 2026-07-03 for the Fable 5 model
 * upgrade (see backend/app.py PAID_PRODUCTS for the margin rationale), and the publication workflow
 * (Paper Review -> Revision Review -> Response Review) repriced 2026-11-13. The _V2 names are new
 * Stripe Prices; the inline amount is the fallback, so price and page copy flip in the same build:
 *   STRIPE_PRICE_PAPER_REVIEW_STANDARD_V2  (paper-review-standard, $14)
 *   STRIPE_PRICE_PAPER_REVIEW_JOURNAL_V2   (paper-review-journal, $24)
 *   STRIPE_PRICE_PAPER_REVIEW_DEEP_V2      (paper-review-deep, $39)
 *   STRIPE_PRICE_PAPER_REVIEW_PACK_5_V2    (paper-review-pack-5, lab pack of 5 Journal reviews, $99)
 *   STRIPE_PRICE_PAPER_REVIEW_PACK_20_V2   (paper-review-pack-20, lab pack of 20 Journal reviews, $349)
 *   STRIPE_PRICE_PUBLICATION_PACK          (publication-pack, $59; gated by PUBLICATION_PACK_OPEN)
 *   STRIPE_PRICE_LAB_MONTHLY / _ANNUAL     (lab-monthly $199/mo, lab-annual $1,990/yr; gated by LAB_PLANS_OPEN)
 *   STRIPE_PRICE_LAB_PLUS_MONTHLY / _ANNUAL (lab-plus-monthly $349/mo, lab-plus-annual $3,490/yr; same gate)
 *   STRIPE_PRICE_COVER_LETTER              (cover-letter, $2)
 *   STRIPE_PRICE_ANONYMITY_CHECK           (anonymity-check, $2)
 *   STRIPE_PRICE_CITATION_GAP              (citation-gap, $3)
 *   STRIPE_PRICE_REVISION_REVIEW_V2        (revision-review, $5)
 *   STRIPE_PRICE_RESPONSE_REVIEW_V2        (response-review, $12)
 *   STRIPE_PRICE_RESPONSE_DRAFT            (response-draft, $24) — drafts the letter, then the panel checks it
 *   STRIPE_PRICE_RESUME_REVIEW             (resume-review, $5) — first non-academic product
 *   STRIPE_PRICE_PROSE_REVIEW              (prose-review, $12, up to 12,000 words; optional, inline amount used when unset)
 *   STRIPE_PRICE_PROSE_REVIEW_LONG         (prose-review-long, $24, up to 40,000 words; optional)
 *   Vitae (vitae, $24.99 one-time) is priced inline and needs no Stripe Price. The old Vitae Plus subscription Prices
 *   (STRIPE_PRICE_VITAE_PLUS_MONTHLY, STRIPE_PRICE_VITAE_PLUS_ANNUAL) are retired: no page sells them any more.
 *   STRIPE_PRICE_MODERNPAPER               (modernpaper, $49 one-time; optional, the inline amount is used when unset)
 *   STRIPE_SECRET_KEY (shared, sk_test_… or sk_live_…)
 */

import { PORCHLIGHT_CENTS, PORCHLIGHT_NAME } from "../lib/porchlight-product.mjs";
import { readAttrCookie, touchFromCookie } from "../lib/attr-cookie.mjs";
import { readCookie, VID_COOKIE, CONSENT_COOKIE, VID_RE, gpcRequested, countryCode, mayKeepLabel } from "../lib/visitor-cookie.mjs";
import { UUID_V4_RE } from "../lib/app-events.mjs";
import { MAX_SEATS, parseSeats, seatUnitCents } from "../lib/seats.mjs";
import { BUNDLES, bundleCents, parseBundleParts, partsSentence, isResearchSuite } from "../lib/bundles.mjs";
import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { managedPaymentsOn, applyManagedPayments } from "../lib/managed-payments.mjs";
import { pickAddons, setOptionalItems } from "../lib/addons.mjs";
import { appProductId, productOfPrice } from "../lib/app-products.mjs";
import { recoveryParams, isRecoveryParamError } from "../lib/checkout-recovery.mjs";
import { CHECKOUT_NOTICE } from "../lib/newsletter.mjs";
import { checkCode, STORE as BUYER_CODE_STORE } from "../lib/buyer-codes.mjs";
import { UPGRADE_CENTS, STORE as UPGRADE_STORE, SESSION_SECONDS as UPGRADE_SESSION_SECONDS, verifyModernTexKey, keyHash, upgradeState, reserveUpgrade, creditForSession, sessionHash } from "../lib/suite-upgrade.mjs";
import { REF_RE, FRIEND_COUPON, FRIEND_PERCENT, friendEligible, checkRef, ensureFriendCoupon } from "../lib/referrals.mjs";
import { checkoutSecretKey, priceEnvName, newAccountActive } from "../lib/stripe-account.mjs";
import { readJson } from "../lib/body.mjs";

const STRIPE_API = "https://api.stripe.com/v1";

// success_url/cancel_url are handed back to the browser as part of a real
// Stripe Checkout URL, so the Origin header must be checked against a fixed
// allowlist rather than trusted verbatim — otherwise an attacker can point a
// victim's post-payment redirect (with the live session_id) at a domain they
// control. Mirrors backend/app.py's ALLOWED_ORIGINS.
const ALLOWED_ORIGINS = new Set([
  "https://purplelink.llc",
  "https://www.purplelink.llc",
]);
const DEFAULT_ORIGIN = "https://purplelink.llc";

// Idempotency window: retries of the *same* checkout click (e.g. after a
// timed-out/lost response) within this many milliseconds collapse into the
// same Stripe Checkout Session instead of creating a duplicate one.
const IDEMPOTENCY_WINDOW_MS = 5 * 60 * 1000;

// ModernTex also asked "Which best describes you?" and "Your main field?" from 2026-10-13 to 2026-12-02. Nothing read the
// answers, and the extra dropdowns sat above the card form on the product with the most abandoned checkouts, so they
// were removed (the answers given stay in Stripe). Only the optional "heard" question remains.

// The trial day the app's Buy link carries (?td=): a whole number of days 0 to 30, or the word "unknown".
// Anything else is dropped. Returns the string to store, or "".
export function cleanTrialDay(v) {
  if (typeof v === "number") v = Number.isInteger(v) ? String(v) : "";
  if (typeof v !== "string") return "";
  return /^(?:[0-9]|[12][0-9]|30|unknown)$/.test(v) ? v : "";
}
// The utm_source of the visit that opened the Buy page, kept only in a short safe charset ("moderntex-app").
export function cleanAppSource(v) {
  if (typeof v !== "string") return "";
  return /^[a-z0-9_-]{1,40}$/.test(v) ? v : "";
}

// Refund line shown beside the Pay button (Stripe custom_text.submit). Each string is the
// "Refunds." sentence of that product's section on /terms/, word for word (a test compares
// them against site/terms/index.html). Only products whose terms carry a no-reason 14-day
// refund are listed; the others (reviews, kits, retired Vitae Plus, seats, bundles) get no line
// rather than a paraphrase of a different policy.
const REFUND_EMAIL = "Email ben@purplelink.llc within 14 days of purchase and we will refund";
const REFUND_TEXT = {
  "moderntex": `${REFUND_EMAIL} the full $19.99 to the original payment method. You don't need to give a reason. A refunded purchase's license key is no longer licensed for use.`,
  "outbound-veil": `${REFUND_EMAIL} the full $14.99 to the original payment method. You don't need to give a reason. A refunded purchase's license key is no longer licensed for use.`,
  "legroom": `${REFUND_EMAIL} the full $9.99 to the original payment method. You don't need to give a reason. A refunded purchase's license key is no longer licensed for use.`,
  "rubblefront": `${REFUND_EMAIL} the full $4.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working.`,
  "keyfeel": `${REFUND_EMAIL} the full $9.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working.`,
  "tapefolio": `${REFUND_EMAIL} the full $29.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working.`,
  "lenscrib": `${REFUND_EMAIL} the full $19.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working.`,
  "nee": `${REFUND_EMAIL} the full $14.99 to the original payment method. You don't need to give a reason. A refunded purchase's license key is no longer licensed for use.`,
  "modernpaper": `${REFUND_EMAIL} the full $49 to the original payment method. You don't need to give a reason. A refunded purchase's license key is no longer licensed for use.`,
  "lenses": `${REFUND_EMAIL} the full $4.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working and its license key is no longer licensed for use.`,
  "panely": `${REFUND_EMAIL} the full $9.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working.`,
  "summonly": `${REFUND_EMAIL} the full $9.99 to the original payment method. You don't need to give a reason. A refunded purchase's download link stops working.`,
  // The annual Paper Review plan. Mirrors the "Refunds." sentence of its /terms/ auto-renewal section.
  "paper-review-annual": "Renews at $79 a year on the same date until you cancel. Cancel in one click from any plan email. We email you 30 and 7 days before each renewal. Unused reviews end with the year; cancelling stops the next charge and is not a refund for the current year.",
  "vitae": `${REFUND_EMAIL} the full $24.99 to the original payment method. You don't need to give a reason. A refunded purchase's license key is no longer licensed for use.`,
  "porchlight": `${REFUND_EMAIL} the full $49 to the original payment method. You don't need to give a reason. A refunded purchase does not add a year.`,
  "app-suite": `${REFUND_EMAIL} the full amount you paid to the original payment method. You don't need to give a reason. A refunded Suite's download links stop working, and its ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses and ModernPaper license keys and its Vitae license key are no longer licensed for use.`,
};

// Tax line beside the Pay button (Ben, 2026-12-19, "explain the tax line"). Prices are tax-inclusive since the new
// Stripe account (2026-11-06), so Checkout's Tax line can read $0.00. Added after the refund line on every session
// (custom_text.submit, up to 1200 characters; Managed Payments strips custom_text, so those sessions show neither).
export const TAX_TEXT = "Prices include any applicable tax.";

// Defense-in-depth: cap how many Checkout Sessions one IP can spin up per
// day. This costs the attacker nothing directly, but unbounded creation
// pollutes the Stripe dashboard and can trip Stripe's own abuse detection
// on the account, so it's worth throttling even though it's not a direct
// financial exposure. Mirrors backend/latextools/core.py's DAILY_LIMIT
// pattern (per-IP, per-bucket, per-UTC-day counter).
const CHECKOUT_DAILY_LIMIT = 25;

async function checkoutRateLimited(clientIp) {
  const day = new Date().toISOString().slice(0, 10); // YYYY-MM-DD (UTC)
  const digest = createHash("sha256").update(clientIp).digest("hex").slice(0, 16);
  const key = `rl:checkout:${day}:${digest}`;
  try {
    const store = getStore("rate-limits");
    const raw = await store.get(key);
    const current = raw ? parseInt(raw, 10) || 0 : 0;
    if (current >= CHECKOUT_DAILY_LIMIT) {
      return true;
    }
    await store.set(key, String(current + 1));
  } catch (err) {
    // The counter only protects against abuse. When storage is down, let the buyer pay.
    console.error("checkout: rate limit store failed, allowing the request:", err?.message);
  }
  return false;
}

// product key -> {env var name for price_id, success path}. `cancelPath` names the page a canceled checkout returns to
// when it is not the success path minus its last segment (that page may not exist, or the product is sold elsewhere).
export const PRODUCT_CATALOG = {
  // Repriced 2026-11-13 (publication workflow). New _V2 Price names so the env Price and this inline amount, and
  // the page copy, change in the same build. Lab packs mint Journal-tier credits (backend PAID_PRODUCTS).
  "paper-review-standard":   { envKey: "STRIPE_PRICE_PAPER_REVIEW_STANDARD_V2", amount: 1400, name: "Paper Review: Standard", successPath: "/tools/paper-review/upload/" },
  "paper-review-journal":    { envKey: "STRIPE_PRICE_PAPER_REVIEW_JOURNAL_V2",  amount: 2400, name: "Paper Review: Journal", successPath: "/tools/paper-review/upload/" },
  "paper-review-deep":       { envKey: "STRIPE_PRICE_PAPER_REVIEW_DEEP_V2",     amount: 3900, name: "Paper Review: Deep", successPath: "/tools/paper-review/upload/" },
  "paper-review-pack-5":     { envKey: "STRIPE_PRICE_PAPER_REVIEW_PACK_5_V2",   amount: 9900, name: "Paper Review: lab pack of 5 Journal reviews", successPath: "/tools/paper-review/packs/success/" },
  "paper-review-pack-20":    { envKey: "STRIPE_PRICE_PAPER_REVIEW_PACK_20_V2",  amount: 34900, name: "Paper Review: lab pack of 20 Journal reviews", successPath: "/tools/paper-review/packs/success/" },
  // A year of reviews: 12 Journal reviews, $79, renews yearly until cancelled. New sales stopped 2026-11-13 (lab
  // plans replace it); current subscribers keep renewing through the webhook. Reopen only with PAPER_REVIEW_ANNUAL_OPEN=1.
  "paper-review-annual":     { envKey: "STRIPE_PRICE_PAPER_REVIEW_ANNUAL", amount: 7900, name: "Paper Review: a year of reviews (12 Journal reviews)", interval: "year", mode: "subscription", openEnv: "PAPER_REVIEW_ANNUAL_OPEN", successPath: "/tools/paper-review/packs/success/" },
  // Publication Pack: one Deep review, one Revision Review, one response letter draft and check. Closed until the
  // backend mints the three tokens together (PUBLICATION_PACK_OPEN=1 opens it).
  "publication-pack":        { envKey: "STRIPE_PRICE_PUBLICATION_PACK", amount: 5900, name: "Publication Pack: Deep review, Revision Review, response letter draft and check", openEnv: "PUBLICATION_PACK_OPEN", successPath: "/tools/paper-review/packs/success/" },
  // Lab plans: monthly review credits (20 or 40), revision and response checks under fair use. Closed until the
  // backend plan records and renewals ship (LAB_PLANS_OPEN=1 opens all four).
  "lab-monthly":             { envKey: "STRIPE_PRICE_LAB_MONTHLY",       amount: 19900,  name: "Paper Review Lab: 20 reviews a month", interval: "month", mode: "subscription", openEnv: "LAB_PLANS_OPEN", successPath: "/tools/paper-review/packs/success/", cancelPath: "/labs/" },
  "lab-annual":              { envKey: "STRIPE_PRICE_LAB_ANNUAL",        amount: 199000, name: "Paper Review Lab, yearly: 20 reviews a month", interval: "year", mode: "subscription", openEnv: "LAB_PLANS_OPEN", successPath: "/tools/paper-review/packs/success/", cancelPath: "/labs/" },
  "lab-plus-monthly":        { envKey: "STRIPE_PRICE_LAB_PLUS_MONTHLY",  amount: 34900,  name: "Paper Review Lab Plus: 40 reviews a month and group seats", interval: "month", mode: "subscription", openEnv: "LAB_PLANS_OPEN", successPath: "/tools/paper-review/packs/success/", cancelPath: "/labs/" },
  "lab-plus-annual":         { envKey: "STRIPE_PRICE_LAB_PLUS_ANNUAL",   amount: 349000, name: "Paper Review Lab Plus, yearly: 40 reviews a month and group seats", interval: "year", mode: "subscription", openEnv: "LAB_PLANS_OPEN", successPath: "/tools/paper-review/packs/success/", cancelPath: "/labs/" },
  "cover-letter":            { envKey: "STRIPE_PRICE_COVER_LETTER",            successPath: "/tools/cover-letter/compose/" },
  "anonymity-check":         { envKey: "STRIPE_PRICE_ANONYMITY_CHECK",         successPath: "/tools/anonymity-check/upload/" },
  // $10 journal checklist offered after a Standard review (backend/latextools/upgrades.py). Inline price, no env Price.
  "journal-check":           { amount: 1000, name: "Paper Review: journal check", successPath: "/tools/paper-review/journal-check/upload/" },
  "citation-gap":            { envKey: "STRIPE_PRICE_CITATION_GAP",            successPath: "/tools/citation-gap/upload/" },
  "revision-review":         { envKey: "STRIPE_PRICE_REVISION_REVIEW_V2", amount: 500, name: "Revision Review", successPath: "/tools/paper-review/revision/upload/" },
  "response-review":         { envKey: "STRIPE_PRICE_RESPONSE_REVIEW_V2", amount: 1200, name: "Response Review: response letter check", successPath: "/tools/response-review/upload/" },
  // Response letter drafting: on sale together with its upload page, /tools/response-review/draft/upload/.
  "response-draft":          { envKey: "STRIPE_PRICE_RESPONSE_DRAFT", amount: 2400, name: "Response Review: response letter draft and check", successPath: "/tools/response-review/draft/upload/", cancelPath: "/tools/response-review/" },
  "resume-review":           { envKey: "STRIPE_PRICE_RESUME_REVIEW",           successPath: "/tools/resume-review/upload/" },
  // Wording Review: sentence edits that remove AI-sounding wording (backend/latextools/prose_review.py). Inline prices;
  // on sale when PROSE_REVIEW_OPEN=1. The word limit is checked at upload, before the order is used.
  "prose-review":            { envKey: "STRIPE_PRICE_PROSE_REVIEW", amount: 1200, name: "Wording Review: up to 12,000 words", openEnv: "PROSE_REVIEW_OPEN", successPath: "/tools/wording-review/upload/" },
  "prose-review-long":       { envKey: "STRIPE_PRICE_PROSE_REVIEW_LONG", amount: 2400, name: "Wording Review: up to 40,000 words", openEnv: "PROSE_REVIEW_OPEN", successPath: "/tools/wording-review/upload/" },
  // Digital "kits" (downloadable products). Delivery is a token-gated PDF from
  // the kits-delivery Blobs store; see download.mjs. Success page lists the links.
  "kit-faceless":            { envKey: "STRIPE_PRICE_KIT_FACELESS",            successPath: "/kits/success/" },
  "kit-monetization":        { envKey: "STRIPE_PRICE_KIT_MONETIZATION",        successPath: "/kits/success/" },
  "kit-bundle":              { envKey: "STRIPE_PRICE_KIT_BUNDLE",              successPath: "/kits/success/" },
  "kit-clip":                { envKey: "STRIPE_PRICE_KIT_CLIP",                successPath: "/kits/success/" },
  // The Agent Posting Playbook: inline $39 price. Closed until KIT_SOCIAL_OPEN=1, which is set only after the two files are in the kit-files store.
  "kit-social":              { amount: 3900, name: "The Agent Posting Playbook", openEnv: "KIT_SOCIAL_OPEN", successPath: "/kits/success/" },
  // ModernTex for macOS: $19.99 one-time. Delivery is the session-gated DMG from the
  // moderntex-files Blobs store; see moderntex-download.mjs.
  "moderntex":               { amount: 1999, name: "ModernTex for macOS", successPath: "/moderntex/success/" },
  // ModernTex for labs and departments: 5 or more seats, one license key per seat, priced by seat count in
  // netlify/lib/seats.mjs (never from the client). The same delivery page as a single copy; it lists every key.
  "moderntex-seats":         { seats: true, name: "ModernTex for macOS, license seats", successPath: "/moderntex/success/" },
  // Penpause for macOS: $14.99 one-time since 2027-01-01 (was $29.99). The amount is set here, so the page and the
  // charge change in the same deploy. STRIPE_PRICE_OUTBOUND_VEIL is read only for its Stripe product, which the
  // student coupon is limited to; the amount on that Price is no longer charged.
  // Delivery is the session-gated DMG from the outbound-veil-files Blobs store; see
  // outbound-veil-download.mjs.
  "outbound-veil":           { amount: 1499, name: "Penpause for macOS", productFromPrice: "STRIPE_PRICE_OUTBOUND_VEIL", successPath: "/penpause/success/" },
  // Legroom for macOS: $9.99 one-time (price set in the Stripe Price that
  // STRIPE_PRICE_LEGROOM points at; keep it equal to the copy on /legroom/).
  // Delivery is the session-gated DMG from the legroom-files Blobs store; see
  // legroom-download.mjs.
  "legroom":                 { envKey: "STRIPE_PRICE_LEGROOM",                 successPath: "/legroom/success/" },
  // Keyfeel for macOS: $9.99 one-time, priced inline (no Stripe Price to create), like ModernTex.
  // Delivery is the session-gated DMG from the keyfeel-files Blobs store; see keyfeel-download.mjs.
  "keyfeel":                 { amount: 999, name: "Keyfeel for macOS", successPath: "/keyfeel/success/" },
  // Tapefolio for macOS: $29.99 one-time, priced inline (no Stripe Price to create), like Keyfeel.
  // Delivery is the session-gated DMG from the tapefolio-files Blobs store; see tapefolio-download.mjs.
  // Product page and success page: /tapefolio/ and /tapefolio/success/. See docs/products/tapefolio.md.
  "tapefolio":               { amount: 2999, name: "Tapefolio for macOS", successPath: "/tapefolio/success/" },
  // Lenscrib for macOS: $19.99 one-time, priced inline (no Stripe Price to create), like Tapefolio. Sold on its own:
  // not in the Mac Suite or the custom bundles. Delivery is the session-gated DMG from the lenscrib-files Blobs store;
  // see lenscrib-download.mjs. Product page and success page: /lenscrib/ and /lenscrib/success/. See docs/products/lenscrib.md.
  // Not released yet: refused until the Netlify env var LENSCRIB_SALES_OPEN is "1" (set it before the launch test
  // purchase, docs/products/lenscrib.md). The page's Buy button is also off until site/lenscrib/launch.js says live.
  "lenscrib":                { amount: 1999, name: "Lenscrib for macOS", successPath: "/lenscrib/success/", openEnv: "LENSCRIB_SALES_OPEN" },
  // Lenses for macOS: $4.99 one-time. The Stripe Price STRIPE_PRICE_LENSES points at (product prod_VZncC6arvZzEdp, created
  // 2026-11-05 with Ben's approval) wins when set; the inline amount is the fallback. Keep both equal to the copy on /lenses/.
  // A paid download only: no license key, no trial, no updater. Sold on its own, not in the Mac Suite or the custom bundles. Delivery is the session-gated DMG from
  // the lenses-files Blobs store; see lenses-download.mjs. Product page and success page: /lenses/ and /lenses/success/.
  // See docs/products/lenses.md.
  "lenses":                  { envKey: "STRIPE_PRICE_LENSES", amount: 499, name: "Lenses for macOS", successPath: "/lenses/success/" },
  // Née for macOS: $14.99 one-time, priced inline (no Stripe Price to create), like Lenscrib. Licensed with the shared
  // PurplelinkLicenseV1 scheme (NEE1 keys, netlify/lib/license.mjs). Part of the Mac Suite and the custom bundles
  // (Ben, 2026-11-02; the `inSuite` gate in license.mjs is open). Delivery is the session-gated DMG from the
  // nee-files Blobs store; see nee-download.mjs. Product page and success page: /nee/ and /nee/success/.
  // See docs/products/nee.md.
  "nee":                { amount: 1499, name: "Née for macOS", successPath: "/nee/success/" },
  // ModernPaper (PDF reader and editor for academics): $49 one-time, priced inline (no Stripe Price to create). The Stripe
  // Price STRIPE_PRICE_MODERNPAPER, if Ben ever sets it, wins over the inline amount; keep both equal to the copy on /modernpaper/.
  // Licensed with PurplelinkLicenseV1 (MP1, netlify/lib/license.mjs). Public since 2026-11-27, and part of the Mac Suite and
  // the custom bundles from then (the `inSuite` gate in license.mjs is open). Delivery is the session-gated DMG and the free trial
  // download from the modernpaper-files Blobs store; see modernpaper-download.mjs. Pages: /modernpaper/ and /modernpaper/success/.
  // See docs/products/modernpaper.md.
  "modernpaper":             { envKey: "STRIPE_PRICE_MODERNPAPER", amount: 4900, name: "ModernPaper for macOS", successPath: "/modernpaper/success/" },
  // Panely (window manager) and Summonly (launcher and file search): $9.99 one-time each, priced inline like Keyfeel.
  // Delivery is the session-gated DMG from the panely-files / summonly-files Blobs stores. Pages: /panely/ and /summonly/.
  "panely":                { amount: 999, name: "Panely for macOS", successPath: "/panely/success/" },
  "summonly":                { amount: 999, name: "Summonly for macOS", successPath: "/summonly/success/" },
  // One year for one household (netlify/lib/porchlight-license.mjs). HELD BACK until PORCHLIGHT_OPEN is "true".
  // One payment that does not renew. Not in the Suite, bundles, add-ons or codes. Pages: /porchlight/.
  "porchlight":              { amount: PORCHLIGHT_CENTS, name: `${PORCHLIGHT_NAME}: one year for your household`, openEnv: "PORCHLIGHT_OPEN", openValue: "true", successPath: "/porchlight/success/", cancelPath: "/porchlight/buy/" },
  // Purplelink Mac Suite: ModernTex + Penpause + Legroom + Keyfeel + Tapefolio + Panely + Summonly + Née + Lenses + ModernPaper + Vitae for life,
  // $99.99 one-time since 2026-11-27, when ModernPaper joined (was $59.99 until then, $54.99 until 2026-10-12 and $54 until 2026-10-07; $49 with four apps, $39 before Legroom; Tapefolio
  // joined 2026-10-09 at the same price, Panely and Summonly joined 2026-10-12 and Née at launch, Lenses joined 2026-11-06, all at $59.99). Priced inline (no Stripe
  // Price to create). One session unlocks all eleven: the ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses and
  // ModernPaper download functions accept it, and vitae-license.mjs signs a 100-year Vitae key from it. See
  // docs/products/app-suite.md.
  "app-suite":               { amount: 9999, name: "Purplelink Mac Suite: ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses, ModernPaper and Vitae for life", successPath: "/suite/success/" },
  // Custom bundles of the Mac Suite: any 2 parts for 20% off their combined price, any 3 for 30%, 4 to 10 for 30% capped at the Suite price (netlify/lib/bundles.mjs), whichever parts
  // are chosen. The client sends only `apps`; the amount is computed per request from netlify/lib/bundles.mjs
  // (bundleCents), so these entries carry no fixed `amount`. Delivery reuses /suite/success/ and the per-app
  // download functions, which read metadata.apps back. See docs/products/app-suite.md.
  "bundle-2":                { bundle: true, name: `Purplelink Mac Suite bundle, ${BUNDLES["bundle-2"].percent}% off`, successPath: "/suite/success/" },
  "bundle-3":                { bundle: true, name: `Purplelink Mac Suite bundle, ${BUNDLES["bundle-3"].percent}% off`, successPath: "/suite/success/" },
  "bundle-4":                { bundle: true, name: `Purplelink Mac Suite bundle, ${BUNDLES["bundle-4"].percent}% off`, successPath: "/suite/success/" },
  // Vitae for macOS: 7-day free trial from first launch, then $24.99 once, all future updates included (Ben, 2026-12-19).
  // Priced inline like "nee" and "panely" (no Stripe Price to create). The session is a one-time payment; the success
  // page asks vitae-license.mjs for a lifetime v2 key (payload p "vitae-plus", plan "lifetime"), the same key a Mac Suite
  // buyer gets, so the shipped app accepts it unchanged. cancel_url below maps /vitae/plus/success/ back to /vitae/plus/.
  "vitae":                   { amount: 2499, name: "Vitae for macOS", successPath: "/vitae/plus/success/" },
  // RETIRED 2026-12-19: Vitae Plus subscriptions ($2.99/month, $23.99/year, 7-day trial). No page links these any more;
  // the entries stay so an old link or an open tab cannot 404 mid-checkout, and the key refresh, portal and recover paths
  // in vitae-license.mjs keep serving anyone who already subscribed (there were none). Do not re-link them.
  "vitae-plus-monthly": {
    envKey: "STRIPE_PRICE_VITAE_PLUS_MONTHLY",
    successPath: "/vitae/plus/success/",
    mode: "subscription",
    trialDays: 7,
  },
  "vitae-plus-annual": {
    envKey: "STRIPE_PRICE_VITAE_PLUS_ANNUAL",
    successPath: "/vitae/plus/success/",
    mode: "subscription",
    trialDays: 7,
  },
  // Spreadsheet templates (/sheets/). These carry their price inline
  // (`amount`, `name`) instead of an env-var Price id: Checkout builds the price
  // from price_data, so a new product needs no Stripe dashboard setup and the
  // price shown on the page and the one charged live side by side here.
  // Delivery: kit-download.mjs streams the .xlsx from the kit-files store.
  "sheet-submission": { amount: 1200, name: "Journal Submission & R&R Tracker (spreadsheet)", successPath: "/sheets/success/" },
  "sheet-tenure":     { amount: 1200, name: "Tenure & Promotion Dossier Tracker (spreadsheet)", successPath: "/sheets/success/" },
  "sheet-jobmarket":  { amount: 900,  name: "Academic Job Market Tracker (spreadsheet)", successPath: "/sheets/success/" },
  "sheet-grantpipeline": { amount: 1200, name: "Grant Pipeline & PI Effort Tracker (spreadsheet)", successPath: "/sheets/success/" },
  "sheet-reviewmatrix": { amount: 1400, name: "Systematic Review Screening Matrix (spreadsheet)", successPath: "/sheets/success/" },
  "rubblefront": { amount: 499, name: "RubbleFront (Windows and macOS)", successPath: "/rubblefront/success/" },
  "sheet-bundle":     { amount: 3900, name: "Researcher Spreadsheet Bundle (six spreadsheets)", successPath: "/sheets/success/" },
  // Live-data sheets: yearly subscriptions whose feed live-sheet.mjs serves as
  // CSV for Google Sheets' IMPORTDATA or Excel's From Web. The setup page turns
  // the session into a private feed key.
  "live-scholar": { amount: 3900, name: "Live Citation Dashboard (yearly)", interval: "year", successPath: "/sheets/live/setup/", mode: "subscription", trialDays: 7 },
  "live-funding": { amount: 5900, name: "Live Funding Feed (yearly)", interval: "year", successPath: "/sheets/live/setup/", mode: "subscription", trialDays: 7 },
  // Photograph licenses (/photography/license/). The request carries `photo`
  // (a DSC_ stem from site/photography/hub-data.json); it is copied into the
  // session metadata so photo-download.mjs knows which original to stream.
  // Tiers are non-exclusive; terms are on the page and in the delivered
  // license text. The agencies' contributor terms are non-exclusive too, so
  // selling the same file here is allowed; price parity is not required.
  "photo-license-web":        { amount: 2900,  name: "Photograph license: web and social (one site)", successPath: "/photography/license/success/", photo: true },
  "photo-license-commercial": { amount: 7900,  name: "Photograph license: commercial (one business)", successPath: "/photography/license/success/", photo: true },
  "photo-license-extended":   { amount: 19900, name: "Photograph license: extended (print, editorial, products)", successPath: "/photography/license/success/", photo: true },
  // 2027 printable calendars (/photography/calendars/). PDFs in the photo-files store.
  "photo-calendar-iceland":         { amount: 700,  name: "2027 Iceland calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-japan":           { amount: 700,  name: "2027 Japan calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-switzerland":     { amount: 700,  name: "2027 Switzerland calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-european-cities": { amount: 700,  name: "2027 European Cities calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-arizona-desert":  { amount: 700,  name: "2027 Arizona Desert calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-hawaii":          { amount: 700,  name: "2027 Hawaii calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-best-of":         { amount: 700,  name: "2027 Best Of calendar (PDF)", successPath: "/photography/calendars/success/" },
  "photo-calendar-bundle":          { amount: 1900, name: "2027 calendars, all seven (PDF)", successPath: "/photography/calendars/success/" },
};

// A photo stem as hub-data.json names it: DSC_1326, DSC_6629-Edit, DSC_7559-Pano-Edit.
const PHOTO_RE = /^DSC_[A-Za-z0-9-]{1,40}$/;

function jsonResponse(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function formEncode(params) {
  const parts = [];
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null) continue;
    parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(String(v)));
  }
  return parts.join("&");
}

// Channel attribution sent by analytics.js: how the buyer first and most
// recently arrived (campaign tags, referring site, a Google-ad-click flag,
// landing page, date, and t: the utm_content tag naming the one link, so the
// marketing hub can credit an order to a single placement). Untrusted and
// optional. Each field is clipped to a short safe charset; sales.mjs reads it
// back to report revenue by channel.
const ATTR_FIELDS = { s: 60, m: 40, c: 80, r: 80, l: 120, d: 10, t: 60 };
// Stripe allows 500 characters per metadata value. With every field at its cap
// the JSON would be a little over, so the landing path (the least useful field)
// is shortened first, then the campaign, until it fits.
const ATTR_MAX = 500;
// True when a cleaned touch (JSON string from cleanTouch) names a real source: a campaign source, referrer or ad flag.
function touchHasSource(json) {
  if (!json) return false;
  try { const t = JSON.parse(json); return !!(t.s || t.r || t.g); } catch { return false; }
}
function cleanTouch(t) {
  if (!t || typeof t !== "object") return null;
  const out = {};
  for (const [k, n] of Object.entries(ATTR_FIELDS)) {
    if (typeof t[k] !== "string") continue;
    const v = t[k].replace(/[^\w.\-:/ ]/g, "").slice(0, n);
    if (v) out[k] = v;
  }
  if (t.g === 1 || t.g === true) out.g = 1;
  if (!Object.keys(out).length) return "";
  for (const k of ["l", "c"]) {
    const over = JSON.stringify(out).length - ATTR_MAX;
    if (over > 0 && out[k]) out[k] = out[k].slice(0, Math.max(0, out[k].length - over));
    if (out[k] === "") delete out[k];
  }
  return JSON.stringify(out);
}

/** The page a canceled checkout returns to: the entry's cancelPath, else its success path minus the paid segment. */
export function cancelPathFor(entry) {
  return entry.cancelPath || entry.successPath.replace(/\/(upload|compose|packs\/success|success|subscribed|setup)\/$/, "/");
}

export default async function handler(request, context) {
  if (request.method !== "POST") {
    return jsonResponse(405, { error: "method_not_allowed" });
  }

  const clientIp =
    request.headers.get("x-nf-client-connection-ip") ||
    request.headers.get("x-forwarded-for") ||
    "unknown";

  if (await checkoutRateLimited(clientIp)) {
    return jsonResponse(429, { error: "rate_limited" });
  }

  let body;
  body = await readJson(request, 32 * 1024);
  if (body === null) return jsonResponse(400, { error: "invalid_request" });
  if (!body || typeof body !== "object" || Array.isArray(body) || typeof body.product !== "string" || !body.product) {
    return jsonResponse(400, { error: "invalid_request" });
  }
  const product = body.product;
  const entry = Object.hasOwn(PRODUCT_CATALOG, product) ? PRODUCT_CATALOG[product] : undefined;
  if (!entry) {
    return jsonResponse(400, { error: "unknown_product", detail: product });
  }
  // A product that is not on sale yet: its page has no working Buy button, so only a hand-made request reaches here.
  if (entry.openEnv && Netlify.env.get(entry.openEnv) !== (entry.openValue || "1")) {
    return jsonResponse(400, { error: "not_for_sale", detail: "This product is not on sale yet." });
  }
  // Referral code from a shared report's footer link (?ref=...), passed
  // through as Stripe metadata so stripe-webhook.mjs can forward it to
  // the backend's register-token endpoint. Untrusted input — just a short
  // opaque string, validated server-side against referral_dict, not used
  // for anything here.
  const referralCode = typeof body?.ref === "string" ? body.ref.trim().slice(0, 32) : "";
  // No funnel ids and no arrival label under Do Not Track, Global Privacy Control or a declined choice.
  const noIds = request.headers.get("dnt") === "1" || gpcRequested(request) || readCookie(request, CONSENT_COOKIE) === "0";
  let attrFirst = noIds ? null : cleanTouch(body?.attr?.first);
  const attrLast = noIds ? null : cleanTouch(body?.attr?.last);
  // The pl_attr cookie (set by moderntex-download at trial download, see netlify/lib/attr-cookie.mjs) fills in what the
  // page could not send: a browser that dropped its stored attribution before a buyer returned after the trial.
  // Anything the page did send wins; the cookie only fills a first touch with no source, referrer or ad flag.
  // Read only where it may be kept, so one left from before the visitor was asked is not used.
  const cookieAttr = mayKeepLabel(request, countryCode(request, context)) ? readAttrCookie(request) : null;
  if (cookieAttr && !touchHasSource(attrFirst)) attrFirst = cleanTouch(touchFromCookie(cookieAttr));
  // ModernTex Buy page opened from the app's expired-trial screen: trial day and utm_source, as metadata.
  const trialDay = product === "moderntex" ? cleanTrialDay(body?.td) : "";
  const appSource = product === "moderntex" ? cleanAppSource(body?.src) : "";
  // Reddit ad signal: present only for ModernTex products; a click id is a short opaque token or dropped.
  const isMtx = product === "moderntex" || product === "moderntex-seats";
  const bodyRdt = !!body?.rdt && typeof body.rdt === "object" && !Array.isArray(body.rdt);
  // No `rdt` in the body: fall back to the pl_attr cookie (a Reddit click id, or a first-touch channel of paid:reddit).
  const cookieRdt = !bodyRdt && !!cookieAttr && (!!cookieAttr.rdt || cookieAttr.channel === "paid:reddit");
  // Global Privacy Control asks a site not to share data for advertising, so such an order is never marked for Reddit: no
  // click id in Stripe, and the webhook then sends Reddit no purchase report.
  const redditAd = isMtx && !noIds && (bodyRdt || cookieRdt);
  const bodyClick = bodyRdt && typeof body.rdt.c === "string" && /^[\w.\-:=]{1,128}$/.test(body.rdt.c) ? body.rdt.c : "";
  const redditClick = redditAd ? (bodyClick || (cookieAttr ? cookieAttr.rdt : "")) : "";
  // Funnel ids (2026-12-21): the trial id the Mac app put on the Buy link (?tid=, read by the page and sent here as body.tid)
  // and the visitor cookie pl_vid. Each is validated to its exact format, or dropped; neither can block a sale, and neither
  // is sent under Do Not Track, Global Privacy Control or a declined choice. They go into the session metadata (and the
  // payment's), where the webhook copies them to the order record.
  const funnelTid = !noIds && typeof body?.tid === "string" && UUID_V4_RE.test(body.tid) ? body.tid.toLowerCase() : "";
  const cookieVid = readCookie(request, VID_COOKIE);
  const funnelVid = !noIds && VID_RE.test(cookieVid) ? cookieVid : "";
  // Photograph licenses need the photo; anything else ignores it.
  const photo = entry.photo && typeof body?.photo === "string" && PHOTO_RE.test(body.photo) ? body.photo : "";
  if (entry.photo && !photo) {
    return jsonResponse(400, { error: "missing_photo", detail: "Choose a photograph first." });
  }

  // Seat packs: the count is the only thing the client chooses; the unit price comes from the table.
  let seats = 0;
  let seatUnit = 0;
  if (entry.seats) {
    seats = parseSeats(body.seats);
    const unit = seatUnitCents(seats);
    if (unit === null) {
      return jsonResponse(400, {
        error: "invalid_seats",
        detail: `Choose 5, 10, 15 or 20 seats, or any number from 25 to ${MAX_SEATS}. For one to four copies, buy ModernTex at $19.99 each.`,
      });
    }
    seatUnit = unit;
  }

  // Custom bundles: the count is fixed by the product, so the client must name exactly that many known parts.
  let bundleParts = [];
  if (entry.bundle) {
    bundleParts = parseBundleParts(body.apps, [BUNDLES[product].min, BUNDLES[product].max]) || [];
    if (!bundleParts.length) {
      return jsonResponse(400, {
        error: "invalid_apps",
        detail: BUNDLES[product].min === BUNDLES[product].max
          ? `Choose exactly ${BUNDLES[product].count} different parts of the Mac Suite.`
          : `Choose ${BUNDLES[product].min} to ${BUNDLES[product].max} different parts of the Mac Suite.`,
      });
    }
  }

  // The amount in cents this session charges per unit: a bundle's is computed from the chosen parts, every other
  // entry's is fixed in the catalog. Buyer codes and the friend discount never apply to bundles (both refuse them),
  // so a bundle is charged exactly this amount; a Stripe promotion code the buyer types is applied by Stripe on top.
  // ModernTex owners upgrade to the Suite at the Suite price less $30 (netlify/lib/suite-upgrade.mjs). The key is checked
  // offline against the public key here; whether it is used or already in an open checkout is checked below, once the
  // request's idempotency key exists. It never stacks with any discount.
  let upgradeHash = null;
  let upgradeCents = UPGRADE_CENTS;
  let upgradeFrom = "moderntex";
  let upgradeLabel = "ModernTex";
  if (product === "app-suite" && typeof body.upgrade_key === "string" && body.upgrade_key.trim()) {
    if (typeof body.code === "string" && body.code.trim()) {
      return jsonResponse(400, { error: "upgrade_no_code", detail: "The upgrade price cannot be combined with a code." });
    }
    // A throwaway public key (MODERNTEX_LICENSE_PUBLIC_KEY) is honoured only with a Stripe TEST key, never in live mode.
    const testPub = String(checkoutSecretKey() || "").startsWith("sk_test_") ? Netlify.env.get("MODERNTEX_LICENSE_PUBLIC_KEY") : "";
    if (!verifyModernTexKey(body.upgrade_key, { publicB64: testPub || undefined })) {
      return jsonResponse(400, { error: "upgrade_key_not_valid", detail: "That is not a ModernTex licence key. Paste the key from your purchase email; it starts with MTX1-." });
    }
    upgradeHash = keyHash(body.upgrade_key);
  } else if (product === "app-suite" && body.upgrade_session) {
    // A single-app buyer upgrades for the Suite price less what that order paid. The page sends only the order's
    // session id; the order is read from Stripe here and the price is worked out from it. Never a silent full price.
    if (typeof body.code === "string" && body.code.trim()) {
      return jsonResponse(400, { error: "upgrade_no_code", detail: "The upgrade price cannot be combined with a code." });
    }
    let credit;
    try {
      credit = await creditForSession(body.upgrade_session);
    } catch (err) {
      console.error("checkout: upgrade order lookup failed:", err?.message);
      return jsonResponse(503, { error: "upgrade_check_failed", detail: "Could not check your order just now. Try again in a minute." });
    }
    if (!credit) return jsonResponse(400, { error: "upgrade_order_not_valid", detail: "This order does not qualify for the Suite upgrade price." });
    upgradeHash = sessionHash(body.upgrade_session);
    upgradeCents = credit.cents;
    upgradeFrom = credit.product;
    upgradeLabel = credit.label;
  }

  const unitAmount = upgradeHash ? upgradeCents : entry.bundle ? bundleCents(bundleParts) : entry.amount;

  // A buyer's cross-sell code (netlify/lib/buyer-codes.mjs): 30% off one other product, once. A code that does not
  // apply is refused with a plain reason (the page shows it, and site.js forgets the code so the next press goes
  // through at full price); it is never silently dropped, so nobody pays full price thinking the code was used.
  let buyerCode = null;
  if (typeof body.code === "string" && body.code.trim()) {
    let check;
    try {
      check = await checkCode(getStore(BUYER_CODE_STORE), body.code, product, entry);
    } catch (err) {
      console.error("checkout: buyer code check failed:", err?.message);
      return jsonResponse(503, { error: "code_check_failed", detail: "Could not check your code just now. Try again in a minute." });
    }
    if (!check.ok) return jsonResponse(400, { error: "code_not_valid", detail: `${check.detail} Press the button again to buy at the full price.` });
    buyerCode = check;
  }

  // A friend's referral link (netlify/lib/referrals.mjs): 20% off when the code belongs to a real buyer and the
  // product qualifies. Never with a buyer code. Any failure to check means the full price, never a blocked sale.
  let friend = false;
  if (!buyerCode && !upgradeHash && REF_RE.test(referralCode) && friendEligible(product, entry)) {
    friend = await checkRef(getStore(BUYER_CODE_STORE), referralCode, { secret: Netlify.env.get("BACKEND_WEBHOOK_SECRET") });
  }

  // New sessions use the new Stripe account only while STRIPE_NEW_ACCOUNT is on (netlify/lib/stripe-account.mjs); otherwise unchanged.
  const secretKey = checkoutSecretKey();
  // An entry with an inline amount may also name an env Price; the env Price wins when it is set.
  const envPrice = entry.envKey ? Netlify.env.get(priceEnvName(entry.envKey)) : "";
  const priceId = entry.seats ? null : unitAmount ? (envPrice || null) : envPrice;
  const inlinePrice = !priceId && (unitAmount || entry.seats);
  if (!secretKey || (!inlinePrice && !priceId)) {
    return jsonResponse(500, {
      error: "misconfigured",
      detail: `Set STRIPE_SECRET_KEY and ${priceEnvName(entry.envKey)} on this site.`,
    });
  }

  const requestOrigin = request.headers.get("origin");
  const origin = ALLOWED_ORIGINS.has(requestOrigin) ? requestOrigin : DEFAULT_ORIGIN;

  // Derive a stable Idempotency-Key from the buyer's client + the product
  // they're buying, bucketed into a short time window. A client retry (lost
  // response, timeout, double-click) for the same buyer+product within the
  // window reuses the same key, so Stripe returns the original Checkout
  // Session instead of creating a second, independently payable one. A
  // genuinely new purchase attempt after the window (or by a different
  // client) still gets a fresh session.
  // Pages that send a per-page-load `attempt` nonce (Vitae Plus) keep two buyers behind one
  // campus NAT apart; the referral code and attribution are included so
  // differing tags never collide (Stripe rejects a reused key with new params).
  const attempt = typeof body?.attempt === "string" && /^[A-Za-z0-9_-]{8,64}$/.test(body.attempt) ? body.attempt : "";
  // Stripe as merchant of record for this product (off unless STRIPE_MANAGED_PAYMENTS names it); see
  // netlify/lib/managed-payments.mjs. Part of the idempotency key, because Stripe rejects a reused key with new params.
  // Paper Review only: the buyer ran the free check on this device in the last 30 days (a flag, no identifier).
  const prPreview = product.startsWith("paper-review") && body?.pr_preview === 1;
  const managed = managedPaymentsOn(product, Netlify.env.get("STRIPE_MANAGED_PAYMENTS"));
  const timeBucket = Math.floor(Date.now() / IDEMPOTENCY_WINDOW_MS);
  // Optional second app at 25% off (netlify/lib/addons.mjs). Single Mac apps only, never with a discount or Managed
  // Payments. Any failure to find the Prices gives [] and the checkout is exactly what it was. It is part of the
  // idempotency key below, so a retry that finds different rows gets a fresh session instead of a Stripe key clash.
  let addonRows = [];
  try {
    addonRows = await pickAddons({ product, entry, managed, discounted: !!(buyerCode || friend || upgradeHash), secretKey });
  } catch (_) { addonRows = []; }
  // A single Mac app with an inline price names its fixed Stripe product (netlify/lib/app-products.mjs), so a
  // promotion code limited to the Mac apps (BLACKFRIDAY26) can apply. null keeps the inline product exactly as before.
  let fixedProduct = null;
  if (inlinePrice && !photo && !entry.bundle && !entry.seats && !entry.interval && !upgradeHash) {
    fixedProduct = entry.productFromPrice
      ? await productOfPrice(secretKey, Netlify.env.get(priceEnvName(entry.productFromPrice)))
      : await appProductId(secretKey, product, unitAmount);
  }
  const idempotencyKey = createHash("sha256")
    .update(`v7:${buyerCode ? "xs" + buyerCode.code + ":" : ""}${friend ? "fr:" : ""}${managed ? "mp:" : ""}${clientIp}:${product}:${timeBucket}:${attempt}:${referralCode}:${attrFirst}:${attrLast}:${trialDay}:${appSource}:${redditAd ? "r" + redditClick : ""}:${photo}:${seats}:${bundleParts.join("+")}:${prPreview ? "pv" : ""}${fixedProduct ? ":fp" + fixedProduct : ""}${addonRows.length ? ":ao" + addonRows.map((r) => r[0]).join("+") : ""}${upgradeHash ? ":up" + upgradeHash + (upgradeFrom === "moderntex" ? "" : ":" + upgradeCents) : ""}${funnelTid ? ":ft" + funnelTid : ""}${funnelVid ? ":fv" + funnelVid : ""}`)
    .digest("hex");

  if (upgradeHash) {
    let upgrade;
    try {
      upgrade = await upgradeState(getStore(UPGRADE_STORE), upgradeHash, idempotencyKey);
    } catch (err) {
      console.error("checkout: upgrade check failed:", err?.message);
      return jsonResponse(503, { error: "upgrade_check_failed", detail: `Could not check your ${upgradeFrom === "moderntex" ? "key" : "order"} just now. Try again in a minute.` });
    }
    if (upgrade.state === "used") return jsonResponse(400, { error: "upgrade_used", detail: `This ${upgradeLabel} ${upgradeFrom === "moderntex" ? "key" : "order"} has already been used for a Suite upgrade.` });
    // Its checkout is still open (Back, then the button again): give the same one back rather than a refusal.
    if (upgrade.state === "resume") return jsonResponse(200, { url: upgrade.url, id: upgrade.id, product });
    if (upgrade.state === "open") return jsonResponse(409, { error: "upgrade_open", detail: `An upgrade checkout for this ${upgradeFrom === "moderntex" ? "key" : "order"} was opened in the last half hour. Finish it there, or try again once it expires.` });
  }

  // Attach the product key as Stripe metadata so the webhook can route
  // correctly without re-deriving from price_id.
  const mode = entry.mode || "payment";
  const params = {
    mode,
    // Instant methods only. Card also carries Apple Pay and Google Pay; Link
    // is Stripe's saved-card wallet. Delayed methods (bank debits) would
    // complete with payment_status "unpaid", and stripe-webhook only delivers
    // on "paid" and never handles checkout.session.async_payment_succeeded.
    "payment_method_types[0]": "card",
    "payment_method_types[1]": "link",
    // Lets a buyer enter a promotion code created in the Stripe dashboard.
    allow_promotion_codes: "true",
    ...(inlinePrice
      ? {
          "line_items[0][price_data][currency]": "usd",
          "line_items[0][price_data][unit_amount]": String(entry.seats ? seatUnit : unitAmount),
          ...(fixedProduct
            ? { "line_items[0][price_data][product]": fixedProduct }
            : { "line_items[0][price_data][product_data][name]": photo ? `${entry.name}: ${photo}` : entry.bundle ? (isResearchSuite(bundleParts) ? `Purplelink Research Suite: ${partsSentence(bundleParts)}` : `${entry.name}: ${partsSentence(bundleParts)}`) : upgradeHash ? `${entry.name} (upgrade for ${upgradeLabel} owners)` : entry.name }),
          ...(entry.interval ? { "line_items[0][price_data][recurring][interval]": entry.interval } : {}),
        }
      : { "line_items[0][price]": priceId }),
    "line_items[0][quantity]": String(entry.seats ? seats : 1),
    success_url: `${origin}${entry.successPath}?session_id={CHECKOUT_SESSION_ID}`,
    // Strips the terminal path segment to send a canceled checkout back to
    // the product's own landing page instead of the paid confirmation page.
    // "subscribed" (digest-monthly/digest-annual's successPath is
    // /blog/digest/subscribed/) was missing until 2026-09-21: nothing matched,
    // so a canceled — unpaid — digest checkout landed on the "You're
    // subscribed" page.
    // ?checkout=canceled lets the page say plainly that nothing was charged.
    // An entry's own cancelPath wins (response-draft has no /draft/ page: its cancel was a 404 until 2026-11-14).
    cancel_url: `${origin}${cancelPathFor(entry)}?checkout=canceled`,
    "metadata[product]": product,
  };
  // customer_creation is only valid in "payment" mode -- Stripe always
  // creates a Customer automatically for "subscription" mode sessions, and
  // rejects the param outright if it's present there.
  if (mode === "payment") {
    params.customer_creation = "if_required";
  }
  params["custom_text[submit][message]"] = [REFUND_TEXT[product], TAX_TEXT].filter(Boolean).join(" ");
  // Newsletter notice under the Pay button (netlify/lib/newsletter.mjs adds paying buyers outside the EU, EEA, UK
  // and Switzerland). The submit slot holds the refund line, so it goes in after_submit. If Stripe refuses it, the
  // session is made again without it, so the notice can never block a sale.
  params["custom_text[after_submit][message]"] = CHECKOUT_NOTICE;
  if (entry.seats) params["metadata[seats]"] = String(seats);
  if (entry.bundle) params["metadata[apps]"] = bundleParts.join(",");
  if (referralCode) {
    params["metadata[referral_code]"] = referralCode;
  }
  if (photo) {
    params["metadata[photo]"] = photo;
  }
  if (trialDay) params["metadata[trial_day]"] = trialDay;
  if (appSource) params["metadata[app_source]"] = appSource;
  if (prPreview) params["metadata[pr_preview]"] = "1";
  if (attrFirst) params["metadata[attr_first]"] = attrFirst;
  if (attrLast) params["metadata[attr_last]"] = attrLast;
  // ModernTex sale from a Reddit ad (the browser sends `rdt` only for that visitor and never under Do Not Track):
  // the webhook reads these two to send Reddit's server-side Purchase event. See netlify/lib/reddit-capi.mjs.
  if (redditAd) {
    params["metadata[reddit_ad]"] = "1";
    if (redditClick) params["metadata[reddit_click_id]"] = redditClick;
  }
  const funnelKeys = [];
  for (const [k, v] of [["tid", funnelTid], ["vid", funnelVid]]) {
    if (!v) continue;
    params[`metadata[${k}]`] = v;
    funnelKeys.push(`metadata[${k}]`);
    // The same ids on the payment (or subscription) object, so a refund or dispute can be traced to the trial.
    const second = mode === "subscription" ? `subscription_data[metadata][${k}]` : `payment_intent_data[metadata][${k}]`;
    params[second] = v;
    funnelKeys.push(second);
  }
  if (mode === "subscription") {
    // Copy the product key onto the Subscription too, so customer.subscription.*
    // events and the dashboard can tell a Vitae Plus subscription from a digest one.
    params["subscription_data[metadata][product]"] = product;
    if (attrFirst) params["subscription_data[metadata][attr_first]"] = attrFirst;
    if (attrLast) params["subscription_data[metadata][attr_last]"] = attrLast;
    // paper-review-annual: the buyer ticks "I agree to the Terms of Service" before paying for an auto-renewing plan.
    // Stripe refuses this parameter unless a Terms URL (https://purplelink.llc/terms/) is set under Settings > Public
    // details in the dashboard (Ben approved setting it, 2026-11-05). The renewal terms also sit beside the Pay button.
    if (product === "paper-review-annual") params["consent_collection[terms_of_service]"] = "required";
    if (entry.trialDays) {
      params["subscription_data[trial_period_days]"] = String(entry.trialDays);
    }
  }

  // The new Stripe account rejects payment_method_types ("no longer supported"; methods come from the Dashboard
  // settings there, which must stay limited to card and Link). Live error 2026-11-06 on Paper Review.
  if (newAccountActive()) {
    delete params["payment_method_types[0]"];
    delete params["payment_method_types[1]"];
  }
  if (managed) applyManagedPayments(params, product);
  // The buyer is added to the newsletter only when the notice is really on the page (stripe-webhook.mjs checks this
  // flag). Managed Payments strips custom_text, so those sessions carry no flag.
  if (params["custom_text[after_submit][message]"]) params["metadata[nl_notice]"] = "1";
  if (addonRows.length) {
    setOptionalItems(params, addonRows);
    // Only says which rows were OFFERED (the webhook reads the paid line items for what was bought).
    params["metadata[addon_offered]"] = addonRows.map((r) => r[0]).join(",");
  }

  // The upgrade price is the whole discount: no promotion-code box, and the webhook records the key hash as used.
  if (upgradeHash) {
    delete params.allow_promotion_codes;
    params["metadata[upgrade_from]"] = upgradeFrom;
    params["metadata[upgrade_key_hash]"] = upgradeHash;
    // The key's reservation outlives the session, so two upgrade checkouts for one key are never open at once.
    // Counted from the end of the idempotency window, not from now: a repeated press must send Stripe the same value.
    params.expires_at = String(((timeBucket + 1) * IDEMPOTENCY_WINDOW_MS) / 1000 + UPGRADE_SESSION_SECONDS);
  }

  // Stripe takes either a fixed discount or the promotion-code box, not both, so a code replaces the box.
  if (buyerCode) {
    delete params.allow_promotion_codes;
    params["discounts[0][coupon]"] = buyerCode.coupon;
    params["metadata[buyer_code]"] = buyerCode.code;
  } else if (friend) {
    delete params.allow_promotion_codes;
    params["discounts[0][coupon]"] = FRIEND_COUPON;
    params["metadata[friend_discount]"] = String(FRIEND_PERCENT);
  }

  // Checkout recovery (netlify/lib/checkout-recovery.mjs): consent box plus a recovery link when the session
  // expires unpaid. If Stripe ever rejects those parameters, the session is created again without them, so the
  // experiment can never block a sale.
  const recovery = mode === "payment" ? recoveryParams(product) : {};
  const post = async (p, key) => {
    const r = await fetch(`${STRIPE_API}/checkout/sessions`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${secretKey}`,
        "Content-Type": "application/x-www-form-urlencoded",
        "Idempotency-Key": key,
      },
      body: formEncode(p),
    });
    let d = null;
    try { d = await r.json(); } catch (_) { d = null; }
    return { resp: r, data: d };
  };

  let resp, data;
  try {
    ({ resp, data } = await post({ ...params, ...recovery }, idempotencyKey));
    if (!resp.ok && Object.keys(recovery).length && isRecoveryParamError(data)) {
      console.error("checkout: recovery parameters rejected, retrying without them:", data?.error?.param || data?.error?.code);
      ({ resp, data } = await post(params, `${idempotencyKey}:norecovery`));
    }
    if (!resp.ok && /after_submit|custom_text/i.test(`${data?.error?.param || ""} ${data?.error?.message || ""}`)) {
      console.error("checkout: newsletter notice rejected, retrying without it:", data?.error?.param || data?.error?.code);
      delete params["custom_text[after_submit][message]"];
      delete params["metadata[nl_notice]"];
      ({ resp, data } = await post({ ...params, ...recovery }, `${idempotencyKey}:nonotice`));
      if (!resp.ok && Object.keys(recovery).length && isRecoveryParamError(data)) {
        ({ resp, data } = await post(params, `${idempotencyKey}:nonotice:norecovery`));
      }
    }
  } catch (err) {
    console.error("checkout: stripe request failed:", err?.name, err?.message);
    return jsonResponse(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." });
  }

  // The funnel ids are for measurement: if Stripe refuses them, the session is made again without them.
  if (!resp.ok && funnelKeys.length && /metadata/i.test(`${data?.error?.param || ""} ${data?.error?.message || ""}`)) {
    console.error("checkout: funnel metadata rejected, retrying without it:", data?.error?.param || data?.error?.code);
    for (const k of funnelKeys) delete params[k];
    try {
      ({ resp, data } = await post({ ...params, ...recovery }, `${idempotencyKey}:nofunnel`));
    } catch (err) {
      console.error("checkout: stripe request failed:", err?.name, err?.message);
      return jsonResponse(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." });
    }
  }

  // If Stripe refuses the optional rows, the session is created again without them, so the upsell can never block a sale.
  if (!resp.ok && addonRows.length && /optional_items/i.test(`${data?.error?.param || ""} ${data?.error?.message || ""}`)) {
    console.error("checkout: optional items rejected, retrying without them:", data?.error?.param || data?.error?.code);
    const bare = { ...params };
    for (const k of Object.keys(bare)) if (k.startsWith("optional_items[")) delete bare[k];
    delete bare["metadata[addon_offered]"];
    try {
      ({ resp, data } = await post({ ...bare, ...recovery }, `${idempotencyKey}:noaddon`));
    } catch (err) {
      console.error("checkout: stripe request failed:", err?.name, err?.message);
      return jsonResponse(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." });
    }
  }

  if (data === null) {
    return jsonResponse(502, { error: "stripe_bad_response" });
  }

  // The friend coupon is made the first time it is needed. If Stripe still refuses it, the sale goes ahead at the
  // full price with the promotion-code box back.
  const couponError = (d) => /coupon|discount/i.test(`${d?.error?.param || ""} ${d?.error?.code || ""} ${d?.error?.message || ""}`);
  if (!resp.ok && friend && couponError(data)) {
    try {
      if (/no such coupon/i.test(data?.error?.message || "") && (await ensureFriendCoupon(secretKey))) {
        ({ resp, data } = await post({ ...params, ...recovery }, `${idempotencyKey}:coupon`));
      }
      if (!resp.ok && couponError(data)) {
        console.error("checkout: friend coupon refused, retrying at full price:", data?.error?.code);
        const plain = { ...params, allow_promotion_codes: "true" };
        delete plain["discounts[0][coupon]"];
        delete plain["metadata[friend_discount]"];
        ({ resp, data } = await post({ ...plain, ...recovery }, `${idempotencyKey}:nofriend`));
      }
    } catch (err) {
      console.error("checkout: stripe request failed:", err?.name, err?.message);
      return jsonResponse(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." });
    }
    if (data === null) return jsonResponse(502, { error: "stripe_bad_response" });
  }

  if (!resp.ok && buyerCode && /coupon|discount/i.test(`${data?.error?.param || ""} ${data?.error?.code || ""} ${data?.error?.message || ""}`)) {
    return jsonResponse(400, { error: "code_not_valid", detail: "That code has already been used or has expired. Press the button again to buy at the full price." });
  }

  if (!resp.ok) {
    const detail =
      (data && data.error && (data.error.message || data.error.code)) ||
      "Stripe rejected the request.";
    return jsonResponse(502, { error: "stripe_error", detail });
  }

  if (!data.url) {
    return jsonResponse(502, { error: "no_redirect_url" });
  }

  if (upgradeHash) {
    try {
      await reserveUpgrade(getStore(UPGRADE_STORE), upgradeHash, idempotencyKey, { id: data.id, url: data.url, expiresAt: Number(data.expires_at || params.expires_at) });
    } catch (err) {
      // The session exists; without the reservation a parallel checkout is possible, and the webhook reports a double use.
      console.error("checkout: upgrade reserve failed:", err?.message);
    }
  }
  return jsonResponse(200, { url: data.url, id: data.id, product });
}
