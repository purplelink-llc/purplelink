/**
 * Per-tool, count-only statistics for the free tool pages: runs, how each run ended, and the offer card's views and
 * clicks. One small JSON record per day and tool in the "tool-counts" store:
 *
 *   key   d/<YYYY-MM-DD>/<tool slug>          e.g. d/2026-10-14/latex-diff
 *   value { runs, ok, error, limit, userInput, server, offerViews, offerClicks, railClicks }   whole numbers
 *
 * How a run ended is one class: ok, limit, user_input (counted in userInput: the document itself failed) or server
 * (5xx or network). Before 2026-12-11 every failure was a bare "error"; old records keep their error count, and pages
 * that were open before the change (and the browser-only tools) may still send "error", so it stays an accepted outcome.
 *
 * Nothing else is stored: no IP, user agent, timestamp finer than the day, visitor id, file name or content. The tool
 * slug is taken from the page path of the beacon and must be one of TOOL_SLUGS; the outcome and offer app must be one
 * of the short allowlists below. Anything else is dropped, so free text can never become a key or a value.
 *
 * TOOL_SLUGS is the list of directories under site/tools/ that hold a page. A site test
 * (site-tests/test_tool_offers.py) fails when the two differ, so adding a tool means adding it here too.
 */

export const TOOL_SLUGS = [
  "abstract-checker", "academic-email-signature", "alt-text-generator", "anonymity-check", "ar-glasses-text-test", "arxiv-latex-cleaner", "avif-to-jpg", "bib-builder", "bib-validator",
  "camera-ready-checker", "caption-safe-zone-checker", "citation-gap", "citation-generator", "cover-letter", "csv-to-json", "csv-to-xlsx", "equation-renderer", "file-to-markdown",
  "heic-to-jpg", "icns-to-png", "ico-to-png", "image-to-base64", "jpg-to-pdf", "json-to-csv", "keyboard-sound-test", "latex-diff", "latex-table-generator", "latex-to-pdf", "latex-to-word", "lecture-video-to-slides", "mac-keyboard-tester", "markdown-to-pdf",
  "metadata-cleaner", "paper-review", "pdf-citation-generator", "pdf-redaction-checker", "pdf-structure", "pdf-to-jpg", "pdf-to-text", "pdf-tools", "photo-to-logo", "pii-checker", "png-to-icns", "wording-review", "png-to-ico", "png-to-jpg",
  "reference-converter",
  "reproducibility-checker", "response-letter-template", "response-review", "resume-review", "retraction-check", "srt-to-vtt",
  "stock-keyword-checker", "stock-keyword-cleaner", "submission-checklist", "svg-to-png", "thesis-format-checker", "tiff-to-jpg", "transcript-cleaner", "vtt-to-srt", "webp-to-png", "word-counter",
  "word-to-latex", "xlsx-to-csv", "xlsx-to-json", "xlsx-to-latex",
];
export const OUTCOMES = ["ok", "error", "limit", "user_input", "server"];
/** The counter each outcome bumps (user_input is stored as userInput, like offerViews). */
const OUTCOME_FIELD = { ok: "ok", error: "error", limit: "limit", user_input: "userInput", server: "server" };
export const OFFER_APPS = ["moderntex", "tapefolio", "outbound-veil", "vitae", "nee", "modernpaper", "lenscrib", "suite"];
/** Apps that only the tool rail (never the offer card) points to, so only "rail:<app>" clicks count for them. */
export const RAIL_ONLY_APPS = ["keyfeel", "lenses"];
export const COUNT_FIELDS = ["runs", "ok", "error", "limit", "userInput", "server", "offerViews", "offerClicks", "railClicks"];
/** The beacon event types this module counts. tool_use is also stored as an event record by track.mjs, as before. */
export const COUNTED_TYPES = ["tool_use", "tool_outcome", "offer_view", "offer_click"];

const SLUG_SET = new Set(TOOL_SLUGS);

/** /tools/<slug>/ (trailing slash optional) -> the slug if it is an allowlisted tool, else "". */
export function toolSlugFromPath(path) {
  const m = /^\/tools\/([a-z0-9-]{1,40})\/?$/.exec(String(path || ""));
  return m && SLUG_SET.has(m[1]) ? m[1] : "";
}

/** Which counter an event bumps, or "" when its meta is not on the allowlist for that type. */
export function countField(type, meta) {
  if (type === "tool_use") return "runs";
  if (type === "tool_outcome") return OUTCOMES.includes(meta) ? OUTCOME_FIELD[meta] : "";
  if (type === "offer_view") return OFFER_APPS.includes(meta) ? "offerViews" : "";
  if (type === "offer_click") {
    // The tool rail's app link sends "rail:<app>" (scripts/tools_rail.py). It is a different spot from the offer card,
    // so it has its own counter; before 2026-12-09 it matched nothing and every rail click was dropped.
    if (typeof meta === "string" && meta.startsWith("rail:")) return OFFER_APPS.includes(meta.slice(5)) || RAIL_ONLY_APPS.includes(meta.slice(5)) ? "railClicks" : "";
    return OFFER_APPS.includes(meta) ? "offerClicks" : "";
  }
  return "";
}

export const emptyCounts = () => Object.fromEntries(COUNT_FIELDS.map((f) => [f, 0]));
export const countKey = (day, slug) => `d/${day}/${slug}`;

/**
 * Add one to a counter. Read, add, write, like the other counters in this repo (Blobs here has no atomic increment):
 * two events in the same millisecond can count once, which is negligible at tens of events a day.
 */
export async function bumpToolCount(store, day, slug, field) {
  if (!SLUG_SET.has(slug) || !COUNT_FIELDS.includes(field)) return false;
  const key = countKey(day, slug);
  const cur = (await store.get(key, { type: "json" })) || {};
  const next = emptyCounts();
  for (const f of COUNT_FIELDS) next[f] = Number.isInteger(cur[f]) && cur[f] >= 0 ? cur[f] : 0;
  next[field] += 1;
  await store.setJSON(key, next);
  return true;
}

/**
 * Counts for a list of YYYY-MM-DD days: { "<day>": { "<slug>": counts } }, skipping unknown slugs and empty days.
 * When `errs` ({ days, records }) is passed, a day whose listing failed and a record whose read failed are counted there,
 * so the caller can tell "no use" from "could not read".
 */
export async function readToolCounts(store, days, errs = null) {
  const out = {};
  for (const day of days) {
    let listing;
    try { listing = await store.list({ prefix: `d/${day}/` }); } catch (_) { if (errs) errs.days += 1; continue; }
    for (const b of (listing && listing.blobs) || []) {
      const slug = b.key.split("/")[2];
      if (!SLUG_SET.has(slug)) continue;
      let cur = null;
      try { cur = await store.get(b.key, { type: "json" }); } catch (_) { if (errs) errs.records += 1; }
      if (!cur) continue;
      const row = emptyCounts();
      for (const f of COUNT_FIELDS) row[f] = Number.isInteger(cur[f]) && cur[f] >= 0 ? cur[f] : 0;
      (out[day] = out[day] || {})[slug] = row;
    }
  }
  return out;
}
