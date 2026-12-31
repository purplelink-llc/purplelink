/**
 * Netlify scheduled function: strips the persistent ids from raw records once they are 180 days old, once a day.
 * The privacy page states this period, so it must keep running: a failure is logged, and each run also covers the
 * CATCH_UP_DAYS before the cutoff, so a missed night is made up.
 *
 * What is stripped (the field is removed, the rest of the record stays, aggregates are kept):
 *   analytics  ev/<day>/*              cid (the pl_vid cookie id)
 *   analytics  ev2/<app>/<day>/*       tid (the trial id)
 *   <app>-stats dl/<store>/<day>/...   the cookie id in the download record's value
 * The daily address hash (vid) is not an id that follows anyone across days, so it is not touched here.
 * A run logs its counts: "id-retention: stripped N records (cutoff DAY)".
 */
import { getStore } from "@netlify/blobs";
import { APP_SLUGS_ALL } from "../lib/app-events.mjs";

export const RETENTION_DAYS = 180;
export const CATCH_UP_DAYS = 10;
export const STATS_STORES = ["moderntex", "modernpaper", "tapefolio", "keyfeel", "legroom", "outbound-veil", "lenscrib", "lenses", "nee", "panely", "summonly", "porchlight", "batterymeter", "barroom", "rubblefront"].map((a) => `${a}-stats`);

const dayAt = (now, back) => new Date(now - back * 86400000).toISOString().slice(0, 10);

async function stripPrefix(store, prefix, fields, errs) {
  let n = 0;
  let blobs = [];
  try { blobs = ((await store.list({ prefix })) || {}).blobs || []; } catch { errs.n++; return 0; }
  for (const b of blobs) {
    try {
      const raw = await store.get(b.key);
      let rec = raw;
      if (typeof raw === "string") { try { rec = JSON.parse(raw); } catch { continue; } }
      if (!rec || typeof rec !== "object" || !fields.some((f) => f in rec)) continue;
      const next = { ...rec };
      for (const f of fields) delete next[f];
      if (typeof raw === "string") await store.set(b.key, Object.keys(next).length ? JSON.stringify(next) : "1");
      else await store.setJSON(b.key, next);
      n++;
    } catch { errs.n++; }
  }
  return n;
}

export async function stripOldIds(now = Date.now()) {
  const errs = { n: 0 };
  let stripped = 0;
  const analytics = getStore("analytics");
  for (let back = RETENTION_DAYS; back <= RETENTION_DAYS + CATCH_UP_DAYS; back++) {
    const day = dayAt(now, back);
    stripped += await stripPrefix(analytics, `ev/${day}/`, ["cid"], errs);
    for (const app of APP_SLUGS_ALL) stripped += await stripPrefix(analytics, `ev2/${app}/${day}/`, ["tid"], errs);
    for (const name of STATS_STORES) stripped += await stripPrefix(getStore(name), `dl/${name}/${day}/`, ["c"], errs);
  }
  return { stripped, errors: errs.n, cutoff: dayAt(now, RETENTION_DAYS) };
}

export default async function handler() {
  try {
    const r = await stripOldIds();
    console.log(`id-retention: stripped ${r.stripped} records (cutoff ${r.cutoff})${r.errors ? `, ${r.errors} could not be read or written` : ""}`);
    if (r.errors) console.error(`id-retention: ${r.errors} errors`);
  } catch (err) {
    console.error("id-retention failed:", String(err).slice(0, 200));
  }
  return new Response(null, { status: 204 });
}

export const config = { schedule: "40 4 * * *" };
