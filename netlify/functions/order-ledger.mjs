/**
 * The order record ledger, for the daily reconciliation (docs/funnel-definition.md). Owner token only.
 *
 *   GET  ?since=YYYY-MM-DD   the order records (netlify/lib/order-record.mjs) created on or after that day, with the count
 *                            of write failures logged under analytics-health/wf/ for the same days
 *   POST { sessions: ["cs_..."] }   for each Checkout Session id (at most 50): fetch it from Stripe, and if it is paid (or a
 *                            complete $0 order) and has no record, write one. Idempotent. Answers { written, exists, skipped }.
 *
 * The reconciliation lists Stripe's paid sessions itself, compares them with this ledger by session id, and posts the
 * missing ones here. A record is a backfill: its `event` is "backfill".
 */
import { getStore } from "@netlify/blobs";
import { ownerToken, safeEqual } from "../lib/auth.mjs";
import { lookupKeys } from "../lib/stripe-account.mjs";
import { ORDER_STORE, recordOrder } from "../lib/order-record.mjs";

const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
const SESSION_RE = /^cs_(?:live|test)_[A-Za-z0-9]{10,200}$/;
const STRIPE_VERSION = "2024-06-20";

async function fetchSession(id) {
  for (const key of lookupKeys()) {
    try {
      const r = await fetch(`https://api.stripe.com/v1/checkout/sessions/${id}`, {
        headers: { Authorization: `Bearer ${key}`, "Stripe-Version": STRIPE_VERSION }, signal: AbortSignal.timeout(8000),
      });
      if (r.ok) return await r.json();
    } catch (err) { console.error("order-ledger: stripe read failed:", err?.name); }
  }
  return null;
}

export default async function handler(request) {
  if (!safeEqual(ownerToken(request), Netlify.env.get("STATS_TOKEN") || "")) return json(401, { error: "unauthorized" });
  const url = new URL(request.url);
  if (request.method === "GET") {
    const since = url.searchParams.get("since") || "";
    if (!/^\d{4}-\d{2}-\d{2}$/.test(since)) return json(400, { error: "bad_since" });
    const sinceMs = Date.parse(since + "T00:00:00Z");
    if (!Number.isFinite(sinceMs)) return json(400, { error: "bad_since" });
    const store = getStore(ORDER_STORE);
    const keys = (((await store.list({ prefix: "order/" })) || {}).blobs || []).map((b) => b.key);
    const orders = [];
    for (const k of keys) {
      const rec = await store.get(k, { type: "json" }).catch(() => null);
      if (rec && (rec.created ?? rec.recordedAt) >= sinceMs) orders.push(rec);
    }
    let writeFailures = 0;
    try {
      const health = getStore("analytics-health");
      for (let d = sinceMs; d <= Date.now(); d += 86400000) {
        writeFailures += ((((await health.list({ prefix: `wf/${new Date(d).toISOString().slice(0, 10)}/` })) || {}).blobs) || []).length;
      }
    } catch { writeFailures = null; }
    return json(200, { since, orders, writeFailures });
  }
  if (request.method === "POST") {
    let b;
    try { b = await request.json(); } catch { return json(400, { error: "invalid_request" }); }
    const ids = Array.isArray(b?.sessions) ? b.sessions.filter((s) => typeof s === "string" && SESSION_RE.test(s)).slice(0, 50) : [];
    const out = { written: [], exists: [], skipped: [] };
    for (const id of ids) {
      const session = await fetchSession(id);
      const paid = session && (session.payment_status === "paid" || (session.payment_status === "no_payment_required" && session.status === "complete" && (session.amount_total || 0) === 0));
      if (!paid) { out.skipped.push(id); continue; }
      const r = await recordOrder(session, "backfill");
      (r === "written" ? out.written : r === "exists" ? out.exists : out.skipped).push(id);
    }
    return json(200, out);
  }
  return json(405, { error: "method_not_allowed" });
}
