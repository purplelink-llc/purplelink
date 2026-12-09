/**
 * Behaviour counts for purplelink.llc pages: where people click, how far they scroll, how long the price, buy button
 * and trial link are on screen, how long until the first buy or trial click, how often the pointer rests on those
 * buttons without a click, and (on a sample of page views) a coarse grid of where the mouse pointer went.
 *
 * site/analytics.js sends one small batch ("bx") per page view when the page is hidden. track.mjs passes it to
 * sanitizeBatch() and mergeBatch() and keeps nothing else: no event record, visitor code, country, IP hash, user agent
 * or timestamp finer than the day. One JSON record per day and page in the "behaviour" store:
 *
 *   key   d/<YYYY-MM-DD>/<page>      page = path with "/" written as "~", e.g. d/2026-12-08/~moderntex~
 *   value { v, s, c, cg, r, d, w, f, hv, m }   whole numbers only (see emptyAgg)
 *
 * Every name that becomes a key is checked against a strict pattern or allowlist here, and every increment is clamped,
 * so one forged beacon can neither add free text nor add thousands. Cursor positions arrive already binned to a
 * 10 x 25 grid by the browser (no path leaves it) and are dropped here for visitors in the EEA, UK and Switzerland
 * and for browsers that send Global Privacy Control.
 *
 * Records older than RETENTION_DAYS are deleted by netlify/functions/behaviour-prune.mjs.
 */

export const STORE = "behaviour";
export const RETENTION_DAYS = 400;
export const MAX_BX_BYTES = 4096;

// Grid for page-level click and cursor heatmaps: x as a tenth of the viewport width, y as a 25th of the page height.
export const GRID_COLS = 10;
export const GRID_ROWS = 25;
export const GRID_CELLS = GRID_COLS * GRID_ROWS;
// Per-element click position: a 3 x 3 grid over the element's box.
export const EL_CELLS = 9;

export const SCROLL_MARKS = [25, 50, 75, 100];
export const KINDS = ["pricing", "buy", "trial"];
export const CLICK_KINDS = ["buy", "trial"];
// Time from page load to the first buy or trial click.
export const TTFC_BUCKETS = ["lt5s", "5to15s", "15to30s", "30to60s", "1to3m", "3to10m", "gt10m"];
const TTFC_LIMITS = [5e3, 15e3, 30e3, 60e3, 180e3, 600e3];

// Per-batch caps (the browser stays under these; anything past them is ignored, not stored).
export const MAX_CLICKS = 40;
export const MAX_FLAGS = 10;
export const MAX_CURSOR_PER_CELL = 50;
export const MAX_CURSOR_SAMPLES = 600;
export const MAX_DWELL_MS = 30 * 60 * 1000;
// Per-record caps: distinct element names per page and day (the rest count under OVERFLOW), pages per day.
export const MAX_TARGETS = 80;
export const MAX_PAGES_PER_DAY = 400;
export const OVERFLOW = "(other)";

// Element names: "dt:<data-track name>", or a short path that may start at an id, such as "#pricing>div:2>button" or
// "main>section:3>div:2>img" (tag and position among same-tag siblings), at most 80 characters.
// Letters, digits and a few separators only; never text, a link or a value.
export const TARGET_RE = /^(?=.{1,80}$)(dt:[a-z0-9_:-]{1,48}|(#[A-Za-z][\w-]{0,47}|[a-z][a-z0-9]{0,9}(:\d{1,2})?)(>[a-z][a-z0-9]{0,9}(:\d{1,2})?){0,5})$/;
// Site paths only: lowercase letters, digits, "-", "_", "." and "/", starting and ending with "/" or a file name.
export const PATH_RE = /^\/(?:[a-z0-9][a-z0-9._-]{0,60}\/){0,5}(?:[a-z0-9][a-z0-9._-]{0,60})?$/;
export const PAGE_HOSTS = new Set(["purplelink.llc", "www.purplelink.llc"]);

// Cursor data is not kept from these countries (EEA, UK, Switzerland).
export const NO_CURSOR_COUNTRIES = new Set([
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
  "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO", "GB", "CH",
]);

const int = (v, lo, hi) => (Number.isInteger(v) && v >= lo && v <= hi ? v : null);
const ms = (v) => (Number.isFinite(v) && v >= 0 ? Math.min(Math.round(v), MAX_DWELL_MS) : null);

/** "/moderntex/index.html" -> "/moderntex/", query and hash dropped; "" when the path is not a plain site path. */
export function normalizePath(p) {
  let s = String(p == null ? "" : p).split(/[?#]/)[0].toLowerCase();
  s = s.replace(/\/index\.html$/, "/");
  if (s.length > 200 || !PATH_RE.test(s)) return "";
  return s;
}
export const pageKey = (day, path) => `d/${day}/${path.replace(/\//g, "~")}`;
export const pathFromKey = (key) => String(key).split("/").slice(2).join("/").replace(/~/g, "/");

export function ttfcBucket(v) {
  for (let i = 0; i < TTFC_LIMITS.length; i++) if (v < TTFC_LIMITS[i]) return TTFC_BUCKETS[i];
  return TTFC_BUCKETS[TTFC_BUCKETS.length - 1];
}

/**
 * The batch as the browser sends it (field v of the beacon):
 *   n   1 on the first batch of a page view, 0 on a later one (the page was hidden and shown again)
 *   s   scroll marks newly reached: some of 25, 50, 75, 100
 *   c   clicks: [target, element cell 0-8, page cell 0-249]
 *   r   rage-click targets (3 or more clicks within 600 ms), d   dead-click targets
 *   w   { pricing, buy, trial }: ms on screen in this batch
 *   f   { buy, trial }: ms from load to the first click of that kind (once per page view)
 *   hv  { buy, trial }: [hovered, clicked] for a mouse pointer that rested on it 500 ms or more
 *   m   cursor grid "cell:count,cell:count" in base 36 (sampled page views only)
 * Returns a clean batch, or null when nothing usable is left.
 */
export function sanitizeBatch(raw, { country = "", gpc = false } = {}) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const out = { n: raw.n === 1 ? 1 : 0, s: [], c: [], r: [], d: [], w: {}, f: {}, hv: {}, m: null };
  if (Array.isArray(raw.s)) for (const x of raw.s) if (SCROLL_MARKS.includes(x) && !out.s.includes(x)) out.s.push(x);
  if (Array.isArray(raw.c)) {
    for (const c of raw.c.slice(0, MAX_CLICKS)) {
      if (!Array.isArray(c) || typeof c[0] !== "string" || !TARGET_RE.test(c[0])) continue;
      out.c.push([c[0], int(c[1], 0, EL_CELLS - 1), int(c[2], 0, GRID_CELLS - 1)]);
    }
  }
  for (const k of ["r", "d"]) {
    if (Array.isArray(raw[k])) for (const t of raw[k].slice(0, MAX_FLAGS)) if (typeof t === "string" && TARGET_RE.test(t)) out[k].push(t);
  }
  if (raw.w && typeof raw.w === "object") for (const k of KINDS) { const v = ms(raw.w[k]); if (v) out.w[k] = v; }
  if (raw.f && typeof raw.f === "object") for (const k of CLICK_KINDS) { const v = ms(raw.f[k]); if (v != null) out.f[k] = v; }
  if (raw.hv && typeof raw.hv === "object") {
    for (const k of CLICK_KINDS) {
      const h = raw.hv[k];
      if (Array.isArray(h) && h[0] === 1) out.hv[k] = h[1] === 1 ? 1 : 0;
    }
  }
  if (typeof raw.m === "string" && raw.m.length <= 3000 && !gpc && !NO_CURSOR_COUNTRIES.has(country)) {
    const cells = {};
    let total = 0;
    for (const part of raw.m.split(",")) {
      const m = /^([0-9a-z]{1,2}):([0-9a-z]{1,2})$/.exec(part);
      if (!m) continue;
      const cell = parseInt(m[1], 36), n = Math.min(parseInt(m[2], 36), MAX_CURSOR_PER_CELL);
      if (cell >= GRID_CELLS || !n || total + n > MAX_CURSOR_SAMPLES) continue;
      cells[cell] = (cells[cell] || 0) + n;
      total += n;
    }
    if (total) out.m = cells;
  }
  const empty = !out.n && !out.s.length && !out.c.length && !out.r.length && !out.d.length && !Object.keys(out.w).length
    && !Object.keys(out.f).length && !Object.keys(out.hv).length && !out.m;
  return empty ? null : out;
}

export function emptyAgg() {
  return {
    v: 0,                                 // page views that sent a batch
    s: [0, 0, 0, 0],                      // views reaching 25, 50, 75, 100 percent
    c: {},                                // target -> [clicks, cell0..cell8]
    cg: {},                               // page cell -> clicks
    r: {}, d: {},                         // target -> rage / dead clicks
    w: { pricing: 0, buy: 0, trial: 0 },  // total ms on screen
    f: { buy: TTFC_BUCKETS.map(() => 0), trial: TTFC_BUCKETS.map(() => 0) },
    hv: { buy: [0, 0], trial: [0, 0] },   // [views hovered, views hovered without a click]
    m: { n: 0, g: {} },                   // sampled views with cursor data, page cell -> samples
  };
}

const nat = (v) => (Number.isInteger(v) && v >= 0 ? v : 0);
/** A stored record read back defensively: anything out of shape becomes zero. */
export function coerceAgg(cur) {
  const a = emptyAgg();
  if (!cur || typeof cur !== "object") return a;
  a.v = nat(cur.v);
  if (Array.isArray(cur.s)) a.s = a.s.map((_, i) => nat(cur.s[i]));
  const nums = (o, keyOk) => {
    const r = {};
    if (o && typeof o === "object") for (const [k, v] of Object.entries(o)) if (keyOk(k) && nat(v)) r[k] = nat(v);
    return r;
  };
  const targetOk = (k) => k === OVERFLOW || TARGET_RE.test(k);
  const cellOk = (k) => /^\d{1,3}$/.test(k) && +k < GRID_CELLS;
  if (cur.c && typeof cur.c === "object") {
    for (const [k, v] of Object.entries(cur.c)) {
      if (targetOk(k) && Array.isArray(v)) a.c[k] = Array.from({ length: EL_CELLS + 1 }, (_, i) => nat(v[i]));
    }
  }
  a.cg = nums(cur.cg, cellOk);
  a.r = nums(cur.r, targetOk);
  a.d = nums(cur.d, targetOk);
  for (const k of KINDS) a.w[k] = nat(cur.w && cur.w[k]);
  for (const k of CLICK_KINDS) {
    a.f[k] = TTFC_BUCKETS.map((_, i) => nat(cur.f && Array.isArray(cur.f[k]) ? cur.f[k][i] : 0));
    a.hv[k] = [0, 1].map((i) => nat(cur.hv && Array.isArray(cur.hv[k]) ? cur.hv[k][i] : 0));
  }
  if (cur.m && typeof cur.m === "object") { a.m.n = nat(cur.m.n); a.m.g = nums(cur.m.g, cellOk); }
  return a;
}

function slot(map, target) {
  if (target in map) return target;
  return Object.keys(map).length >= MAX_TARGETS ? OVERFLOW : target;
}

/** Add a clean batch (from sanitizeBatch) to a stored record; returns the new record. */
export function mergeBatch(cur, b) {
  const a = coerceAgg(cur);
  a.v += b.n;
  for (const x of b.s) a.s[SCROLL_MARKS.indexOf(x)] += 1;
  for (const [t, el, cell] of b.c) {
    const k = slot(a.c, t);
    const row = a.c[k] || (a.c[k] = Array(EL_CELLS + 1).fill(0));
    row[0] += 1;
    if (el != null) row[1 + el] += 1;
    if (cell != null) a.cg[cell] = (a.cg[cell] || 0) + 1;
  }
  for (const t of b.r) { const k = slot(a.r, t); a.r[k] = (a.r[k] || 0) + 1; }
  for (const t of b.d) { const k = slot(a.d, t); a.d[k] = (a.d[k] || 0) + 1; }
  for (const [k, v] of Object.entries(b.w)) a.w[k] += v;
  for (const [k, v] of Object.entries(b.f)) a.f[k][TTFC_BUCKETS.indexOf(ttfcBucket(v))] += 1;
  for (const [k, clicked] of Object.entries(b.hv)) { a.hv[k][0] += 1; if (!clicked) a.hv[k][1] += 1; }
  if (b.m) {
    a.m.n += 1;
    for (const [cell, n] of Object.entries(b.m)) a.m.g[cell] = (a.m.g[cell] || 0) + n;
  }
  return a;
}

/**
 * Read, add, write, like the other counters here (Blobs has no atomic increment, so two batches for the same page in
 * the same instant can count once). A page not yet seen today is added only while the day has fewer than
 * MAX_PAGES_PER_DAY pages, so made-up paths cannot fill the store.
 */
export async function recordBatch(store, day, path, batch) {
  const key = pageKey(day, path);
  let cur = await store.get(key, { type: "json" });
  if (!cur) {
    const listing = await store.list({ prefix: `d/${day}/` });
    if (((listing && listing.blobs) || []).length >= MAX_PAGES_PER_DAY) return false;
  }
  await store.setJSON(key, mergeBatch(cur, batch));
  return true;
}

/** Add one stored record into another (both already coerced). */
export function addAgg(into, a) {
  into.v += a.v;
  a.s.forEach((n, i) => { into.s[i] += n; });
  for (const [k, row] of Object.entries(a.c)) {
    const cur = into.c[k] || (into.c[k] = Array(EL_CELLS + 1).fill(0));
    row.forEach((n, i) => { cur[i] += n; });
  }
  for (const f of ["cg", "r", "d"]) for (const [k, n] of Object.entries(a[f])) into[f][k] = (into[f][k] || 0) + n;
  for (const k of KINDS) into.w[k] += a.w[k];
  for (const k of CLICK_KINDS) {
    a.f[k].forEach((n, i) => { into.f[k][i] += n; });
    a.hv[k].forEach((n, i) => { into.hv[k][i] += n; });
  }
  into.m.n += a.m.n;
  for (const [k, n] of Object.entries(a.m.g)) into.m.g[k] = (into.m.g[k] || 0) + n;
  return into;
}

/**
 * The dashboard's view of one page over a run of days: counts plus the rates the dashboard draws.
 *   scrollPct      share of views reaching 25/50/75/100
 *   dwellMsPerView average ms the price, buy button and trial link were on screen, per view
 *   hesitation     { buy, trial }: hovered views, hovered without a click, and the rate (null under 1 hover)
 */
export function summarize(path, a) {
  const pct = (n) => (a.v ? Math.round((1000 * n) / a.v) / 10 : null);
  const clicks = Object.entries(a.c).map(([target, row]) => ({ target, clicks: row[0], cells: row.slice(1) }))
    .sort((x, y) => y.clicks - x.clicks);
  const top = (o) => Object.entries(o).map(([target, n]) => ({ target, n })).sort((x, y) => y.n - x.n).slice(0, 20);
  const hes = (k) => ({ hovered: a.hv[k][0], noClick: a.hv[k][1], rate: a.hv[k][0] ? Math.round((1000 * a.hv[k][1]) / a.hv[k][0]) / 10 : null });
  return {
    page: path,
    views: a.v,
    scroll: a.s,
    scrollPct: a.s.map(pct),
    clicks: clicks.slice(0, 40),
    clickGrid: a.cg,
    rage: top(a.r),
    dead: top(a.d),
    dwellMsPerView: Object.fromEntries(KINDS.map((k) => [k, a.v ? Math.round(a.w[k] / a.v) : 0])),
    timeToFirstClick: Object.fromEntries(CLICK_KINDS.map((k) => [k, Object.fromEntries(TTFC_BUCKETS.map((b, i) => [b, a.f[k][i]]))])),
    hesitation: { buy: hes("buy"), trial: hes("trial") },
    cursor: { sampledViews: a.m.n, grid: a.m.g },
  };
}

/** Every page's summary for a list of days, most viewed first. errs ({ days, records }) counts read failures. */
export async function readBehaviour(store, days, errs = null) {
  const byPage = new Map();
  for (const day of days) {
    let listing;
    try { listing = await store.list({ prefix: `d/${day}/` }); } catch (_) { if (errs) errs.days += 1; continue; }
    for (const b of (listing && listing.blobs) || []) {
      const path = pathFromKey(b.key);
      if (!PATH_RE.test(path)) continue;
      let cur;
      try { cur = await store.get(b.key, { type: "json" }); } catch (_) { if (errs) errs.records += 1; continue; }
      addAgg(byPage.get(path) || byPage.set(path, emptyAgg()).get(path), coerceAgg(cur));
    }
  }
  return [...byPage.entries()].map(([p, a]) => summarize(p, a)).sort((x, y) => y.views - x.views);
}
