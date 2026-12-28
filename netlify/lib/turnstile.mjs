/**
 * Cloudflare Turnstile check for the public forms (Ben 2026-12-22). site/newsletter.js holds the browser half.
 *
 * Off until BOTH are in the same deploy: SITE_KEY below (public, and the same value as in site/newsletter.js; a test
 * compares them) and TURNSTILE_SECRET_KEY in the Netlify environment. That way setting the secret early cannot refuse
 * every form while the pages still send no token.
 *
 * A missing, invalid, expired or reused token is refused. Cloudflare being down is not the visitor's fault: a timeout,
 * a network error, a 5xx or an "internal-error" lets the request through to the honeypot and the daily limits, which
 * stay in place either way. An empty token is still sent to Cloudflare for that reason: when Cloudflare is down the page
 * cannot get a token at all, and only asking tells that apart from a bot that never tried. A wrong secret also lets requests through, loudly in the log, because a typo in a setting
 * must not close the support form.
 */
export const SITE_KEY = "";

const VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
const TIMEOUT_MS = 4000;
const MAX_TOKEN = 2048;
const OUR_FAULT = new Set(["missing-input-secret", "invalid-input-secret", "internal-error"]);

export const PURPLELINK_HOSTS = ["purplelink.llc", "www.purplelink.llc"];

/**
 * True when the request may go ahead. `token` is the body's "human" field (or "cf-turnstile-response" on a native
 * form post). `action` is the name the page gave the widget, so a token from one form does not open another.
 */
export async function humanOk(token, { action, ip = "", hosts = PURPLELINK_HOSTS, siteKey = SITE_KEY } = {}) {
  const secret = process.env.TURNSTILE_SECRET_KEY;
  if (!secret || !siteKey) return true;
  if (typeof token !== "string") token = "";
  if (token.length > MAX_TOKEN) return false;

  let result;
  try {
    const body = { secret, response: token };
    if (ip && ip !== "unknown") body.remoteip = ip;
    const r = await fetch(VERIFY_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (r.status >= 500) throw new Error(`http_${r.status}`);
    result = await r.json();
  } catch (err) {
    console.error("turnstile: Cloudflare unreachable, allowing", action, err?.message);
    return true;
  }

  if (result?.success === true) return hosts.includes(result.hostname) && result.action === action;
  const codes = Array.isArray(result?.["error-codes"]) ? result["error-codes"] : [];
  if (codes.some((c) => OUR_FAULT.has(c))) {
    console.error("turnstile: check could not run, allowing", action, codes.join(","));
    return true;
  }
  return false;
}
