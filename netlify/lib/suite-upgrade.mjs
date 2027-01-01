/**
 * ModernTex owners upgrade to the Mac Suite for the Suite price less $30 (pricing panel 2026-12-21: ChatGPT, Gemini
 * and Claude agreed on "Suite less $30"; the Suite stayed $99.99 on a Grok tiebreak, so the upgrade is $69.99).
 *
 * Proof of ownership is the buyer's ModernTex licence key (MTX1). It is checked here against the PUBLIC key that the
 * app also carries, the same offline check the app does, so no secret is needed and every past buyer qualifies,
 * including the ones whose 30-day cross-sell code has run out. (A refunded ModernTex order's key cannot be told apart
 * here: refund records are keyed by the order, and a key does not lead back to its order.)
 *
 * One key, one upgrade:
 * - The record is keyed by a hash of the DECODED key bytes, so spellings that decode to the same key (O for 0, I or L
 *   for 1, the unused low bit of the last character, case, dashes) all land on one record.
 * - Opening an upgrade checkout reserves the key until just after that session expires, so two upgrade checkouts can
 *   never be open at once. Pressing the button again while it is open gives the buyer the same checkout back.
 * - The paid session's webhook turns the reservation into a used record. A second paid session for the same key
 *   (which the reservation should prevent) is reported so the operator can refund it.
 *
 * The session stays product "app-suite" (delivery, keys, refunds and recovery are the Suite's, unchanged) and only
 * the amount differs. It never stacks: no buyer code, no friend discount, no promotion-code box, no add-on rows.
 * The key itself is never stored, logged, put in a URL or sent to Stripe; only its hash is.
 */
import { createHash, createPublicKey, verify as edVerify } from "node:crypto";
import { PART_CENTS, SUITE_CENTS } from "./bundles.mjs";
import { crockfordDecode } from "./license.mjs";
import { withAddons } from "./addons.mjs";
import { revocationFor } from "./refunds.mjs";
import { stripeFetchAny } from "./stripe-account.mjs";

export const UPGRADE_OFF_CENTS = 3000;
export const UPGRADE_CENTS = SUITE_CENTS - UPGRADE_OFF_CENTS;
export const STORE = "suite-upgrades";
/** Stripe's shortest session lifetime is 30 minutes. checkout.mjs counts this from the end of its idempotency window. */
export const SESSION_SECONDS = 31 * 60;
/** The reservation outlives the session by a minute. */
export const RESERVE_MARGIN_MS = 60 * 1000;
/** The ModernTex public key (same bytes as stripe-webhook.mjs and the app's LicenseKey.swift). */
export const MTX_PUBLIC_KEY_B64 = "2bJapUgUz0FhlnCVgEnPUGOdr6TE8swfvdqHkB/6cBM=";
const DOMAIN = Buffer.from("ModernTexLicenseV1", "utf8");
const b64url = (b64) => b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** The key's 68 decoded bytes (4-byte nonce, 64-byte signature), or null when it is not shaped like an MTX1 key. */
export function keyBytes(key) {
  if (typeof key !== "string" || key.length > 200) return null;
  const t = key.trim().toUpperCase().replace(/[\s-]/g, "");
  if (!t.startsWith("MTX1")) return null;
  const body = t.slice(4);
  if (body.length !== 109) return null;   // 68 bytes in Crockford Base32
  const raw = crockfordDecode(body);
  return raw && raw.length === 68 ? raw : null;
}

/** True when the key was signed by the ModernTex licence key (offline Ed25519 check). Never throws. */
export function verifyModernTexKey(key, { publicB64 = MTX_PUBLIC_KEY_B64 } = {}) {
  const raw = keyBytes(key);
  if (!raw) return false;
  try {
    const publicKey = createPublicKey({ key: { kty: "OKP", crv: "Ed25519", x: b64url(publicB64) }, format: "jwk" });
    return edVerify(null, Buffer.concat([DOMAIN, raw.subarray(0, 4)]), publicKey, raw.subarray(4));
  } catch {
    return false;
  }
}

/** A stable hash of the decoded key for the one-use record and Stripe metadata (the key itself is never kept). */
export function keyHash(key) {
  const raw = keyBytes(key);
  return raw ? createHash("sha256").update("suite-upgrade|").update(raw).digest("hex").slice(0, 32) : null;
}

async function readRec(store, hash) {
  const v = await store.get(`key/${hash}`);
  if (!v) return null;
  try { return typeof v === "string" ? JSON.parse(v) : v; } catch { return { paid: true }; }   // unreadable: treat as used
}

/**
 * Can this key open an upgrade checkout now? { state } is "ok", "used" (paid before), "resume" (its checkout is still
 * open: { id, url } is that checkout) or "open" (reserved by another request with no usable link). Whoever holds the
 * key may resume its checkout. Throws on a store error (checkout then asks to retry).
 */
export async function upgradeState(store, hash, requestId, nowMs = Date.now()) {
  if (!hash) return { state: "used" };
  const rec = await readRec(store, hash);
  if (!rec) return { state: "ok" };
  if (rec.paid) return { state: "used" };
  if (rec.url && rec.expires > nowMs) return { state: "resume", id: rec.session, url: rec.url };
  if (rec.until > nowMs && rec.request !== requestId) return { state: "open" };
  return { state: "ok" };
}

/** Reserves the key for a just-created upgrade session { id, url, expiresAt (Unix seconds) }. Throws on a store error. */
export async function reserveUpgrade(store, hash, requestId, { id, url, expiresAt }) {
  const expires = expiresAt * 1000;
  await store.set(`key/${hash}`, JSON.stringify({ paid: false, request: requestId, session: id || null, url: url || null, expires, until: expires + RESERVE_MARGIN_MS }));
}

/**
 * Records a paid upgrade session. Returns "recorded", "already" (this session was recorded before), "duplicate"
 * (the key had already paid through another session: the caller reports it) or "skipped" (not a paid upgrade).
 * Throws on a store error, so the caller can report that too.
 */
export async function markUpgradeUsed(store, session, nowMs = Date.now()) {
  const hash = session?.metadata?.upgrade_key_hash;
  if (!hash || !/^[0-9a-f]{32}$/.test(hash) || session?.payment_status !== "paid") return "skipped";
  const rec = await readRec(store, hash);
  if (rec && rec.paid) return rec.session === session.id ? "already" : "duplicate";
  await store.set(`key/${hash}`, JSON.stringify({ paid: true, session: session.id, at: new Date(nowMs).toISOString() }));
  return "recorded";
}

// ---- Upgrade from a paid order (roadmap Q6, Ben 2027-01-01) ----
//
// A buyer of one of these apps gets the Suite for its price less what that order paid, offered on the app's success
// page. The paid Checkout Session id is the proof, as it is for the download. An app joins this list once it reaches
// 20 trial downloads (Ben's rule, 2026-10-11); Legroom did on 2027-01-01. ModernTex owners have the key upgrade above.
// The one-use record is the same store, keyed by a hash of the session id, so one order upgrades once.
// A Legroom refund AFTER the upgrade is not clawed back here: see docs/products/app-suite.md.
export const SESSION_UPGRADES = Object.freeze({ "legroom": "Legroom" });
export const SESSION_ID_RE = /^cs_(live|test)_[A-Za-z0-9]{10,200}$/;

/** The one-use record's hash for an order. The prefix keeps it apart from licence-key hashes. */
export function sessionHash(sessionId) {
  return createHash("sha256").update(`suite-upgrade-session|${sessionId}`).digest("hex").slice(0, 32);
}

/**
 * What a Checkout Session (line items and latest charge expanded) is worth towards the Suite:
 * { product, label, paidCents, cents }, or null when it earns no upgrade. Tax and any partial refund are not credited,
 * and the credit never exceeds the app's own price. An order with a second app added at checkout is left out: it is
 * shown on the Suite success page, and it is not a single-app order.
 */
export function sessionCredit(raw) {
  const session = withAddons(raw);
  const product = session?.metadata?.product || "";
  if (!Object.hasOwn(SESSION_UPGRADES, product) || session.metadata.addons) return null;
  if (session.mode !== "payment" || session.payment_status !== "paid" || session.currency !== "usd") return null;
  const charge = session.payment_intent?.latest_charge;
  if (!charge || typeof charge !== "object" || charge.disputed) return null;
  const net = Number(session.amount_total) - Number(session.total_details?.amount_tax || 0) - Number(charge.amount_refunded || 0);
  const paidCents = Math.min(net, PART_CENTS[product]);
  if (!Number.isInteger(paidCents) || paidCents <= 0) return null;
  return { product, label: SESSION_UPGRADES[product], paidCents, cents: SUITE_CENTS - paidCents };
}

/** Reads the order from Stripe and returns its sessionCredit, or null. Throws when Stripe cannot answer. */
export async function creditForSession(sessionId) {
  if (typeof sessionId !== "string" || !SESSION_ID_RE.test(sessionId)) return null;
  const resp = await stripeFetchAny(`https://api.stripe.com/v1/checkout/sessions/${sessionId}?expand[]=line_items&expand[]=payment_intent.latest_charge`);
  if (resp.status === 404) return null;
  if (!resp.ok) throw new Error(`stripe answered ${resp.status}`);
  const session = await resp.json();
  const credit = sessionCredit(session);
  return credit && !(await revocationFor(session)) ? credit : null;
}
