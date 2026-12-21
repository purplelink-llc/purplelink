/**
 * Netlify scheduled function: the dead man's switch for the dashboard collector. Every 6 hours it reads the collector's
 * heartbeat (functions/heartbeat.mjs) and, when the last one is 36 hours old or more, emails the operator, at most once a
 * day. Silent until a first heartbeat exists, so deploying it before the collector sends one does not email anyone.
 */
import { getStore } from "@netlify/blobs";
import { alertOperator } from "../lib/operator-alert.mjs";
import { KEY } from "./heartbeat.mjs";

export const STALE_HOURS = 36;
const ALERTED = "collector-heartbeat-alerted";

export async function checkHeartbeat(now = Date.now()) {
  const store = getStore("analytics-health");
  const rec = await store.get(KEY, { type: "json" });
  if (!rec || !Number.isFinite(rec.ts)) return "no-heartbeat-yet";
  const ageH = (now - rec.ts) / 3600000;
  if (ageH < STALE_HOURS) return "fresh";
  const last = await store.get(ALERTED, { type: "json" }).catch(() => null);
  if (last && now - last.ts < 24 * 3600000) return "already-alerted";
  const sent = await alertOperator("heartbeat-watch", "Dashboard collector has gone quiet",
    `The collector last reported ${Math.round(ageH)} hours ago (${new Date(rec.ts).toISOString()}). Its numbers are stale from then on.\n` +
    `Check the collector job on the Mac (launchd, ~/.purplelink/traffic) and its log.`);
  if (sent) await store.setJSON(ALERTED, { ts: now });
  return sent ? "alerted" : "alert-failed";
}

export default async function handler() {
  try {
    console.log("heartbeat-watch:", await checkHeartbeat());
  } catch (err) {
    console.error("heartbeat-watch failed:", String(err).slice(0, 200));
  }
  return new Response(null, { status: 204 });
}

export const config = { schedule: "25 */6 * * *" };
