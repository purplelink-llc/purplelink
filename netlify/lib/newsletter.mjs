/**
 * The Purplelink newsletter list: about one issue a month on what the company shipped, what it learned and what
 * comes next. Two ways onto it:
 *
 *   "customer"   A paying buyer outside the EU, EEA, UK and Switzerland, added by stripe-webhook.mjs after a paid
 *                order (opt-out: checkout says so, every issue has an unsubscribe link). US law (CAN-SPAM) allows
 *                this; EU/UK soft opt-in would need a refusal box at checkout, which Stripe cannot carry, so those
 *                buyers, and buyers whose billing country is unknown, are never added this way.
 *   "confirmed"  Anyone who signs up on the site and presses the button in the confirmation email
 *                (newsletter-signup.mjs, then confirm-signup.mjs).
 *
 * Nothing here sends an issue. netlify/functions/newsletter-broadcast.mjs sends one, only when
 * scripts/newsletter/newsletter.py send is run for an issue Ben approved himself (docs/newsletter.md).
 *
 * Blobs:
 *   "newsletter"        key: emailHash(email)  value: { email, basis, source, country, createdAt }
 *   "newsletter-unsub"  key: emailHash(email)  value: ISO time. A buyer here is never added again by a purchase;
 *                       a new confirmed signup clears it.
 * Buyers who stopped the day-14 follow-up email ("followup-suppressed") are not added by a purchase either.
 *
 * Unsubscribe links carry an HMAC of the address with its own purpose prefix, so a follow-up or product-news
 * token cannot unsubscribe anyone from this list, and the reverse.
 *
 * Env: SUBSCRIBE_SECRET (signs the links), NEWSLETTER_BUYER_OPTOUT=off stops adding buyers at once.
 */
import { createHmac, timingSafeEqual } from "node:crypto";
import { emailHash } from "./followup.mjs";

export const NEWSLETTER_STORE = "newsletter";
export const NEWSLETTER_UNSUB_STORE = "newsletter-unsub";
export const FOLLOWUP_SUPPRESSED_STORE = "followup-suppressed";
export const NEWSLETTER_CONFIRM_KIND = "newsletter-confirm";
const SITE_ORIGIN = "https://purplelink.llc";
const EMAIL_PATTERN = /^[^\s@<>"`\\]{1,64}@[^\s@<>"`\\]{1,190}\.[^\s@<>"`\\]{2,}$/;

/** EU members, the rest of the EEA, the UK and Switzerland (ISO 3166-1 alpha-2). GB and UK both, to be safe. */
export const NO_OPTOUT_COUNTRIES = new Set([
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU",
  "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
  "IS", "LI", "NO",
  "GB", "UK", "CH",
  // Outermost regions and territories Stripe may report with their own code; EU law applies there.
  "GF", "GP", "MQ", "RE", "YT", "MF", "AX", "GI",
]);

/**
 * The checkout notice (checkout.mjs, custom_text[after_submit]). Kept here so the text and the rule match.
 * Changing it changes the Stripe params, so bump the idempotency key prefix in checkout.mjs in the same change.
 * Every issue must carry List-Unsubscribe (newsletterUnsubscribeUrl) and
 * List-Unsubscribe-Post: List-Unsubscribe=One-Click, so mail clients can offer their own one-click button.
 */
export const CHECKOUT_NOTICE =
  "We send customers the Purplelink newsletter, about once a month. Unsubscribe from any issue. " +
  "Buyers in the EU, EEA, UK and Switzerland are not added unless they sign up.";

export function normalEmail(value) {
  const e = typeof value === "string" ? value.trim().toLowerCase() : "";
  return e.length <= 254 && EMAIL_PATTERN.test(e) ? e : "";
}

/** True when a buyer from this billing country may be added without a signup. Unknown country: false. */
export function optOutAllowed(country) {
  const c = typeof country === "string" ? country.trim().toUpperCase() : "";
  return /^[A-Z]{2}$/.test(c) && !NO_OPTOUT_COUNTRIES.has(c);
}

export function newsletterUnsubscribeToken(email, secret) {
  const e = email.trim().toLowerCase();
  const mac = createHmac("sha256", secret).update(`newsletter-unsub|${e}`).digest("hex").slice(0, 32);
  return `${Buffer.from(e).toString("base64url")}.${mac}`;
}

/** The address a valid token names, or null. */
export function verifyNewsletterUnsubscribeToken(token, secret) {
  if (typeof token !== "string" || token.length > 400 || !secret) return null;
  const [encoded, mac] = token.split(".");
  if (!encoded || !mac) return null;
  let email;
  try { email = Buffer.from(encoded, "base64url").toString("utf8"); } catch { return null; }
  if (!normalEmail(email) || normalEmail(email) !== email) return null;
  const expected = newsletterUnsubscribeToken(email, secret).split(".")[1];
  const a = Buffer.from(mac), b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b) ? email : null;
}

export function newsletterUnsubscribeUrl(email, secret) {
  return `${SITE_ORIGIN}/.netlify/functions/newsletter-unsubscribe?u=${encodeURIComponent(newsletterUnsubscribeToken(email, secret))}`;
}

function parse(raw) {
  try { return raw ? JSON.parse(raw) : null; } catch { return null; }
}

/**
 * Add a buyer after a paid order. `stores` is { list, unsub, followup } (Blobs stores), so tests pass Maps.
 * Returns one of: "added", "exists", "off", "not_paid", "no_notice", "no_email", "country", "unsubscribed".
 * Never throws for a missing field; the caller still wraps it, since enrollment must never touch delivery.
 */
export async function enrollBuyer(session, product, stores, env = {}) {
  if (String(env.NEWSLETTER_BUYER_OPTOUT || "").toLowerCase() === "off") return "off";
  const paid = session && session.payment_status === "paid" && Number(session.amount_total) > 0;
  if (!paid) return "not_paid";
  // Only sessions that showed CHECKOUT_NOTICE (checkout.mjs sets metadata.nl_notice beside it).
  if (!session.metadata || session.metadata.nl_notice !== "1") return "no_notice";
  const details = session.customer_details || {};
  const email = normalEmail(details.email || session.customer_email);
  if (!email) return "no_email";
  const country = details.address && details.address.country;
  if (!optOutAllowed(country)) return "country";
  const key = emailHash(email);
  if (await stores.unsub.get(key)) return "unsubscribed";
  if (await stores.followup.get(key)) return "unsubscribed";
  if (parse(await stores.list.get(key))) return "exists";
  await stores.list.set(key, JSON.stringify({
    email,
    basis: "customer",
    source: `purchase:${String(product || "").slice(0, 60)}`,
    country: String(country).toUpperCase(),
    createdAt: new Date().toISOString(),
  }));
  return "added";
}

/**
 * Add an address that confirmed a signup. A confirmed signup overrides an earlier unsubscribe, since the owner
 * just asked again. Returns "added" or "exists" (a buyer record is upgraded to "confirmed").
 */
export async function addConfirmedSubscriber(email, source, stores) {
  const e = normalEmail(email);
  if (!e) throw new Error("invalid_email");
  const key = emailHash(e);
  const existing = parse(await stores.list.get(key));
  await stores.unsub.delete(key);
  if (existing && existing.basis === "confirmed") return "exists";
  await stores.list.set(key, JSON.stringify({
    email: e,
    basis: "confirmed",
    source: (existing && existing.source) || String(source || "").slice(0, 200),
    country: (existing && existing.country) || "",
    createdAt: (existing && existing.createdAt) || new Date().toISOString(),
    confirmedAt: new Date().toISOString(),
  }));
  return existing ? "exists" : "added";
}

/** True when the address is on the list now. */
export async function isSubscribed(email, stores) {
  const e = normalEmail(email);
  return Boolean(e && parse(await stores.list.get(emailHash(e))));
}

/** Remove the address and remember the choice, so a later purchase does not add it back. */
export async function unsubscribeNewsletter(email, stores) {
  const key = emailHash(email);
  await stores.list.delete(key);
  await stores.unsub.set(key, new Date().toISOString());
}

/*
 * Opt-in from the purchase email. Buyers who were not added by a purchase because their checkout could not show the
 * notice (Managed Payments strips it: every Mac app) or because opt-out is not allowed where they live get one line
 * in the purchase email with a signed link. Only someone who opens it and presses the button joins, as "confirmed"
 * (they asked, from their own inbox). The token has its own purpose prefix, so it is not an unsubscribe token and an
 * unsubscribe token is not an opt-in token.
 */
export const OPTIN_ENROLL_RESULTS = new Set(["no_notice", "country"]);

export function newsletterOptinToken(email, secret) {
  const e = email.trim().toLowerCase();
  const mac = createHmac("sha256", secret).update(`newsletter-optin|${e}`).digest("hex").slice(0, 32);
  return `${Buffer.from(e).toString("base64url")}.${mac}`;
}

/** The address a valid opt-in token names, or null. */
export function verifyNewsletterOptinToken(token, secret) {
  if (typeof token !== "string" || token.length > 400 || !secret) return null;
  const [encoded, mac] = token.split(".");
  if (!encoded || !mac) return null;
  let email;
  try { email = Buffer.from(encoded, "base64url").toString("utf8"); } catch { return null; }
  if (!normalEmail(email) || normalEmail(email) !== email) return null;
  const expected = newsletterOptinToken(email, secret).split(".")[1];
  const a = Buffer.from(mac), b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b) ? email : null;
}

export function newsletterOptinUrl(email, secret) {
  return `${SITE_ORIGIN}/.netlify/functions/newsletter-optin?u=${encodeURIComponent(newsletterOptinToken(email, secret))}`;
}

/**
 * The purchase-email line for a buyer the purchase did not add (enrollBuyer's result in OPTIN_ENROLL_RESULTS), or
 * empty text and html. Needs the address and the signing secret; without either it offers nothing.
 */
export function newsletterOptinOffer(email, secret, enrollResult) {
  const e = normalEmail(email);
  if (!e || !secret || !OPTIN_ENROLL_RESULTS.has(enrollResult)) return { text: "", html: "" };
  const url = newsletterOptinUrl(e, secret);
  const line = "About once a month I send a short email with new versions, fixes and any sale.";
  return {
    text: `${line} You are not on that list. To join, open this link and press the button:\n${url}\n\n`,
    html: `<p>${line} You are not on that list. <a href="${url}">Join it</a> if you would like it.</p>`,
  };
}
