// Year keys for porchlight, and the record of what each household has paid for.
//
// Text form: `PCH1-` + Crockford Base32, in groups of five, of 83 bytes:
//   0x01 ‖ 16-byte purchase number ‖ 2-byte big-endian day ‖ 64-byte Ed25519 signature over
//   "PorchlightLicenseV1|" + the first 19 bytes.
// `day` counts whole days from 2020-01-01 UTC; the key is paid through the end of that day. The app reads it in
// Sources/ShieldCore/License.swift; the two MUST stay byte-for-byte compatible. The private key lives only in
// PORCHLIGHT_LICENSE_PRIVATE_KEY and is never logged, returned or committed.
//
// The purchase number is HMAC-SHA256(PORCHLIGHT_PURCHASE_SECRET, "porchlight-purchase|" + address), cut to 16 bytes: one
// address always has the same number and nobody can work it out. The secret is not the signing seed, so a leaked seed can
// be replaced and every buyer keeps their record. PORCHLIGHT_PURCHASE_SECRET itself must never change.
//
// Blobs store "porchlight-licenses", one key per paid order: p/<purchase hex>/<checkout session id> ->
// { day, pi } (the day of payment and the payment intent; no email address). The paid-through day is worked out from
// all of a household's orders each time it is read. The installed @netlify/blobs has no conditional writes, so a
// single summed record could lose a year when two orders arrive together; separate keys cannot.
import { createHmac, sign as edSign } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { ed25519PrivateKeyFromSeed } from "./ed25519-seed.mjs";
import { crockfordBase32Encode } from "./summonly-license.mjs";
import { revocationFor } from "./refunds.mjs";

export const LICENSE_STORE = "porchlight-licenses";
export const YEAR_DAYS = 365;
const DAY_ZERO_MS = Date.UTC(2020, 0, 1);
const DOMAIN = Buffer.from("PorchlightLicenseV1|", "utf8");
const PURCHASE_RE = /^[0-9a-f]{32}$/;

const netlifyEnv = (name) => globalThis.Netlify?.env?.get(name);
const store = () => getStore({ name: LICENSE_STORE, consistency: "strong" });

/** Whole days from 2020-01-01 UTC to the time `seconds` (Unix). */
export const dayOfPayment = (seconds) => Math.floor((seconds * 1000 - DAY_ZERO_MS) / 86_400_000);

/** "December 29, 2027": the last paid day. */
export const paidUntilText = (day) =>
  new Date(DAY_ZERO_MS + day * 86_400_000).toLocaleDateString("en-US", { timeZone: "UTC", year: "numeric", month: "long", day: "numeric" });

/** { privateKey }, or null when the key is not configured or unusable. */
function signingKey(env) {
  const raw = env("PORCHLIGHT_LICENSE_PRIVATE_KEY");
  if (!raw) return null;
  try {
    const privateKey = ed25519PrivateKeyFromSeed(raw); // throws unless the seed is 32 bytes
    return { privateKey };
  } catch {
    return null;
  }
}

export const canSign = (env = netlifyEnv) => signingKey(env) !== null;

/** The secret behind the purchase numbers, or null when it is missing or shorter than 32 bytes. */
function purchaseSecret(env) {
  const bytes = Buffer.from(String(env("PORCHLIGHT_PURCHASE_SECRET") || "").trim(), "base64");
  return bytes.length >= 32 ? bytes : null;
}

/** The 32-hex purchase number for an address, or null (no secret, or no address). */
export function porchlightPurchase(email, env = netlifyEnv) {
  const secret = purchaseSecret(env);
  const who = String(email || "").trim().toLowerCase();
  if (!secret || !who) return null;
  return createHmac("sha256", secret).update("porchlight-purchase|" + who).digest().subarray(0, 16).toString("hex");
}

/** The key text for a purchase number paid through `day`, or null. */
export function signPorchlightKey(purchaseHex, day, env = netlifyEnv) {
  const key = signingKey(env);
  if (!key || !PURCHASE_RE.test(purchaseHex || "") || !Number.isInteger(day) || day < 0 || day > 0xffff) return null;
  const payload = Buffer.concat([Buffer.from([1]), Buffer.from(purchaseHex, "hex"), Buffer.from([day >> 8, day & 255])]);
  const signature = edSign(null, Buffer.concat([DOMAIN, payload]), key.privateKey);
  const groups = crockfordBase32Encode(Buffer.concat([payload, signature])).match(/.{1,5}/g);
  return "PCH1-" + groups.join("-");
}

/**
 * The day a household is paid through, or null when nothing is on record. Each order adds a year to the end of the
 * one before it, or starts at its own day when that has passed. A refunded or disputed order adds nothing
 * (netlify/lib/refunds.mjs); a key already issued still runs to its day. Throws on a storage fault.
 */
export async function paidThroughDay(purchaseHex) {
  if (!PURCHASE_RE.test(purchaseHex || "")) return null;
  const s = store();
  const { blobs } = await s.list({ prefix: `p/${purchaseHex}/` });
  const orders = [];
  for (const b of blobs) {
    const raw = await s.get(b.key);
    if (raw) orders.push({ key: b.key, ...JSON.parse(raw) });
  }
  orders.sort((a, b) => a.day - b.day || (a.key < b.key ? -1 : 1));
  let through = null;
  for (const o of orders) {
    if (o.pi && (await revocationFor({ payment_intent: o.pi }))) continue;
    through = Math.max(o.day, through ?? 0) + YEAR_DAYS;
  }
  return through;
}

/**
 * Record one paid order and return { purchase, day } (the household's paid-through day), or null when there is no
 * purchase secret or address. Safe to call again for the same session, and from the webhook and the success page at
 * once: an order is written under its own session id and only once. Only those two callers may use it. Throws on
 * a storage fault.
 */
export async function grantYear({ email, sessionId, paidAt, paymentIntent = null }, env = netlifyEnv) {
  const purchase = porchlightPurchase(email, env);
  if (!purchase || !/^cs_[A-Za-z0-9_]{10,200}$/.test(sessionId || "")) return null;
  const s = store();
  const key = `p/${purchase}/${sessionId}`;
  if (!(await s.get(key))) {
    const seconds = Number(paidAt) > 0 ? Number(paidAt) : Math.floor(Date.now() / 1000);
    await s.set(key, JSON.stringify({ day: dayOfPayment(seconds), pi: paymentIntent }));
  }
  return { purchase, day: await paidThroughDay(purchase) };
}
