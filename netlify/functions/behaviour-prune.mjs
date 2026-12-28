/**
 * Netlify scheduled function: deletes behaviour records (lib/behaviour.mjs) older than RETENTION_DAYS, once a day.
 * The privacy page states this period, so it must keep running: a failure is logged, and the next run catches up
 * because it deletes every day older than the cutoff, not only one.
 */

import { getStore } from "@netlify/blobs";
import { STORE, RETENTION_DAYS } from "../lib/behaviour.mjs";

export async function pruneBehaviour(store, now = Date.now()) {
  const cutoff = new Date(now - RETENTION_DAYS * 864e5).toISOString().slice(0, 10);
  let removed = 0;
  const listing = await store.list({ prefix: "d/" });
  for (const b of (listing && listing.blobs) || []) {
    const day = String(b.key).split("/")[1] || "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(day) && day < cutoff) { await store.delete(b.key); removed++; }
  }
  return removed;
}

export default async function handler() {
  try {
    const removed = await pruneBehaviour(getStore({ name: STORE, consistency: "strong" }));
    console.log(`behaviour-prune: removed ${removed} records`);
  } catch (err) {
    console.error("behaviour-prune failed:", String(err).slice(0, 200));
  }
  return new Response(null, { status: 204 });
}

export const config = { schedule: "20 4 * * *" };
