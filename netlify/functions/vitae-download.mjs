/**
 * Netlify Function — Vitae delivery. Same shape as moderntex-download.mjs: the DMG
 * lives only in a private Blobs store and every download passes through here so it
 * can be counted. Vitae is free, so there is no purchase door.
 *
 *   GET /.netlify/functions/vitae-download                     -> newest Vitae DMG
 *   GET /.netlify/functions/vitae-download?file=Vitae-0.1.dmg  -> that DMG if staged,
 *                                                                  else the newest
 *   GET /.netlify/functions/vitae-download?stats=1             -> counts (JSON)
 *       requires header  X-Vitae-Stats: <VITAE_STATS_TOKEN>
 *
 *   Updates (Sparkle inside Vitae 0.2 and later, never a browser):
 *   GET /.netlify/functions/vitae-download?feed=1              -> appcast.xml
 *   GET /.netlify/functions/vitae-download?update=Vitae-0.2.dmg -> that DMG
 *       Open, unlike ModernTex's update channel: Vitae is free, so there is nothing
 *       to gate. Update downloads are counted under separate `updates:` and
 *       `updates-day:` keys, so an existing user updating never inflates the
 *       new-user `downloads:` / `day:` numbers the traffic dashboard reports.
 *
 * netlify.toml rewrites /vitae/download and every /vitae/Vitae-*.dmg URL here, so the
 * site button, old links, and the downloadURL that installed copies read from
 * /vitae/version.json all land on the counter without changing.
 *
 * Installs of 0.1 predate Sparkle and read /vitae/version.json instead; once that
 * points at a Sparkle build, they make one manual hop and Sparkle takes over.
 *
 * Counts are requests we decided to serve (GET, non-crawler User-Agent), not
 * confirmed completions or unique machines. Crawlers are served but not counted:
 * the page's structured data advertises the download URL, so Googlebot fetches it.
 * Requests from our own addresses (PURPLELINK_OWN_IPS, see lib/visitor.mjs) are
 * served but not counted either.
 *
 * Every new-user GET also writes one event, `ev:<day>:<ts>-<id>` in vitae-stats:
 *   { ts, file, vid, cls, mac, counted, own }
 * vid is the same daily visitor hash track.mjs puts on beacon events, so a download
 * can be joined to that day's page views; cls is "browser", "crawler" or "other"
 * (the user agent itself is not stored); mac is whether the request looks like a
 * person's browser on a Mac, whatever counted and own say.
 * Update downloads write no event.
 *
 * counted says the request was eligible for the counters, not that every write succeeded.
 *
 * People (2026-12-30): a counted request with mac true and a known address also marks one
 * dlp/vitae-stats/<day>/<hash> key per address and UTC day, using the shared test for a Mac browser
 * (lib/download-counts.mjs). `day:` counts every client except named crawlers, empty user agents, our own addresses
 * and, since 2026-12-30, continuations (a Range that starts past byte 0). It includes scripts and other systems, so
 * compare Vitae with another app by people, never by `day:`.
 */
import { createHash, randomUUID } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { latestReleasedDmg } from "../lib/release-pick.mjs";
import { clientIp } from "../lib/ratelimit.mjs";
import { BOT_UA, clientClass, isOwnIp, visitorId } from "../lib/visitor.mjs";
import { isRangeContinuation, looksLikeMacPerson, writePeopleMarker } from "../lib/download-counts.mjs";

const FILE_STORE = "vitae-files";
const STATS_STORE = "vitae-stats";
const DMG_NAME = /^Vitae-\d+\.\d+(\.\d+)?\.dmg$/;
const DAILY_LIMIT = 20;
const RECORD_MS = 1000;        // longest a download waits for its own counters
const PEOPLE_LIST_MS = 5000;   // longest the stats reply waits for the people list

/** `promise`, or a rejection when it takes longer than `ms`. */
function within(ms, promise) {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`not done in ${ms} ms`)), ms); });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "private, no-store" },
  });
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function bump(stats, key) {
  const n = parseInt((await stats.get(key)) || "0", 10) || 0;
  await stats.set(key, String(n + 1));
}

/** The newest released DMG in the store; beta-channel versions are left out (netlify/lib/release-pick.mjs). */
async function latestDmgName(store) {
  return latestReleasedDmg(store, DMG_NAME);
}

async function streamBlob(store, key) {
  let r;
  try {
    r = await store.getWithMetadata(key, { type: "stream" });
  } catch (err) {
    return json(500, { error: "file_unavailable", detail: "The download is temporarily unavailable. Contact ben@purplelink.llc." });
  }
  if (!r) return json(404, { error: "file_unavailable", detail: "That file is not available. Contact ben@purplelink.llc." });
  const headers = {
    "Content-Type": "application/x-apple-diskimage",
    "Content-Disposition": `attachment; filename="${key}"`,
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
  };
  if (r.metadata?.size) headers["Content-Length"] = String(r.metadata.size);
  return new Response(r.data, { status: 200, headers });
}

/**
 * The appcast, with every enclosure URL rewritten to the canonical update door.
 * generate_appcast resolves filenames relative to a prefix that ends in a query
 * string, which collapses to .../functions/Vitae-x.y.dmg (a 404). publish-release.sh
 * in the Vitae repo fixes its own output; this keeps a stale or hand-uploaded feed
 * from shipping a dead link. The EdDSA signature covers the DMG, not the URL.
 */
async function serveFeed(store) {
  let xml = null;
  try {
    xml = await store.get("appcast.xml", { type: "text" });
  } catch (err) {
    xml = null;
  }
  if (!xml) return json(404, { error: "file_unavailable", detail: "No update feed is staged." });
  const fixed = xml.replace(
    /url="[^"]*\/(Vitae-\d+\.\d+(?:\.\d+)?\.dmg)"/g,
    (_m, name) => `url="https://purplelink.llc/.netlify/functions/vitae-download?update=${name}"`,
  );
  return new Response(fixed, {
    status: 200,
    headers: {
      "Content-Type": "application/rss+xml; charset=utf-8",
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

async function serveStats() {
  const stats = getStore(STATS_STORE);
  const downloads = {}, byDay = {}, updates = {}, updatesByDay = {};
  for (const [prefix, out] of [
    ["downloads:", downloads], ["day:", byDay], ["updates:", updates], ["updates-day:", updatesByDay],
  ]) {
    const { blobs } = await stats.list({ prefix });
    for (const b of blobs) out[b.key.slice(prefix.length)] = parseInt((await stats.get(b.key)) || "0", 10) || 0;
  }
  // One key per person-looking address and UTC day. Nothing was recorded before 2026-12-30; a later day that is absent has
  // no recorded marker. null means the list could not be read in time, which must not hide the older counts.
  let peopleByDay = {};
  const prefix = `dlp/${STATS_STORE}/`;
  try {
    const { blobs } = await within(PEOPLE_LIST_MS, stats.list({ prefix }));
    for (const b of blobs) {
      if (!b.key.startsWith(prefix)) continue;
      const day = b.key.slice(prefix.length).split("/")[0];
      peopleByDay[day] = (peopleByDay[day] || 0) + 1;
    }
  } catch (err) {
    console.error("vitae-download: people list unavailable", err?.message);
    peopleByDay = null;
  }
  return json(200, { downloads, byDay, updates, updatesByDay, peopleByDay });
}

/** Every record of one new-user download. Each write is caught on its own, so one failure does not stop the others. */
async function recordDownload({ day, name, ip, ua, mac, counted, own }) {
  const attempt = async (what, write) => {
    try { await write(); } catch (err) { console.error(`vitae-download: ${what} not stored`, err?.message); }
  };
  const stats = getStore(STATS_STORE);
  const ts = Date.now();
  await Promise.all([
    counted && attempt("file count", () => bump(stats, `downloads:${name}`)),
    counted && attempt("day count", () => bump(stats, `day:${day}`)),
    counted && mac && ip !== "unknown" && attempt("people marker", () => writePeopleMarker(stats, STATS_STORE, day, ip)),
    attempt("event", () => stats.setJSON(`ev:${day}:${ts}-${randomUUID().slice(0, 8)}`, {
      ts, file: name, vid: ip === "unknown" ? "" : visitorId(day, ip), cls: clientClass(ua), mac, counted, own,
    })),
  ]);
}

async function handleRequest(request, context) {
  if (request.method !== "GET" && request.method !== "HEAD") return json(405, { error: "method_not_allowed" });
  const url = new URL(request.url);

  if (url.searchParams.get("stats") === "1") {
    const expected = Netlify.env.get("VITAE_STATS_TOKEN") || "";
    const presented = request.headers.get("x-vitae-stats") || "";
    if (!expected || !timingSafeEqual(presented, expected)) return json(403, { error: "forbidden" });
    return serveStats();
  }

  const store = getStore(FILE_STORE);

  // --- Update channel (Sparkle) ---------------------------------------------------
  if (url.searchParams.get("feed") === "1") return serveFeed(store);
  const updateFile = url.searchParams.get("update");
  if (updateFile !== null) {
    if (!DMG_NAME.test(updateFile)) return json(400, { error: "bad_file" });
    if (request.method === "HEAD") {
      return new Response(null, { status: 200, headers: { "Content-Type": "application/x-apple-diskimage" } });
    }
    // Counted when we decide to serve it, like the new-user door: a request, not a
    // confirmed install. Separate keys keep updates out of the "downloads" numbers.
    const ua = request.headers.get("user-agent") || "";
    if (ua && !BOT_UA.test(ua)) {
      try {
        const stats = getStore(STATS_STORE);
        await bump(stats, `updates:${updateFile}`);
        await bump(stats, `updates-day:${new Date().toISOString().slice(0, 10)}`);
      } catch (err) { console.error("update count failed, serving the update:", err?.message); }
    }
    return streamBlob(store, updateFile);
  }

  const wanted = url.searchParams.get("file") || "";
  let name = null;
  if (DMG_NAME.test(wanted) && (await store.getMetadata(wanted))) name = wanted;
  if (!name) name = await latestDmgName(store);
  if (!name) return json(404, { error: "no_release", detail: "No Vitae build is available right now." });

  if (request.method === "HEAD") {
    return new Response(null, { status: 200, headers: { "Content-Type": "application/x-apple-diskimage" } });
  }

  const ua = request.headers.get("user-agent") || "";
  const ip = clientIp(request);
  const day = new Date().toISOString().slice(0, 10);
  const own = isOwnIp(ip, Netlify.env.get("PURPLELINK_OWN_IPS") || "");
  const counted = Boolean(ua) && !BOT_UA.test(ua) && !own && !isRangeContinuation(request);
  const mac = looksLikeMacPerson(request);
  if (ua && !BOT_UA.test(ua)) {
    // Bandwidth guard, same as the ModernTex trial door: a generous per-address cap.
    const rl = getStore("rate-limits");
    const rlKey = `rl:vitae:${day}:${createHash("sha256").update(ip).digest("hex").slice(0, 16)}`;
    // Best effort: a rate-limit store fault must not refuse the download.
    try {
      const n = parseInt((await rl.get(rlKey)) || "0", 10) || 0;
      if (n >= DAILY_LIMIT) return json(429, { error: "rate_limited", detail: "Too many downloads from this address today." });
      await rl.set(rlKey, String(n + 1));
    } catch (err) { console.error("rate limit store unavailable, serving the download:", err?.message); }
  }

  // Recording starts now and, where the runtime offers waitUntil, runs on without holding up the download. Without it the
  // download waits at most RECORD_MS.
  const work = recordDownload({ day, name, ip, ua, mac, counted, own })
    .catch((err) => console.error("vitae-download: nothing recorded", err?.message));
  if (typeof context?.waitUntil === "function") context.waitUntil(work);
  else await within(RECORD_MS, work).catch((err) => console.error("vitae-download: recording", err?.message));

  return streamBlob(store, name);
}

// The newest-release pick throws when the appcast cannot be read (netlify/lib/release-pick.mjs): without it a beta
// could go out as the release. Answer "try again" rather than crash or serve the beta.
export default async function handler(request, context) {
  try {
    return await handleRequest(request, context);
  } catch (err) {
    if (err?.message !== "appcast_unreadable") throw err;
    const res = json(503, { error: "temporarily_unavailable", detail: "The download is briefly unavailable. Try again in a minute." });
    res.headers.set("Retry-After", "60");
    return res;
  }
}
