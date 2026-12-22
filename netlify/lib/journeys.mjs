/**
 * Ordered journeys on purplelink.llc, read from the event records track.mjs already stores. Pure: records in, totals
 * out. Nothing new is collected for it.
 *
 * Only browsers with a visitor cookie have a journey (cs "granted" or "implied", which is when a record carries cid): one
 * that declined, or that sends Do Not Track or Global Privacy Control, is counted in coverage and nowhere else. This
 * replaces guessing by the daily address hash (journeysOf in stats.mjs), where two people on one Wi-Fi look like one.
 *
 * A session ends after 30 minutes without an event. The report holds counts only: no visitor code, no times, and a move
 * or path made fewer than MIN_LISTED times is counted in the totals but not listed, so no one visit can be read back.
 */
export const SESSION_GAP_MS = 30 * 60 * 1000;
export const MIN_LISTED = 2;
const OUTCOMES = ["product", "trial", "checkout", "purchase"];
const TRIAL_RE = /_?trial_download$/;
// Pages a paid checkout returns to (successPath in functions/checkout.mjs). They can also be opened by hand, so a visit
// counts as a purchase only after a checkout click by the same browser.
export const PAID_PAGE_RE = /\/(?:success|upload|setup)\/$|^\/tools\/cover-letter\/compose\/$/;

const clean = (p) => String(p || "/").split(/[?#]/)[0].replace(/\/index\.html$/, "/").slice(0, 200) || "/";
const isTrial = (r) => TRIAL_RE.test(r.type || "") || r.meta === "guide_mtx_trial";
const add = (o, k, n = 1) => { o.set(k, (o.get(k) || 0) + n); };
const top = (m, n, shape) => [...m.entries()].filter(([, c]) => c >= MIN_LISTED)
  .sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, n).map(([k, c]) => shape(k, c));

export function journeyReport(records, { kindOf, productOf }) {
  const byBrowser = new Map();
  const coverage = { pageviews: 0, withCode: 0 };
  for (const r of records) {
    if (!r || !Number.isFinite(r.ts)) continue;
    const ok = !!r.cid && (r.cs === "granted" || r.cs === "implied");
    if (r.type === "pageview") { coverage.pageviews++; if (ok) coverage.withCode++; }
    if (ok) (byBrowser.get(r.cid) || byBrowser.set(r.cid, []).get(r.cid)).push(r);
  }
  const totals = { browsers: 0, sessions: 0, onePage: 0, returningBrowsers: 0, turnedBack: 0, ...Object.fromEntries(OUTCOMES.map((k) => [k, 0])) };
  const checkout = { browsers: 0, bought: 0, sameSession: 0, laterSession: 0, notSeen: 0 };
  const kinds = new Map(), entries = new Map(), moves = new Map(), paths = new Map(), backs = new Map(), exits = new Map(), before = new Map();
  const entryRow = (m, k) => m.get(k) || m.set(k, { sessions: 0, ...Object.fromEntries(OUTCOMES.map((o) => [o, 0])) }).get(k);

  for (const events of byBrowser.values()) {
    events.sort((a, b) => a.ts - b.ts);
    const sessions = [];
    for (const e of events) {
      const cur = sessions[sessions.length - 1];
      if (cur && e.ts - cur[cur.length - 1].ts <= SESSION_GAP_MS) cur.push(e); else sessions.push([e]);
    }
    let clicked = -1, bought = -1, counted = 0;   // session index of the first checkout click and of the purchase
    sessions.forEach((evs, si) => {
      const views = [];
      const did = { product: false, trial: false, checkout: false, purchase: false };
      for (const e of evs) {
        if (e.type === "pageview") {
          const p = clean(e.path);
          if (views[views.length - 1] !== p) views.push(p);     // a reload is not a move
          if (productOf(p) && !PAID_PAGE_RE.test(p)) did.product = true;
          if (clicked >= 0 && bought < 0 && PAID_PAGE_RE.test(p)) { did.purchase = true; bought = si; }
        } else if (e.type === "checkout_click") {
          did.checkout = true;
          if (clicked < 0) { clicked = si; if (views.length > 1) add(before, `${views[views.length - 2]}\n${views[views.length - 1]}`); }
        } else if (isTrial(e)) did.trial = true;
      }
      if (!views.length) return;                                // events only (a tab left open): no path to report
      counted++;
      totals.sessions++;
      if (views.length === 1) totals.onePage++;
      for (const row of [entryRow(kinds, kindOf(views[0])), entryRow(entries, views[0])]) {
        row.sessions++;
        for (const o of OUTCOMES) if (did[o]) row[o]++;
      }
      for (const o of OUTCOMES) if (did[o]) totals[o]++;
      add(exits, views[views.length - 1]);
      let back = false;
      for (let i = 1; i < views.length; i++) {
        add(moves, `${views[i - 1]}\n${views[i]}`);
        if (i < 2) continue;
        if (views[i] === views[i - 2]) { back = true; add(backs, `${views[i - 2]}\n${views[i - 1]}`); }
        else add(paths, views.slice(i - 2, i + 1).join("\n"));
      }
      if (back) totals.turnedBack++;
    });
    if (counted) totals.browsers++;
    if (counted > 1) totals.returningBrowsers++;
    if (clicked >= 0) {
      checkout.browsers++;
      if (bought < 0) checkout.notSeen++;
      else { checkout.bought++; checkout[bought === clicked ? "sameSession" : "laterSession"]++; }
    }
  }
  const pair = (k, n) => { const [from, to] = k.split("\n"); return { from, to, n }; };
  return {
    coverage, totals, checkout,
    entryKinds: Object.fromEntries([...kinds.entries()].sort((a, b) => b[1].sessions - a[1].sessions)),
    entryPages: [...entries.entries()].filter(([, r]) => r.sessions >= MIN_LISTED)
      .sort((a, b) => b[1].sessions - a[1].sessions || (a[0] < b[0] ? -1 : 1)).slice(0, 25).map(([page, r]) => ({ page, ...r })),
    moves: top(moves, 40, pair),
    paths: top(paths, 20, (k, n) => ({ pages: k.split("\n"), n })),
    turnBacks: top(backs, 15, (k, n) => { const [page, visited] = k.split("\n"); return { page, visited, n }; }),
    lastPages: top(exits, 20, (page, n) => ({ page, n })),
    beforeCheckout: top(before, 15, pair),
  };
}
