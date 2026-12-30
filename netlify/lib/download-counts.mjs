/**
 * Download counters for the paid-app download functions, kept in each app's `<app>-stats` Blobs store.
 *
 * Same keys as panely-download.mjs and summonly-download.mjs, so one collector reads every app the same way
 * (scripts/traffic-dashboard/traffic_dashboard.py, fetch_app_stats_blobs):
 *
 *   public:<file>          lifetime trial downloads of that file (the public ?download=1 / ?trial=1 door)
 *   buyer:<file>           lifetime purchase downloads of that file (the ?session_id=cs_…&file= door)
 *   day:<date>:public      trial downloads that UTC day
 *   day:<date>:buyer       purchase downloads that UTC day
 *   day:<date>:people      trial downloads that UTC day that look like a person (2026-12-18): a GET from a browser on a
 *                          Mac, a real navigation when the browser says so (Sec-Fetch-Mode), counted once per address a
 *                          day. public: keeps repeats, scripts and crawlers that do not name themselves (named ones are
 *                          left out of both), so the two together say how much of it is people.
 *   seen:<date>:<hash>     the once-per-address marker for the people count (a hash of store, day and address; there is no
 *                          secret in it, so it is a short pseudonym that changes daily, not anonymous)
 *   downloads:<file>       Sparkle in-app updates of that file (the ?update= door; existing key, unchanged). Every GET that was
 *                          served, resumed ones included
 *
 * Race-free counts (2026-12-21, docs/funnel-definition.md): the counters above are read-increment-write, so two downloads
 * in the same instant lose one. Every served file therefore also writes ONE KEY OF ITS OWN, and a count is the number of
 * keys, which cannot race:
 *
 *   dl/<store>/<day>/<kind>/<file>/<ts>-<uuid8>   one served trial ("public") or purchase ("buyer") download
 *   dlp/<store>/<day>/<hash>                      one person-looking trial download per address and day (existence = counted)
 *   dlsum/<store>/<day>                           the day's totals, written once the UTC day is closed plus a day of grace;
 *                                                 readers use it when present, so old days are one read, not a listing
 *
 * (The spec put <kind> in the value; it is in the key so a count never has to read the keys it counts.) The legacy
 * counters keep being written beside these for the comparison period; readStats() returns both, and byDayV2 is the
 * race-free one. Excluded from both: HEAD, crawlers, and a range continuation (Range: bytes=N- with N above 0, the
 * second request a download manager or Safari makes for the same file).
 *
 * Updates never touch `public:`, `buyer:` or `day:` keys, so an existing user updating never shows up as a new
 * download. Every count is a request that was handed the file, not a confirmed install.
 *
 * A counter must never block a download: every write is caught and logged (function name and error only).
 */
import { getStore } from "@netlify/blobs";
import { createHash, randomUUID } from "node:crypto";

const CRAWLER_UA = /bot|crawl|spider|slurp|preview|monitor/i;
const DAY_KEY = /^day:(\d{4}-\d{2}-\d{2}):(public|buyer|people)$/;
// More than CRAWLER_UA: scripts, HTTP libraries and headless browsers that name themselves.
const AUTOMATED_UA = /bot|crawl|spider|slurp|preview|monitor|curl|wget|python|go-http|java\/|okhttp|headless|axios|node-fetch|undici|libwww|httpclient|scan|probe|lighthouse|https?:\/\//i;

/** True when a served trial download looks like a person on a Mac: a browser user agent on macOS that names no
 *  automation, and, when the browser sends Fetch Metadata, a navigation rather than a script's fetch.
 *  "Mac OS X" alone is not enough: iPhones say "like Mac OS X", and the rule before 2026-12-30 admitted them. Some iPads
 *  asking for desktop pages send a Mac's user agent and pass. */
export function looksLikeMacPerson(request) {
  const ua = request.headers.get("user-agent") || "";
  if (!ua.startsWith("Mozilla/5.0") || !ua.includes("(Macintosh;") || AUTOMATED_UA.test(ua)) return false;
  const mode = request.headers.get("sec-fetch-mode");
  return !mode || mode === "navigate";
}

/** The address to count a person by: Netlify's own header, else the first hop of x-forwarded-for, else "". */
function clientAddress(request) {
  return (request.headers.get("x-nf-client-connection-ip") || (request.headers.get("x-forwarded-for") || "").split(",")[0]).trim();
}

/** Lets a count finish after the response is sent. Never awaited: a slow or stuck store must not hold up a download. */
export function inBackground(context, work, label) {
  try { context?.waitUntil?.(work); } catch (err) { console.error(`${label}: waitUntil`, err?.message); }
}

async function bump(stats, key) {
  const n = parseInt((await stats.get(key)) || "0", 10) || 0;
  await stats.set(key, String(n + 1));
}

/** True for one byte range that starts past byte 0 (bytes=1000- or bytes=1000-1999), which is treated as the continuation
 *  of an earlier download and not counted. Malformed, suffix and multi-part ranges are not continuations. */
export function isRangeContinuation(request) {
  const m = /^bytes=(\d+)-(\d*)$/i.exec(request.headers.get("range") || "");
  if (!m) return false;
  const start = BigInt(m[1]);   // BigInt: a Number rounds positions past 2^53
  return start > 0n && (m[2] === "" || BigInt(m[2]) >= start);
}

/** First full UTC day with one key per download; an earlier day without keys is not a fault. */
const EVENT_KEYS_SINCE = "2026-12-22";
const SAFE_PART = /[^A-Za-z0-9._-]/g;
const safePart = (v) => String(v).replace(SAFE_PART, "_").slice(0, 120);

/** Writes the one-key-per-download record. Throws on a store failure; the caller logs it apart from the legacy write. */
export async function writeServedEvent(stats, storeName, kind, fileName, day = new Date().toISOString().slice(0, 10), now = Date.now(), cid = "") {
  // The value is "1", or {"c": "<pl_vid>"} when the request carried the visitor cookie (consent was given or not needed),
  // so a consented visitor's download joins their page view. The id is stripped after 180 days (functions/id-retention.mjs).
  await stats.set(`dl/${safePart(storeName)}/${day}/${kind}/${safePart(fileName)}/${now}-${randomUUID().slice(0, 8)}`, cid ? JSON.stringify({ c: cid }) : "1");
}

/** The visitor cookie id on a download request, when present and well formed; "" otherwise (and always under GPC or DNT). */
export function cookieIdOf(request) {
  if (request.headers.get("dnt") === "1" || request.headers.get("sec-gpc") === "1") return "";
  const m = /(?:^|;\s*)pl_vid=([0-9a-f]{32})(?:;|$)/.exec(request.headers.get("cookie") || "");
  const consent = /(?:^|;\s*)pl_consent=0(?:;|$)/.test(request.headers.get("cookie") || "");
  return m && !consent ? m[1] : "";
}

/** Marks one person-looking trial download for this address and day. Same key again = same person: no read-modify-write. */
export async function writePeopleMarker(stats, storeName, day, ip) {
  const h = createHash("sha256").update(`${storeName}|${day}|${ip}`).digest("hex").slice(0, 16);
  await stats.set(`dlp/${safePart(storeName)}/${day}/${h}`, "1");
}

async function listKeys(stats, prefix) {
  const { blobs } = await stats.list({ prefix });
  return (blobs || []).map((b) => b.key).filter((k) => k.startsWith(prefix));
}

/** One UTC day from its keys: { public, buyer, people, files: { public: {file: n}, buyer: {file: n} } }. */
export async function tallyDay(stats, storeName, day) {
  const out = { public: 0, buyer: 0, people: 0, files: { public: {}, buyer: {} } };
  for (const kind of ["public", "buyer"]) {
    const prefix = `dl/${safePart(storeName)}/${day}/${kind}/`;
    for (const k of await listKeys(stats, prefix)) {
      const file = k.slice(prefix.length).split("/")[0];
      out[kind]++;
      out.files[kind][file] = (out.files[kind][file] || 0) + 1;
    }
  }
  out.people = (await listKeys(stats, `dlp/${safePart(storeName)}/${day}/`)).length;
  return out;
}

const isCount = (n) => Number.isSafeInteger(n) && n >= 0;
/** Is a stored summary whole and about this day? Its per-file counts must add up to its totals. When in doubt, no: the
 *  day is then counted again from its keys, which is always right. */
function validSummary(t, day) {
  if (!t || t.day !== day || ![t.public, t.buyer, t.people].every(isCount)) return false;
  if (t.people > t.public || (t.public === 0 && t.buyer === 0)) return false;
  return ["public", "buyer"].every((kind) => {
    const files = t.files?.[kind];
    if (!files || typeof files !== "object" || Array.isArray(files)) return false;
    const counts = Object.values(files);
    return counts.every(isCount) && counts.reduce((a, b) => a + b, 0) === t[kind];
  });
}

const dayBefore = (n, now) => new Date(now - n * 86400000).toISOString().slice(0, 10);

/**
 * Writes dlsum/<store>/<day> for every closed day that has event keys and no summary yet, at most `limit` a call.
 * A day is closed once it is two UTC days old (a day of grace for a late write). Returns the days written.
 */
export async function compactClosedDays(stats, storeName, { now = Date.now(), limit = 3, lookbackDays = 40 } = {}) {
  const written = [];
  for (let n = 2; n <= lookbackDays && written.length < limit; n++) {
    const day = dayBefore(n, now);
    const sumKey = `dlsum/${safePart(storeName)}/${day}`;
    if (await stats.get(sumKey)) continue;
    const t = await tallyDay(stats, storeName, day);
    if (!t.public && !t.buyer && !t.people) continue;
    await stats.set(sumKey, JSON.stringify({ ...t, day, compactedAt: new Date(now).toISOString() }));
    written.push(day);
  }
  return written;
}

/** Counts one served trial ("public") or purchase ("buyer") download. HEAD requests, crawlers and range continuations are skipped. */
export async function countServed(storeName, request, kind, fileName, label = storeName) {
  try {
    if (request.method !== "GET" || CRAWLER_UA.test(request.headers.get("user-agent") || "") || isRangeContinuation(request)) return;
    const stats = getStore(storeName);
    const day = new Date().toISOString().slice(0, 10);
    const ip = clientAddress(request);
    const person = kind === "public" && ip !== "" && looksLikeMacPerson(request);   // no address: a download, but nobody to count
    // Race-free record first, legacy counters second; each failure is logged on its own, neither blocks the download.
    try {
      await writeServedEvent(stats, storeName, kind, fileName, day, Date.now(), cookieIdOf(request));
      if (person) await writePeopleMarker(stats, storeName, day, ip);
    } catch (err) {
      console.error(`${label}: ${kind} download event key failed:`, err?.name, err?.message);
    }
    try {
      await bump(stats, `${kind}:${fileName}`);
      await bump(stats, `day:${day}:${kind}`);
      if (person) {
        const seen = `seen:${day}:${createHash("sha256").update(`${storeName}|${day}|${ip}`).digest("hex").slice(0, 16)}`;
        if (!(await stats.get(seen))) {
          await stats.set(seen, "1");
          await bump(stats, `day:${day}:people`);
        }
      }
    } catch (err) {
      console.error(`${label}: ${kind} download legacy counter failed:`, err?.name, err?.message);
    }
  } catch (err) {
    console.error(`${label}: ${kind} download counter failed:`, err?.name, err?.message);
  }
}

/** Counts one Sparkle update download under `downloads:<file>`, apart from the trial and purchase counts. */
export async function countUpdate(storeName, request, fileName, label = storeName) {
  try {
    if (request.method !== "GET") return;
    await bump(getStore(storeName), `downloads:${fileName}`);
  } catch (err) {
    console.error(`${label}: update download counter failed:`, err?.name, err?.message);
  }
}

async function readPrefix(stats, prefix) {
  const { blobs } = await stats.list({ prefix });
  const out = {};
  for (const b of blobs) {
    if (!b.key.startsWith(prefix)) continue;
    out[b.key.slice(prefix.length)] = parseInt((await stats.get(b.key)) || "0", 10) || 0;
  }
  return out;
}

/** The ?stats=1 body: { downloads (updates by file), public, buyer, byDay: { date: { public, buyer, people? } } } from the
 *  legacy counters, plus byDayV2 (the race-free counts, same shape plus files) and dualWrite (per closed day, legacy
 *  against V2: V2 should be at least the legacy count, since the legacy counter can lose a download but never invent one). */
export async function readStats(storeName, { days = 35, now = Date.now() } = {}) {
  const stats = getStore(storeName);
  const downloads = await readPrefix(stats, "downloads:");
  const pub = await readPrefix(stats, "public:");
  const buyer = await readPrefix(stats, "buyer:");
  const byDay = {};
  for (const [rest, n] of Object.entries(await readPrefix(stats, "day:"))) {
    const m = `day:${rest}`.match(DAY_KEY);
    if (m) (byDay[m[1]] ||= { public: 0, buyer: 0 })[m[2]] = n;   // people appears only on days it was counted
  }
  const out = { downloads, public: pub, buyer, byDay };
  try {
    try { await compactClosedDays(stats, storeName, { now }); } catch (err) { console.error(`${storeName}: download compaction failed:`, err?.name, err?.message); }
    const byDayV2 = {}, dualWrite = {};
    const today = new Date(now).toISOString().slice(0, 10);
    for (let n = 0; n < days; n++) {
      const day = dayBefore(n, now);
      let t = null;
      const sum = await stats.get(`dlsum/${safePart(storeName)}/${day}`);
      if (sum) { try { t = JSON.parse(sum); } catch { t = null; } }
      const compacted = validSummary(t, day);   // a damaged summary is counted again from the keys
      if (!compacted) t = await tallyDay(stats, storeName, day);
      if (t.public || t.buyer || t.people) byDayV2[day] = { public: t.public, buyer: t.buyer, people: t.people, files: t.files, ...(compacted ? { compacted: true } : {}) };
      if (day >= EVENT_KEYS_SINCE && day < today && byDay[day]) {
        const legacy = { public: byDay[day].public || 0, buyer: byDay[day].buyer || 0 };
        const ok = t.public >= legacy.public && t.buyer >= legacy.buyer;
        dualWrite[day] = { legacy, v2: { public: t.public, buyer: t.buyer }, ok };
        if (!ok) console.error(`${storeName}: ${day} legacy download count is above the per-event count`, JSON.stringify(dualWrite[day]));
      }
    }
    out.byDayV2 = byDayV2;
    out.dualWrite = dualWrite;
  } catch (err) {
    console.error(`${storeName}: per-event download read failed:`, err?.name, err?.message);
  }
  return out;
}
