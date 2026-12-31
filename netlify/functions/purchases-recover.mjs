/**
 * Find my purchases. POST { "email": "<address used at checkout>" } from /recover/.
 *
 * ModernTex keys and kit links are emailed once at purchase and never stored,
 * so a lost email used to mean a lost key. This looks up the paid Checkout
 * Sessions for the address in Stripe and emails that same address:
 *   - for ModernTex (alone or in the Mac Suite), a newly signed license key (any validly
 *     signed key unlocks the app) and the download page of the latest purchase;
 *   - for kits, the download page of each purchase.
 * The answer is the same whether or not anything matched, and it goes out
 * before the lookup, so the endpoint says nothing about an address. Requests
 * are capped per address and per IP per UTC day.
 *
 * Env: STRIPE_SECRET_KEY, RESEND_API_KEY, MODERNTEX_LICENSE_PRIVATE_KEY
 * (the last through issueModernTexLicense in stripe-webhook.mjs).
 */

import { paidThroughDay, paidUntilText, porchlightPurchase, signPorchlightKey } from "../lib/porchlight-license.mjs";
import { PORCHLIGHT_NAME, PORCHLIGHT_ONE_TIME_LINE } from "../lib/porchlight-product.mjs";
import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { issueKeyfeelLicense } from "../lib/keyfeel-license.mjs";
import { issueTapefolioLicense } from "../lib/tapefolio-license.mjs";
import { issueLenscribLicense } from "../lib/lenscrib-license.mjs";
import { issuePanelyLicense } from "../lib/panely-license.mjs";
import { issueSummonlyLicense } from "../lib/summonly-license.mjs";
import { issueModernTexLicense, licenseKeysForSession, BLOB_DELIVERED_PRODUCTS, LIVE_PRODUCTS } from "./stripe-webhook.mjs";
import { addonPartsOf, entitledParts, isBundleProduct, partsSentence, bundlePartsOf } from "../lib/bundles.mjs";
import { addonsFromSession } from "../lib/addons.mjs";
import { revocationFor, paymentIntentOf } from "../lib/refunds.mjs";
import { lookupKeys } from "../lib/stripe-account.mjs";
import { readJson } from "../lib/body.mjs";
import { humanOk } from "../lib/turnstile.mjs";
import { orderSettled } from "../lib/order-settled.mjs";

const SITE_ORIGIN = "https://purplelink.llc";
const RESEND_API_URL = "https://api.resend.com/emails";
const ORDER_FROM_ADDRESS = "Purplelink LLC <orders@purplelink.llc>";
const ORDER_REPLY_TO = "ben@purplelink.llc";
const EMAIL_PATTERN = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$/;
const PER_EMAIL_DAILY = 3;
const PER_IP_DAILY = 20;
const MAX_PAGES = 5;

function json(status, body) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function clientIpOf(request) {
  return request.headers.get("x-nf-client-connection-ip") || request.headers.get("x-forwarded-for") || "unknown";
}

async function overLimit(kind, value, limit) {
  const day = new Date().toISOString().slice(0, 10);
  const digest = createHash("sha256").update(value).digest("hex").slice(0, 16);
  const key = `rl:purchases-${kind}:${day}:${digest}`;
  const store = getStore("rate-limits");
  const current = parseInt((await store.get(key)) || "0", 10) || 0;
  if (current >= limit) return true;
  await store.set(key, String(current + 1));
  return false;
}

async function stripeGet(path, secretKey) {
  try {
    const resp = await fetch(`https://api.stripe.com/v1${path}`, {
      headers: { Authorization: `Bearer ${secretKey}` },
    });
    if (!resp.ok) return { error: `stripe_${resp.status}` };
    return { data: await resp.json() };
  } catch (_) {
    return { error: "stripe_unreachable" };
  }
}

/** Paid ModernTex and kit purchases made with this address, newest first. */
export async function purchasesForEmail(email, secretKey) {
  const found = new Map();
  // A list is not a 404 when the buyer is in the other account, so past buyers are found by listing each account in turn:
  // the key passed in first, then the new account's key once STRIPE_SECRET_KEY_NEW is set (netlify/lib/stripe-account.mjs).
  const keys = [...new Set([secretKey, ...lookupKeys()])];
  for (const [keyIndex, key] of keys.entries())
  // Stripe matches the email as stored; try it as typed and in lower case.
  for (const address of new Set([email, email.toLowerCase()])) {
    let after = "";
    for (let page = 0; page < MAX_PAGES; page++) {
      const query =
        `/checkout/sessions?customer_details%5Bemail%5D=${encodeURIComponent(address)}&limit=100&expand%5B%5D=data.line_items` +
        (after ? `&starting_after=${encodeURIComponent(after)}` : "");
      const res = await stripeGet(query, key);
      if (res.error) { if (keyIndex === 0) return { error: res.error }; break; }
      const rows = res.data?.data ?? [];
      for (const s of rows) {
        const product = s?.metadata?.product || "";
        if (typeof s?.id !== "string") continue;
        // Live sheets start on a free trial, so their session is complete but unpaid.
        const live = LIVE_PRODUCTS.has(product) && s.status === "complete";
        if (!live && (!orderSettled(s) || !BLOB_DELIVERED_PRODUCTS.has(product))) continue;
        found.set(s.id, { sessionId: s.id, product, created: s.created || 0, seats: parseInt(s?.metadata?.seats || "0", 10) || 0, apps: s?.metadata?.apps || "", addons: addonsFromSession(s).join(","), paymentIntent: paymentIntentOf(s) });
      }
      if (!res.data?.has_more || rows.length === 0) break;
      after = rows[rows.length - 1].id;
    }
  }
  return { purchases: [...found.values()].sort((a, b) => b.created - a.created) };
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

/** The email body for a set of purchases; exported for tests. */
export function recoveryEmail(purchases, license, keyfeelLicense = null, keysBySession = new Map(), tapefolioLicense = null, panelyLicense = null, summonlyLicense = null, lenscribLicense = null, porchlightLicense = null) {
  const lines = [];
  const html = [];
  const mtx = purchases.filter((p) => p.product === "moderntex");
  if (mtx.length) {
    const link = `${SITE_ORIGIN}${BLOB_DELIVERED_PRODUCTS.get("moderntex").successPath}?session_id=${encodeURIComponent(mtx[0].sessionId)}`;
    lines.push("ModernTex", `Download page: ${link}`);
    html.push(`<h3>ModernTex</h3><p><a href="${escapeHtml(link)}">Open your download page</a></p>`);
    if (license) {
      lines.push(`License key (in ModernTex, choose Enter license key and paste it): ${license}`,
        "This is a new key; any key you had before keeps working too.");
      html.push(`<p>License key (in ModernTex, choose Enter license key and paste it):</p>` +
        `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(license)}</p>` +
        `<p>This is a new key; any key you had before keeps working too.</p>`);
    } else {
      lines.push("Reply to this email for your license key.");
      html.push("<p>Reply to this email for your license key.</p>");
    }
    // A second app added to a ModernTex order at checkout: its download is on the same page, its key is here.
    for (const m of mtx) {
      const added = addonPartsOf("moderntex", { addons: m.addons || "" });
      if (!added.length) continue;
      const line = `Also on this order: ${partsSentence(added)}, added at checkout. The download page above has its download.`;
      lines.push(line);
      html.push(`<p>${escapeHtml(line)}</p>`);
      const keyed = [["keyfeel", "Keyfeel", keyfeelLicense], ["tapefolio", "Tapefolio", tapefolioLicense], ["panely", "Panely", panelyLicense], ["summonly", "Summonly", summonlyLicense]];
      for (const [slug, name, key] of keyed) {
        if (!key || !added.includes(slug)) continue;
        lines.push(`${name} license key (in ${name}, choose Enter License Key and paste it): ${key}`);
        html.push(`<p>${name} license key (in ${name}, choose Enter License Key and paste it):</p>` +
          `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(key)}</p>`);
      }
      for (const k of keysBySession.get(m.sessionId) || []) {
        lines.push(`${k.label} license key (paste it into "Enter license key"): ${k.key}`);
        html.push(`<p>${escapeHtml(k.label)} license key (paste it into &quot;Enter license key&quot;):</p>` +
          `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(k.key)}</p>`);
      }
    }
    lines.push("");
  }
  let porchlightShown = false;
  for (const p of purchases.filter((q) => q.product !== "moderntex")) {
    if (p.product === "vitae") {
      // One-time Vitae: the page below signs the lifetime key on request (vitae-license.mjs), so no key is stored or emailed here.
      const vlink = `${SITE_ORIGIN}${BLOB_DELIVERED_PRODUCTS.get("vitae").successPath}?session_id=${encodeURIComponent(p.sessionId)}`;
      lines.push("Vitae", `Page with your license key: ${vlink}`, "");
      html.push(`<h3>Vitae</h3><p><a href="${escapeHtml(vlink)}">Open the page with your license key</a></p>`);
      continue;
    }
    const suite = p.product === "app-suite";
    const bundle = isBundleProduct(p.product);
    const parts = entitledParts(p.product, { apps: p.apps || "", addons: p.addons || "" });
    const live = LIVE_PRODUCTS.has(p.product);
    const entry = live ? LIVE_PRODUCTS.get(p.product) : BLOB_DELIVERED_PRODUCTS.get(p.product);
    const link = `${SITE_ORIGIN}${entry.successPath}?session_id=${encodeURIComponent(p.sessionId)}`;
    const what = live ? "Setup page (your formulas and billing)" : "Download page";
    lines.push(entry.name.charAt(0).toUpperCase() + entry.name.slice(1), `${what}: ${link}`, "");
    html.push(`<h3>${escapeHtml(entry.name.charAt(0).toUpperCase() + entry.name.slice(1))}</h3><p><a href="${escapeHtml(link)}">Open your ${live ? "setup" : "download"} page</a></p>`);
    if (keyfeelLicense && parts.has("keyfeel")) {
      lines.splice(lines.length - 1, 0, `Keyfeel license key (in Keyfeel, choose Enter License Key and paste it): ${keyfeelLicense}`);
      html.push(`<p>Keyfeel license key (in Keyfeel, choose Enter License Key and paste it):</p>` +
        `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(keyfeelLicense)}</p>`);
    }
    if (tapefolioLicense && parts.has("tapefolio")) {
      lines.splice(lines.length - 1, 0, `Tapefolio license key (in Tapefolio, choose Enter License Key and paste it): ${tapefolioLicense}`);
      html.push(`<p>Tapefolio license key (in Tapefolio, choose Enter License Key and paste it):</p>` +
        `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(tapefolioLicense)}</p>`);
    }
    // Lenscrib is sold on its own, so it is matched on the product, not on bundle parts.
    if (lenscribLicense && p.product === "lenscrib") {
      lines.splice(lines.length - 1, 0, `Lenscrib license key (in Lenscrib, choose Enter License Key and paste it): ${lenscribLicense}`);
      html.push(`<p>Lenscrib license key (in Lenscrib, choose Enter License Key and paste it):</p>` +
        `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(lenscribLicense)}</p>`);
    }
    if (porchlightLicense && p.product === "porchlight" && !porchlightShown) {
      porchlightShown = true;
      // One key for the household, however many years were bought. Read from the record; asking here adds no time.
      const line = `Your ${PORCHLIGHT_NAME} key, the same on every Mac at home, paid until ${porchlightLicense.paidUntil}. ${PORCHLIGHT_ONE_TIME_LINE}`;
      const open = `porchlight://key/${porchlightLicense.key}`;
      lines.splice(lines.length - 1, 0, line, porchlightLicense.key, `Or open this link on your Mac: ${open}`);
      html.push(`<p>${escapeHtml(line)}</p><p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(porchlightLicense.key)}</p>` +
        `<p><a href="${escapeHtml(open)}">Open ${escapeHtml(PORCHLIGHT_NAME)} with this key</a></p>`);
    }
    for (const [slug, name, key] of [["panely", "Panely", panelyLicense], ["summonly", "Summonly", summonlyLicense]]) {
      if (key && parts.has(slug)) {
        lines.splice(lines.length - 1, 0, `${name} license key (in ${name}, choose Enter License Key and paste it): ${key}`);
        html.push(`<p>${name} license key (in ${name}, choose Enter License Key and paste it):</p>` +
          `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(key)}</p>`);
      }
    }
    const added = addonPartsOf(p.product, { addons: p.addons || "" });
    if (added.length) {
      const line = `Also on this order: ${partsSentence(added)}, added at checkout. That page has its download, and its license key is below.`;
      lines.splice(lines.length - 1, 0, line);
      html.push(`<p>${escapeHtml(line)}</p>`);
    }
    if (bundle) {
      // A custom bundle: the page lists only the chosen parts; the ModernTex key, if chosen, is only ever emailed.
      const chosen = bundlePartsOf({ product: p.product, apps: p.apps || "" });
      const line = `Your bundle: ${partsSentence(chosen)}. That page has the downloads for the apps you chose` +
        (chosen.includes("vitae-plus") ? " and your lifetime Vitae key." : ".");
      lines.splice(lines.length - 1, 0, line);
      html.push(`<p>${escapeHtml(line)}</p>`);
      if (license && parts.has("moderntex")) {
        lines.splice(lines.length - 1, 0, `ModernTex license key (in ModernTex, choose Enter license key and paste it): ${license}`);
        html.push(`<p>ModernTex license key (in ModernTex, choose Enter license key and paste it):</p>` +
          `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(license)}</p>`);
      }
    }
    if (suite) {
      // The page holds the downloads and the Vitae key; the ModernTex key is only ever emailed.
      lines.splice(lines.length - 1, 0, "That page has the ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses and ModernPaper downloads and your lifetime Vitae key.");
      html.push("<p>That page has the ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses and ModernPaper downloads and your lifetime Vitae key.</p>");
      if (license) {
        lines.splice(lines.length - 1, 0, `ModernTex license key (in ModernTex, choose Enter license key and paste it): ${license}`);
        html.push(`<p>ModernTex license key (in ModernTex, choose Enter license key and paste it):</p>` +
          `<p style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(license)}</p>`);
      }
    }
    // Penpause and Legroom keys are derived from the session, so these are the keys the
    // original purchase email and the download page show.
    const keys = keysBySession.get(p.sessionId) || [];
    if (keys.length) {
      const head = `${keys.length > 1 ? "License keys" : "License key"} (each app runs free for 7 days, then asks for its key; paste it into "Enter license key"):`;
      lines.splice(lines.length - 1, 0, head, ...keys.map((k) => `${k.label}: ${k.key}`));
      html.push(`<p>${escapeHtml(head)}</p>` + keys.map((k) => `<p>${escapeHtml(k.label)}<br>` +
        `<span style="font-family: ui-monospace, monospace; font-size: 14px; letter-spacing: 0.5px;">${escapeHtml(k.key)}</span></p>`).join(""));
    }
  }
  const intro = "Here are the purchases made with this address, as requested.";
  const outro = "If you did not ask for this, you can ignore it; nothing has changed.";
  return {
    subject: "Your Purplelink purchases",
    text: `${intro}\n\n${lines.join("\n")}\n${outro}\n\nPurplelink LLC, Atlanta, Georgia`,
    html: `<p>${intro}</p>${html.join("")}<p>${outro}</p><p>Purplelink LLC, Atlanta, Georgia</p>`,
  };
}

/**
 * Splits out the purchases that were fully refunded or disputed (netlify/lib/refunds.mjs). Their links and keys are
 * not sent again; the email says so in one line instead, since it only ever goes to the buyer's own address.
 */
export async function withoutRevoked(purchases) {
  const kept = [];
  let revoked = 0;
  for (const p of purchases) {
    if (await revocationFor({ payment_intent: p.paymentIntent })) revoked++;
    else kept.push(p);
  }
  return { kept, revoked };
}

const REVOKED_LINE =
  "An order made with this address was refunded or disputed, so its download links and license keys are no longer sent. " +
  "If you think this is a mistake, reply to this email.";

/** The email when every purchase found was refunded or disputed; exported for tests. */
export function revokedOnlyEmail() {
  const outro = "If you did not ask for this, you can ignore it; nothing has changed.";
  return {
    subject: "Your Purplelink purchases",
    text: `${REVOKED_LINE}\n\n${outro}\n\nPurplelink LLC, Atlanta, Georgia`,
    html: `<p>${REVOKED_LINE}</p><p>${outro}</p><p>Purplelink LLC, Atlanta, Georgia</p>`,
  };
}

async function sendRecovery(to, purchases, revoked = 0) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  if (!apiKey) return false;
  if (!purchases.length) return postMail(apiKey, to, revokedOnlyEmail());
  // The ModernTex key is derived from the newest ModernTex or Suite purchase, so it matches what that
  // purchase's own email and download page show. Keyfeel's and Tapefolio's keys are derived from the address (their own schemes).
  const mtxPurchase = purchases.find((p) => p.product === "moderntex" || p.product === "app-suite" || entitledParts(p.product, { apps: p.apps || "", addons: p.addons || "" }).has("moderntex"));
  const license = mtxPurchase ? issueModernTexLicense(mtxPurchase.sessionId) : null;
  const keyfeelLicense = purchases.some((p) => p.product === "keyfeel" || p.product === "app-suite" || entitledParts(p.product, { apps: p.apps || "", addons: p.addons || "" }).has("keyfeel")) ? issueKeyfeelLicense(to) : null;
  const tapefolioLicense = purchases.some((p) => p.product === "tapefolio" || p.product === "app-suite" || entitledParts(p.product, { apps: p.apps || "", addons: p.addons || "" }).has("tapefolio")) ? issueTapefolioLicense(to) : null;
  const hasPart = (slug) => purchases.some((p) => p.product === slug || p.product === "app-suite" || entitledParts(p.product, { apps: p.apps || "", addons: p.addons || "" }).has(slug));
  const panelyLicense = hasPart("panely") ? issuePanelyLicense(to) : null;
  const summonlyLicense = hasPart("summonly") ? issueSummonlyLicense(to) : null;
  const lenscribLicense = purchases.some((p) => p.product === "lenscrib") ? issueLenscribLicense(to) : null;
  let porchlightLicense = null;
  if (purchases.some((p) => p.product === "porchlight")) {
    // A fault leaves the key out; the page link in the same email still shows it.
    try {
      const number = porchlightPurchase(to);
      const day = number ? await paidThroughDay(number) : null;
      const key = day !== null ? signPorchlightKey(number, day) : null; // null too when the signing key is missing
      if (key) porchlightLicense = { key, paidUntil: paidUntilText(day) };
    } catch (err) { console.error("purchases-recover: porchlight record unreadable:", err?.name); }
  }
  const keysBySession = new Map(purchases.map((p) => [p.sessionId, licenseKeysForSession(p.product, p.sessionId, { seats: p.seats || 0, apps: p.apps || "", addons: p.addons || "" }).filter((k) => k.slug !== "moderntex")]));
  const mail = recoveryEmail(purchases, license, keyfeelLicense, keysBySession, tapefolioLicense, panelyLicense, summonlyLicense, lenscribLicense, porchlightLicense);
  if (revoked) {
    mail.text = mail.text.replace("If you did not ask for this", `${REVOKED_LINE}\n\nIf you did not ask for this`);
    mail.html = mail.html.replace("<p>If you did not ask for this", `<p>${REVOKED_LINE}</p><p>If you did not ask for this`);
  }
  return postMail(apiKey, to, mail);
}

async function postMail(apiKey, to, mail) {
  try {
    const resp = await fetch(RESEND_API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ from: ORDER_FROM_ADDRESS, reply_to: ORDER_REPLY_TO, to: [to], ...mail }),
    });
    return resp.ok;
  } catch (_) {
    return false;
  }
}

async function recover(email, secretKey) {
  const found = await purchasesForEmail(email, secretKey);
  if (found.error) {
    console.error("purchases-recover: lookup failed", found.error);
    return;
  }
  const { kept, revoked } = await withoutRevoked(found.purchases);
  if ((kept.length || revoked) && !(await sendRecovery(email, kept, revoked))) {
    console.error("purchases-recover: email failed");
  }
}

export default async function handler(request, context) {
  if (request.method !== "POST") return json(405, { error: "method_not_allowed" });
  const body = await readJson(request);
  const email = typeof body?.email === "string" ? body.email.trim() : "";
  if (!EMAIL_PATTERN.test(email)) {
    return json(400, { error: "bad_email", detail: "Enter the email address you used at checkout." });
  }
  if (!(await humanOk(body.human, { action: "recover", ip: clientIpOf(request) }))) return json(403, { error: "human_check", detail: "The spam check did not finish. Reload the page and try again, or email ben@purplelink.llc." });
  if ((await overLimit("ip", clientIpOf(request), PER_IP_DAILY)) ||
      (await overLimit("email", email.toLowerCase(), PER_EMAIL_DAILY))) {
    return json(429, { error: "rate_limited", detail: "Too many requests today. Please try again tomorrow." });
  }
  const secretKey = Netlify.env.get("STRIPE_SECRET_KEY");
  if (!secretKey) return json(500, { error: "misconfigured", detail: "Purchase lookup is not set up." });
  // Answer first, the same way for every address; look up and email afterwards.
  const work = recover(email, secretKey);
  if (context && typeof context.waitUntil === "function") context.waitUntil(work);
  else await work;
  return json(200, { status: "sent_if_found" });
}
