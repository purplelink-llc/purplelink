/**
 * Student discount: 30% off one single Mac app, for a buyer who confirms a university email address and says they are
 * a currently enrolled student (Ben, 2026-12-07). The email proves the address belongs to a university; the student
 * part is the buyer's own word (a checkbox), the way MacPaw's student offer works.
 *
 * The discount itself is Stripe coupon STUDENT_30 (30% off once, `applies_to` the fixed Mac-app products), made by
 * scripts/student_discount_coupon.mjs. It is never made here: a coupon without a product list would apply to bundles,
 * the Suite and Paper Review. Each confirmed address gets its own promotion code on that coupon, good for one purchase
 * and 7 days. Bundles, the Suite, add-on rows (their own inline products), Paper Review, sheets, subscriptions and
 * ModernPaper are outside the coupon's product list, so Stripe refuses the code there.
 *
 * Nothing here stores an address: the record key is an HMAC of the lowercase address, and the value lists the codes
 * made for it (id, code, expiry, time), so a second confirmation reuses the open code instead of minting another.
 */
import { createHmac } from "node:crypto";

export const COUPON_ID = "STUDENT_30";
export const PERCENT = 30;
export const CODE_DAYS = 7;
export const MAX_CODES_PER_YEAR = 3;
export const STORE = "student-discount";
export const CONFIRM_KIND = "student-discount";
const YEAR_S = 365 * 24 * 60 * 60;

// University address rules. Ends in .edu (US, including subdomains such as g.harvard.edu), .edu.<cc> (edu.au, edu.cn,
// edu.br ...) or .ac.<cc> (ac.uk, ac.jp, ac.nz ...). Anything else goes to Ben by email and is handled by hand
// (/students/ says so). A list such as Hipo's university-domains-list could widen this later.
const ACADEMIC_RES = [/(^|\.)edu$/, /\.edu\.[a-z]{2}$/, /\.ac\.[a-z]{2}$/];
const DOMAIN_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;

/** True when the address's domain matches a university rule. `email` must already be a valid address. */
export function isAcademicEmail(email) {
  const at = String(email || "").lastIndexOf("@");
  if (at < 1) return false;
  const domain = String(email).slice(at + 1).toLowerCase();
  if (domain.length > 190 || !DOMAIN_RE.test(domain)) return false;
  return ACADEMIC_RES.some((re) => re.test(domain));
}

/** The record key for an address: an HMAC, so the store never holds the address itself. */
export function recordKey(email, secret) {
  return createHmac("sha256", secret).update(`student-discount:${String(email).trim().toLowerCase()}`).digest("hex").slice(0, 32);
}

// No 0/O/1/I/L, so a code read aloud or retyped comes out right.
const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";

/**
 * The n-th code for an address, derived from the record key: the same address and count always give the same code, so
 * a double press or a retry after a lost answer finds the code Stripe already has instead of making a second one.
 */
export function codeFor(key, n, secret) {
  const bytes = createHmac("sha256", secret).update(`student-code:${key}:${n}`).digest();
  let s = "";
  for (const b of bytes.subarray(0, 10)) s += ALPHABET[b % ALPHABET.length];
  return `STUDENT-${s}`;
}

/**
 * The code for a confirmed address: the open one if there is one, else a new one. Returns
 *   { status: "ok", code, expiresAt, reused }
 *   { status: "limit" }        MAX_CODES_PER_YEAR codes already made for this address in the last year
 *   { status: "off" }          coupon STUDENT_30 does not exist or is not valid (the offer is not switched on)
 *   { status: "error", why }   Stripe or the store failed; nothing promised to the buyer
 *
 * `store` is a Netlify Blobs store (get/set), `stripe(method, path, form)` returns { ok, status, data }.
 */
export async function codeForAddress({ email, secret, store, stripe, now = Math.floor(Date.now() / 1000) }) {
  const key = recordKey(email, secret);
  let record;
  try {
    record = JSON.parse((await store.get(key)) || "null");
  } catch (_) {
    return { status: "error", why: "store_read" };
  }
  const codes = Array.isArray(record?.codes) ? record.codes.filter((c) => c && typeof c.id === "string") : [];

  // Reuse the newest code while it has at least an hour left and has not been used.
  const latest = codes[codes.length - 1];
  if (latest && latest.exp > now + 3600) {
    const r = await stripe("GET", `/promotion_codes/${encodeURIComponent(latest.id)}`);
    if (r.ok && r.data?.active === true && (r.data.times_redeemed || 0) === 0) {
      return { status: "ok", code: latest.code, expiresAt: latest.exp, reused: true };
    }
    if (!r.ok && r.status !== 404) return { status: "error", why: `stripe_${r.status}` };
  }

  const recent = codes.filter((c) => c.at > now - YEAR_S);
  if (recent.length >= MAX_CODES_PER_YEAR) return { status: "limit" };

  const coupon = await stripe("GET", `/coupons/${COUPON_ID}`);
  if (coupon.status === 404 || (coupon.ok && coupon.data?.valid !== true)) return { status: "off" };
  if (!coupon.ok) return { status: "error", why: `stripe_${coupon.status}` };

  const code = codeFor(key, codes.length, secret);
  const exp = now + CODE_DAYS * 24 * 60 * 60;
  const base = { code, max_redemptions: "1", expires_at: String(exp), "metadata[purpose]": "student-discount" };
  const errText = (r) => `${r.data?.error?.param || ""} ${r.data?.error?.code || ""} ${r.data?.error?.message || ""}`;
  let made = await stripe("POST", "/promotion_codes", { ...base, "promotion[type]": "coupon", "promotion[coupon]": COUPON_ID });
  if (!made.ok && made.status === 400 && /promotion/.test(errText(made)) && !/already exists/i.test(errText(made))) {
    // Older API versions take `coupon` instead of `promotion` (as scripts/black_friday_promo_code.mjs does).
    made = await stripe("POST", "/promotion_codes", { ...base, coupon: COUPON_ID });
  }
  if (!made.ok && made.status === 400 && /already exists/i.test(errText(made))) {
    // A press that raced this one (or one whose record was not saved) made this code already: use it.
    const found = await stripe("GET", `/promotion_codes?code=${encodeURIComponent(code)}&limit=1`);
    const hit = found.ok ? (found.data?.data || [])[0] : null;
    made = hit ? { ok: true, status: 200, data: hit } : made;
  }
  if (!made.ok || typeof made.data?.id !== "string") return { status: "error", why: `stripe_${made.status}` };

  const entry = { id: made.data.id, code: made.data.code || code, exp: made.data.expires_at || exp, at: now };
  // A code found after a race may already be listed; don't list it twice.
  const next = codes.some((c) => c.id === entry.id) ? codes : [...codes, entry];
  try {
    await store.set(key, JSON.stringify({ codes: next.slice(-10) }));
  } catch (_) {
    // The code exists in Stripe and is shown to the buyer; only the reuse record is missing.
    console.error("student-discount: record not saved");
  }
  return { status: "ok", code: entry.code, expiresAt: entry.exp, reused: false };
}
