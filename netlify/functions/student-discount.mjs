/**
 * Student discount (netlify/lib/student-discount.mjs): a university address gets a link, the link gets a code.
 *
 *   POST JSON { email, student: true, website }   from /students/. Checks the address is a university one and the
 *        student box is ticked, then emails a signed link (3 days, confirm-token kind "student-discount").
 *        200 { ok: true }                         sent (also the silent answer when the per-address limit is hit)
 *        400 { error: "invalid_email" | "not_academic" | "not_student" | "invalid_json" }
 *        403 forbidden_origin, 413 too_large, 429 rate_limited
 *        503 { error: "unavailable" }             the offer is off (no coupon) or the rate-limit store is down
 *        502 { error: "send_failed" }             Resend refused
 *   GET  ?t=<token>   a page with one button. Changes nothing, so a university mail scanner that opens the link
 *                     does not use up the buyer's code.
 *   POST t=<token>    the button: shows the buyer's code (the open one, or a new one; at most 3 a year per address).
 *
 * The rate limits fail closed, as in send-to-mac.mjs: an unthrottled email sender is worse than a missed offer.
 * Promotion codes are made on the account checkout uses (checkoutSecretKey), or Stripe would refuse them at checkout.
 * No address is stored or logged. Env: RESEND_API_KEY, SUBSCRIBE_SECRET, the Stripe keys of stripe-account.mjs.
 */
import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { escapeHtml, page } from "../lib/fn-page.mjs";
import { signConfirmToken, verifyConfirmToken } from "../lib/confirm-token.mjs";
import { checkoutSecretKey } from "../lib/stripe-account.mjs";
import { humanOk } from "../lib/turnstile.mjs";
import { POSTAL_ADDRESS } from "../lib/trial-reminder.mjs";
import { CONFIRM_KIND, COUPON_ID, PERCENT, STORE, SUITE_AMOUNT_OFF, codeForAddress, isAcademicEmail } from "../lib/student-discount.mjs";

const SITE_ORIGIN = "https://purplelink.llc";
const ALLOWED_ORIGINS = new Set([SITE_ORIGIN, "https://www.purplelink.llc"]);
const FROM_ADDRESS = "Benjamin Ampel <orders@purplelink.llc>";
const REPLY_TO = "ben@purplelink.llc";
const EMAIL_PATTERN = /^[^\s@<>"`\\]{1,64}@[^\s@<>"`\\]{1,190}\.[^\s@<>"`\\]{2,}$/;
const CONTROL = /[\u0000-\u001f\u007f]/;
export const MAX_BODY_BYTES = 4096; // a Turnstile token alone can be 2048
export const PER_IP_DAILY = 5;
export const PER_EMAIL_DAILY = 2;
export const ALL_DAILY = 100;
const FN_PATH = "/.netlify/functions/student-discount";

// The apps the code works on, in the order /students/ lists them (the coupon's product list in
// scripts/student_discount_coupon.mjs). Shown on the code page so the buyer goes straight to one.
export const APPS = [
  ["ModernPaper", "/modernpaper/", 4900], ["ModernTex", "/moderntex/", 1999], ["Outbound Veil", "/outbound-veil/", 2999], ["Tapefolio", "/tapefolio/", 2999],
  ["Lenscrib", "/lenscrib/", 1999], ["Née", "/nee/", 1499], ["Legroom", "/legroom/", 999], ["Keyfeel", "/keyfeel/", 999],
  ["Panely", "/panely/", 999], ["Summonly", "/summonly/", 999], ["Lenses", "/lenses/", 499],
];
const dollars = (c) => `$${(c / 100).toFixed(2)}`;
const studentPrice = (c) => Math.round(c * (100 - PERCENT) / 100);
// The Mac Suite (checkout.mjs "app-suite") and its student price with coupon STUDENT_SUITE_50.
export const SUITE_CENTS = 9999;
const OFFER = "30% off one Mac app, or half off the Mac Suite";

function allowedOrigin(request) {
  const origin = request.headers.get("origin");
  if (!origin) return null;
  if (ALLOWED_ORIGINS.has(origin)) return origin;
  const preview = [Netlify.env.get("DEPLOY_PRIME_URL"), Netlify.env.get("DEPLOY_URL")];
  return preview.includes(origin) ? origin : null;
}

function json(status, body, origin = SITE_ORIGIN) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": origin, "Vary": "Origin", "Cache-Control": "no-store" },
  });
}

const clientIpOf = (request) =>
  request.headers.get("x-nf-client-connection-ip") || request.headers.get("x-forwarded-for") || "unknown";

// Throws when the store is unreachable; the handler answers 503 (fail closed).
async function overLimit(kind, value, limit) {
  const day = new Date().toISOString().slice(0, 10);
  const digest = createHash("sha256").update(String(value)).digest("hex").slice(0, 16);
  const key = `rl:student-${kind}:${day}:${digest}`;
  const limits = getStore("rate-limits");
  const current = parseInt((await limits.get(key)) || "0", 10) || 0;
  if (current >= limit) return true;
  await limits.set(key, String(current + 1));
  return false;
}

async function stripeCall(method, path, form) {
  const key = checkoutSecretKey();
  if (!key) return { ok: false, status: 0, data: null };
  try {
    const r = await fetch(`https://api.stripe.com/v1${path}`, {
      method,
      signal: AbortSignal.timeout(8000),
      headers: { Authorization: `Bearer ${key}`, ...(form ? { "Content-Type": "application/x-www-form-urlencoded" } : {}) },
      body: form ? new URLSearchParams(form).toString() : undefined,
    });
    return { ok: r.ok, status: r.status, data: await r.json().catch(() => null) };
  } catch (_) {
    return { ok: false, status: 0, data: null };
  }
}

// Is the offer switched on (coupon made and valid)? Checked before any email goes out, so nobody is promised a code
// the code page cannot give. Cached for 5 minutes per instance.
let couponCache = { at: 0, on: false };
export function resetCouponCache() { couponCache = { at: 0, on: false }; }
async function offerOn(now = Date.now()) {
  if (now - couponCache.at < 5 * 60 * 1000) return couponCache.on;
  const r = await stripeCall("GET", `/coupons/${COUPON_ID}`);
  if (r.ok || r.status === 404) couponCache = { at: now, on: r.ok && r.data?.valid === true };
  return r.ok && r.data?.valid === true;
}

export function buildEmail(to, link) {
  const text =
    `Here is the link for the Purplelink student discount, ${OFFER}. It works for 3 days:\n${link}\n\n` +
    `Open it and press the button to see your codes. Each code is good for one purchase in the next 7 days; type it in the "Add promotion code" box on the payment page.\n\n` +
    `Questions: reply to this email and I will answer.\n\nBenjamin Ampel`;
  const html =
    `<p>Here is the link for the Purplelink student discount, ${OFFER}. It works for 3 days.</p>` +
    `<p><a href="${escapeHtml(link)}">Get my student codes</a></p>` +
    `<p>Open it and press the button to see your codes. Each code is good for one purchase in the next 7 days; type it in the "Add promotion code" box on the payment page.</p>` +
    `<p>Questions: reply to this email and I will answer.</p><p>Benjamin Ampel</p>`;
  const why = "Someone entered this address on purplelink.llc/students/ and asked for this link. If it was not you, ignore this email: the address was not kept.";
  return {
    from: FROM_ADDRESS, reply_to: REPLY_TO, to: [to], subject: "Your Purplelink student discount link",
    text: `${text}\n\n${why}\n${POSTAL_ADDRESS}`,
    html: `${html}<p>${why}<br>${POSTAL_ADDRESS}</p>`,
  };
}

async function sendMail(mail) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  if (!apiKey) return "no_api_key";
  try {
    const resp = await fetch("https://api.resend.com/emails", {
      method: "POST",
      signal: AbortSignal.timeout(8000),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify(mail),
    });
    return resp.ok ? null : `resend_${resp.status}`;
  } catch (_) {
    return "resend_unreachable";
  }
}

const help = '<p>Something not right? Write to <a href="mailto:ben@purplelink.llc">ben@purplelink.llc</a> from your university address.</p>';

function expiredPage() {
  return page("Link expired", "This link has expired",
    `<p class="post-lede">Student links work for 3 days, and this one is past that or not valid. <a href="/students/">Ask for a fresh one</a>.</p>`, 400);
}

function confirmPage(token) {
  return page("Student discount", "Your student code",
    `<p class="post-lede">Press the button to see your codes: ${OFFER}.</p>` +
    `<form method="post" action="${FN_PATH}"><input type="hidden" name="t" value="${escapeHtml(token)}">` +
    `<button type="submit" class="btn btn-primary">Show my code</button></form>`);
}

const untilText = (t) => new Date(t * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric", timeZone: "America/New_York" });

/**
 * The page with the buyer's codes. `code`/`expiresAt` is the app code (STUDENT_30); `suite` is { code, expiresAt } for
 * the Suite code (STUDENT_SUITE_50), or null when that offer is off or capped. Either part may be missing, not both.
 */
export function codePage(code, expiresAt, suite = null) {
  const parts = [];
  if (code) {
    const rows = APPS.map(([name, path, c]) =>
      `<li><a href="${path}">${escapeHtml(name)}</a>: ${dollars(studentPrice(c))} instead of ${dollars(c)}</li>`).join("");
    parts.push(
      `<h2>One Mac app, 30% off</h2>` +
      `<p>Your code: <code class="student-code">${escapeHtml(code)}</code></p>` +
      `<p>It takes 30% off one Mac app, once, until ${escapeHtml(untilText(expiresAt))}. On the payment page, choose "Add promotion code" and type it in.</p>` +
      `<ul>${rows}</ul>`);
  }
  if (suite?.code) {
    parts.push(
      `<h2>The Mac Suite, half off</h2>` +
      `<p>Your code: <code class="student-code">${escapeHtml(suite.code)}</code></p>` +
      `<p>The <a href="/suite/">Mac Suite</a> (ten Mac apps plus Vitae) for ${dollars(SUITE_CENTS - SUITE_AMOUNT_OFF)} instead of ${dollars(SUITE_CENTS)}, once, until ${escapeHtml(untilText(suite.expiresAt))}.</p>`);
  }
  return page("Student discount", code && suite?.code ? "Your student codes" : "Your student code",
    parts.join("") +
    `<p>The codes do not work on bundles, Paper Review or subscriptions, which have their own prices.</p>` + help);
}

async function showCode(request) {
  const raw = await request.text().catch(() => "");
  const token = raw.length <= 2048 ? new URLSearchParams(raw).get("t") || "" : "";
  const secret = Netlify.env.get("SUBSCRIBE_SECRET");
  const claim = verifyConfirmToken(CONFIRM_KIND, token, secret);
  if (!claim || typeof claim.e !== "string" || !EMAIL_PATTERN.test(claim.e) || !isAcademicEmail(claim.e)) return expiredPage();
  let store;
  try { store = getStore(STORE); } catch (_) { store = null; }
  // The app code first, then the Suite code; each kind has its own record list, so the two calls never clash.
  const result = store
    ? await codeForAddress({ email: claim.e, secret, store, stripe: stripeCall, kind: "app" })
    : { status: "error", why: "store" };
  const suite = store
    ? await codeForAddress({ email: claim.e, secret, store, stripe: stripeCall, kind: "suite" })
    : { status: "error", why: "store" };
  if (suite.status === "error") console.error("student-discount: suite code not made", suite.why);
  const suiteOk = suite.status === "ok" ? { code: suite.code, expiresAt: suite.expiresAt } : null;
  if (result.status === "ok") return codePage(result.code, result.expiresAt, suiteOk);
  if (suiteOk) return codePage(null, 0, suiteOk);
  if (result.status === "limit") {
    return page("Student discount", "No more codes this year",
      `<p class="post-lede">This address has had three student codes in the last twelve months, which is the limit.</p>` + help, 429);
  }
  if (result.status === "off") {
    return page("Student discount", "The student discount is paused",
      `<p class="post-lede">No codes are being made right now.</p>` + help, 503);
  }
  console.error("student-discount: code not made", result.why);
  return page("Student discount", "Something went wrong",
    `<p class="post-lede">Your code could not be made just now. Press back and try again in a minute.</p>` + help, 502);
}

export default async function handler(request) {
  const url = new URL(request.url);
  const contentType = request.headers.get("content-type") || "";

  if (request.method === "GET") {
    const t = url.searchParams.get("t");
    if (!t) return Response.redirect(`${SITE_ORIGIN}/students/`, 302);
    const claim = verifyConfirmToken(CONFIRM_KIND, t, Netlify.env.get("SUBSCRIBE_SECRET"));
    return claim ? confirmPage(t) : expiredPage();
  }
  // The button on the confirm page posts a form (same origin, no JS).
  if (request.method === "POST" && contentType.startsWith("application/x-www-form-urlencoded")) return showCode(request);

  const origin = allowedOrigin(request);
  if (request.method === "OPTIONS") {
    if (!origin) return new Response(null, { status: 403 });
    return new Response(null, {
      status: 204,
      headers: {
        "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400", "Vary": "Origin",
      },
    });
  }
  if (request.method !== "POST") return json(405, { error: "method_not_allowed" });
  if (!origin) return json(403, { error: "forbidden_origin" });

  const raw = await request.text().catch(() => "");
  if (raw.length > MAX_BODY_BYTES) return json(413, { error: "too_large" }, origin);
  let body = null;
  try { body = JSON.parse(raw); } catch (_) { body = null; }
  if (!body || typeof body !== "object" || Array.isArray(body)) return json(400, { error: "invalid_json" }, origin);
  if (typeof body.website === "string" && body.website.trim()) return json(200, { ok: true }, origin);

  const email = typeof body.email === "string" ? body.email.trim() : "";
  if (email.length > 254 || CONTROL.test(email) || !EMAIL_PATTERN.test(email)) return json(400, { error: "invalid_email" }, origin);
  if (!isAcademicEmail(email)) return json(400, { error: "not_academic" }, origin);
  if (body.student !== true) return json(400, { error: "not_student" }, origin);
  const secret = Netlify.env.get("SUBSCRIBE_SECRET");
  if (!secret || !(await offerOn())) return json(503, { error: "unavailable" }, origin);
  if (!(await humanOk(body.human, { action: "student", ip: clientIpOf(request) }))) return json(403, { error: "human_check" }, origin);

  const key = email.toLowerCase();
  try {
    if (await overLimit("ip", clientIpOf(request), PER_IP_DAILY)) return json(429, { error: "rate_limited" }, origin);
    if (await overLimit("email", key, PER_EMAIL_DAILY)) return json(200, { ok: true }, origin);
    if (await overLimit("all", "all", ALL_DAILY)) return json(429, { error: "rate_limited" }, origin);
  } catch (_) {
    console.error("student-discount: rate-limit store unavailable");
    return json(503, { error: "unavailable" }, origin);
  }

  const t = signConfirmToken(CONFIRM_KIND, { e: key }, secret);
  const failure = await sendMail(buildEmail(email, `${SITE_ORIGIN}${FN_PATH}?t=${encodeURIComponent(t)}`));
  if (failure) {
    console.error("student-discount: email failed", failure);
    return json(502, { error: "send_failed" }, origin);
  }
  return json(200, { ok: true }, origin);
}
