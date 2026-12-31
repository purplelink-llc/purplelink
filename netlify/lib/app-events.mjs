/**
 * Idempotent app events (schema version 2, 2026-12-21; docs/app-trial-counts.md, docs/funnel-definition.md).
 *
 * A new app build creates a random UUID v4 for each event and saves it with the event BEFORE the first send, then
 * reuses it on every retry, together with `at` (when the event really happened, Unix seconds). The server keys the record
 * by that id, so a retry after a lost answer cannot count twice and a count cannot be lost to an answer that never came:
 *
 *   ev2/<app>/<day of at>/<id>     (the spec said ev2/<app>/<id>; the day is in the key so a reader lists only the days it
 *                                  wants. `at` is fixed before the first send, so the key is still the same on every retry)
 *
 * Answers to a new build (one that sends `id`): 204 only after the write; 400 for a request that can never succeed (the
 * build must not retry it); 503 + Retry-After when storage failed (retry on the next launch). Builds before this
 * change send no id, keep the old path and the old answers, and are stored with legacy: true.
 */
import { getStore } from "@netlify/blobs";

export const SCHEMA_VERSION = 2;
// Every app that may send counts. netlify/functions/track.mjs builds its meta pattern from this list; a new app adds its slug here.
export const APP_SLUGS_ALL = ["moderntex", "modernpaper", "tapefolio", "keyfeel", "legroom", "outbound-veil", "lenscrib", "lenses",
  "nee", "panely", "summonly", "vitae", "batterymeter", "globepin", "porchlight"];
// ModernTex (from the first build after 3.6.0 beta 5): the first time a document of the person's own, or the bundled sample,
// compiles during the trial. Each once per install, with the trial id; no other app may send them.
export const MODERNTEX_EVENTS = ["app_first_compile", "app_sample_compile"];
// GlobePin (iOS, from 1.6.0): where a new install stops on the way to a filled map. Each at most once per install, each with
// its own random id, `at` rounded to noon UTC, never a trial id; only from App Store copies that saw the notice. No other app
// may send these, and GlobePin may send nothing else but app_first_launch. docs/app-trial-counts.md, "GlobePin".
export const GLOBEPIN_EVENTS = ["app_scan_start", "app_scan_denied", "app_scan_empty", "app_scan_done", "app_added_1_9", "app_added_10_49",
  "app_added_50_plus", "app_start_by_hand", "app_example", "app_first_place", "app_share", "app_paywall"];
export const UUID_V4_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
// How far back a client time is believed (the longest an app holds an unsent event: its 45-day trial plus a margin) and
// how far ahead (clock skew). Outside that the receipt time is used and the record says so (atClamped).
export const AT_MAX_AGE_MS = 60 * 86400000;
export const AT_MAX_AHEAD_MS = 86400000;
// Readers count an event on the day it happened, and a day's count can still grow for this long after it ends.
export const LATE_ARRIVAL_DAYS = 7;

export const dayOf = (ms) => new Date(ms).toISOString().slice(0, 10);

// The Mac apps send `at` as an ISO 8601 UTC time (ISO8601DateFormatter, .withInternetDateTime: 2026-12-22T14:03:09Z).
const ISO_UTC_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/;

/** Client event time to milliseconds: Unix seconds (or milliseconds) as a number, or an ISO 8601 UTC string; else null. */
export function parseAt(raw) {
  if (typeof raw === "string") {
    if (!ISO_UTC_RE.test(raw)) return null;
    const ms = Date.parse(raw);
    return Number.isFinite(ms) && ms > 0 ? ms : null;
  }
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw <= 0) return null;
  return raw > 1e12 ? Math.round(raw) : Math.round(raw * 1000);
}

/**
 * A new-build event body to its stored record, or { error }. `isApp` is the shared allow-list check (track.mjs appRecord).
 * Returns { ok: true, key, rec } or { ok: false, reason }.
 */
export function eventV2(b, appBase, now = Date.now()) {
  if (typeof b.id !== "string" || !UUID_V4_RE.test(b.id)) return { ok: false, reason: "bad_id" };
  if (!appBase) return { ok: false, reason: "bad_event" };
  const atRaw = b.at === undefined ? null : parseAt(b.at);
  if (b.at !== undefined && atRaw === null) return { ok: false, reason: "bad_at" };
  let at = atRaw ?? now, atClamped = false;
  if (at < now - AT_MAX_AGE_MS || at > now + AT_MAX_AHEAD_MS) { at = now; atClamped = true; }
  const app = appBase.meta.split(":")[0];
  const version = appBase.meta.slice(app.length + 1);
  const id = b.id.toLowerCase();
  // The trial id (random per trial, made in the app when the trial starts, deleted there after 45 days or on a license).
  // Optional, UUID v4 or the request is refused; it joins the trial's events to its purchase and is stripped after 180 days.
  if (b.tid !== undefined && (typeof b.tid !== "string" || !UUID_V4_RE.test(b.tid))) return { ok: false, reason: "bad_tid" };
  const rec = { type: appBase.type, meta: appBase.meta, host: "app", path: "", app, version, sv: SCHEMA_VERSION, id, at, ts: now };
  if (atClamped) rec.atClamped = true;
  if (b.tid !== undefined) rec.tid = b.tid.toLowerCase();
  return { ok: true, key: `ev2/${app}/${dayOf(at)}/${id}`, rec };
}

/**
 * Every ev2 record whose event day is in `days` (a Set of YYYY-MM-DD), for `apps`. Lists each app's prefix once and reads
 * only the keys of the wanted days. `errs` counts what could not be read, so a failed read is not shown as zero.
 */
export async function readEventsV2(store, apps, days, errs = { days: 0, records: 0 }, concurrency = 32) {
  const wanted = [];
  for (const app of apps) {
    let blobs = [];
    try { blobs = ((await store.list({ prefix: `ev2/${app}/` })) || {}).blobs || []; } catch (_) { errs.days += 1; continue; }
    for (const b of blobs) {
      const day = b.key.split("/")[2];
      if (days.has(day)) wanted.push(b.key);
    }
  }
  const out = [];
  for (let i = 0; i < wanted.length; i += concurrency) {
    const recs = await Promise.all(wanted.slice(i, i + concurrency).map(async (k) => {
      try { return await store.get(k, { type: "json" }); } catch (_) { errs.records += 1; return null; }
    }));
    for (const r of recs) if (r) out.push(r);
  }
  return out;
}

/** A write-failure marker, one key each (no read-modify-write), for the daily reconciliation. Never throws. */
export async function noteWriteFailure(kind, err, now = Date.now(), label = "track") {
  console.error(`${label}: ${kind} write failed:`, String(err).slice(0, 200));
  try {
    await getStore("analytics-health").set(`wf/${dayOf(now)}/${now}-${Math.random().toString(36).slice(2, 10)}`, kind);
  } catch (_) { /* the log line above is the out-of-band record */ }
}
