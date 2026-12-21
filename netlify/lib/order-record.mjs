/**
 * The order record: one small JSON per paid (or free) Checkout Session the webhook saw, keyed by the session id, in the
 * `orders` store. It is what the funnel reads for "checkout completed", with the visitor id and trial id the checkout
 * carried (metadata `vid` and `tid`, netlify/functions/checkout.mjs), and what the daily reconciliation compares with
 * Stripe's own list of paid sessions (docs/funnel-definition.md).
 *
 * Idempotent by key: the same session written again changes nothing, so a Stripe retry or a backfill cannot double an order.
 * Test-mode sessions are kept and marked test: true so a reader can leave them out. No email, name, address or card detail.
 */
import { getStore } from "@netlify/blobs";
import { noteWriteFailure } from "./app-events.mjs";

export const ORDER_STORE = "orders";
const ID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const VID_RE = /^[0-9a-f]{32}$/i;

const clean = (v, re) => (typeof v === "string" && re.test(v) ? v.toLowerCase() : "");

/** The record for a Checkout Session object (from a webhook event or the Stripe API). Pure. */
export function orderRecord(session, eventId = "", now = Date.now()) {
  const md = (session && session.metadata) || {};
  return {
    session: session.id,
    product: String(md.product || "").slice(0, 60),
    mode: session.mode || "",
    amount: Number.isFinite(session.amount_total) ? session.amount_total : null,
    currency: String(session.currency || "").slice(0, 3),
    test: session.livemode === false,
    free: (session.amount_total || 0) === 0,
    created: Number.isFinite(session.created) ? session.created * 1000 : null,
    event: eventId || "",
    vid: clean(md.vid, VID_RE),
    tid: clean(md.tid, ID_RE),
    recordedAt: now,
  };
}

/** Writes the order once. Returns "written", "exists" or "failed" (logged and counted; never throws, never blocks delivery). */
export async function recordOrder(session, eventId = "", now = Date.now()) {
  try {
    const store = getStore(ORDER_STORE);
    const key = `order/${session.id}`;
    if (await store.get(key, { type: "json" })) return "exists";
    await store.setJSON(key, orderRecord(session, eventId, now));
    return "written";
  } catch (err) {
    await noteWriteFailure("order record", err, now, "stripe-webhook");
    return "failed";
  }
}
