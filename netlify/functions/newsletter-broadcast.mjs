/**
 * The Purplelink newsletter (netlify/lib/newsletter.mjs): the issue sender. Never scheduled, never automatic; only
 * `scripts/newsletter/newsletter.py send` calls it, and that script sends only an issue that sits in the approval
 * queue's approved/ folder with Ben's own yes (needs_ben: true, approved --by-ben). Runbook: docs/newsletter.md.
 *
 * POST /.netlify/functions/newsletter-broadcast         Authorization: Bearer <NEWSLETTER_BROADCAST_SECRET>
 *   { action: "count" }
 *       -> { count }                          recipients an issue would go to now (a number, never addresses)
 *   { action: "test", to, subject, text, html }
 *       -> { ok: true }                       one copy to one address; its unsubscribe link is inert
 *   { action: "send", issueId, subject, text, html, expect? }
 *       -> { sent, remaining, total }         sends to up to BATCH_SIZE recipients that have not had this issue, and
 *                                             records them, so a retry or resume never double-sends. `expect` (first
 *                                             call) must equal the current count or nothing is sent (409). The first
 *                                             send freezes the issue: a later call with another subject or body is
 *                                             refused (409 issue_changed), so a resume cannot send different text.
 *
 * Recipients: every record in "newsletter" whose address is not in "newsletter-unsub", and, for buyers added on the
 * opt-out basis ("customer"), only those whose billing country still passes optOutAllowed (never EU/EEA/UK/CH or
 * unknown). Confirmed signups get it wherever they live: they asked.
 *
 * Every message is from "Ben from Purplelink LLC", carries its own signed unsubscribe link (newsletter purpose only),
 * List-Unsubscribe and List-Unsubscribe-Post headers, why the reader gets it, and the postal address (CAN-SPAM).
 *
 * Blobs: "newsletter-sent" key "<issueId>:<emailHash>" (who got which issue); "newsletter-pending" key "<issueId>"
 * (the one batch in flight, exact body and key, cleared once marked); "newsletter-issues" key "<issueId>"
 * ({ subject, digest, startedAt }). Env: RESEND_API_KEY, SUBSCRIBE_SECRET, NEWSLETTER_BROADCAST_SECRET.
 * Addresses are never logged or returned.
 */
import { getStore } from "@netlify/blobs";
import { createHash, timingSafeEqual } from "node:crypto";
import { emailHash } from "../lib/followup.mjs";
import {
  NEWSLETTER_STORE, NEWSLETTER_UNSUB_STORE, newsletterUnsubscribeUrl, normalEmail, optOutAllowed,
} from "../lib/newsletter.mjs";

export const BATCH_SIZE = 50;
export const SENT_STORE = "newsletter-sent";
export const PENDING_STORE = "newsletter-pending";
export const ISSUES_STORE = "newsletter-issues";
export const FROM_ADDRESS = "Ben from Purplelink LLC <ben@purplelink.llc>";
export const REPLY_TO = "ben@purplelink.llc";
export const POSTAL_ADDRESS = "Purplelink LLC, 8735 Dunwoody Place #12398, Atlanta, GA 30350";
// Same reasoning as rubblefront-broadcast.mjs: a slow accept must not turn into a failure that a resume re-sends, and
// the Idempotency-Key (Resend dedupes it for 24 h) covers the case where it does.
export const BATCH_TIMEOUT_MS = 25000;
const BATCH_URL = "https://api.resend.com/emails/batch";
const SEND_URL = "https://api.resend.com/emails";
const SITE_ORIGIN = "https://purplelink.llc";
const ID_PATTERN = /^[a-z0-9-]{8,64}$/;

const reply = (status, body) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

const escapeHtml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function authorized(request) {
  const secret = Netlify.env.get("NEWSLETTER_BROADCAST_SECRET");
  const got = request.headers.get("authorization") ?? "";
  if (!secret) return false;
  const a = Buffer.from(got);
  const b = Buffer.from(`Bearer ${secret}`);
  return a.length === b.length && timingSafeEqual(a, b);
}

/** The same key for the same issue and the same recipients, whatever order they come in. No address in it. */
export function batchIdempotencyKey(issueId, emails) {
  const hashes = emails.map((e) => emailHash(e)).sort();
  return `nl-${issueId}-${createHash("sha256").update(hashes.join(",")).digest("hex").slice(0, 32)}`;
}

export function issueDigest(subject, text, html) {
  return createHash("sha256").update(JSON.stringify([subject, text, html])).digest("hex");
}

function parse(raw) {
  try { return raw ? JSON.parse(raw) : null; } catch { return null; }
}

/** Records an issue may go to now, sorted by hash so batches are stable. */
export async function recipients() {
  const list = getStore(NEWSLETTER_STORE);
  const unsub = getStore(NEWSLETTER_UNSUB_STORE);
  const { blobs } = await list.list();
  const out = [];
  for (const { key } of blobs) {
    const rec = parse(await list.get(key));
    const email = rec && normalEmail(rec.email);
    if (!email || emailHash(email) !== key) continue;
    if ((await unsub.get(key)) !== null) continue;
    if (rec.basis === "customer" && !optOutAllowed(rec.country)) continue;
    if (rec.basis !== "customer" && rec.basis !== "confirmed") continue;
    out.push({ key, email, basis: rec.basis });
  }
  return out.sort((a, b) => (a.key < b.key ? -1 : 1));
}

const WHY = {
  customer: "You get this because you bought something from Purplelink. You can stop it with one click.",
  confirmed: "You get this because you signed up at purplelink.llc and confirmed your address.",
  test: "Test copy. The unsubscribe link in it does nothing.",
};

/** One message. `unsubUrl` is the signed link for this address (or an inert one for a test copy). */
export function issueMail(to, unsubUrl, why, subject, text, html) {
  const whyLine = WHY[why] || WHY.confirmed;
  return {
    from: FROM_ADDRESS,
    reply_to: REPLY_TO,
    to: [to],
    subject,
    text: `${text}\n\n--\n${whyLine}\nUnsubscribe: ${unsubUrl}\n${POSTAL_ADDRESS}`,
    html: `${html}<hr><p>${escapeHtml(whyLine)} <a href="${escapeHtml(unsubUrl)}">Unsubscribe</a></p><p>${escapeHtml(POSTAL_ADDRESS)}</p>`,
    headers: { "List-Unsubscribe": `<${unsubUrl}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
  };
}

async function resend(url, body, idempotencyKey) {
  try {
    const headers = { "Content-Type": "application/json", Authorization: `Bearer ${Netlify.env.get("RESEND_API_KEY")}` };
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    const resp = await fetch(url, {
      method: "POST", signal: AbortSignal.timeout(BATCH_TIMEOUT_MS), headers, body: JSON.stringify(body),
    });
    return resp.ok ? null : `resend_${resp.status}`;
  } catch (_) {
    return "resend_unreachable";
  }
}

export default async function handler(request) {
  if (request.method !== "POST") return reply(405, { error: "method_not_allowed" });
  if (!authorized(request)) return reply(401, { error: "unauthorized" });
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object") return reply(400, { error: "invalid_json" });

  try {
    if (body.action === "count") return reply(200, { count: (await recipients()).length });

    const subject = typeof body.subject === "string" ? body.subject.trim() : "";
    const text = typeof body.text === "string" ? body.text : "";
    const html = typeof body.html === "string" ? body.html : "";
    if (!subject || subject.length > 200 || !text || !html) return reply(400, { error: "invalid_message" });

    if (body.action === "test") {
      const to = normalEmail(body.to);
      if (!to) return reply(400, { error: "invalid_email" });
      const inert = `${SITE_ORIGIN}/.netlify/functions/newsletter-unsubscribe?u=test`;
      const failure = await resend(SEND_URL, issueMail(to, inert, "test", `[TEST] ${subject}`, text, html));
      if (failure) { console.error("newsletter-broadcast: test failed", failure); return reply(502, { error: "send_failed" }); }
      return reply(200, { ok: true });
    }

    if (body.action !== "send") return reply(400, { error: "unknown_action" });
    const id = typeof body.issueId === "string" ? body.issueId : "";
    if (!ID_PATTERN.test(id)) return reply(400, { error: "invalid_issue_id" });
    const secret = Netlify.env.get("SUBSCRIBE_SECRET");
    if (!secret) return reply(500, { error: "not_configured" });

    // Freeze the issue on its first send.
    const issues = getStore(ISSUES_STORE);
    const digest = issueDigest(subject, text, html);
    const frozen = parse(await issues.get(id));
    if (frozen && frozen.digest !== digest) return reply(409, { error: "issue_changed" });

    const records = await recipients();
    if (Number.isInteger(body.expect) && body.expect !== records.length) {
      return reply(409, { error: "count_changed", count: records.length });
    }
    if (!frozen) await issues.set(id, JSON.stringify({ subject, digest, startedAt: new Date().toISOString() }));

    const sentStore = getStore(SENT_STORE);
    const pendingStore = getStore(PENDING_STORE);
    const markAndCount = async (hashes) => {
      const at = new Date().toISOString();
      for (const h of hashes) await sentStore.set(`${id}:${h}`, at);
      await pendingStore.delete(id);
      let remaining = 0;
      for (const rec of records) if ((await sentStore.get(`${id}:${rec.key}`)) === null) remaining++;
      return remaining;
    };

    // A batch that was in flight when the last call failed is re-sent unchanged, with the same key.
    const pending = parse(await pendingStore.get(id));
    if (pending) {
      const failure = await resend(BATCH_URL, pending.mails, pending.key);
      if (failure) { console.error("newsletter-broadcast: pending batch failed", failure); return reply(502, { error: "send_failed" }); }
      const remaining = await markAndCount(pending.hashes);
      return reply(200, { sent: pending.hashes.length, remaining, total: records.length, resumed: true });
    }

    const todo = [];
    for (const rec of records) {
      if (todo.length >= BATCH_SIZE) break;
      if ((await sentStore.get(`${id}:${rec.key}`)) === null) todo.push(rec);
    }
    if (todo.length === 0) return reply(200, { sent: 0, remaining: 0, total: records.length });
    const batch = {
      key: batchIdempotencyKey(id, todo.map((r) => r.email)),
      hashes: todo.map((r) => r.key),
      mails: todo.map((r) => issueMail(r.email, newsletterUnsubscribeUrl(r.email, secret), r.basis, subject, text, html)),
    };
    await pendingStore.set(id, JSON.stringify(batch));
    const failure = await resend(BATCH_URL, batch.mails, batch.key);
    if (failure) { console.error("newsletter-broadcast: batch failed", failure); return reply(502, { error: "send_failed" }); }
    const remaining = await markAndCount(batch.hashes);
    return reply(200, { sent: todo.length, remaining, total: records.length });
  } catch (_) {
    console.error("newsletter-broadcast: failed");
    return reply(500, { error: "server_error" });
  }
}
