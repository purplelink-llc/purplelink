/**
 * Netlify Function — analytics reader/aggregator (purplelink), owner-only.
 *
 * GET /.netlify/functions/stats?token=SECRET&days=30
 *
 * Aggregates the per-event records track.mjs wrote into a JSON summary:
 * pageviews + rough uniques per day, top paths (articles + tool pages), top
 * referrers, UTM sources, per-host split, and — the reason this exists —
 * `tool_use` runs grouped by tool page, so you can finally see which LaTeX
 * tools have actually been used and how often.
 *
 * Other sites send their beacons to the same collector (track.mjs stores the host each event came from). Hosts in
 * EXTERNAL_HOSTS are kept OUT of the default aggregation, so Purplelink's own totals, paths, referrers and days never
 * include them, and are read on their own with ?host=<host>, which returns only that host's records in the same shape
 * plus per-day counts of the event types in HOST_EVENT_FIELDS and the breakdowns byCountry, device, scrollDepth and
 * engagedTime (never in the default response). Without the filter the response says how many records
 * it left out, in `excludedHosts`. Events from the YouTube link scanner (see youtubeScannerVids) and the LinkedIn link
 * checker (see linkedinCheckerVids) are left out of every count and tallied by event type in `excludedScanner`.
 * Visitors that look automated only as a crowd (see likelyAutomatedVids) stay in every total and are also counted apart, per
 * day, in `likelyAutomated` (visitors) and `likelyAutomatedPageviews`, so a reader can take them out of `uniques` and `pageviews`.
 *
 * GET ...stats?section=signals&weeks=8 returns only the count-only answers signal.mjs stores (why-not and
 * trial-download poll), per ISO week, newest first. No analytics records are read for it.
 *
 * GET ...stats?section=tools&weeks=8 returns, per ISO week (newest first) and per free tool, the counts tool-counts stores
 * (runs, ok, error, limit, userInput, server, offerViews, offerClicks, railClicks; see lib/tool-counts.mjs), plus what visitors whose first touch was that
 * tool's offer link went on to do (page views, daily visitors, trial downloads, buy clicks, read from the event records).
 *
 * GET ...stats?section=behaviour&days=7 returns, per purplelink.llc page (most viewed first), the behaviour counts
 * lib/behaviour.mjs stores: clicks by element with a 3 x 3 position grid, a page click grid and a sampled cursor grid
 * (GRID_COLS x GRID_ROWS), scroll depth, rage and dead clicks, dwell on the price, buy button and trial link, time to
 * the first buy or trial click, and how often a mouse rested on them without a click. Since 2026-12-22 also every buy and
 * trial link on its own, the order of steps on the page, and input and screen class.
 * &day=YYYY-MM-DD returns that one UTC day instead. No event records are read for it.
 *
 * GET ...stats?section=journeys&days=7[&through=YYYY-MM-DD] returns where browsers with a visitor cookie went, in order
 * (lib/journeys.mjs): entries, page-to-page moves, turn-backs, and which entries led to a product page, trial, checkout
 * or purchase. Totals only: no visitor code leaves the server, and a move made once is counted but not listed.
 *
 * Gated by STATS_TOKEN (set it on the Netlify site). Scale note: this
 * lists+reads one blob per event, fine at early-stage volume; if daily events
 * reach the thousands, switch to pre-aggregated counters.
 */

import { getStore } from "@netlify/blobs";
import { createHash } from "node:crypto";
import { ownerToken, safeEqual } from "../lib/auth.mjs";
import { readSignals, recentWeeks, isoWeek } from "../lib/signals.mjs";
import { TOOL_SLUGS, COUNT_FIELDS, emptyCounts, readToolCounts } from "../lib/tool-counts.mjs";
import { APP_SLUGS_ALL, readEventsV2, LATE_ARRIVAL_DAYS } from "../lib/app-events.mjs";
import { STORE as BX_STORE, readBehaviour, reportPages, GRID_COLS, GRID_ROWS, TTFC_BUCKETS } from "../lib/behaviour.mjs";
import { journeyReport } from "../lib/journeys.mjs";

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}
function bump(obj, key, n = 1) { if (key) obj[key] = (obj[key] || 0) + n; }
// Games review (2026-12-21): which game a page belongs to (/games/chess/analysis/ counts as chess), and which site
// section a house-promo event came from (/games/, /guides/, / for the home page).
const GAME_PATH_RE = /^\/games\/([a-z0-9-]+)\//;
const sectionOf = (path) => { const m = /^\/([a-z0-9-]+)\//.exec(String(path || "")); return m ? `/${m[1]}/` : "/"; };

// LinkedIn arrives under several names: any linkedin.com host, lnkd.in, the Android app referrer
// (android-app://com.linkedin.android, or com.linkedin.android as a bare host) and utm_source=linkedin in any
// case. They are one channel, "linkedin". Only the host is read, so a label that merely contains "linkedin"
// in a path or query does not match. This mirrors isLinkedin() in site/analytics.js; it is applied here when
// records are read, so history stored under the separate labels is counted too and no stored record changes.
export function isLinkedin(v) {
  const h = String(v || "").toLowerCase().replace(/^[a-z][a-z0-9+.\-]*:\/\//, "").split(/[/?#]/)[0].replace(/:\d+$/, "");
  return h === "linkedin" || h === "lnkd.in" || /(^|\.)linkedin\.com$/.test(h) || /^com\.linkedin\.android(\.[a-z]+)?$/.test(h);
}
// The social poster's other channels (scripts/social, docs/social-poster.md), each one label however it arrives: the
// utm_source its short links carry (/bs/ bluesky, /th/ threads, /x/ x, /md/ mastodon, /dev/ devto) or the referring
// host. Host match only, the same way as isLinkedin. Folded here at read time, so site/analytics.js is unchanged
// and records stored under a host label are counted too. Mastodon servers vary: the common ones are listed and every
// poster link carries utm_source=mastodon anyway.
const SOCIAL = [
  ["bluesky", /^(bluesky|bsky|bsky\.app|bsky\.social|go\.bsky\.app)$/],
  ["threads", /^(threads|(www\.|l\.)?threads\.(net|com))$/],
  ["x", /^(x|twitter|t\.co|(www\.|mobile\.)?(x|twitter)\.com)$/],
  ["mastodon", /^(mastodon|mastodon\.(social|online|world)|mas\.to|mstdn\.social|fosstodon\.org|hachyderm\.io|infosec\.exchange|sigmoid\.social|scholar\.social)$/],
  ["devto", /^(devto|(www\.)?dev\.to)$/],
];
export function socialChannel(v) {
  const h = String(v || "").toLowerCase().replace(/^[a-z][a-z0-9+.\-]*:\/\//, "").split(/[/?#]/)[0].replace(/:\d+$/, "");
  for (const [name, re] of SOCIAL) if (re.test(h)) return name;
  return "";
}
export const foldChannel = (v) => (isLinkedin(v) ? "linkedin" : socialChannel(v) || v);

// The free tool pages tag their offer link utm_source=tool-<slug>. That is channel "tool" with the slug as detail, written
// "tool:<slug>". Only a campaign source or a first-touch label is folded, never a referrer host, so a referring site with
// "tool" in its name keeps its own label (a host has a dot; the pattern has none). This mirrors toolChannel() in
// site/analytics.js, which writes "tool:<slug>" for new visits; this fold also catches a cached older script's "tool-<slug>".
export function toolChannel(v) {
  const m = /^tool-([a-z0-9][a-z0-9-]{0,39})$/i.exec(String(v || ""));
  return m ? `tool:${m[1].toLowerCase()}` : "";
}
// Free-app download clicks (event "download", meta "<app>" or "<group>:<file>") are counted per app, apart from trials.
export const freeApp = (m) => String(m || "download").split(":")[0].slice(0, 40) || "download";
export const foldSource = (v) => toolChannel(v) || foldChannel(v);

// Sites other than purplelink.llc that beacon to this collector. Their records are never mixed into the default numbers.
// cambiumgoods.com (the wood-dial watch concept site) joined 2026-12-19 with its own analytics.js, h="cambiumgoods.com".
export const EXTERNAL_HOSTS = ["rubblefront.com", "cambiumgoods.com"];
// Event types counted per day in a ?host= response (the host's own funnel), keyed to the byDay / totals field they feed.
export const HOST_EVENT_FIELDS = {
  steam_click: "steamClicks",
  outbound_click: "outboundClicks",
  download: "downloads",
  newsletter_submit: "newsletterSubmits",
  waitlist_submit: "waitlistSubmits",   // cambiumgoods.com: the waitlist accepted an address (meta "top" or "bottom")
};
// Values the rubblefront beacon sends as meta. Anything else is ignored by the ?host= breakdowns.
export const DEVICE_CLASSES = ["mobile", "tablet", "desktop"];
export const SCROLL_BUCKETS = ["0", "25", "50", "75", "100"];
export const ENGAGED_BUCKETS = ["0-10s", "10-30s", "30-60s", "1-3m", "3m-plus"];
const zeroed = (keys) => Object.fromEntries(keys.map((k) => [k, 0]));

// Journeys (analytics backlog AB-20261020-3): of the visitors whose first page of the day was a guide, a tool or
// anything else, how many viewed a product page later that day, and which one. Built from the daily-salted visitor
// hash already on every record, so a journey never spans two days and nothing new is stored.
export const PRODUCT_PAGES = ["moderntex", "outbound-veil", "legroom", "keyfeel", "tapefolio", "lenscrib", "lenses", "nee", "modernpaper", "panely", "summonly", "suite", "vitae", "batterymeter"];
const PRODUCT_RE = new RegExp(`^/(${PRODUCT_PAGES.join("|")})/`);
export const entryKind = (path) => (/^\/guides\//.test(path) ? "guide" : /^\/tools\//.test(path) ? "tool" : PRODUCT_RE.test(path) ? "product" : "other");
export const productOf = (path) => { const m = PRODUCT_RE.exec(path || ""); return m ? m[1] : ""; };
// The ten paid Mac-app pages where the Buddy chat holdout is read (docs/designs/buddy-chat.md, "Conversion pass",
// section 3): the page itself, localized or not, and not its success or buy subpages.
const CHAT_APP_PAGE_RE = /^\/(?:(?:de|fr|ja|pt-br|zh-cn)\/)?(?:moderntex|outbound-veil|legroom|keyfeel|tapefolio|panely|summonly|lenscrib|lenses|nee|modernpaper|suite)\/?$/;
export const isChatAppPage = (path) => CHAT_APP_PAGE_RE.test(path || "");
// Pages the Scholar Belt Chrome extension opens by itself on install and uninstall (mostly Windows Chrome). They stay
// in pageviews; extensionPageviews lets a reader take them back out of site traffic, per day.
const EXTENSION_PAGE_RE = /^\/scholar-utility-belt\/(?:start|uninstalled)\/?$/;
export const isExtensionPage = (path) => EXTENSION_PAGE_RE.test(path || "");
// In-app Buy presses in ModernTex (2026-12-08), read from the landing they open; the app itself sends nothing. The
// expired-trial screen opens /moderntex/buy/?utm_source=moderntex-app&..., which analytics.js records as utm
// "moderntex-app"; the trial bar, the day 5-6 note and Settings open /moderntex/?from=trial&d=N, recorded as utm
// "from:trial". Unlike the first-touch channel (funnelByChannel["from:trial"]), this counts a trial user who first came
// from Google too. Returns "expired", "bar" or "" (not an app landing; self-test metas "__" are not one either).
// The two anonymous counts a trial copy of ModernTex sends itself (track.mjs appRecord, from the first beta after 3.5.0): per day,
// apart from every site series (no pageview, unique, event or host count), keyed to the byDay / totals field they feed.
// Version 0.0.0 is reserved for the end-to-end check after a deploy (a real post to /track): stored, never counted.
export const APP_EVENT_FIELDS = { app_first_launch: "appFirstLaunches", app_trial_screen: "appTrialScreen" };
// Every app count, per app and event ("<app>:<event>", e.g. "modernpaper:app_first_launch"), in the appEvents count map
// and per UTC day in appEventsByDay. appFirstLaunches and appTrialScreen above stay ModernTex-only, as they were.
export const APP_COUNT_EVENTS = ["app_first_launch", "app_trial_end", "app_trial_screen", "app_locked", "app_buy_click", "app_active_day"];
export const APP_COUNT_META_RE = /^([a-z-]{1,24}):[A-Za-z0-9.-]{1,24}$/;
export const APP_SELFTEST_META = "moderntex:0.0.0";
export const APP_LANDING_RE = /^\/moderntex\/(?:buy\/)?$/;
export function appTrialSource(rec) {
  if (!rec || !APP_LANDING_RE.test(rec.path || "") || String(rec.meta || "").startsWith("__")) return "";
  return rec.utm === "moderntex-app" ? "expired" : rec.utm === "from:trial" ? "bar" : "";
}
/** visits: Map of vid -> [{ ts, path }] for one day. Returns { guide|tool|product|other: { visitors, reachedProduct, byProduct } }. */
export function journeysOf(visits) {
  const out = {};
  for (const views of visits.values()) {
    views.sort((a, b) => a.ts - b.ts);
    const kind = entryKind(views[0].path);
    const o = out[kind] || (out[kind] = { visitors: 0, reachedProduct: 0, byProduct: {} });
    o.visitors++;
    if (kind === "product") continue;
    const reached = new Set(views.slice(1).map((v) => productOf(v.path)).filter(Boolean));
    if (reached.size) o.reachedProduct++;
    for (const pr of reached) o.byProduct[pr] = (o.byProduct[pr] || 0) + 1;
  }
  return out;
}
/** A record's host, lower-cased without a leading "www.", so "RubbleFront.com" and "www.rubblefront.com" match. */
export function normalizeHost(h) {
  return String(h || "").trim().toLowerCase().replace(/^www\./, "");
}

/* Run fn over items with at most `limit` in flight, preserving input order.
   Bounded rather than a bare Promise.all: a month of events is unbounded in
   principle, and firing every read at once risks throttling or exhausting
   sockets, which would trade a slow response for a flaky one. */
async function mapLimit(items, limit, fn) {
  const out = new Array(items.length);
  let next = 0;
  const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
    for (let i = next++; i < items.length; i = next++) out[i] = await fn(items[i]);
  });
  await Promise.all(workers);
  return out;
}
function topN(obj, n = 25) {
  return Object.entries(obj).sort((a, b) => b[1] - a[1]).slice(0, n)
    .map(([k, v]) => ({ key: k, count: v }));
}
// Turn a tool API path or page path into a readable tool name.
function toolName(rec) {
  const p = rec.path || "";
  const m = p.match(/\/tools\/([a-z0-9-]+)/i);
  if (m) return m[1];
  if (rec.meta) return rec.meta.replace(/^\//, "").split("?")[0];
  return p || "(unknown)";
}

const TOOL_SET = new Set(TOOL_SLUGS);

/**
 * The ?section=tools answer. Counts come from the tool-counts store (the day-and-tool records track.mjs writes). The
 * attribution columns come from the event records: pageviews whose first-touch label folds to tool:<slug>, the distinct
 * daily visitors among them (a visitor id is a per-day hash, so a person on two days counts twice), and the trial
 * downloads and buy clicks that carry the same label. Orders are not here: the Stripe order's first-touch metadata is
 * read by the dashboard's ledger, not by this function.
 */
async function toolsSection(weeks) {
  const now = Date.now();
  const days = Array.from({ length: weeks * 7 }, (_, i) => new Date(now - i * 86400000).toISOString().slice(0, 10));
  const weekOf = (day) => isoWeek(new Date(`${day}T12:00:00Z`));
  // The weeks the last weeks*7 days touch, newest first; the oldest may be only partly covered.
  const weekLabels = [...new Set(days.map(weekOf))];

  const out = {};   // week -> slug -> counts + attributed
  const row = (week, slug) => {
    const w = out[week] || (out[week] = {});
    return w[slug] || (w[slug] = { ...emptyCounts(), attributed: { pageviews: 0, dayVisitors: 0, trialDownloads: 0, checkoutClicks: 0 } });
  };

  // Days and records that could not be read are reported (readErrors), so a failed read is not shown as zero use.
  const errs = { days: 0, records: 0 };
  const counts = await readToolCounts(getStore("tool-counts"), days, errs);
  for (const [day, bySlug] of Object.entries(counts)) {
    const week = weekOf(day);
    for (const [slug, c] of Object.entries(bySlug)) {
      const r = row(week, slug);
      for (const f of COUNT_FIELDS) r[f] += c[f];
    }
  }

  const events = getStore("analytics");
  await mapLimit(days, 6, async (day) => {
    const week = weekOf(day);
    let blobs = [];
    try { blobs = ((await events.list({ prefix: `ev/${day}/` })) || {}).blobs || []; } catch (_) { errs.days += 1; return; }
    const seen = {};
    const recs = await mapLimit(blobs, 64, async (b) => {
      try { return await events.get(b.key, { type: "json" }); } catch (_) { errs.records += 1; return null; }
    });
    for (const rec of recs) {
      if (!rec || !rec.ft || String(rec.meta || "").startsWith("__")) continue;
      if (EXTERNAL_HOSTS.includes(normalizeHost(rec.host))) continue;
      const ch = foldSource(rec.ft);
      if (!ch.startsWith("tool:")) continue;
      const slug = ch.slice(5);
      const key = TOOL_SET.has(slug) ? slug : "(other)";
      const a = row(week, key).attributed;
      if (rec.type === "pageview") {
        a.pageviews++;
        const set = seen[key] || (seen[key] = new Set());
        if (rec.vid && !set.has(rec.vid)) { set.add(rec.vid); a.dayVisitors++; }
      } else if (/_?trial_download$/.test(rec.type)) a.trialDownloads++;
      else if (rec.type === "checkout_click") a.checkoutClicks++;
    }
  });

  // One failure total plus its split. Before 2026-12-11 every failed run was a bare "error" (kept here as `unclassified`);
  // `error` stays the total of all failures, so a reader of the old field sees the same kind of number, and `userInput`
  // (the document itself failed) and `server` (5xx or network) say why.
  for (const w of Object.values(out)) {
    for (const r of Object.values(w)) {
      r.unclassified = r.error;
      r.error = r.unclassified + r.userInput + r.server;
    }
  }

  if (errs.days || errs.records) console.error(`stats: tools section could not read ${errs.days} day(s) and ${errs.records} record(s)`);
  return {
    generatedAt: new Date().toISOString(),
    ...(errs.days || errs.records ? { readErrors: errs } : {}),
    weeks: weekLabels,
    tools: Object.fromEntries(weekLabels.filter((w) => out[w]).map((w) => [w, Object.fromEntries(Object.entries(out[w]).sort())])),
    notes: [
      "runs counts tool_use beacons; ok, limit, userInput and server count how a backend run ended and are only sent by tools that call the compile and convert API, so they can sum to less than runs. limit is a size, time or daily limit (408, 413, 429, 504, timeout); userInput is the document itself failing (400, 415, 422: a compile error, a file that is not LaTeX); server is everything else that failed (5xx, a refused route, a network failure). error is the total of all failures: unclassified (the bare \"error\" counts from before 2026-12-11, and the browser-only tools) plus userInput plus server.",
      "The oldest week listed may be only partly covered. offerViews counts a page view once when half the offer card was on screen; offerClicks counts clicks on its link. railClicks counts clicks on the app link in the tool rail (from 2026-12-09).",
      "attributed.* reads visitors whose first touch was utm_source=tool-<slug>. Orders are not included: read them from the Stripe checkout metadata (attr_first) in the dashboard ledger.",
    ],
  };
}

// Totals and the per-day row start from these shapes, in this key order (the response keeps it).
function newTotals(hostFilter) {
  const t = { pageviews: 0, toolRuns: 0, checkoutClicks: 0, trialDownloads: 0, ovTrialDownloads: 0, lgTrialDownloads: 0, kfTrialDownloads: 0, tfTrialDownloads: 0, lcbTrialDownloads: 0, neeTrialDownloads: 0, lensesTrialDownloads: 0, mpTrialDownloads: 0, pnTrialDownloads: 0, smTrialDownloads: 0, guideTrialClicks: 0, guidePageClicks: 0, sendToMac: 0, trialNotMac: 0, trialSuspect: 0, extensionPageviews: 0, appTrialBuy: 0, appTrialBuyExpired: 0, appTrialCheckouts: 0, appFirstLaunches: 0, appTrialScreen: 0, events: 0 };
  if (hostFilter) for (const f of Object.values(HOST_EVENT_FIELDS)) t[f] = 0;
  else { t.likelyAutomated = 0; t.likelyAutomatedPageviews = 0; }
  return t;
}
function newDayRow(hostFilter) {
  const r = { pageviews: 0, uniques: 0, toolRuns: 0, checkoutClicks: 0, trialDownloads: 0, ovTrialDownloads: 0, lgTrialDownloads: 0, kfTrialDownloads: 0, tfTrialDownloads: 0, lcbTrialDownloads: 0, neeTrialDownloads: 0, lensesTrialDownloads: 0, mpTrialDownloads: 0, pnTrialDownloads: 0, smTrialDownloads: 0, guideTrialClicks: 0, guidePageClicks: 0, sendToMac: 0, trialNotMac: 0, trialSuspect: 0, extensionPageviews: 0, appTrialBuy: 0, appTrialBuyExpired: 0, appTrialCheckouts: 0, appFirstLaunches: 0, appTrialScreen: 0, appPageviews: 0, appConversions: 0 };
  if (hostFilter) for (const f of Object.values(HOST_EVENT_FIELDS)) r[f] = 0;
  else { r.likelyAutomated = 0; r.likelyAutomatedPageviews = 0; }
  return r;
}
// Plain count maps a day contributes to; merged by adding, in the order their keys first appeared.
const COUNT_MAPS = ["byPath", "byReferrer", "byUtm", "byHost", "toolRuns", "checkoutByProduct", "checkoutByPath", "otherEvents",
  "otherEventDetail", "guideTrialByPlacement", "guidePageByPlacement", "guideCardClicksByPath", "guidePageviewsByPath", "excludedHosts",
  "excludedScanner", "likelyAutomatedByCountry", "appEvents"];

// The YouTube link scanner (found 2026-12-09 in the 2026-11-11 to 12-08 events): on the day a video goes up, about four
// "visitors" from one country follow each link in its description within ten minutes. Each loads one page, and on a
// product page clicks the "-not-mac" pointer at about 6 s and the trial at about 9 s. Their browser user agent passes
// BOT_RE, so track.mjs keeps them. A visitor is a scanner visit when: its first touch is YouTube; its OS is not a Mac or
// iPhone; it viewed one page; its events span at most SCANNER_MAX_SPAN_MS; and another such visitor arrived from the
// same video (utm_content without "-short") within SCANNER_WINDOW_MS. One reader, a Mac reader, or a reader who moves
// on to a second page is never dropped. Stored events are not changed; dayPartial leaves these visitors out.
export const SCANNER_WINDOW_MS = 10 * 60 * 1000;
export const SCANNER_MAX_SPAN_MS = 30 * 1000;
const SCANNER_SPARED_OS = ["mac", "ios"];
export function youtubeScannerVids(records) {
  const byVid = new Map();
  for (const rec of records) {
    if (!rec || !rec.vid) continue;
    const v = byVid.get(rec.vid) || byVid.set(rec.vid, { ft: "", fc: "", path: "", paths: new Set(), pageviews: 0, os: new Set(), first: Infinity, last: -Infinity }).get(rec.vid);
    const ts = Number(rec.ts) || 0;
    v.first = Math.min(v.first, ts); v.last = Math.max(v.last, ts);
    if (rec.os) v.os.add(rec.os);
    if (rec.type === "pageview") {
      v.pageviews++; v.paths.add(String(rec.path));
      if (!v.ft && rec.ft) { v.ft = String(rec.ft); v.fc = String(rec.fc || ""); v.path = String(rec.path); }
    }
  }
  const groups = new Map();
  for (const [vid, v] of byVid) {
    if (!/youtube/i.test(v.ft) || v.pageviews !== 1 || v.paths.size !== 1) continue;
    if (SCANNER_SPARED_OS.some((o) => v.os.has(o)) || v.last - v.first > SCANNER_MAX_SPAN_MS) continue;
    const key = v.fc ? v.fc.replace(/-short$/, "") : `${v.ft}|${v.path}`;
    (groups.get(key) || groups.set(key, []).get(key)).push([vid, v.first]);
  }
  const out = new Set();
  for (const list of groups.values()) {
    for (const [vid, t] of list) if (list.some(([o, u]) => o !== vid && Math.abs(u - t) <= SCANNER_WINDOW_MS)) out.add(vid);
  }
  return out;
}

// The LinkedIn link checker (found 2026-12-21 in the 2026-11-24 to 12-21 events): 21 of 27 tagged company-page posts got
// one visitor within ten minutes of going up (median 24 s), always on Windows, who never clicked anything; many then
// loaded up to three more pages in the same second. The YouTube rule misses it (one visitor, several pages). Posting
// times are not known here, so the rule uses the date in the link tag (utm_content holds "linkedin" and a YYMMDD). A
// visitor is the checker when: it arrived on a tag dated this UTC day or the day before; it was the first visitor on that
// tag this day, on any system; every page view it made is from Windows; and it sent only the events in
// LINKEDIN_CHECKER_EVENTS. Visitor ids are a daily hash of the IP address, so an id with a second system is kept.
// Someone who clicks, downloads or buys is never dropped. The known cost: if the checker skips a post, a Windows reader
// who comes first and clicks nothing is dropped. Pass the whole UTC day, never part of it, or "first" is wrong.
const LINKEDIN_CHECKER_EVENTS = ["pageview", "promo_view"];
export function linkedinTagDay(fc) {
  const parts = String(fc || "").toLowerCase().split("-");
  const d = parts.includes("linkedin") && parts.find((x) => /^\d{6}$/.test(x));
  return d ? `20${d.slice(0, 2)}-${d.slice(2, 4)}-${d.slice(4)}` : "";
}
export function linkedinCheckerVids(day, records) {
  const dayBefore = new Date(Date.parse(`${day}T00:00:00Z`) - 86400000).toISOString().slice(0, 10);
  const firstByTag = new Map();
  const person = new Set();
  for (const rec of records) {
    if (!rec || !rec.vid || rec.synthetic) continue;
    if (!LINKEDIN_CHECKER_EVENTS.includes(rec.type) || (rec.type === "pageview" && rec.os !== "windows")) person.add(rec.vid);
    if (rec.type !== "pageview" || !isLinkedin(rec.ft)) continue;
    const tagDay = linkedinTagDay(rec.fc);
    if (tagDay !== day && tagDay !== dayBefore) continue;
    const ts = Number(rec.ts) || 0;
    const seen = firstByTag.get(rec.fc);
    if (!seen || ts < seen.ts) firstByTag.set(rec.fc, { vid: rec.vid, ts });
  }
  return new Set([...firstByTag.values()].map((v) => v.vid).filter((vid) => !person.has(vid)));
}
const FUNNEL_MAPS = ["pageviewsByPath", "sendToMac", "trial", "trialSuspect", "freeDownload", "checkout", "os"];

/**
 * One day's contribution to the stats: its byDay row (uniques included), its journeys, and what it adds to every total,
 * count map, funnel and ?host= breakdown. The loop is the one that used to run inline in the handler, with the day's
 * own state in `p` instead of the shared `s`. A plain JSON object, so a finished day can be cached (see readDay).
 */
/** The US Eastern calendar date (YYYY-MM-DD) of an event time in ms, daylight saving included. */
const ET_FORMAT = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
export function etDate(ts) {
  return ET_FORMAT.format(new Date(ts));
}

// Automated visits that pass BOT_RE (found 2026-12-24): from 2026-12-22 visitors from Singapore went from about 3 a day to
// 89 to 133 and from China from about 6 to 60 to 77, nearly all one page, no referrer, no link tag and no action. One such visit
// proves nothing, so a country's quiet visitors are labelled only on a day when there are at least AUTOMATED_MIN of them
// and they are at least AUTOMATED_SHARE of that country's visitors. No country is named here. On 2026-12-15 to 12-21 the rule
// labels nobody. It is a likelihood, not proof: a real reader who typed the address in and only read can be in the
// crowd. They stay in every total; the label is worked out here on each read and no stored event changes. The
// extension's own pages are left out, so a reader can subtract extensionPageviews too without removing a view twice.
export const AUTOMATED_MIN = 15;
export const AUTOMATED_SHARE = 0.6;
const AUTOMATED_EVENTS = ["pageview", "chat_shown", "promo_view"];   // what a page sends by itself
/** Map of visitor id -> country for one UTC day's likely automated visitors. */
export function likelyAutomatedVids(records, skip = new Set()) {
  const byVid = new Map();
  for (const rec of records) {
    if (!rec || !rec.vid || rec.synthetic || skip.has(rec.vid) || rec.host === "app" || EXTERNAL_HOSTS.includes(normalizeHost(rec.host))) continue;
    const v = byVid.get(rec.vid) || byVid.set(rec.vid, { cc: "", views: 0, quiet: true }).get(rec.vid);
    if (!v.cc && /^[A-Z]{2}$/.test(rec.cc || "")) v.cc = rec.cc;
    if (rec.type === "pageview") v.views++;
    if (!AUTOMATED_EVENTS.includes(rec.type) || rec.refHost || rec.utm || rec.fc || (rec.ft && rec.ft !== "direct") || isExtensionPage(rec.path)) v.quiet = false;
  }
  const byCountry = new Map();
  for (const [vid, v] of byVid) {
    if (!v.cc) continue;
    const c = byCountry.get(v.cc) || byCountry.set(v.cc, { all: 0, quiet: [] }).get(v.cc);
    c.all++;
    if (v.quiet && v.views === 1) c.quiet.push(vid);
  }
  const out = new Map();
  for (const [cc, c] of byCountry) {
    if (c.quiet.length >= AUTOMATED_MIN && c.quiet.length >= AUTOMATED_SHARE * c.all) for (const vid of c.quiet) out.set(vid, cc);
  }
  return out;
}

export function dayPartial(day, records, hostFilter, opts = {}) {
  const p = {
    day, row: newDayRow(hostFilter), totals: newTotals(hostFilter), journeys: null,
    ...Object.fromEntries(COUNT_MAPS.map((m) => [m, {}])),
    funnelByChannel: {}, funnelByContent: {},
    geo: { countries: {}, unknown: 0 },
    device: zeroed(DEVICE_CLASSES), scrollDepth: zeroed(SCROLL_BUCKETS), engagedTime: zeroed(ENGAGED_BUCKETS),
  };
  const uniques = new Set();
  const visits = new Map();
  const gameVisitors = new Set();
  const scanner = youtubeScannerVids(records);
  // Found once from the whole day and handed to the ET pieces below: in a piece, "first visitor" could be a reader.
  const checker = opts.checker || linkedinCheckerVids(day, records);
  // Also from the whole day: an ET piece holds only part of a crowd.
  const automated = opts.automated || (hostFilter ? new Map() : likelyAutomatedVids(records, new Set([...scanner, ...checker])));
  for (const rec of records) {
    if (!rec || rec.synthetic) continue;   // the end-to-end probe's own records (functions/track.mjs) are never counted
    if (rec.vid && (scanner.has(rec.vid) || checker.has(rec.vid))) { bump(p.excludedScanner, rec.type); continue; }
    if (APP_COUNT_EVENTS.includes(rec.type)) {
      const meta = String(rec.meta || "");
      const am = APP_COUNT_META_RE.exec(meta);
      if (!hostFilter && rec.host === "app" && am && !/:0\.0\.0$/.test(meta)) {
        bump(p.appEvents, `${am[1]}:${rec.type}`);
        const appField = APP_EVENT_FIELDS[rec.type];
        if (appField && am[1] === "moderntex") { p.totals[appField]++; p.row[appField]++; }
      }
      continue;
    }
    const recHost = normalizeHost(rec.host);
    if (hostFilter) {
      if (recHost !== hostFilter) continue;
    } else if (EXTERNAL_HOSTS.includes(recHost)) {
      bump(p.excludedHosts, recHost);
      continue;
    }
    if (hostFilter && !String(rec.meta || "").startsWith("__")) {
      const meta = String(rec.meta || "");
      if (rec.type === "pageview") {
        const cc = /^[A-Z]{2}$/.test(rec.cc || "") ? rec.cc : "";
        if (cc) bump(p.geo.countries, cc); else p.geo.unknown++;
        if (DEVICE_CLASSES.includes(meta)) p.device[meta]++;
      } else if (rec.type === "scroll_depth" && SCROLL_BUCKETS.includes(meta)) p.scrollDepth[meta]++;
      else if (rec.type === "engaged_time" && ENGAGED_BUCKETS.includes(meta)) p.engagedTime[meta]++;
    }
    p.totals.events++;
    if (rec.vid && automated.has(rec.vid)) {
      if (!uniques.has(rec.vid)) { p.totals.likelyAutomated++; p.row.likelyAutomated++; bump(p.likelyAutomatedByCountry, automated.get(rec.vid)); }
      if (rec.type === "pageview") { p.totals.likelyAutomatedPageviews++; p.row.likelyAutomatedPageviews++; }
    }
    if (rec.vid) uniques.add(rec.vid);
    if (rec.host) bump(p.byHost, rec.host);
    // Distinct visitors per game per day (games review 2026-12-21): tells many players apart from a few heavy ones.
    // Summed over a window it is visitor-days, not unique people.
    if (rec.type === "pageview" && rec.vid && !String(rec.meta || "").startsWith("__")) {
      const gm = GAME_PATH_RE.exec(rec.path || "");
      const gk = gm && `${gm[1]}|${rec.vid}`;
      if (gk && !gameVisitors.has(gk)) { gameVisitors.add(gk); bump(p.otherEventDetail, `game_visitor: ${gm[1]}`); }
    }
    // Funnel by first-touch channel (analytics.js sends ft on pageviews, send-to-Mac requests, trial downloads and buy
    // clicks only).
    // Product-page views are the denominator for a channel's trial and buy rates; the path is kept for pageviews
    // so the dashboard can restrict them to product pages.
    if (rec.ft && !String(rec.meta || "").startsWith("__")) {
      const ft = foldSource(rec.ft);
      const fc = p.funnelByChannel[ft] || (p.funnelByChannel[ft] = { pageviews: 0, pageviewsByPath: {}, sendToMac: {}, trial: {}, trialSuspect: {}, freeDownload: {}, checkout: {}, os: {} });
      // Operating-system family of the channel's pageviews (records before 2026-10-31 have none and are not counted).
      if (rec.type === "pageview") { fc.pageviews++; bump(fc.pageviewsByPath, rec.path); if (rec.os) bump(fc.os, rec.os); }
      else if (rec.type === "checkout_click") bump(fc.checkout, rec.meta || "unknown");
      else if (rec.type === "send_to_mac") bump(fc.sendToMac, rec.meta || "unknown");
      else if (/_?trial_download$/.test(rec.type)) bump(rec.suspect ? fc.trialSuspect : fc.trial, rec.meta || rec.type);
      else if (rec.type === "guide_mtx_trial") bump(fc.trial, "guide_mtx_trial");
      else if (rec.type === "download") bump(fc.freeDownload, freeApp(rec.meta));
      // The same counts by the first-touch link tag (utm_content), so one placement can be read on its own.
      if (rec.fc) {
        const fk = String(rec.fc).slice(0, 60);
        const fx = p.funnelByContent[fk] || (p.funnelByContent[fk] = { channel: ft, pageviews: 0, pageviewsByPath: {}, sendToMac: {}, trial: {}, trialSuspect: {}, freeDownload: {}, checkout: {}, os: {} });
        if (rec.type === "pageview") { fx.pageviews++; bump(fx.pageviewsByPath, rec.path); if (rec.os) bump(fx.os, rec.os); }
        else if (rec.type === "checkout_click") bump(fx.checkout, rec.meta || "unknown");
        else if (rec.type === "send_to_mac") bump(fx.sendToMac, rec.meta || "unknown");
        else if (/_?trial_download$/.test(rec.type)) bump(rec.suspect ? fx.trialSuspect : fx.trial, rec.meta || rec.type);
        else if (rec.type === "guide_mtx_trial") bump(fx.trial, "guide_mtx_trial");
        else if (rec.type === "download") bump(fx.freeDownload, freeApp(rec.meta));
      }
    }

    // "Send to my Mac" pointer clicks: a trial-button click by a visitor not on a Mac that downloaded nothing (meta
    // "<app>-not-mac"). They stay in trialDownloads and the per-app counts so the hero test's metric keeps its
    // definition; trialNotMac lets a reader take them back out, per day.
    if (/_?trial_download$/.test(rec.type) && String(rec.meta || "").endsWith("-not-mac")) {
      p.totals.trialNotMac++; p.row.trialNotMac++;
    } else if (/_?trial_download$/.test(rec.type) && rec.suspect) {
      // A trial click track.mjs labelled suspect (under 1.5 s on the page with no interaction: a link checker or
      // bot). Kept in trialDownloads like the pointer clicks above; trialSuspect lets a reader take them out. A
      // -not-mac click is counted only in trialNotMac, so subtracting both never removes one click twice.
      p.totals.trialSuspect++; p.row.trialSuspect++;
    }

    // Buddy chat holdout: views of the ten Mac-app pages and the trial downloads and checkout clicks made on them, per
    // UTC day. A "send to my Mac" pointer click (meta ending -not-mac) downloads nothing, so it is not a conversion.
    if (!hostFilter && isChatAppPage(rec.path)) {
      if (rec.type === "pageview") p.row.appPageviews++;
      else if (rec.type === "checkout_click" || (/_?trial_download$/.test(rec.type) && !String(rec.meta || "").endsWith("-not-mac"))) {
        p.row.appConversions++;
      }
    }

    // In-app Buy presses (see appTrialSource). appTrialBuy: every landing from an in-app Buy link; appTrialBuyExpired:
    // those from the expired-trial screen. appTrialCheckouts: checkout requests made from a tagged landing (the
    // checkout_click analytics.js records on the request; /moderntex/buy/ sends it on load, /moderntex/ on Buy).
    const appSrc = hostFilter ? "" : appTrialSource(rec);
    if (appSrc && rec.type === "pageview") {
      p.totals.appTrialBuy++; p.row.appTrialBuy++;
      if (appSrc === "expired") { p.totals.appTrialBuyExpired++; p.row.appTrialBuyExpired++; }
    } else if (appSrc && rec.type === "checkout_click") {
      p.totals.appTrialCheckouts++; p.row.appTrialCheckouts++;
    }

    if (rec.type === "pageview") {
      if (rec.vid && !hostFilter && typeof rec.path === "string") {
        const v = visits.get(rec.vid) || visits.set(rec.vid, []).get(rec.vid);
        v.push({ ts: Number(rec.ts) || 0, path: rec.path });
      }
      p.totals.pageviews++; p.row.pageviews++;
      if (isExtensionPage(rec.path)) { p.totals.extensionPageviews++; p.row.extensionPageviews++; }
      bump(p.byPath, rec.path);
      if (rec.refHost) bump(p.byReferrer, foldChannel(rec.refHost));
      if (rec.utm) bump(p.byUtm, foldSource(rec.utm));
      // Exact guide app-card clicks (experiment guide-trial-card, 2026-11-18). A card link lands on the target page with
      // utm_source=guide-card, and the pageview beacon carries that as rec.utm, so this counts the click even when the
      // reader's first touch was Google (the funnel keeps first touch). Self-test pageviews (meta "__") are skipped.
      // guidePageviewsByPath is the per-guide denominator: byPath is truncated to the top 200 for the whole site.
      if (!String(rec.meta || "").startsWith("__") && typeof rec.path === "string") {
        if (rec.utm === "guide-card") bump(p.guideCardClicksByPath, rec.path);
        if (rec.path.startsWith("/guides/")) bump(p.guidePageviewsByPath, rec.path);
      }
    } else if (rec.type === "tool_use") {
      p.totals.toolRuns++; p.row.toolRuns++;
      bump(p.toolRuns, toolName(rec));
    } else if (rec.type === "trial_download") {
      // ModernTex trial DMG downloads (2026-09-11). The funnel this exists to
      // measure is trial_download -> checkout_click -> a paid session.
      p.totals.trialDownloads++; p.row.trialDownloads++;
    } else if (rec.type === "ov_trial_download") {
      // Outbound Veil trial DMG downloads (2026-10-04). A separate event type, not a second meta on
      // trial_download, so the ModernTex trial funnel above keeps counting only ModernTex.
      p.totals.ovTrialDownloads++; p.row.ovTrialDownloads++;
    } else if (rec.type === "lg_trial_download") {
      // Legroom trial DMG downloads. Its own event type for the same reason as Outbound Veil'p.
      p.totals.lgTrialDownloads++; p.row.lgTrialDownloads++;
    } else if (rec.type === "kf_trial_download") {
      // Keyfeel trial DMG downloads. Its own event type, for the same reason.
      p.totals.kfTrialDownloads++; p.row.kfTrialDownloads++;
    } else if (rec.type === "tf_trial_download") {
      // Tapefolio trial DMG downloads. Its own event type, for the same reason.
      p.totals.tfTrialDownloads++; p.row.tfTrialDownloads++;
    } else if (rec.type === "send_to_mac" && !String(rec.meta || "").startsWith("__")) {
      // "Send to my Mac" (2026-11-02): a visitor not on a Mac asked for the download link by email. A funnel stage of
      // its own, between the product-page visit and the trial; meta is the app. See docs/designs/send-to-mac.md.
      p.totals.sendToMac++; p.row.sendToMac++;
    } else if (rec.type === "lcb_trial_download") {
      // Lenscrib trial DMG downloads. Its own event type, for the same reason.
      p.totals.lcbTrialDownloads++; p.row.lcbTrialDownloads++;
    } else if (rec.type === "nee_trial_download") {
      // Née trial DMG downloads. Its own event type, for the same reason.
      p.totals.neeTrialDownloads++; p.row.neeTrialDownloads++;
    } else if (rec.type === "lenses_trial_download") {
      // Lenses trial DMG downloads. Its own event type, for the same reason.
      p.totals.lensesTrialDownloads++; p.row.lensesTrialDownloads++;
    } else if (rec.type === "mp_trial_download") {
      // ModernPaper trial DMG downloads. Its own event type, for the same reason.
      p.totals.mpTrialDownloads++; p.row.mpTrialDownloads++;
    } else if (rec.type === "pn_trial_download") {
      // Panely trial DMG downloads. Its own event type, for the same reason.
      p.totals.pnTrialDownloads++; p.row.pnTrialDownloads++;
    } else if (rec.type === "sm_trial_download") {
      // Summonly trial DMG downloads. Its own event type, for the same reason.
      p.totals.smTrialDownloads++; p.row.smTrialDownloads++;
    } else if ((rec.type === "guide_mtx_trial" || rec.type === "guide_mtx_click") && !String(rec.meta || "").startsWith("__")) {
      // ModernTex cards in the guides (2026-10-15): "guide_mtx_trial" is the card's trial button, which downloads the
      // DMG directly and so is not a trial_download (that keeps the /moderntex/ hero test clean); "guide_mtx_click"
      // goes to the product page. meta is the placement, e.g. "editors-guide:top-page".
      const trial = rec.type === "guide_mtx_trial";
      const f = trial ? "guideTrialClicks" : "guidePageClicks";
      p.totals[f]++; p.row[f]++;
      bump(trial ? p.guideTrialByPlacement : p.guidePageByPlacement, String(rec.meta || "unknown").slice(0, 80));
    } else if (rec.type === "checkout_click" && !String(rec.meta || "").startsWith("__")) {
      // Product keys are dunder-prefixed only by the self-test that verifies
      // the beacon actually fires end to end. Real keys never look like this,
      // and two synthetic clicks would badly distort a counter whose honest
      // value is currently zero.
      // Buy-button presses, counted at intent rather than at payment, and
      // split by product so a page with traffic but no clicks is
      // distinguishable from one with clicks that never reach Stripe.
      p.totals.checkoutClicks++; p.row.checkoutClicks++;
      bump(p.checkoutByProduct, rec.meta || "unknown");
      // Where the press happened. The dashboard's checkout rate divides by
      // views of pages that carry a buy button, and that list is maintained
      // by hand; recording the path makes it checkable instead of trusted.
      bump(p.checkoutByPath, rec.path || "unknown");
    } else if (hostFilter && HOST_EVENT_FIELDS[rec.type] && !String(rec.meta || "").startsWith("__")) {
      // This host's own funnel events (steam_click, outbound_click, download, newsletter_submit): a per-day count,
      // and the same type and type-plus-meta counts every other event gets.
      const f = HOST_EVENT_FIELDS[rec.type];
      p.totals[f]++; p.row[f]++;
      bump(p.otherEvents, rec.type);
      if (rec.meta) bump(p.otherEventDetail, `${rec.type}: ${String(rec.meta).slice(0, 80)}`);
    } else if (rec.type && !String(rec.meta || "").startsWith("__")) {
      // Every other first-party event (deadline_signup, feedback_rating,
      // checkout_canceled, search, tool_next, sticky_cta, ...) was stored
      // but never counted. Count by type, and by type plus its meta, so a
      // new event shows up here without another change to this file.
      bump(p.otherEvents, rec.type);
      if (rec.meta) bump(p.otherEventDetail, `${rec.type}: ${String(rec.meta).slice(0, 80)}`);
      // House promo by the section it was shown on, so the games pages' share of clicks can be read on its own.
      if (rec.type === "promo_click" || rec.type === "promo_seen") bump(p.otherEventDetail, `${rec.type}_from: ${sectionOf(rec.path)}`);
    }
  }
  p.row.uniques = uniques.size;
  if (opts.part) { p.vids = [...uniques]; return p; }
  if (!hostFilter) p.journeys = journeysOf(visits);
  // The same day split by US Eastern date (2026-12-06): this UTC day's events fall on two ET dates, and the handler adds
  // the matching pieces of neighbouring UTC days. Each piece keeps its visitor ids so ET uniques are a union, not a sum.
  // Records without a time (none since track.mjs stamped ts) are counted in etNoTime instead of guessed.
  const byEt = new Map();
  let noTime = 0;
  for (const rec of records) {
    if (!rec) continue;
    const ts = Number(rec.ts);
    if (!ts) { noTime++; continue; }
    const d = etDate(ts);
    (byEt.get(d) || byEt.set(d, []).get(d)).push(rec);
  }
  p.et = {};
  for (const [d, recs] of byEt) {
    const q = dayPartial(day, recs, hostFilter, { part: true, checker, automated });
    p.et[d] = { row: q.row, vids: q.vids };
  }
  p.etNoTime = noTime;
  return p;
}

const addCounts = (dst, src) => { for (const [k, v] of Object.entries(src)) dst[k] = (dst[k] || 0) + v; };
const newFunnel = (extra) => ({ ...extra, pageviews: 0, pageviewsByPath: {}, sendToMac: {}, trial: {}, trialSuspect: {}, freeDownload: {}, checkout: {}, os: {} });

/** Adds one day's partial into the running stats. Days are merged newest first, the order the old loop read them in. */
function mergePartial(s, p, hostFilter) {
  s.byDay[p.day] = p.row;
  if (p.appEvents && Object.keys(p.appEvents).length) s.appEventsByDay[p.day] = p.appEvents;
  for (const [d, e] of Object.entries(p.et || {})) {
    const acc = s.etAcc[d] || (s.etAcc[d] = { row: newDayRow(hostFilter), vids: new Set() });
    for (const [k, v] of Object.entries(e.row)) if (k !== "uniques") acc.row[k] = (acc.row[k] || 0) + v;
    for (const v of e.vids || []) acc.vids.add(v);
  }
  s.etNoTime += p.etNoTime || 0;
  if (!hostFilter) s.journeysByDay[p.day] = p.journeys;
  for (const [k, v] of Object.entries(p.totals)) s.totals[k] += v;
  for (const m of COUNT_MAPS) addCounts(s[m], p[m]);
  for (const [ch, v] of Object.entries(p.funnelByChannel)) {
    const f = s.funnelByChannel[ch] || (s.funnelByChannel[ch] = newFunnel({}));
    f.pageviews += v.pageviews;
    for (const m of FUNNEL_MAPS) addCounts(f[m], v[m]);
  }
  for (const [k, v] of Object.entries(p.funnelByContent)) {
    // channel is the first-touch channel of the first record seen with this tag, newest day first, as before.
    const f = s.funnelByContent[k] || (s.funnelByContent[k] = newFunnel({ channel: v.channel }));
    f.pageviews += v.pageviews;
    for (const m of FUNNEL_MAPS) addCounts(f[m], v[m]);
  }
  addCounts(s.geo.countries, p.geo.countries);
  s.geo.unknown += p.geo.unknown;
  addCounts(s.device, p.device); addCounts(s.scrollDepth, p.scrollDepth); addCounts(s.engagedTime, p.engagedTime);
}

// Finished days are cached (store "stats-cache"). track.mjs fixes an event's day before two awaited store calls, so an
// event sent just before midnight UTC can land a moment after it under the old day: only days that ended at least a
// full day ago (today - 2 and older) are cached, and only when the listing and every read succeeded. The key carries a
// fingerprint of the aggregation code, so a change to it reads every day afresh instead of serving old partials.
export const CACHE_MIN_AGE_DAYS = 2;
const DAY_CONCURRENCY = 3;      // days read at once
const READS_PER_DAY = 32;       // blob reads in flight per day: at most 96 in all (the old code ran 64, one day at a time)
// Every function dayPartial reaches and every constant it reads. tests/stats-day-cache.test.mjs checks that each
// top-level function or constant named in dayPartial's source is listed here.
export const FINGERPRINT_PARTS = () => [
  dayPartial, etDate, JSON.stringify(ET_FORMAT.resolvedOptions()), newTotals, newDayRow, journeysOf, entryKind, productOf, isChatAppPage, isExtensionPage, appTrialSource, normalizeHost,
  foldSource, foldChannel, isLinkedin, socialChannel, toolChannel, freeApp, toolName, bump, zeroed, youtubeScannerVids, linkedinTagDay, linkedinCheckerVids, likelyAutomatedVids,
  JSON.stringify({ AUTOMATED_MIN, AUTOMATED_SHARE, AUTOMATED_EVENTS, SCANNER_WINDOW_MS, SCANNER_MAX_SPAN_MS, SCANNER_SPARED_OS, LINKEDIN_CHECKER_EVENTS, COUNT_MAPS, EXTERNAL_HOSTS, HOST_EVENT_FIELDS, APP_EVENT_FIELDS, APP_COUNT_EVENTS, APP_SELFTEST_META, DEVICE_CLASSES, SCROLL_BUCKETS, ENGAGED_BUCKETS, PRODUCT_PAGES }),
  ...SOCIAL.map(([n, re]) => `${n}:${re.source}`), PRODUCT_RE.source, APP_COUNT_META_RE.source, CHAT_APP_PAGE_RE.source, EXTENSION_PAGE_RE.source, APP_LANDING_RE.source,
  GAME_PATH_RE.source, sectionOf,
].map(String).join("\n");
let fingerprint = "";
export function aggregationFingerprint() {
  return fingerprint || (fingerprint = createHash("sha256").update(FINGERPRINT_PARTS()).digest("hex").slice(0, 12));
}

/** One day's partial: from the cache when the day is finished and cached, else read and (when finished) cached. */
// `errs` counts what could not be read (a day whose listing failed, a record whose read failed or came back empty), so
// the report can say it is short instead of passing a Blobs failure off as "no events".
async function readDay(store, cache, day, hostFilter, cacheable, errs) {
  const key = `${aggregationFingerprint()}/${hostFilter || "_"}/${day}`;
  if (cacheable && cache) {
    try {
      const hit = await cache.get(key, { type: "json" });
      if (hit && hit.day === day) return hit;
    } catch (_) { /* cache unavailable: read the events */ }
  }
  let blobs;
  try {
    const listing = await store.list({ prefix: `ev/${day}/` });
    blobs = (listing && listing.blobs) || [];
  } catch (_) {
    errs.days += 1;
    return null;                     // "could not read", not "no events": the day is skipped and counted
  }
  let complete = true;
  const records = await mapLimit(blobs, READS_PER_DAY, async (b) => {
    try {
      const rec = await store.get(b.key, { type: "json" });
      if (!rec) { complete = false; errs.records += 1; }
      return rec;
    } catch (_) { complete = false; errs.records += 1; return null; }
  });
  const p = dayPartial(day, records, hostFilter);
  if (cacheable && cache && complete) {
    try { await cache.setJSON(key, p); } catch (_) { /* best effort */ }
  }
  return p;
}

// Event details kept in full in eventDetail (otherEventDetail is cut to the overall top 60, so small pages and buttons
// drop out): Buddy chat, house promo, and the site click events the dashboard breaks down by button, game, app or target.
export const EVENT_DETAIL_RE = /^(chat_|promo_|home_cta:|sticky_cta:|ball_lab_|game_start:|game_end:|game_visitor:|bio_link:|trial_email_offer:|mac_only_note:)/;

const isDay = (d) => /^\d{4}-\d{2}-\d{2}$/.test(d) && !Number.isNaN(Date.parse(d + "T00:00:00Z"));

/** The records journeys are read from: same exclusions as dayPartial (tests, link scanners, app counts, other sites). */
export function journeyRecords(day, records) {
  const drop = new Set([...youtubeScannerVids(records), ...linkedinCheckerVids(day, records)]);
  return records.filter((rec) => rec && !rec.synthetic && !(rec.vid && drop.has(rec.vid)) && !APP_COUNT_EVENTS.includes(rec.type)
    && !EXTERNAL_HOSTS.includes(normalizeHost(rec.host)) && !String(rec.meta || "").startsWith("__"));
}
async function journeysSection(store, days, through) {
  const end = Date.parse(through + "T12:00:00Z");
  const list = Array.from({ length: days }, (_, i) => new Date(end - i * 864e5).toISOString().slice(0, 10));
  const errs = { days: 0, records: 0 };
  const perDay = await mapLimit(list, 4, async (day) => {
    let blobs;
    try { blobs = ((await store.list({ prefix: `ev/${day}/` })) || {}).blobs || []; } catch (_) { errs.days += 1; return []; }
    const records = await mapLimit(blobs, READS_PER_DAY, async (b) => {
      try {
        const rec = await store.get(b.key, { type: "json" });
        if (!rec) errs.records += 1;
        return rec;
      } catch (_) { errs.records += 1; return null; }
    });
    return journeyRecords(day, records);
  });
  return {
    generatedAt: new Date().toISOString(), days, through, readErrors: errs,
    ...journeyReport(perDay.flat(), { kindOf: (p) => (isExtensionPage(p) ? "extension" : entryKind(p)), productOf }),
  };
}

export default async function handler(request) {
  const url = new URL(request.url);
  const expected = Netlify.env.get("STATS_TOKEN");
  if (!expected) return json(500, { error: "misconfigured", detail: "Set STATS_TOKEN on this site." });
  if (!safeEqual(ownerToken(request, url), expected)) return json(401, { error: "unauthorized" });

  if (url.searchParams.get("section") === "signals") {
    let weeks = parseInt(url.searchParams.get("weeks") || "8", 10);
    if (!Number.isFinite(weeks) || weeks < 1) weeks = 8;
    if (weeks > 52) weeks = 52;
    try {
      return json(200, { generatedAt: new Date().toISOString(), signals: await readSignals(getStore("signals"), recentWeeks(weeks)) });
    } catch (_) {
      return json(502, { error: "signals_unavailable" });
    }
  }

  if (url.searchParams.get("section") === "tools") {
    let weeks = parseInt(url.searchParams.get("weeks") || "8", 10);
    if (!Number.isFinite(weeks) || weeks < 1) weeks = 8;
    if (weeks > 16) weeks = 16;
    try {
      return json(200, await toolsSection(weeks));
    } catch (_) {
      return json(502, { error: "tools_unavailable" });
    }
  }

  if (url.searchParams.get("section") === "behaviour") {
    let bdays = parseInt(url.searchParams.get("days") || "7", 10);
    if (!Number.isFinite(bdays) || bdays < 1) bdays = 7;
    if (bdays > 90) bdays = 90;
    const list = [];
    const oneDay = url.searchParams.get("day");
    if (oneDay !== null) {
      if (!isDay(oneDay)) return json(400, { error: "bad_day" });
      bdays = 1;
      list.push(oneDay);
    } else for (let i = 0; i < bdays; i++) list.push(new Date(Date.now() - i * 864e5).toISOString().slice(0, 10));
    const errs = { days: 0, records: 0 };
    try {
      const pages = await readBehaviour(getStore({ name: BX_STORE, consistency: "strong" }), list, errs);
      return json(200, { generatedAt: new Date().toISOString(), days: bdays, ...(oneDay ? { day: oneDay } : {}), grid: { cols: GRID_COLS, rows: GRID_ROWS }, ttfcBuckets: TTFC_BUCKETS, readErrors: errs, pages: reportPages(pages) });
    } catch (_) {
      return json(502, { error: "behaviour_unavailable" });
    }
  }

  if (url.searchParams.get("section") === "journeys") {
    let jdays = parseInt(url.searchParams.get("days") || "7", 10);
    if (!Number.isFinite(jdays) || jdays < 1) jdays = 7;
    if (jdays > 14) jdays = 14;           // raw events are read here (never cached: they carry the visitor code)
    const through = url.searchParams.get("through") || new Date().toISOString().slice(0, 10);
    if (!isDay(through)) return json(400, { error: "bad_through" });
    try {
      return json(200, await journeysSection(getStore("analytics"), jdays, through));
    } catch (_) {
      return json(502, { error: "journeys_unavailable" });
    }
  }

  // ?host=<host> returns only that host's records; without it, EXTERNAL_HOSTS are left out.
  const hostFilter = normalizeHost(url.searchParams.get("host"));
  if (url.searchParams.has("host") && !/^[a-z0-9.-]{1,80}$/.test(hostFilter)) return json(400, { error: "bad_host" });

  let days = parseInt(url.searchParams.get("days") || "30", 10);
  if (!Number.isFinite(days) || days < 1) days = 30;
  if (days > 120) days = 120;
  // ?through=YYYY-MM-DD ends the window on that UTC day instead of today, so a caller can ask for full days only
  // (the dashboard's 7-day figures end yesterday; 2026-12-09). Without it the window ends today, as before.
  const throughRaw = url.searchParams.get("through");
  let through = null;
  if (throughRaw !== null) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(throughRaw) || Number.isNaN(Date.parse(throughRaw + "T00:00:00Z")))
      return json(400, { error: "bad_through" });
    const todayKey = new Date().toISOString().slice(0, 10);
    const lag = Math.round((Date.parse(todayKey + "T00:00:00Z") - Date.parse(throughRaw + "T00:00:00Z")) / 86400000);
    if (lag < 0 || lag > 120) return json(400, { error: "bad_through" });
    through = throughRaw;
  }

  const store = getStore("analytics");
  let cache = null;
  try { cache = getStore("stats-cache"); } catch (_) { /* no cache store: every day is read */ }
  const now = Date.now();
  const s = {
    totals: newTotals(hostFilter),
    ...Object.fromEntries(COUNT_MAPS.map((m) => [m, {}])),
    byDay: {},
    funnelByChannel: {},
    funnelByContent: {},
    journeysByDay: {}, appEventsByDay: {},
    etAcc: {},
    etNoTime: 0,
    geo: { countries: {}, unknown: 0 },
    device: zeroed(DEVICE_CLASSES), scrollDepth: zeroed(SCROLL_BUCKETS), engagedTime: zeroed(ENGAGED_BUCKETS),
  };
  // ?host= only: country, device, scroll depth and engaged time. Read-only side tallies; they feed no total above.
  const { geo, device, scrollDepth, engagedTime } = s;

  // History: every blob read was once awaited one at a time (21 s at ~670 events, 502s on 2026-08-14); then each day's
  // reads ran 64 at a time but the days one after another, which at ~13,000 events over 28 days took 14-16 s and
  // returned 502 at the 30 s limit on two of three calls (2026-12-02). Now finished days come from the cache (readDay)
  // and the rest are read DAY_CONCURRENCY days at a time. Partials are merged newest day first, the order the old loop
  // read them in, so key order, first-seen values and the response are byte-identical.
  const end = through ? Date.parse(through + "T12:00:00Z") : now;
  const dayKeys = Array.from({ length: days },
    (_, i) => new Date(end - i * 86400000).toISOString().slice(0, 10));
  const cutoff = new Date(now - CACHE_MIN_AGE_DAYS * 86400000).toISOString().slice(0, 10);
  const errs = { days: 0, records: 0 };
  const partials = await mapLimit(dayKeys, DAY_CONCURRENCY,
    (day) => readDay(store, cache, day, hostFilter, day <= cutoff, errs));
  if (errs.days || errs.records) console.error(`stats: could not read ${errs.days} day(s) and ${errs.records} record(s)`);
  for (const p of partials) if (p) mergePartial(s, p, hostFilter);

  // App events from builds that send an id (schema version 2, lib/app-events.mjs) live under ev2/<app>/<event day>/<id>.
  // They are added to the same per-app counts, by the day the event HAPPENED. This is read fresh on every request, not
  // through the day cache, so an event that arrives up to LATE_ARRIVAL_DAYS late still lands on its own day.
  // legacy = events from builds with no id (read above); instrumented = events from builds with an id.
  let appEventShare = null;
  if (!hostFilter) {
    const legacy = Object.values(s.appEvents).reduce((a, n) => a + n, 0);
    const recs = await readEventsV2(store, APP_SLUGS_ALL, new Set(dayKeys), errs);
    let instrumented = 0;
    for (const rec of recs) {
      const day = new Date(rec.at || rec.ts).toISOString().slice(0, 10);
      if (!APP_COUNT_EVENTS.includes(rec.type) || rec.synthetic || /:0\.0\.0$/.test(String(rec.meta || ""))) continue;
      const am = APP_COUNT_META_RE.exec(String(rec.meta || ""));
      if (!am || !dayKeys.includes(day)) continue;
      instrumented++;
      const k = `${am[1]}:${rec.type}`;
      s.appEvents[k] = (s.appEvents[k] || 0) + 1;
      const byDay = s.appEventsByDay[day] || (s.appEventsByDay[day] = {});
      byDay[k] = (byDay[k] || 0) + 1;
      const f = APP_EVENT_FIELDS[rec.type];
      if (f && am[1] === "moderntex") {
        s.totals[f]++;
        if (s.byDay[day]) s.byDay[day][f]++;
      }
    }
    appEventShare = { legacy, instrumented, instrumentedShare: legacy + instrumented ? Math.round((instrumented / (legacy + instrumented)) * 1000) / 1000 : null, lateArrivalDays: LATE_ARRIVAL_DAYS };
  }

  return json(200, {
    ...(through ? { through } : {}),
    generatedAt: new Date().toISOString(),
    // Present only when a day or record could not be read: the totals below are then short by that much.
    ...(errs.days || errs.records ? { readErrors: errs } : {}),
    ...(hostFilter ? { host: hostFilter } : { excludedHosts: s.excludedHosts }),
    excludedScanner: s.excludedScanner,
    ...(hostFilter ? {} : { likelyAutomatedByCountry: s.likelyAutomatedByCountry }),
    totals: s.totals,
    ...(hostFilter ? {
      byCountry: {
        top: topN(geo.countries, 15),
        other: Object.values(geo.countries).reduce((a, n) => a + n, 0) - topN(geo.countries, 15).reduce((a, x) => a + x.count, 0),
        unknown: geo.unknown,
      },
      device, scrollDepth, engagedTime,
    } : {}),
    toolRuns: topN(s.toolRuns),
    checkoutByProduct: topN(s.checkoutByProduct),
    checkoutByPath: topN(s.checkoutByPath),
    // Full path list, not the default top-N. The dashboard derives its
    // checkout rate by summing views of pages that carry a buy button,
    // and truncation silently zeroed any product page outside the top
    // slice -- which is precisely the low-traffic product pages the
    // metric exists to measure. Both sites are well under 200 pages.
    topPaths: topN(s.byPath, 200),
    topReferrers: topN(s.byReferrer),
    topUtm: topN(s.byUtm),
    byHost: topN(s.byHost),
    // ModernTex cards in the guides, by placement (see the guide_mtx_* branch above).
    guideTrialByPlacement: topN(s.guideTrialByPlacement, 40),
    guidePageByPlacement: topN(s.guidePageByPlacement, 40),
    // Exact per-path counts, capped at 400 paths (see the pageview branch above).
    guideCardClicksByPath: Object.fromEntries(topN(s.guideCardClicksByPath, 400).map((x) => [x.key, x.count])),
    guidePageviewsByPath: Object.fromEntries(topN(s.guidePageviewsByPath, 400).map((x) => [x.key, x.count])),
    // App counts per "<app>:<event>" (all of them, never cut) and per UTC day; see APP_COUNT_EVENTS.
    appEvents: Object.fromEntries(Object.entries(s.appEvents).sort()),
    appEventsByDay: Object.fromEntries(Object.entries(s.appEventsByDay).sort()),
    ...(appEventShare ? { appEventTelemetry: appEventShare } : {}),
    otherEvents: topN(s.otherEvents, 50),
    otherEventDetail: topN(s.otherEventDetail, 60),
    // Buddy chat and house promo events by meta, not cut to the overall top 60 (the dashboard's Buddy funnel and promo
    // click rate need every page and every app, including the small ones).
    eventDetail: topN(Object.fromEntries(Object.entries(s.otherEventDetail).filter(([k]) => EVENT_DETAIL_RE.test(k))), 300),
    byDay: Object.fromEntries(Object.entries(s.byDay).sort()),
    // The same rows by US Eastern date. An ET date is whole only when both UTC days it spans were read, so dates before
    // the oldest UTC day are left out (the newest one is today so far, as in byDay). uniques is the union of each
    // piece's daily visitor ids; ids reset at 00:00 UTC, so one person on both sides of that hour counts twice.
    byDayET: Object.fromEntries(Object.keys(s.etAcc).filter((d) => d >= dayKeys[dayKeys.length - 1]).sort()
      .map((d) => [d, { ...s.etAcc[d].row, uniques: s.etAcc[d].vids.size }])),
    ...(s.etNoTime ? { byDayETNoTime: s.etNoTime } : {}),
    ...(hostFilter ? {} : { journeysByDay: Object.fromEntries(Object.entries(s.journeysByDay).sort()) }),
    funnelByChannel: Object.fromEntries(Object.entries(s.funnelByChannel).map(([ch, v]) => [ch, {
      pageviews: v.pageviews, pageviewsByPath: Object.fromEntries(topN(v.pageviewsByPath, 40).map((x) => [x.key, x.count])),
      sendToMac: v.sendToMac, trial: v.trial, trialSuspect: v.trialSuspect, freeDownload: v.freeDownload, checkout: v.checkout, os: v.os,
    }])),
    funnelByContent: Object.fromEntries(Object.entries(s.funnelByContent).map(([k, v]) => [k, {
      channel: v.channel, pageviews: v.pageviews,
      pageviewsByPath: Object.fromEntries(topN(v.pageviewsByPath, 20).map((x) => [x.key, x.count])),
      sendToMac: v.sendToMac, trial: v.trial, trialSuspect: v.trialSuspect, freeDownload: v.freeDownload, checkout: v.checkout, os: v.os,
    }])),
  });
}
