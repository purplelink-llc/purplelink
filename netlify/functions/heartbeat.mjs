/**
 * The dashboard collector's heartbeat. The collector (a job on the owner's Mac) POSTs here after every successful run with
 * the owner token; the time is stored as analytics-health/collector-heartbeat. heartbeat-watch.mjs emails the operator when
 * it has not moved for 36 hours. GET with the token returns the stored time and its age in hours.
 */
import { getStore } from "@netlify/blobs";
import { ownerToken, safeEqual } from "../lib/auth.mjs";

export const KEY = "collector-heartbeat";
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });

export default async function handler(request) {
  const expected = Netlify.env.get("STATS_TOKEN") || "";
  if (!safeEqual(ownerToken(request), expected)) return json(401, { error: "unauthorized" });
  const store = getStore("analytics-health");
  if (request.method === "POST") {
    try {
      await store.setJSON(KEY, { ts: Date.now() });
    } catch (err) {
      console.error("heartbeat: write failed:", String(err).slice(0, 200));
      return new Response(null, { status: 503, headers: { "retry-after": "300" } });
    }
    return new Response(null, { status: 204 });
  }
  if (request.method === "GET") {
    const rec = await store.get(KEY, { type: "json" }).catch(() => null);
    return json(200, rec ? { ts: rec.ts, ageHours: Math.round(((Date.now() - rec.ts) / 3600000) * 10) / 10 } : { ts: null, ageHours: null });
  }
  return json(405, { error: "method_not_allowed" });
}
