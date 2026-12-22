/**
 * Netlify Function — first-party, cookieless analytics collector (purplelink).
 *
 * POST /.netlify/functions/track
 *   body: { t: "pageview"|"tool_use"|..., p: path, h: host, r: referrer-host,
 *           u: utm_source, m: meta (e.g. the tool's API path),
 *           ft: first-touch channel label, funnel events only,
 *           fc: first-touch link tag (utm_content), funnel events only,
 *           dwell_ms, interacted: trial downloads only (see isSuspectTrial) }
 *
 * Complements the existing Cloudflare Web Analytics (which gives sampled
 * pageviews but no custom events) by recording which LaTeX tools are actually
 * *run* and which articles are read. Stores one small JSON record per event in
 * the `analytics` Netlify Blobs store, keyed by day. No cookies, no
 * fingerprinting; the only per-visitor value is a daily-salted hash of the IP
 * (rotates every day, can't be reversed or linked across days). stats.mjs
 * aggregates on read. Each record also carries `cc`, a two-letter country code from Netlify's geolocation (no city,
 * region, coordinates or IP), empty when unavailable. Funnel events (the ones with a first-touch channel) also carry
 * `os`, the operating-system family read from the User-Agent header (mac, windows, linux, chromeos, ios, android or
 * other; no version, browser or device model), so a channel's Mac share can be read for the Mac-only apps.
 *
 * Per-tool counts (lib/tool-counts.mjs): a tool_use beacon from a /tools/<slug>/ page also bumps that tool's daily "runs"
 * counter. tool_outcome (m: ok|limit|user_input|server, or the older error), offer_view and offer_click (m: moderntex|tapefolio|outbound-veil|vitae|nee|modernpaper|lenscrib|suite)
 * are counted per day and tool and nothing else is kept: no event record is written for them. The slug comes from the
 * page path and must be an allowlisted tool directory; a bad slug or meta drops the event.
 *
 * Behaviour batches (t: "bx", one per page view, up to MAX_BX_BYTES) go to behaviourBatch: counts per page and day in the
 * "behaviour" store (lib/behaviour.mjs), never an event record, visitor code or country. Honors Do Not Track. Best-effort: returns 204 even on an
 * internal hiccup so analytics never breaks a page.
 */

import { getStore } from "@netlify/blobs";
import { createHash, randomUUID } from "node:crypto";
import { toolSlugFromPath, countField, bumpToolCount } from "../lib/tool-counts.mjs";
import { visitorId } from "../lib/visitor.mjs";
import { decide, readCookie, withCookies, OWNER_COOKIE } from "../lib/visitor-cookie.mjs";
import { isSynthetic } from "../lib/synthetic.mjs";
import { eventV2, noteWriteFailure, APP_SLUGS_ALL, UUID_V4_RE } from "../lib/app-events.mjs";
import { STORE as BX_STORE, MAX_BX_BYTES, PAGE_HOSTS, normalizePath, sanitizeBatch, recordBatch } from "../lib/behaviour.mjs";

const BOT_RE = /bot|spider|crawl|slurp|bingpreview|headless|lighthouse|preview|facebookexternalhit|embedly/i;

// Abuse limits (the endpoint is public and writes one Blob per event). A real beacon is a few hundred bytes and one
// visitor sends tens of events a day, so these never touch normal traffic.
export const MAX_BODY_BYTES = 2048;
export const DAILY_EVENT_LIMIT = 500;
const TYPE_RE = /^[a-z0-9_]{1,32}$/;

// The anonymous counts a copy of a Purplelink Mac app sends (ModernTex approved 2026-12-08; every app, Ben 2026-12-18:
// "add the launch and trial events to ModernPaper and all of our applications, always"). Each is the event and
// "<app>:<version>", nothing else; the app's TrialPing and the privacy page (#app-trial-counts) describe them.
//   app_first_launch  once, in the launch that starts the trial (or the first launch of an app without a trial)
//   app_trial_end     once, the first time the app finds its trial over
//   app_trial_screen  at most once a UTC day while the expired-trial screen is shown (ModernTex)
//   app_locked        at most once a UTC day, when a feature that needs a key is tried without one after the trial
//   app_buy_click     at most once a UTC day, when Buy is pressed in the app
//   app_active_day    at most once a LOCAL calendar day a trial copy is used (builds with ids only; sent with the trial id)
// Stored with host "app", no path, no visitor hash and no country, so they never mix with page traffic. Any other app_
// type, an app not listed here, or a malformed version is dropped (a build that sends an id gets 400 for it).
// A build that sends `id` and `at` (schema version 2) is stored once per id under ev2/ (lib/app-events.mjs); builds from
// before ids keep ev/ and are stored with legacy: true. docs/app-trial-counts.md is the contract.
export const APP_EVENTS = new Set(["app_first_launch", "app_trial_end", "app_trial_screen", "app_locked", "app_buy_click", "app_active_day"]);
export const APP_SLUGS = APP_SLUGS_ALL;
export const APP_META_RE = new RegExp(`^(?:${APP_SLUGS.join("|")}):[A-Za-z0-9.-]{1,24}$`);
export function appRecord(b, now = Date.now()) {
  if (!b || !APP_EVENTS.has(b.t) || typeof b.m !== "string" || !APP_META_RE.test(b.m)) return null;
  return { type: b.t, meta: b.m, host: "app", path: "", ts: now };
}

// Under this many milliseconds on the page with no press, key or scroll first: not a person reading a product page.
export const SUSPECT_DWELL_MS = 1500;
export function isSuspectTrial(rec) {
  return typeof rec.dwell_ms === "number" && rec.dwell_ms < SUSPECT_DWELL_MS && rec.interacted === false;
}

// A trial click from a visitor whose OS is known (it is recorded with a first touch; "other" is not known) and is not a Mac, that was not
// already the "<app>-not-mac" pointer click: the apps are Mac-only, so this is not a usable trial. Kept and counted apart.
const NON_MAC_OS = new Set(["windows", "linux", "chromeos", "ios", "android"]);
export function isNonMacTrial(rec) {
  return NON_MAC_OS.has(rec.os) && !String(rec.meta || "").endsWith("-not-mac");
}

function clip(v, n) {
  return String(v == null ? "" : v).slice(0, n);
}

/**
 * Two-letter country code of the request, from Netlify's own geolocation, or "" when it is not there or not exactly two
 * letters. Only the country is ever read: city, region, coordinates and the IP never reach the record. Netlify Functions
 * v2 passes it as context.geo.country.code (ISO 3166-1 alpha-2); the x-nf-geo header (base64 JSON, same shape) is the
 * fallback for a runtime that does not pass the context.
 */
// Operating-system family only. iPadOS Safari reports itself as a Mac by default, so a few iPads count as "mac".
export function osFamily(ua) {
  const u = String(ua || "");
  if (/iPhone|iPad|iPod/.test(u)) return "ios";
  if (/Android/.test(u)) return "android";
  if (/CrOS/.test(u)) return "chromeos";
  if (/Macintosh|Mac OS X/.test(u)) return "mac";
  if (/Windows/.test(u)) return "windows";
  if (/Linux|X11/.test(u)) return "linux";
  return "other";
}

export function countryCode(request, context) {
  let code = context && context.geo && context.geo.country && context.geo.country.code;
  if (code == null) {
    try {
      const h = request.headers.get("x-nf-geo");
      if (h) code = JSON.parse(Buffer.from(h, "base64").toString("utf8"))?.country?.code;
    } catch (_) { /* malformed header: treat as absent */ }
  }
  code = typeof code === "string" ? code.trim() : "";
  return /^[A-Za-z]{2}$/.test(code) ? code.toUpperCase() : "";
}

// Daily per-IP cap shared by every beacon type. The key holds a hash of the IP, never the IP. True when over the cap.
async function overDailyCap(ip, day) {
  try {
    const rl = getStore("rate-limits");
    const key = `rl:track:${day}:${createHash("sha256").update(ip).digest("hex").slice(0, 16)}`;
    const count = parseInt((await rl.get(key)) || "0", 10) || 0;
    if (count >= DAILY_EVENT_LIMIT) return true;
    await rl.set(key, String(count + 1));
  } catch (_) { /* limiter unavailable: record it */ }
  return false;
}

/**
 * A behaviour batch: purplelink.llc pages only, counted into the day's record for that page and nothing else is kept
 * (no event record, visitor code, country or time). The country and the Sec-GPC header are read only to drop cursor
 * cells (lib/behaviour.mjs, NO_CURSOR_COUNTRIES).
 */
async function behaviourBatch(b, request, context) {
  const host = String(b.h || "").toLowerCase();
  const path = normalizePath(b.p);
  if (!PAGE_HOSTS.has(host) || !path) return new Response(null, { status: 204 });
  const batch = sanitizeBatch(b.v, { country: countryCode(request, context), gpc: request.headers.get("sec-gpc") === "1" });
  if (!batch) return new Response(null, { status: 204 });
  const ip = request.headers.get("x-nf-client-connection-ip") || request.headers.get("x-forwarded-for") || "unknown";
  const day = new Date().toISOString().slice(0, 10);
  if (await overDailyCap(ip, day)) return new Response(null, { status: 204 });
  try {
    // Strong reads: one page view can send two batches seconds apart, and a stale read would overwrite the first.
    await recordBatch(getStore({ name: BX_STORE, consistency: "strong" }), day, path, batch);
  } catch (err) {
    console.error("track: behaviour write failed:", String(err).slice(0, 200));
  }
  return new Response(null, { status: 204 });
}

/**
 * GET or DELETE /track?app=<slug>&day=<YYYY-MM-DD>&id=<uuid> with the synthetic header: read back, or delete, the probe's own
 * ev2 record. Only a record marked synthetic can be read or deleted this way, so a real count can never be removed.
 */
async function probeReadDelete(request) {
  const q = new URL(request.url).searchParams;
  const app = q.get("app") || "", day = q.get("day") || "", id = (q.get("id") || "").toLowerCase();
  if (!APP_SLUGS_ALL.includes(app) || !/^\d{4}-\d{2}-\d{2}$/.test(day) || !UUID_V4_RE.test(id)) return new Response(null, { status: 400 });
  // Strong: the probe reads its record back within a second of writing it, and an eventually consistent read answered 404.
  const store = getStore({ name: "analytics", consistency: "strong" });
  const key = `ev2/${app}/${day}/${id}`;
  try {
    const rec = await store.get(key, { type: "json" });
    if (!rec || !rec.synthetic) return new Response(null, { status: 404 });
    if (request.method === "DELETE") { await store.delete(key); return new Response(null, { status: 204 }); }
    return new Response(JSON.stringify(rec), { status: 200, headers: { "content-type": "application/json" } });
  } catch (err) {
    console.error("track: probe read failed:", String(err).slice(0, 200));
    return new Response(null, { status: 503 });
  }
}

export default async function handler(request, context) {
  // The end-to-end probe (the daily reconciliation job) proves a count can be written, read back and deleted. It sends
  // x-pl-synthetic: <PL_SYNTHETIC_SECRET>; with the env var unset nothing matches, so none of this is reachable.
  const synthetic = isSynthetic(request);
  if (synthetic && (request.method === "GET" || request.method === "DELETE")) return probeReadDelete(request);
  if (request.method !== "POST") {
    return new Response("", { status: 405 });
  }
  if (request.headers.get("dnt") === "1") {
    return new Response(null, { status: 204 });
  }
  const ua = request.headers.get("user-agent") || "";
  if (BOT_RE.test(ua)) {
    return new Response(null, { status: 204 });
  }

  // The owner's own browser (pl_owner, set from a private URL by owner-mark.mjs) is never counted.
  if (readCookie(request, OWNER_COOKIE) === "1") return new Response(null, { status: 204 });

  // A behaviour batch ("bx", see lib/behaviour.mjs) may be up to MAX_BX_BYTES; every other beacon keeps MAX_BODY_BYTES.
  const declared = parseInt(request.headers.get("content-length") || "0", 10);
  if (declared > MAX_BX_BYTES) return new Response(null, { status: 204 });
  let b;
  try {
    const raw = await request.text();
    if (raw.length > MAX_BX_BYTES) return new Response(null, { status: 204 });
    b = JSON.parse(raw);
    if ((raw.length > MAX_BODY_BYTES || declared > MAX_BODY_BYTES) && !(b && b.t === "bx")) return new Response(null, { status: 204 });
  } catch (_) {
    return new Response(null, { status: 204 });
  }
  if (!b || typeof b !== "object" || Array.isArray(b)) return new Response(null, { status: 204 });
  if (b.t != null && (typeof b.t !== "string" || !TYPE_RE.test(b.t))) return new Response(null, { status: 204 });

  if (b.t === "bx") return behaviourBatch(b, request, context);
  // A synthetic request is only for app events (stored with synthetic: true, never counted); any other kind is dropped.
  if (synthetic && !(typeof b.t === "string" && b.t.startsWith("app_"))) return new Response(null, { status: 204 });

  // App counts: own record shape (see appRecord), same per-IP daily cap, never a visitor hash or country.
  // Answers (lib/app-events.mjs): a build that sends `id` gets 400 for a request that can never succeed (it must not retry)
  // and 503 + Retry-After when storage failed; 204 only after the write. A build from before ids (shipped ModernTex,
  // ModernPaper and others) treats every non-2xx as "retry next launch", so it keeps 204 for a payload it could never fix
  // and for the per-IP cap (a 429 would start a retry storm), and gets 503 only for a storage failure, which is what it
  // should retry. The cap is 204 for both.
  if (typeof b.t === "string" && b.t.startsWith("app_")) {
    const appRec = appRecord(b);
    const v2 = b.id !== undefined;
    if (v2 && typeof b.id !== "string") return new Response(null, { status: 400 });
    if (!appRec) return new Response(null, { status: v2 ? 400 : 204 });
    let v2rec = null;
    if (v2) {
      v2rec = eventV2(b, appRec);
      if (v2rec.ok && synthetic) v2rec.rec.synthetic = true;
      if (!v2rec.ok) return new Response(JSON.stringify({ error: v2rec.reason }), { status: 400, headers: { "content-type": "application/json" } });
    }
    const appIp = request.headers.get("x-nf-client-connection-ip") || request.headers.get("x-forwarded-for") || "unknown";
    const appDay = new Date(appRec.ts).toISOString().slice(0, 10);
    try {
      const rl = getStore("rate-limits");
      const key = `rl:track:${appDay}:${createHash("sha256").update(appIp).digest("hex").slice(0, 16)}`;
      const count = parseInt((await rl.get(key)) || "0", 10) || 0;
      if (count >= DAILY_EVENT_LIMIT) return new Response(null, { status: 204 });
      await rl.set(key, String(count + 1));
    } catch (_) { /* limiter unavailable: record the count */ }
    const unavailable = () => new Response(null, { status: 503, headers: { "retry-after": "3600" } });
    try {
      const store = getStore("analytics");
      if (v2rec) {
        // Idempotent: the same id is the same key. An existing record is left alone so its receipt time stays the first one.
        if (!(await store.get(v2rec.key, { type: "json" }))) await store.setJSON(v2rec.key, v2rec.rec);
      } else {
        await store.setJSON(`ev/${appDay}/${appRec.ts}-${randomUUID().slice(0, 8)}`, { ...appRec, legacy: true, ...(synthetic ? { synthetic: true } : {}) });
      }
    } catch (err) {
      await noteWriteFailure(v2rec ? "app event (v2)" : "app event (legacy)", err);
      return unavailable();
    }
    return new Response(null, { status: 204 });
  }

  const type = clip(b.t || "pageview", 32);
  const path = clip(b.p || "/", 200);
  const host = clip(b.h, 80);
  const refHost = clip(b.r, 120);   // host only, set client-side (no full URL, no query)
  const utm = clip(b.u, 60);
  const meta = clip(b.m, 120);
  // First-touch channel label, sent only with pageviews, trial downloads and buy clicks (analytics.js).
  const ft = clip(String(b.ft || "").replace(/[^\w.\-:\/ ]/g, ""), 40);
  // First-touch link tag (utm_content), kept only alongside a channel label.
  const fc = ft ? clip(String(b.fc || "").replace(/[^\w.\-:\/ ]/g, ""), 60) : "";

  // The three count-only event types are valid only from an allowlisted tool page with an allowlisted meta value.
  const toolSlug = toolSlugFromPath(path);
  const toolField = toolSlug ? countField(type, meta) : "";
  const countOnly = type === "tool_outcome" || type === "offer_view" || type === "offer_click";
  if (countOnly && !toolField) return new Response(null, { status: 204 });

  const ip =
    request.headers.get("x-nf-client-connection-ip") ||
    request.headers.get("x-forwarded-for") ||
    "unknown";
  const day = new Date().toISOString().slice(0, 10);
  const vid = visitorId(day, ip);

  // Country only (see countryCode). Always present; "" when Netlify gave none. Older records have no cc at all.
  const rec = { type, path, host, refHost, utm, meta, vid, ts: Date.now(), cc: countryCode(request, context) };
  // The visitor cookie and the consent state this event was recorded under (lib/visitor-cookie.mjs). `cs` is on every
  // event; `cid` (the cookie id) only where a cookie is allowed. The first beacon of a page asks for the answer
  // (x-pl-hello) so the page knows whether to show the consent prompt, and it carries the id minted for THIS event.
  const dec = decide(request, rec.cc, host);
  rec.cs = dec.cs;
  if (dec.cid) rec.cid = dec.cid;
  const hello = request.headers.get("x-pl-hello") === "1";
  const reply = () => withCookies(hello
    ? new Response(JSON.stringify({ cs: dec.cs, prompt: dec.prompt }), { status: 200, headers: { "content-type": "application/json", "cache-control": "no-store" } })
    : new Response(null, { status: 204 }), dec.cookies);
  if (ft) { rec.ft = ft; rec.os = osFamily(ua); }
  if (fc) rec.fc = fc;
  // Trial downloads carry how long the page had been open and whether the visitor interacted first (analytics.js).
  // Both are kept, and a quick click with no interaction is labelled suspect (a link checker, not a person). The event
  // is never dropped; stats.mjs counts suspect trials apart. Events without the fields (cached older pages) are plain trials.
  if (/_?trial_download$/.test(type) && Number.isFinite(b.dwell_ms) && typeof b.interacted === "boolean") {
    rec.dwell_ms = Math.min(Math.max(Math.round(b.dwell_ms), 0), 86400000);
    rec.interacted = b.interacted;
    if (isSuspectTrial(rec)) rec.suspect = true;
  }
  if (/_?trial_download$/.test(type) && isNonMacTrial(rec)) rec.suspect = true;

  // Per-IP daily cap, same shared "rate-limits" store pattern as the other functions. The key holds a hash of the IP,
  // never the IP. Over the cap the event is dropped quietly; a limiter error never blocks the beacon.
  try {
    const rl = getStore("rate-limits");
    const key = `rl:track:${day}:${createHash("sha256").update(ip).digest("hex").slice(0, 16)}`;
    const count = parseInt((await rl.get(key)) || "0", 10) || 0;
    if (count >= DAILY_EVENT_LIMIT) return reply();
    await rl.set(key, String(count + 1));
  } catch (_) { /* limiter unavailable: record the event */ }

  if (toolField) {
    // Best effort for the visitor (still 204), but logged: a silent failure reads as a flat zero on the dashboard.
    try { await bumpToolCount(getStore("tool-counts"), day, toolSlug, toolField); } catch (err) {
      console.error("track: tool-count write failed:", String(err).slice(0, 200));
    }
  }
  if (countOnly) return reply();

  try {
    await getStore("analytics").setJSON(`ev/${day}/${Date.now()}-${randomUUID().slice(0, 8)}`, rec);
  } catch (err) {
    // Never let analytics failure surface to the visitor, but log it: unlogged, a Blobs outage reads as a quiet day.
    console.error("track: event write failed:", String(err).slice(0, 200));
  }
  return reply();
}
