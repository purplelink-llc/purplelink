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
 *   downloads:<file>       Sparkle in-app updates of that file (the ?update= door; existing key, unchanged)
 *
 * Updates never touch `public:`, `buyer:` or `day:` keys, so an existing user updating never shows up as a new
 * download. Every count is a request that was handed the file, not a confirmed install.
 *
 * A counter must never block a download: every write is caught and logged (function name and error only).
 */
import { getStore } from "@netlify/blobs";

const CRAWLER_UA = /bot|crawl|spider|slurp|preview|monitor/i;
const DAY_KEY = /^day:(\d{4}-\d{2}-\d{2}):(public|buyer)$/;

async function bump(stats, key) {
  const n = parseInt((await stats.get(key)) || "0", 10) || 0;
  await stats.set(key, String(n + 1));
}

/** Counts one served trial ("public") or purchase ("buyer") download. HEAD requests and crawlers are skipped. */
export async function countServed(storeName, request, kind, fileName, label = storeName) {
  try {
    if (request.method !== "GET" || CRAWLER_UA.test(request.headers.get("user-agent") || "")) return;
    const stats = getStore(storeName);
    const day = new Date().toISOString().slice(0, 10);
    await bump(stats, `${kind}:${fileName}`);
    await bump(stats, `day:${day}:${kind}`);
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

/** The ?stats=1 body: { downloads (updates by file), public, buyer, byDay: { date: { public, buyer } } }. */
export async function readStats(storeName) {
  const stats = getStore(storeName);
  const downloads = await readPrefix(stats, "downloads:");
  const pub = await readPrefix(stats, "public:");
  const buyer = await readPrefix(stats, "buyer:");
  const byDay = {};
  for (const [rest, n] of Object.entries(await readPrefix(stats, "day:"))) {
    const m = `day:${rest}`.match(DAY_KEY);
    if (m) (byDay[m[1]] ||= { public: 0, buyer: 0 })[m[2]] = n;
  }
  return { downloads, public: pub, buyer, byDay };
}
