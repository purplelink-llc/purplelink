/**
 * Netlify Function — sales reader, owner-only.
 *
 * GET /.netlify/functions/sales?token=SECRET&days=30
 *
 * Both sites sell through the same Stripe account and tag every Checkout
 * Session (and every subscription) with metadata.product, so one pass gives
 * revenue for purplelink.llc and getmuscleonglp.com at once, split by product.
 * The traffic dashboard renders this above the traffic cards.
 *
 * Gated by STATS_TOKEN, the same owner-only token the stats function uses, so
 * the dashboard needs no second credential.
 *
 * Revenue is paid Checkout Sessions plus paid subscription renewals. Every
 * order in `ledger` carries its Stripe fee, net and refunded amount, so the
 * dashboard can report gross and net the way an app-store revenue tool does.
 * Customers appear in the ledger only as a salted hash of their email: enough
 * to count new vs. returning buyers, never the address itself. The emails in
 * `recent` are unchanged from before, for the owner's own "Recent" table.
 */

import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { ownerToken, safeEqual } from "../lib/auth.mjs";
import { HEARD_STORE, heardAnswers } from "../lib/heard.mjs";
import { lookupKeys } from "../lib/stripe-account.mjs";

const STRIPE_API = "https://api.stripe.com/v1";
// Pinned so invoice.subscription / invoice.charge keep the shape this code reads,
// whatever the account's default API version becomes.
const STRIPE_VERSION = "2024-06-20";
const LIFECYCLE_STATS_URL = "https://ben-ampel--purplelink-latextools-web.modal.run/lifecycle/stats";
const LIFECYCLE_TIMEOUT_MS = 10000;
const PAGE_SIZE = 100;
const MAX_PAGES = 10; // 1000 rows per list; `truncated` says when that was not enough

// Product key -> which site sold it. Derived from netlify/functions/checkout.mjs
// and muscleonglp-site/netlify/functions/lib/products.mjs; a key missing here
// still shows up, under "unknown", rather than being dropped.
const SITE_OF_PRODUCT = new Map(Object.entries({
  "paper-review-standard": "purplelink", "paper-review-journal": "purplelink",
  "paper-review-deep": "purplelink", "paper-review-pack-5": "purplelink",
  "paper-review-pack-20": "purplelink", "cover-letter": "purplelink",
  "anonymity-check": "purplelink", "journal-check": "purplelink", "citation-gap": "purplelink",
  "revision-review": "purplelink", "response-review": "purplelink", "response-draft": "purplelink",
  "resume-review": "purplelink", "prose-review": "purplelink", "prose-review-long": "purplelink", "kit-faceless": "purplelink",
  "kit-monetization": "purplelink", "kit-bundle": "purplelink",
  "kit-clip": "purplelink", "moderntex": "purplelink", "moderntex-seats": "purplelink", "outbound-veil": "purplelink", "legroom": "purplelink", "keyfeel": "purplelink", "tapefolio": "purplelink", "lenscrib": "purplelink", "lenses": "purplelink", "rubblefront": "purplelink", "nee": "purplelink", "modernpaper": "purplelink", "panely": "purplelink", "summonly": "purplelink", "porchlight": "purplelink", "freeboard": "purplelink", "app-suite": "purplelink", "bundle-2": "purplelink", "bundle-3": "purplelink",
  "vitae": "purplelink", "vitae-plus-monthly": "purplelink", "vitae-plus-annual": "purplelink",
  "digest-monthly": "purplelink", "digest-annual": "purplelink",
  "sheet-submission": "purplelink", "sheet-tenure": "purplelink", "sheet-jobmarket": "purplelink", "sheet-grantpipeline": "purplelink", "sheet-reviewmatrix": "purplelink", "sheet-bundle": "purplelink",
  "live-scholar": "purplelink", "live-funding": "purplelink",
  "tracker-sheet": "muscleonglp",

  "muscleonglp-guide": "muscleonglp", "protein-playbook": "muscleonglp",
  "complete-pack": "muscleonglp", "creatine-glp1": "muscleonglp",
  "no-gym-plan": "muscleonglp", "off-ramp": "muscleonglp",
  "tracker": "muscleonglp", "workbook": "muscleonglp",
}));

const SITE_LABEL = { purplelink: "purplelink.llc", muscleonglp: "getmuscleonglp.com", unknown: "unattributed" };

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

const bump = (o, k, n = 1) => { if (k) o[k] = (o[k] || 0) + n; };
const isoDay = (ts) => new Date(ts * 1000).toISOString().slice(0, 10);

const STRIPE_TIMEOUT_MS = 15000;

async function stripeGet(path, params, key) {
  const qs = new URLSearchParams(params).toString();
  // A hung Stripe page ends as an error the handler already reports, instead of holding the function until it is killed.
  const resp = await fetch(`${STRIPE_API}${path}${qs ? `?${qs}` : ""}`, {
    headers: { Authorization: `Bearer ${key}`, "Stripe-Version": STRIPE_VERSION },
    signal: AbortSignal.timeout(STRIPE_TIMEOUT_MS),
  });
  if (!resp.ok) throw new Error(`stripe ${path} ${resp.status}: ${(await resp.text()).slice(0, 200)}`);
  return resp.json();
}

/** Every row of a Stripe list endpoint, up to MAX_PAGES pages. `extra` may carry
 *  repeated keys (expand[]) as [key, value] pairs. */
async function stripeList(path, extra, key) {
  const rows = [];
  let startingAfter = null, pages = 0;
  for (; pages < MAX_PAGES; pages++) {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE) });
    for (const [k, v] of extra) params.append(k, v);
    if (startingAfter) params.set("starting_after", startingAfter);
    const page = await stripeGet(path, params, key);
    const data = page.data || [];
    rows.push(...data);
    if (!page.has_more || !data.length) return { rows, truncated: false };
    startingAfter = data[data.length - 1].id;
  }
  return { rows, truncated: true };
}

/** The same list from every configured Stripe account, merged (a list under the wrong account is 200 with no rows). */
async function stripeListAll(path, extra, keys) {
  const parts = await Promise.all(keys.map((k) => stripeList(path, extra, k)));
  return { rows: parts.flatMap((p) => p.rows), truncated: parts.some((p) => p.truncated) };
}

/** Monthly value of one subscription item, in cents. */
function monthlyCents(item) {
  const price = item.price || {};
  const r = price.recurring;
  if (!r) return 0;
  const amount = (price.unit_amount || 0) * (item.quantity || 1);
  const every = r.interval_count || 1;
  const perMonth = { day: 365 / 12, week: 52 / 12, month: 1, year: 1 / 12 }[r.interval] ?? 0;
  return Math.round((amount * perMonth) / every);
}

export default async function handler(request) {
  const url = new URL(request.url);
  const expected = Netlify.env.get("STATS_TOKEN");
  if (!expected) return json(500, { error: "misconfigured", detail: "Set STATS_TOKEN on this site." });
  if (!safeEqual(ownerToken(request, url), expected)) return json(401, { error: "unauthorized" });

  const keys = lookupKeys();
  if (!keys.length) return json(500, { error: "misconfigured", detail: "STRIPE_SECRET_KEY not set." });

  let days = parseInt(url.searchParams.get("days") || "30", 10);
  if (!Number.isFinite(days) || days < 1) days = 30;
  const now = Math.floor(Date.now() / 1000);
  const cutoff = now - days * 86400;

  // The owner's own end-to-end test purchases are real Stripe charges and would
  // otherwise pad the order count and revenue. Kept out of every total and
  // reported separately, so the headline number is money other people paid.
  // Set SALES_EXCLUDE_EMAILS on the site rather than naming addresses here.
  const ownerEmails = new Set(
    (Netlify.env.get("SALES_EXCLUDE_EMAILS") || "")
      .split(",").map((e) => e.trim().toLowerCase()).filter(Boolean),
  );
  const isOwner = (email) => ownerEmails.has((email || "").toLowerCase());
  // Salted with the stats token so the hash can't be matched against a list of
  // addresses by anyone who only sees the dashboard archive.
  // Paper Review only: the job ledger (backend/app.py) links a job to its order by this hash of the Stripe session id.
  const purchaseKey = (id) => createHash("sha256").update(String(id)).digest("hex").slice(0, 16);
  const isPaperReview = (product) => typeof product === "string" && product.startsWith("paper-review");
  const custKey = (email) => email
    ? createHash("sha256").update(`${expected}:${email.trim().toLowerCase()}`).digest("hex").slice(0, 16)
    : "";

  // --- pull everything in parallel ---------------------------------------------
  let sessions, invoices, subs, fees;
  try {
    [sessions, invoices, subs, fees] = await Promise.all([
      stripeListAll("/checkout/sessions", [["expand[]", "data.payment_intent.latest_charge"]], keys),
      stripeListAll("/invoices", [["status", "paid"], ["expand[]", "data.charge"]], keys),
      stripeListAll("/subscriptions", [["status", "all"], ["expand[]", "data.customer"]], keys),
      stripeListAll("/balance_transactions", [["type", "charge"]], keys),
    ]);
  } catch (err) {
    console.error("sales: Stripe unreachable:", String(err).slice(0, 300));
    return json(502, { error: "stripe_unreachable", detail: "Stripe could not be reached. The function log has the reason." });
  }
  // Any list cut at MAX_PAGES. The fee ledger grows with every charge, so it is usually the first to hit the cap.
  const truncated = sessions.truncated || invoices.truncated || subs.truncated || fees.truncated;

  // Stripe fee and net per charge, from Stripe's own ledger.
  const feeOf = new Map(fees.rows.map((t) => [t.source, { fee: t.fee || 0, net: t.net || 0 }]));
  // What an order cost us. Under Stripe Managed Payments the charge includes the sales tax or VAT Stripe remits,
  // and Stripe books that tax inside the balance transaction's `fee` (a $19.99 + $5.00 VAT order showed fee 640,
  // net 1859). `amount` already excludes tax, so amount - net is the real processing cost. Only for USD, where
  // amount and net share a currency; otherwise Stripe's fee as before.
  const costOf = (p) =>
    p.net != null && (p.currency || "usd") === "usd" && p.amount >= p.net ? p.amount - p.net : p.fee;
  const chargeFacts = (charge) => {
    if (!charge || typeof charge !== "object") return { fee: null, net: null, refunded: 0, disputed: false };
    const f = feeOf.get(charge.id);
    return {
      fee: f ? f.fee : null,
      net: f ? f.net : null,
      refunded: charge.amount_refunded || 0,
      disputed: !!charge.disputed,
    };
  };

  // Subscription id -> product key, for mapping renewal invoices.
  const productOfSub = new Map(subs.rows.map((s) => [s.id, (s.metadata && s.metadata.product) || "unknown"]));

  // Channel attribution that checkout.mjs stored as metadata (first and last
  // touch, compact JSON). Absent on orders from before 2026-09-28 and for
  // buyers with Do Not Track or blocked storage.
  const touch = (v) => {
    if (typeof v !== "string" || !v) return null;
    try { const t = JSON.parse(v); return t && typeof t === "object" ? t : null; } catch (_) { return null; }
  };
  const attrOf = (md) => {
    const first = touch(md && md.attr_first), last = touch(md && md.attr_last);
    return first || last ? { first, last } : null;
  };
  // The optional "How did you first hear about us?" answer as its short code, or null when the buyer skipped it or it
  // was not asked. Orders up to 2026-12-21 carry it in the session's custom_fields; later ones answer on the thank-you
  // page (netlify/functions/heard.mjs), so those come from its store.
  let heardLater = new Map();
  try {
    heardLater = await heardAnswers(getStore(HEARD_STORE));
  } catch (err) {
    console.error("sales: heard answers unavailable:", String(err).slice(0, 200));
  }
  const heardOf = (sess) => {
    const f = (sess.custom_fields || []).find((x) => x && x.key === "heard");
    const v = f && f.dropdown && f.dropdown.value;
    if (typeof v === "string" && /^[a-z0-9]{1,20}$/.test(v)) return v;
    return heardLater.get(sess.id) || null;
  };
  const attrOfSub = new Map(subs.rows.map((s) => [s.id, attrOf(s.metadata)]));

  // The Checkout Session that started each subscription. A free trial's first charge is an invoice, so this is how the daily
  // reconciliation finds the session whose order record should exist.
  const sessionOfSub = new Map(sessions.rows
    .filter((s) => typeof s.subscription === "string" && s.subscription && s.status === "complete")
    .map((s) => [s.subscription, { id: s.id, ts: s.created }]));

  // --- one ledger: first purchases and subscription renewals --------------------
  const paid = [];
  for (const s of sessions.rows) {
    if (s.payment_status !== "paid") continue; // trials start at "no_payment_required"
    const product = (s.metadata && s.metadata.product) || "unknown";
    const pi = s.payment_intent && typeof s.payment_intent === "object" ? s.payment_intent : null;
    paid.push({
      id: s.id, kind: "purchase", created: s.created, product,
      site: SITE_OF_PRODUCT.get(product) || "unknown",
      // Revenue excludes tax: under Stripe Managed Payments (netlify/lib/managed-payments.mjs) Stripe adds and remits
      // VAT or sales tax, so amount_total would count tax as ours. Without it amount_tax is 0 and nothing changes.
      amount: (s.amount_total || 0) - ((s.total_details && s.total_details.amount_tax) || 0), currency: s.currency || "usd",
      email: (s.customer_details && s.customer_details.email) || "",
      attr: attrOf(s.metadata),
      heard: heardOf(s),
      // ModernTex in-app Buy links (checkout.mjs metadata) and checkout recovery (Stripe's recovered_from).
      app: (s.metadata && s.metadata.app_source) || null,
      td: (s.metadata && s.metadata.trial_day) || null,
      // A Reddit-ad ModernTex sale (checkout.mjs metadata, from the page or the pl_attr cookie). Whether a click id
      // was present, never the id itself: the marketing hub needs the flag, and the id stays in Stripe.
      reddit: s.metadata && s.metadata.reddit_ad === "1" ? { ad: true, click: !!s.metadata.reddit_click_id } : null,
      recovered: !!s.recovered_from,
      // Paper Review: the job-ledger join key, and whether the buyer ran the free check in the last 30 days
      // (checkout.mjs metadata). Neither identifies anyone.
      ...(isPaperReview(product)
        ? { purchase: purchaseKey(s.id), pr_preview: !!(s.metadata && s.metadata.pr_preview === "1") }
        : {}),
      ...chargeFacts(pi && pi.latest_charge),
    });
  }
  for (const inv of invoices.rows) {
    // The first invoice of a paid (non-trial) subscription is already the
    // Checkout Session above; everything after it is a renewal. A trial's first
    // charge is a "subscription_cycle" invoice, so trial conversions land here.
    if (!["subscription_cycle", "subscription_update"].includes(inv.billing_reason)) continue;
    if (!(inv.amount_paid > 0)) continue;
    const product = productOfSub.get(inv.subscription) || "unknown";
    paid.push({
      id: inv.id, kind: "renewal", created: inv.created, product,
      site: SITE_OF_PRODUCT.get(product) || "unknown",
      amount: inv.amount_paid, currency: inv.currency || "usd",
      email: inv.customer_email || "",
      attr: attrOfSub.get(inv.subscription) || null,
      checkout: sessionOfSub.get(inv.subscription) || null,
      ...chargeFacts(inv.charge),
    });
  }
  paid.sort((a, b) => b.created - a.created);

  const selfTests = paid.filter((p) => isOwner(p.email));
  // Free copies given with a 100%-off code (a friend, a tester) are "paid" in
  // Stripe at $0. They are not customers or orders; counted on their own.
  const comps = paid.filter((p) => !isOwner(p.email) && p.amount === 0);
  const customer = paid.filter((p) => !isOwner(p.email) && p.amount > 0);

  // --- aggregate (same shape as before, renewals now included) -----------------
  const allTime = { orders: customer.length, gross: customer.reduce((n, p) => n + p.amount, 0) };
  const inWindow = customer.filter((p) => p.created >= cutoff);
  const windowTotals = { days, orders: inWindow.length, gross: inWindow.reduce((n, p) => n + p.amount, 0) };

  // Checkouts that expired unpaid in the window, per product, and how many of those buyers ticked the
  // promotional-consent box (only those get a recovery email; netlify/lib/checkout-recovery.mjs).
  // `engaged`: the buyer typed an email on Stripe's page before it expired. A session nobody touched (a link
  // checker, a bot, an automated test) has no email, so engaged is the figure that means a real person left.
  // `consented` and `recoverable` describe the session, not a person: Stripe can record the consent box with no email
  // typed, and recoverable only means the recovery link was switched on. `reachable` (consented AND an email) is the
  // number a recovery email can actually go to (2026-12-02: ModernTex showed 6 consented, 11 recoverable, 0 reachable).
  const abandoned = {};
  for (const s of sessions.rows) {
    if (s.status !== "expired" || !(s.created >= cutoff)) continue;
    const product = (s.metadata && s.metadata.product) || "unknown";
    const a = abandoned[product] || (abandoned[product] = { expired: 0, engaged: 0, consented: 0, reachable: 0, recoverable: 0 });
    a.expired++;
    const email = !!(s.customer_details && s.customer_details.email);
    const consent = !!(s.consent && s.consent.promotions === "opt_in");
    if (email) a.engaged++;
    if (consent) a.consented++;
    if (consent && email) a.reachable++;
    if (s.after_expiration && s.after_expiration.recovery && s.after_expiration.recovery.enabled) a.recoverable++;
  }

  const siteOrders = {}, siteGross = {}, winOrders = {}, winGross = {};
  const prodOrders = {}, prodGross = {}, prodLast = {}, byDay = {};
  for (const p of customer) {
    bump(siteOrders, p.site); bump(siteGross, p.site, p.amount);
    bump(prodOrders, p.product); bump(prodGross, p.product, p.amount);
    if (!prodLast[p.product] || p.created > prodLast[p.product]) prodLast[p.product] = p.created;
    if (p.created >= cutoff) {
      bump(winOrders, p.site); bump(winGross, p.site, p.amount);
      const day = isoDay(p.created);
      byDay[day] = byDay[day] || { orders: 0, gross: 0 };
      byDay[day].orders += 1;
      byDay[day].gross += p.amount;
    }
  }

  const bySite = Object.keys(siteOrders)
    .map((k) => ({
      key: k, label: SITE_LABEL[k] || k,
      orders: siteOrders[k], gross: siteGross[k],
      windowOrders: winOrders[k] || 0, windowGross: winGross[k] || 0,
    }))
    .sort((a, b) => b.gross - a.gross);

  const byProduct = Object.keys(prodOrders)
    .map((k) => ({
      key: k, site: SITE_OF_PRODUCT.get(k) || "unknown",
      orders: prodOrders[k], gross: prodGross[k],
      lastOrder: isoDay(prodLast[k]),
    }))
    .sort((a, b) => b.gross - a.gross);

  const refunds = {
    orders: customer.filter((p) => p.refunded > 0).length,
    amount: customer.reduce((n, p) => n + p.refunded, 0),
    disputes: customer.filter((p) => p.disputed).length,
  };

  // --- subscriptions: MRR, active, trials, churn --------------------------------
  const subRows = subs.rows.filter((s) => {
    const c = s.customer && typeof s.customer === "object" ? s.customer : null;
    return !isOwner(c && c.email);
  });
  const liveStatus = new Set(["active", "past_due"]);
  const perProduct = {};
  let mrr = 0, active = 0, trialing = 0, cancelScheduled = 0;
  let newInWindow = 0, trialsStarted = 0, trialsEnded = 0, trialsConverted = 0, churned = 0;
  for (const s of subRows) {
    const product = (s.metadata && s.metadata.product) || "unknown";
    const row = perProduct[product] || (perProduct[product] = { active: 0, trialing: 0, mrr: 0 });
    const itemsMrr = ((s.items && s.items.data) || []).reduce((n, it) => n + monthlyCents(it), 0);
    if (liveStatus.has(s.status)) { active++; row.active++; mrr += itemsMrr; row.mrr += itemsMrr; }
    if (s.status === "trialing") { trialing++; row.trialing++; }
    if (s.cancel_at_period_end && (liveStatus.has(s.status) || s.status === "trialing")) cancelScheduled++;
    if (s.created >= cutoff) newInWindow++;
    if (s.trial_start && s.trial_start >= cutoff) trialsStarted++;
    if (s.trial_end && s.trial_end >= cutoff && s.trial_end <= now) {
      trialsEnded++;
      if (liveStatus.has(s.status) || (s.status === "canceled" && s.ended_at && s.ended_at > s.trial_end + 86400)) {
        trialsConverted++;
      }
    }
    const endedAfterPaying = s.ended_at && (!s.trial_end || s.ended_at > s.trial_end + 86400);
    if (s.status === "canceled" && s.ended_at >= cutoff && endedAfterPaying) churned++;
  }
  const subscriptions = {
    mrr, active, trialing, cancelScheduled,
    window: { days, new: newInWindow, trialsStarted, trialsEnded, trialsConverted, churned },
    byProduct: perProduct,
  };

  let balance = null;
  try {
    const books = await Promise.all(keys.map((k) => stripeGet("/balance", {}, k)));
    const sum = (rows) => (rows || []).reduce((n, r) => n + r.amount, 0);
    balance = {
      available: books.reduce((n, b) => n + sum(b.available), 0),
      pending: books.reduce((n, b) => n + sum(b.pending), 0),
    };
  } catch (err) {
    // Balance is a nicety; sales still render without it (null). Logged, so a null is not read as "nothing there".
    console.error("sales: balance read failed:", String(err).slice(0, 200));
  }

  // Follow-up email counts from the backend (trial sign-ups and how many
  // bought, reminders waiting, unsubscribes). Optional, like the balance.
  let lifecycle = null;
  const backendSecret = Netlify.env.get("BACKEND_WEBHOOK_SECRET");
  if (backendSecret) {
    // The Modal backend scales to zero between the hourly dashboard reads; a cold container took 4.6 s to answer
    // (2026-12-21) against the old 5 s limit, so every read timed out and lifecycle stayed null. Allow a cold start,
    // and on a timeout try once more: the first attempt has warmed the container.
    for (let attempt = 1; attempt <= 2 && !lifecycle; attempt++) {
      try {
        const r = await fetch(LIFECYCLE_STATS_URL, {
          headers: { "x-webhook-secret": backendSecret },
          signal: AbortSignal.timeout(LIFECYCLE_TIMEOUT_MS),
        });
        if (r.ok) { lifecycle = await r.json(); break; }
        console.error(`sales: lifecycle stats answered ${r.status}`);
        break;
      } catch (err) {
        // The sales figures stand on their own (lifecycle stays null), but the log says why it is missing.
        console.error("sales: lifecycle stats unreachable:", String(err).slice(0, 200));
        if (err?.name !== "TimeoutError") break;
      }
    }
  }

  return json(200, {
    generatedAt: new Date().toISOString(),
    lifecycle,
    currency: "usd",
    allTime,
    window: windowTotals,
    abandoned,
    bySite,
    byProduct,
    byDay,
    recent: customer.slice(0, 12).map((p) => ({
      date: new Date(p.created * 1000).toISOString().slice(0, 16).replace("T", " "),
      product: p.product, site: p.site, amount: p.amount, email: p.email,
    })),
    // Every customer order, newest first. No emails: `cust` is a salted hash.
    ledger: customer.map((p) => ({
      id: p.id, kind: p.kind, ts: p.created, product: p.product, site: p.site,
      gross: p.amount, fee: costOf(p), net: p.net, refunded: p.refunded, disputed: p.disputed,
      cust: custKey(p.email), attr: p.attr, heard: p.heard,
      app: p.app || null, td: p.td || null, recovered: !!p.recovered, reddit: p.reddit || null,
      ...(p.purchase ? { purchase: p.purchase, pr_preview: !!p.pr_preview } : {}),
      // Renewals only: the Checkout Session that started the subscription (id, and its time in seconds).
      ...(p.checkout ? { checkout: p.checkout.id, checkoutTs: p.checkout.ts } : {}),
    })),
    comps: {
      orders: comps.length,
      note: "Free copies given with a 100%-off code, excluded from every figure above.",
      // Paper Review comps only, for the funnel's signups and comp-to-paid figures. No emails: `cust` is a salted hash.
      paperReview: comps.filter((p) => p.purchase).map((p) => ({
        id: p.id, ts: p.created, product: p.product, cust: custKey(p.email), attr: p.attr,
        purchase: p.purchase, pr_preview: !!p.pr_preview,
      })),
    },
    refunds,
    subscriptions,
    balance,
    truncated,
    selfTests: {
      orders: selfTests.length,
      gross: selfTests.reduce((n, p) => n + p.amount, 0),
      note: "Owner test purchases, excluded from every figure above.",
    },
  });
}
