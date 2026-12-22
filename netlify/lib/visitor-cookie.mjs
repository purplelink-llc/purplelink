/**
 * The visitor cookie and the consent choice (2026-12-21; docs/funnel-definition.md, privacy page "Analytics, advertising and cookies").
 *
 *   pl_vid      a random 128-bit id (32 hex), set by the server, HttpOnly, Secure, SameSite=Lax, 180 days. It lets the
 *               funnel follow one browser from a page to a download and to checkout (checkout copies it to the Stripe order).
 *   pl_consent  "1" (allowed) or "0" (declined): the visitor's choice, nothing else. Set by the server too (a cookie written
 *               by a script is capped at 7 days in Safari), HttpOnly, 180 days.
 *   pl_owner    "1": the owner's own browser, set from a private URL (functions/owner-mark.mjs); its events are not recorded.
 *
 * Who gets the cookie:
 *   - Do Not Track: no cookie and no event at all (track.mjs already stops there).
 *   - Global Privacy Control (Sec-GPC: 1): no cookie anywhere, and an existing pl_vid is expired. The event is counted as before.
 *   - The EEA, the UK, Switzerland and an UNKNOWN country (fail closed): no cookie until the visitor allows it.
 *   The trial cookie pl_attr follows the same rule (mayKeepLabel), and an existing one is expired with pl_vid.
 *   - Everyone else: the cookie, unless the visitor declined with the footer link.
 *
 * Every page event carries `cs`, the state it was recorded under:
 *   granted (consent given)  implied (outside the consent area, not declined)  none (consent area, no choice yet)
 *   declined  gpc  na (not a purplelink.llc page: an external site that posts here, no cookie ever)
 * and `cid` (the cookie id) only for granted and implied. `vid`, the daily address hash, is untouched and still on every event.
 */
import { randomBytes } from "node:crypto";
import { NO_CURSOR_COUNTRIES, PAGE_HOSTS } from "./behaviour.mjs";

export const VID_COOKIE = "pl_vid";
export const CONSENT_COOKIE = "pl_consent";
export const OWNER_COOKIE = "pl_owner";
export const ATTR_COOKIE = "pl_attr";   // the ModernTex trial cookie; written and read by lib/attr-cookie.mjs
export const COOKIE_MAX_AGE = 180 * 24 * 60 * 60;
export const VID_RE = /^[0-9a-f]{32}$/;

// The EEA, the UK and Switzerland (the same list the cursor grid uses) plus the Crown dependencies and Gibraltar.
export const CONSENT_COUNTRIES = new Set([...NO_CURSOR_COUNTRIES, "GG", "JE", "IM", "GI"]);

/** True when a visitor from this country (two letters, or "" when unknown) must be asked first. Unknown fails closed. */
export const needsConsent = (country) => !country || CONSENT_COUNTRIES.has(country);

export function readCookie(request, name) {
  try {
    for (const part of (request.headers.get("cookie") || "").split(";")) {
      const i = part.indexOf("=");
      if (i > 0 && part.slice(0, i).trim() === name) return part.slice(i + 1).trim();
    }
  } catch { /* unreadable header: same as none */ }
  return "";
}

export const mintVid = () => randomBytes(16).toString("hex");
const base = (name, value, maxAge) => `${name}=${value}; Path=/; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=Lax`;
export const setVid = (id) => base(VID_COOKIE, id, COOKIE_MAX_AGE);
export const expireVid = () => base(VID_COOKIE, "", 0);
export const expireAttr = () => base(ATTR_COOKIE, "", 0);
export const setConsent = (v) => base(CONSENT_COOKIE, v === "1" ? "1" : "0", COOKIE_MAX_AGE);
export const gpcRequested = (request) => request.headers.get("sec-gpc") === "1";
/** Expiry lines for the cookies this browser sent that it may no longer keep: the visitor id and the trial cookie. */
export const expireTracking = (request) => [
  ...(readCookie(request, VID_COOKIE) ? [expireVid()] : []),
  ...(readCookie(request, ATTR_COOKIE) ? [expireAttr()] : []),
];

/**
 * Two-letter country code of the request, from Netlify's own geolocation, or "" when it is not there or not exactly two
 * letters. Only the country is ever read: city, region, coordinates and the IP never reach a record. Netlify Functions
 * v2 passes it as context.geo.country.code (ISO 3166-1 alpha-2); the x-nf-geo header (base64 JSON, same shape) is the
 * fallback for a runtime that does not pass the context.
 */
export function countryCode(request, context) {
  let code = context && context.geo && context.geo.country && context.geo.country.code;
  if (code == null) {
    try {
      const h = request.headers.get("x-nf-geo");
      if (h) code = JSON.parse(Buffer.from(h, "base64").toString("utf8"))?.country?.code;
    } catch (_) { /* malformed header: treat as absent */ }
  }
  code = typeof code === "string" ? code.trim() : "";
  return /^[A-Za-z]{2}$/.test(code) ? code.toUpperCase() : "";
}

/** True when the arrival label (the pl_attr cookie) may be kept: no DNT or GPC, not declined, and allowed where consent is needed. */
export function mayKeepLabel(request, country) {
  if (request.headers.get("dnt") === "1" || gpcRequested(request)) return false;
  const choice = readCookie(request, CONSENT_COOKIE);
  return choice === "1" || (choice !== "0" && !needsConsent(country));
}
export const isPageHost = (h) => PAGE_HOSTS.has(String(h || "").toLowerCase());

/**
 * What to do about the cookie for one page event.
 * Returns { cs, cid, cookies: [Set-Cookie lines], prompt }. `prompt` is true when the visitor must be asked.
 */
export function decide(request, country, host) {
  if (!isPageHost(host)) return { cs: "na", cid: "", cookies: [], prompt: false };
  const existing = readCookie(request, VID_COOKIE);
  const have = VID_RE.test(existing) ? existing : "";
  const choice = readCookie(request, CONSENT_COOKIE);   // "1", "0" or ""
  if (gpcRequested(request)) return { cs: "gpc", cid: "", cookies: expireTracking(request), prompt: false };
  if (choice === "0") return { cs: "declined", cid: "", cookies: expireTracking(request), prompt: false };
  if (needsConsent(country) && choice !== "1") {
    // No choice yet in the consent area: no cookie. A pl_vid left from a visit outside it is expired, not used.
    return { cs: "none", cid: "", cookies: expireTracking(request), prompt: true };
  }
  const cs = choice === "1" ? "granted" : "implied";
  if (have) return { cs, cid: have, cookies: [], prompt: false };
  const id = mintVid();
  return { cs, cid: id, cookies: [setVid(id)], prompt: false };
}

/** Appends Set-Cookie lines to a Response's headers. */
export function withCookies(res, cookies) {
  for (const c of cookies) res.headers.append("set-cookie", c);
  return res;
}
