/**
 * Signup for the Purplelink newsletter (netlify/lib/newsletter.mjs): about one issue a month on what the company
 * shipped, what it learned and what comes next.
 *
 * POST /.netlify/functions/newsletter-signup
 *   body: { email, page?: "<path the form was on>", website?: "<honeypot>" }
 *   200 { ok: true, confirm: true }      a confirmation email was sent; nothing is stored yet
 *   200 { ok: true, already: true }      the address already confirmed: nothing sent
 *   400 { error: "invalid_json" | "invalid_email" }
 *   403 { error: "forbidden_origin" }    Origin header present and not this site
 *   429 { error: "rate_limited" }        per IP or per address, per UTC day
 *   502 { error: "send_failed" }         Resend refused; nothing is kept
 *   500 { error: "server_error" }
 *
 * Double opt-in: the address goes on the list only after it opens the signed link in the confirmation email
 * (3 days; netlify/lib/confirm-token.mjs) and presses the button on that page (confirm-signup.mjs). A buyer who was
 * added by a purchase gets the same email; confirming upgrades the record to "confirmed".
 *
 * The address is never logged; errors log a code only.
 *
 * Env: RESEND_API_KEY, SUBSCRIBE_SECRET (signs the link).
 */

import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { signConfirmToken } from "../lib/confirm-token.mjs";
import { emailHash, POSTAL_ADDRESS } from "../lib/followup.mjs";
import { NEWSLETTER_CONFIRM_KIND, NEWSLETTER_STORE, normalEmail } from "../lib/newsletter.mjs";
import { readJson } from "../lib/body.mjs";
import { humanOk } from "../lib/turnstile.mjs";

const SITE_ORIGIN = "https://purplelink.llc";
const ALLOWED_ORIGINS = new Set([SITE_ORIGIN, "https://www.purplelink.llc"]);
const RESEND_API_URL = "https://api.resend.com/emails";
// A hung Resend call ends as the existing failure path (logged, an error answer) instead of holding the function.
const RESEND_TIMEOUT_MS = 8000;
const FROM_ADDRESS = "Ben from Purplelink LLC <orders@purplelink.llc>";
const REPLY_TO = "ben@purplelink.llc";
const PER_EMAIL_DAILY = 3;
const PER_IP_DAILY = 20;

function allowedOrigin(request) {
  const origin = request.headers.get("origin");
  if (!origin) return SITE_ORIGIN; // same-origin form posts and curl send none
  if (ALLOWED_ORIGINS.has(origin)) return origin;
  const preview = [Netlify.env.get("DEPLOY_PRIME_URL"), Netlify.env.get("DEPLOY_URL")];
  return preview.includes(origin) ? origin : null;
}

function json(status, body, origin = SITE_ORIGIN) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json",
      "Access-Control-Allow-Origin": origin,
      "Vary": "Origin",
      "Cache-Control": "no-store",
    },
  });
}

function clientIpOf(request) {
  return request.headers.get("x-nf-client-connection-ip") || request.headers.get("x-forwarded-for") || "unknown";
}

async function overLimit(kind, value, limit) {
  const day = new Date().toISOString().slice(0, 10);
  const digest = createHash("sha256").update(value).digest("hex").slice(0, 16);
  const key = `rl:newsletter-${kind}:${day}:${digest}`;
  const store = getStore("rate-limits");
  const current = parseInt((await store.get(key)) || "0", 10) || 0;
  if (current >= limit) return true;
  await store.set(key, String(current + 1));
  return false;
}

/** The page the form was on: a site path only, no query string, no fragment. */
function sourcePath(value) {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//")) return "";
  return value.split(/[?#]/)[0].replace(/[^\w\-./]/g, "").slice(0, 200);
}

async function sendConfirmation(to, link) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  if (!apiKey) return "no_api_key";
  const what =
    "The newsletter comes about once a month: what Purplelink shipped, what the numbers did and what comes next. " +
    "Every issue has an unsubscribe link.";
  const mail = {
    from: FROM_ADDRESS,
    reply_to: REPLY_TO,
    to: [to],
    subject: "Confirm your email for the Purplelink newsletter",
    text:
      `Someone, probably you, asked for the Purplelink newsletter at this address. Confirm with this link:\n\n${link}\n\n` +
      `${what} The link works for 3 days. If you did not ask, ignore this email and nothing happens.\n\n${POSTAL_ADDRESS}`,
    html:
      `<p>Someone, probably you, asked for the Purplelink newsletter at this address. Confirm with this link:</p>` +
      `<p><a href="${link}">Confirm my email</a></p>` +
      `<p>${what} The link works for 3 days. If you did not ask, ignore this email and nothing happens.</p>` +
      `<p>${POSTAL_ADDRESS}</p>`,
  };
  try {
    const resp = await fetch(RESEND_API_URL, {
      method: "POST",
      signal: AbortSignal.timeout(RESEND_TIMEOUT_MS),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify(mail),
    });
    return resp.ok ? null : `resend_${resp.status}`;
  } catch (_) {
    return "resend_unreachable";
  }
}

export default async function handler(request) {
  const origin = allowedOrigin(request);
  if (request.method === "OPTIONS") {
    if (!origin) return new Response(null, { status: 403 });
    return new Response(null, {
      status: 204,
      headers: {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
        "Access-Control-Max-Age": "86400",
        "Vary": "Origin",
      },
    });
  }
  if (request.method !== "POST") return json(405, { error: "method_not_allowed" });
  if (!origin) return json(403, { error: "forbidden_origin" });

  const body = await readJson(request);
  if (!body || typeof body !== "object") return json(400, { error: "invalid_json" }, origin);

  // Honeypot: a filled "website" field is a bot. Answer as if it worked.
  if (typeof body.website === "string" && body.website.trim()) return json(200, { ok: true }, origin);

  const email = normalEmail(body.email);
  if (!email) return json(400, { error: "invalid_email" }, origin);
  if (!(await humanOk(body.human, { action: "newsletter", ip: clientIpOf(request) }))) return json(403, { error: "human_check" }, origin);

  try {
    if ((await overLimit("ip", clientIpOf(request), PER_IP_DAILY)) ||
        (await overLimit("email", email, PER_EMAIL_DAILY))) {
      return json(429, { error: "rate_limited" }, origin);
    }

    let existing = null;
    try { existing = JSON.parse((await getStore(NEWSLETTER_STORE).get(emailHash(email))) || "null"); } catch (_) { existing = null; }
    if (existing && existing.basis === "confirmed") return json(200, { ok: true, already: true }, origin);

    const secret = process.env.SUBSCRIBE_SECRET;
    if (!secret) {
      console.error("newsletter-signup: SUBSCRIBE_SECRET not set");
      return json(500, { error: "server_error" }, origin);
    }
    const token = signConfirmToken(NEWSLETTER_CONFIRM_KIND, { e: email, p: sourcePath(body.page) }, secret);
    const link = `${SITE_ORIGIN}/.netlify/functions/confirm-signup?t=${encodeURIComponent(token)}`;
    const failure = await sendConfirmation(email, link);
    if (failure) {
      console.error("newsletter-signup: confirmation email failed", failure);
      return json(502, { error: "send_failed" }, origin);
    }
    return json(200, { ok: true, confirm: true }, origin);
  } catch (_) {
    console.error("newsletter-signup: storage failed");
    return json(500, { error: "server_error" }, origin);
  }
}
