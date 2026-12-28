// The One Dollar daily Short: event classifier, narration library, number guards, motif choice and look variation.
// Pure functions, no I/O (build-one-dollar.mjs does the reading, writing and rendering).
//
// Rules (Ben, 2026-12-16):
//  - Every spoken number traces to a frozen snapshot (integer cents) or to a value derived from two snapshots (a
//    delta, a percentage, a weekly sum). The derived values are listed in ctx.allowed; the guard regex is not loosened.
//  - Gift #1 is the owner's own test gift. A gift is called a stranger's only when live.contributors > 1 and the new
//    gift is not the owner's; "people gave" is never said while contributors <= 2.
//  - Milestones are claimed only when crossed today (previous snapshot is yesterday's, below the line; today's is at or above it).
//  - No payment-processor names. Charlotte on eleven_v4 stays (narrate.py, eleven_only).
import { dayNumber, pickStats, cents, money, URL_TEXT, URL_SPOKEN, DAY_ONE } from "./script.js";
export { dayNumber, pickStats, cents, money, URL_TEXT, URL_SPOKEN, DAY_ONE };

// ---------------------------------------------------------------- small helpers
export function fnv(str) { // 32-bit FNV-1a
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h >>> 0;
}
const rng = (seed) => () => { seed = (seed + 0x6d2b79f5) >>> 0; let t = seed; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
export function shuffled(key, arr) { const r = rng(fnv(key)), a = arr.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }
const plural = (n, one, many) => (n === 1 ? one : many);
const people = (n) => `${n} ${plural(n, "person", "people")}`;
const gifts = (n) => `${n} ${plural(n, "gift", "gifts")}`;
const addDays = (d, n) => new Date(Date.parse(`${d}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
const pct = (a, b) => (b > 0 ? Math.round((100 * a) / b) : 0);
const FIELDS = ["visitors", "contributors", "grossCents", "feesCents", "netCents", "refunds"];
export const snapOf = (date, s, extra = {}) => ({ date, ...Object.fromEntries(FIELDS.map((k) => [k, s[k]])), ...extra });

/** Gifts that are the owner's own (contributor #1 is the owner's test gift). The endpoint has no owner marker, so this is an assumption: raise it
 *  (--owner-gifts or ONE_DOLLAR_OWNER_GIFTS) if the owner gives again. Strangers are only ever counted above it. */
export const OWNER_GIFTS = 1;
export const VISITOR_MILESTONES = [10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000];
export const GIFT_MILESTONES = [5, 10, 25, 50, 100, 250, 500, 1000];
const crossed = (list, from, to) => list.filter((m) => from < m && m <= to).pop() || 0;

// ---------------------------------------------------------------- context
/** snaps: frozen snapshots of earlier days (any order); today: pickStats() of today's response. Throws on an inconsistent history. */
export function buildContext(date, today, snaps = [], opts = {}) {
  const owner = Number.isInteger(opts.ownerGifts) && opts.ownerGifts >= 0 ? opts.ownerGifts : OWNER_GIFTS;
  const day = dayNumber(date);
  const prior = snaps.filter((s) => s.date < date).sort((a, b) => (a.date < b.date ? -1 : 1));
  const prev = prior.length ? prior[prior.length - 1] : null;
  const consecutive = !!prev && prev.date === addDays(date, -1);
  const series = [...prior, snapOf(date, today)];
  let delta = null;
  if (consecutive) {
    delta = { visitors: today.visitors - prev.visitors, gifts: today.contributors - prev.contributors, gross: today.grossCents - prev.grossCents, fees: today.feesCents - prev.feesCents, net: today.netCents - prev.netCents, refunds: today.refunds - prev.refunds };
    if (delta.visitors < 0) throw new Error(`visitors went down from ${prev.visitors} to ${today.visitors}: the data is not trustworthy, no video`);
    if (delta.refunds < 0) throw new Error("refunds went down: the data is not trustworthy, no video");
    if (delta.gifts < 0 && delta.refunds === 0) throw new Error(`contributors went down from ${prev.contributors} to ${today.contributors} with no refund: no video`);
  }
  // daily visitor deltas between consecutive snapshots, newest last (today included)
  const daily = [];
  for (let i = 1; i < series.length; i++) if (series[i].date === addDays(series[i - 1].date, 1)) daily.push({ date: series[i].date, visitors: series[i].visitors - series[i - 1].visitors, gifts: series[i].contributors - series[i - 1].contributors });
  const before = daily.filter((d) => d.date < date).slice(-7);
  const yesterdayDelta = consecutive && before.length && before[before.length - 1].date === prev.date ? before[before.length - 1] : null;
  const c = { date, day, today, prev, consecutive, delta, series, daily, before, yesterdayDelta, weekly: day % 7 === 0, retro: [30, 50, 100].includes(day), owner };
  c.strangers = Math.max(0, today.contributors - owner);
  c.conv = today.visitors >= 10 && c.strangers > 0 ? pct(c.strangers, today.visitors) : null; // gifts per 100 visitors, never counting the owner's own, and only once the base is not tiny
  c.week = weekBlock(c);
  return c;
}

/** The last 7 days against the 7 before, from snapshots (the launch counts as zero for the first week). null unless this is a 7th day. */
function weekBlock(c) {
  if (!c.weekly) return null;
  const at = (d) => c.series.find((s) => s.date === d);
  const zero = { visitors: 0, contributors: 0, grossCents: 0, feesCents: 0, netCents: 0, refunds: 0 };
  const startThis = c.day <= 7 ? zero : at(addDays(c.date, -7));
  const startPrev = c.day <= 7 ? null : c.day <= 14 ? zero : at(addDays(c.date, -14));
  if (!startThis) return null;
  const w = { visitors: c.today.visitors - startThis.visitors, gifts: c.today.contributors - startThis.contributors, net: c.today.netCents - startThis.netCents, index: c.day / 7 };
  w.conv = w.visitors > 0 ? pct(Math.max(0, w.gifts), w.visitors) : null;
  if (startPrev) { const p = { visitors: startThis.visitors - startPrev.visitors, gifts: startThis.contributors - startPrev.contributors }; w.prevVisitors = p.visitors; w.prevGifts = p.gifts; }
  return w;
}

// ---------------------------------------------------------------- events (priority order)
/** {id, params}. Never claims a day-over-day event unless the previous snapshot is yesterday's. */
export function classify(c) {
  const t = c.today, p = c.prev, d = c.delta;
  if (!p) {
    if (c.day === 1) return t.contributors > 0 ? { id: "first_recorded_gift", params: {} } : { id: "baseline", params: {} };
    return { id: "status", params: { reason: "no earlier snapshot" } };
  }
  if (!d) return { id: "status", params: { reason: `last snapshot is ${p.date}, not yesterday` } };
  // 1 first gift from someone who is not the owner: gift #1 is the owner's, so it needs contributors above 1 and none above 1 before
  if (p.contributors <= c.owner && t.contributors > c.owner && d.refunds === 0) return { id: "first_stranger_gift", params: { gifts: t.contributors - Math.max(c.owner, p.contributors), from: Math.max(c.owner, p.contributors) + 1 } };
  if (p.contributors === 0 && t.contributors >= 1 && t.contributors <= c.owner) return { id: "first_recorded_gift", params: {} };
  if (d.refunds > 0) return { id: "refund", params: { refunds: d.refunds } };
  const vm = crossed(VISITOR_MILESTONES, p.visitors, t.visitors);
  if (vm) return { id: "visitor_milestone", params: { milestone: vm } };
  const gm = crossed(GIFT_MILESTONES, p.contributors, t.contributors);
  if (gm) return { id: "gift_milestone", params: { milestone: gm } };
  if (c.before.length >= 3) {
    const mean = c.before.reduce((n, x) => n + x.visitors, 0) / c.before.length;
    if (d.visitors >= 5 && d.visitors > 1.5 * mean) return { id: "visitor_spike", params: { visitors: d.visitors } };
  }
  if (d.gifts > 0) return { id: "new_gift", params: { gifts: d.gifts } };
  if (d.visitors === 0) return { id: "quiet", params: {} };
  return { id: "ordinary", params: { visitors: d.visitors } };
}

/** What the first two seconds say: statement (display and spoken), the animated number, its label, and a title phrase for posts. */
export function hookFor(ev, c) {
  const t = c.today, d = c.delta || {};
  const H = {
    first_stranger_gift: { statement: ev.params.gifts > 1 ? "Strangers just gave" : "A stranger just gave", number: { value: t.contributors, fmt: "int", label: plural(t.contributors, "gift so far", "gifts so far") }, title: ev.params.gifts > 1 ? "The first gifts from strangers" : "The first gift from a stranger" },
    first_recorded_gift: { statement: "First recorded gift", number: { value: t.contributors, fmt: "int", label: plural(t.contributors, "gift", "gifts") }, title: "First recorded gift" },
    refund: { statement: "Someone asked for their dollar back", number: { value: ev.params.refunds, fmt: "int", label: plural(ev.params.refunds, "refund today", "refunds today") }, title: "Someone asked for their dollar back" },
    visitor_milestone: { statement: "Visitor milestone", number: { value: ev.params.milestone, fmt: "int", label: "visitors" }, title: `${ev.params.milestone} visitors` },
    gift_milestone: { statement: "Gift milestone", number: { value: ev.params.milestone, fmt: "int", label: "gifts" }, title: `${ev.params.milestone} gifts` },
    visitor_spike: { statement: "A busy day", number: { value: ev.params.visitors, fmt: "plus", label: "new visitors today" }, title: "A busy day" },
    new_gift: { statement: d.gross === 100 * d.gifts ? plural(d.gifts, "Another dollar entered the experiment", "More dollars entered the experiment") : plural(d.gifts, "Another gift entered the experiment", "More gifts entered the experiment"), number: { value: d.gifts, fmt: "plus", label: plural(d.gifts, "new gift today", "new gifts today") }, title: plural(d.gifts, "Another gift arrived", "More gifts arrived") },
    ordinary: { statement: plural(d.visitors, "One new visitor, no new gifts", `${d.visitors} new visitors, no new gifts`), number: { value: d.visitors, fmt: "plus", label: plural(d.visitors, "new visitor today", "new visitors today") }, title: plural(d.visitors, "One new visitor, no new gifts", `${d.visitors} new visitors, no new gifts`) },
    quiet: { statement: "Another day. The experiment continues.", number: { value: c.day, fmt: "day", label: "days" }, title: "A quiet day" },
    status: { statement: "The experiment continues.", number: { value: c.day, fmt: "day", label: "days" }, title: "Where the count stands" },
    baseline: { statement: "The experiment begins.", number: { value: c.day, fmt: "day", label: "day" }, title: "The experiment begins" },
  };
  const h = { ...H[ev.id] };
  if (c.weekly && c.week && !["first_stranger_gift", "refund"].includes(ev.id)) { // the 7th day leads with the look-back
    h.statement = `Week ${c.week.index} in numbers`; h.number = { value: c.week.visitors, fmt: "int", label: plural(c.week.visitors, "visitor this week", "visitors this week") }; h.title = `Week ${c.week.index} in numbers`; h.weekly = true;
  }
  h.spoken = h.weekly ? h.statement : ev.id === "quiet" ? "Nothing new today" : ev.id === "ordinary" ? `${ev.params.visitors} new ${plural(ev.params.visitors, "visitor", "visitors")} today` : h.statement.replace(/\.$/, ""); // quiet days: the card shows "Another day." too, only the short half is spoken (15-18 s)
  return h;
}

// ---------------------------------------------------------------- motifs
export const MOTIFS = { A: "jar", B: "ledger", C: "timeline", D: "counter", E: "field" };
export function eligible(c) {
  return { A: c.today.netCents > 0, B: c.series.length >= 1, C: c.series.length >= 3, D: true, E: c.today.visitors > 0 };
}
export function chooseMotif(ev, c, hookWeekly = false) {
  const ok = eligible(c), key = `${c.date}|${ev.id}`;
  const prefs = { first_stranger_gift: ["E"], first_recorded_gift: ["E"], refund: ["B"], visitor_spike: ["C", "E"], gift_milestone: ["A", "D"], visitor_milestone: ["E"], quiet: shuffled(key, ["C", "B"]), ordinary: ["D"], new_gift: ["D"], status: ["D"], baseline: ["D"] }[ev.id] || ["D"];
  const order = hookWeekly ? ["C", "B", "D"] : prefs;
  const m = [...order, "D"].find((k) => ok[k]);
  return { motif: m, name: MOTIFS[m], why: `${ev.id}${hookWeekly ? " (weekly)" : ""} -> ${m}` };
}

/** Deterministic variation from hash(date + event): never random between renders of the same episode. */
export function variationFor(date, evId) {
  const h = fnv(`${date}|${evId}`), pick = (list, shift) => list[(h >>> shift) % list.length];
  return {
    hash: h.toString(16),
    palette: pick(["violet", "ember", "teal", "dusk"], 0),
    transition: pick(["slide", "fade", "wipe"], 3),
    layout: pick(["center", "left"], 6),
    camera: pick(["zoom-in", "zoom-out", "drift-left", "drift-right"], 9),
  };
}

const shortDate = (d) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
/** Only values that exist in snapshots go into a motif: no placeholder points, no padding rows. */
export function motifData(motif, c) {
  const t = c.today, p = c.prev;
  if (motif === "D") return { rows: [{ label: "Visitors", from: p ? p.visitors : 0, to: t.visitors, fmt: "int" }, { label: "Gifts", from: p ? p.contributors : 0, to: t.contributors, fmt: "int" }, { label: "Kept after fees", from: p ? p.netCents : 0, to: t.netCents, fmt: "money" }], sinceLaunch: !p };
  if (motif === "E") { const unit = t.visitors <= 120 ? 1 : t.visitors <= 600 ? 5 : t.visitors <= 3000 ? 25 : 100; const n = Math.ceil(t.visitors / unit); return { unit, dots: n, visitors: t.visitors, gifts: Math.min(t.contributors, n), newVisitors: c.delta ? c.delta.visitors : null, newGifts: c.delta ? Math.max(0, c.delta.gifts) : null }; }
  if (motif === "A") { const per = t.netCents <= 240 ? 1 : t.netCents <= 1200 ? 5 : t.netCents <= 6000 ? 25 : 100; return { coins: Math.floor(t.netCents / per), perCoin: per, netCents: t.netCents, removed: c.delta && c.delta.refunds > 0 ? Math.abs(Math.min(0, c.delta.net)) / per : 0 }; }
  if (motif === "C") return { points: c.series.slice(-14).map((s, i, a) => ({ date: s.date, label: shortDate(s.date), visitors: s.visitors, gifts: s.contributors, gift: i > 0 && s.contributors > a[i - 1].contributors })), };
  if (motif === "B") {
    const rows = [];
    c.series.forEach((s, i) => {
      const q = c.series[i - 1], consecutive = q && s.date === addDays(q.date, 1);
      const from = q || { visitors: 0, contributors: 0, netCents: 0, refunds: 0 };
      rows.push({ label: i === 0 ? `To ${shortDate(s.date)}` : consecutive ? shortDate(s.date) : `${shortDate(q.date)} to ${shortDate(s.date)}`, visitors: s.visitors - from.visitors, gifts: Math.max(0, s.contributors - from.contributors + (s.refunds - from.refunds)), net: s.netCents - from.netCents, reversal: false });
      if (s.refunds > from.refunds) rows.push({ label: "Refund recorded", visitors: 0, gifts: -(s.refunds - from.refunds), net: 0, reversal: true });
    });
    const keep = rows.slice(-7);
    return { rows: keep, earlier: rows.length - keep.length };
  }
  return {};
}

// ---------------------------------------------------------------- narration library
const STYLES = ["documentary", "analytical", "conversational"];
const lead = { documentary: "doc", analytical: "ana", conversational: "conv" };

/** The fixed opener every episode speaks first (Ben, 2026-12-16). The only place "a million" may be spoken or shown. */
export const openerLine = (day) => `Day ${day} of trying to make a million dollars, one dollar at a time.`;
export const OPENER_TITLE = (day) => `Day ${day} of trying to make $1,000,000, one dollar at a time`;
/** "$0.67 of $1,000,000": the snapshot's net, truncated to the cent (never rounded up); null when there is nothing honest to show. */
export const progressLine = (netCents) => (Number.isInteger(netCents) && netCents >= 0 ? `$${Math.floor(netCents / 100).toLocaleString("en-US")}.${String(netCents % 100).padStart(2, "0")} of $1,000,000` : null);
const QUIET_WORDS = 34; // opener 14 + event beat + totals + closing name: 15-18 s

/** The event beat: the second spoken line, short. The fixed opener already says the day. */
const HOOKS = {
  documentary: [(c, h) => `${h.spoken}.`, (c, h) => `Today. ${h.spoken}.`, (c, h) => `The update. ${h.spoken}.`],
  analytical: [(c, h) => `Update. ${h.spoken}.`, (c, h) => `Latest. ${h.spoken}.`, (c, h) => `${h.spoken}.`],
  conversational: [(c, h) => `Okay. ${h.spoken}.`, (c, h) => `Right. ${h.spoken}.`, (c, h) => `So. ${h.spoken}.`],
};

const visToday = (c, s) => {
  const v = c.delta.visitors;
  if (v === 0) return ["No new visitors today.", "Nobody new stopped by today.", "No one new visited today."][s];
  return [`${people(v)} visited today.`, `${v} new ${plural(v, "visitor", "visitors")} since yesterday.`, `${people(v)} stopped by today.`][s];
};
const cmpYesterday = (c) => (c.yesterdayDelta && c.yesterdayDelta.visitors > 0 ? ` Yesterday brought ${c.yesterdayDelta.visitors}.` : "");

/** Daily observation variants per style. Each returns text or null when it does not apply (no day-over-day facts). */
function observations(ev, c, h) {
  const t = c.today, d = c.delta, s = (i) => i;
  if (c.weekly && c.week && h.weekly) {
    const w = c.week, cmp = w.prevVisitors !== undefined ? ` The week before had ${w.prevVisitors}.` : "";
    const conv = "";
    return {
      documentary: [`This week, ${people(w.visitors)} visited and ${gifts(Math.max(0, w.gifts))} arrived.${cmp}`, `Seven days in: ${w.visitors} ${plural(w.visitors, "visit", "visits")}, ${gifts(Math.max(0, w.gifts))}, and ${cents(Math.max(0, w.net))} kept.${cmp}`],
      analytical: [`Week ${w.index}: ${w.visitors} visitors, ${gifts(Math.max(0, w.gifts))}, ${cents(Math.max(0, w.net))} kept.${cmp}${conv}`, `Over the last 7 days, ${w.visitors} visitors and ${gifts(Math.max(0, w.gifts))}.${cmp}${conv}`],
      conversational: [`Here is the week. ${people(w.visitors)} visited, and ${gifts(Math.max(0, w.gifts))} came in.${cmp}`, `This week ${w.visitors} ${plural(w.visitors, "visit", "visits")}, ${gifts(Math.max(0, w.gifts))}, ${cents(Math.max(0, w.net))} kept.${cmp}`],
    };
  }
  const E = ev.id;
  if (E === "first_recorded_gift" || E === "baseline") {
    const first = E === "baseline" ? ["The counter is at zero gifts.", "No gifts yet.", "No gifts so far."] : ["One gift is on the books.", "The count starts with one gift.", "One gift has been recorded."];
    return { documentary: [first[0], first[1]], analytical: [first[2] || first[0], first[1]], conversational: [first[1], first[0]] };
  }
  if (!d) { // gap in the snapshots: say where the count stands, never what changed today
    return { documentary: ["The count is taken once a day.", "Here is where the count stands."], analytical: ["Current count below.", "Current totals follow."], conversational: ["Here is where things stand.", "Here is the count right now."] };
  }
  if (E === "first_stranger_gift") {
    const n = t.contributors, f = ev.params.from, many = ev.params.gifts > 1; // the hook already said it: the observation adds the gift number, not the same words
    if (many) return { documentary: [`Gifts number ${f} through ${n} did not come from the owner. ${visToday(c, 0)}`, `For the first time, people other than the owner gave: gifts ${f} through ${n}.`], analytical: [`Gifts ${f} through ${n}, none of them the owner's. ${visToday(c, 1)}`, `New gifts, numbers ${f} through ${n}, not the owner's.`], conversational: [`Those are gifts ${f} through ${n}, and none came from us. ${visToday(c, 2)}`, `Gifts ${f} through ${n}, from people we do not know. ${visToday(c, 2)}`] };
    return { documentary: [`Gift number ${n} is the first that did not come from the owner. ${visToday(c, 0)}`, `For the first time, someone other than the owner gave: gift number ${n}.`], analytical: [`Gift number ${n}, and it is not the owner's. ${visToday(c, 1)}`, `New gift, number ${n}, not the owner's.`], conversational: [`That is gift number ${n}, and it did not come from us. ${visToday(c, 2)}`, `Gift number ${n}, from someone we do not know. ${visToday(c, 2)}`] };
  }
  if (E === "refund") {
    const r = ev.params.refunds;
    return { documentary: [`${r} ${plural(r, "gift was", "gifts were")} refunded today. ${visToday(c, 0)}`, `A refund came through, ${r} in all today. ${visToday(c, 0)}`], analytical: [`Refunds today: ${r}. ${visToday(c, 1)}`, `${r} ${plural(r, "refund", "refunds")} recorded today. ${visToday(c, 1)}`], conversational: [`A refund came through, ${r} in all today. ${visToday(c, 2)}`, `${r} ${plural(r, "gift", "gifts")} went back today. ${visToday(c, 2)}`] };
  }
  if (E === "visitor_milestone") {
    const m = ev.params.milestone;
    return { documentary: [`${people(m)} have now visited. ${visToday(c, 0)}`, `The visitor count passed ${m} today. ${visToday(c, 0)}`], analytical: [`Visitors crossed ${m} today. ${visToday(c, 1)}`, `Milestone: ${m} visitors. ${visToday(c, 1)}`], conversational: [`We just passed ${m} visitors. ${visToday(c, 2)}`, `That is ${m} people who have visited. ${visToday(c, 2)}`] };
  }
  if (E === "gift_milestone") {
    const m = ev.params.milestone;
    return { documentary: [`The ${m}th gift arrived. ${visToday(c, 0)}`, `Gifts reached ${m} today. ${visToday(c, 0)}`], analytical: [`Gifts crossed ${m} today. ${visToday(c, 1)}`, `Milestone: ${m} gifts. ${visToday(c, 1)}`], conversational: [`That is ${m} gifts now. ${visToday(c, 2)}`, `We hit ${m} gifts. ${visToday(c, 2)}`] };
  }
  if (E === "visitor_spike") {
    return { documentary: [`${people(d.visitors)} visited today, well above the recent days.`, `Today was busier than usual, with ${d.visitors} ${plural(d.visitors, "visitor", "visitors")}.`], analytical: [`${d.visitors} visitors today, well above the recent average.`, `Visitors jumped to ${d.visitors} today.`], conversational: [`Busy day. ${people(d.visitors)} showed up.`, `${d.visitors} ${plural(d.visitors, "visitor", "visitors")} today, more than usual.`] };
  }
  if (E === "new_gift") {
    const g = d.gifts;
    return { documentary: [`${gifts(g)} arrived today. ${visToday(c, 0)}`, `Today brought ${gifts(g)}. ${visToday(c, 0)}`], analytical: [`New gifts today: ${g}. ${visToday(c, 1)}`, `${gifts(g)} recorded today. ${visToday(c, 1)}`], conversational: [`${gifts(g)} came in today. ${visToday(c, 2)}`, `We got ${gifts(g)} today. ${visToday(c, 2)}`] };
  }
  if (E === "ordinary") { // the hook already said how many new visitors: the observation is about the gifts
    return { documentary: [`No new gifts today.${cmpYesterday(c)}`, `Nobody gave today.${cmpYesterday(c)}`.replace("Nobody gave", "No one gave")], analytical: [`New gifts: 0.${cmpYesterday(c)}`, `No gifts today.${cmpYesterday(c)}`], conversational: [`No new gifts, though.${cmpYesterday(c)}`, `Nothing new in gifts.${cmpYesterday(c)}`] };
  }
  if (E === "quiet") { // short on purpose: the whole episode runs 15-18 s
    return { documentary: ["Nothing changed today.", "The count did not move today.", "No new visitors, no new gifts."], analytical: ["No movement in the numbers today.", "Change since yesterday: none.", "New visitors: 0. New gifts: 0."], conversational: ["Quiet one today.", "Nothing moved today.", "Not a visitor, not a gift."] };
  }
  return { documentary: ["Here is where the count stands."], analytical: ["Current totals follow."], conversational: ["Here is where things stand."] };
}

const cumTotals = (c) => {
  const t = c.today;
  const gifts_ = t.contributors === 0 ? "No gifts yet." : t.contributors === 1 ? "1 gift so far." : `${t.contributors} gifts so far, ${cents(t.grossCents)} in all.`;
  const fees = t.contributors > 0 ? ` Payment fees took ${cents(t.feesCents)}, and ${cents(t.netCents)} was kept.` : "";
  const refunds = t.refunds > 0 ? ` ${t.refunds} ${plural(t.refunds, "gift was", "gifts were")} refunded.` : "";
  return { gifts_, fees, refunds };
};
function cumulatives(ev, c) {
  const t = c.today, { gifts_, fees, refunds } = cumTotals(c), short = ev.id === "quiet";
  const conv = c.conv !== null && t.contributors > 0 ? ` Not counting the owner's own, that is ${c.conv} ${plural(c.conv, "gift", "gifts")} for every 100 visitors.` : "";
  if (short) {
    const g = t.contributors === 0 ? "No gifts yet." : `${gifts(t.contributors)}.`;
    return { documentary: [`So far, ${t.visitors} ${plural(t.visitors, "visit", "visits")}. ${g}${refunds}`, `${t.visitors} ${plural(t.visitors, "visit", "visits")} in all. ${g}`], analytical: [`Totals: ${t.visitors} visitors. ${g}`, `Running total: ${t.visitors} visitors. ${g}`], conversational: [`${t.visitors} ${plural(t.visitors, "visitor", "visitors")} so far. ${g}`, `That is ${t.visitors} ${plural(t.visitors, "visit", "visits")} and ${t.contributors === 0 ? "no gifts" : gifts(t.contributors)} so far.`] };
  }
  return {
    documentary: [`${people(t.visitors)} ${plural(t.visitors, "has", "have")} visited. ${gifts_}${fees}${refunds}`, `So far, ${t.visitors} ${plural(t.visitors, "visit", "visits")}. ${gifts_}${fees}${refunds}`],
    analytical: [`Totals: ${t.visitors} visitors. ${gifts_}${fees}${refunds}${conv}`, `Running total, ${t.visitors} visitors. ${gifts_}${fees}${refunds}${conv}`],
    conversational: [`All together, ${people(t.visitors)} ${plural(t.visitors, "has", "have")} visited. ${gifts_}${fees}${refunds}${conv}`, `So that is ${t.visitors} ${plural(t.visitors, "visitor", "visitors")} so far. ${gifts_}${fees}${refunds}`],
  };
}

/** The share line (spoken at the end on busy days, written on the card every day): rotated, never engagement bait, no promise. */
export const SHARE_LINES = ["Send this to someone who would give a dollar.", "Know someone who would give a dollar? Send them this.", "Send this to a friend who likes odd experiments.", "Pass this to someone who would try a dollar."];
/** The disclosure, spoken once per episode (FTC: inside the video). The short form keeps quiet days at 15-18 s. */
export const DISCLOSURE = /my company, not a charity/i;
const DISC = ["This is my company, not a charity.", "It is my company, not a charity.", "My company, not a charity."];
const DISC_SHORT = ["My company, not a charity."];
/** Written on the closing card, every day. */
export const DISCLOSURE_CARD = "A company, not a charity. Gifts are not tax deductible.";
/** The persistent strip: the day, the snapshot's gift count and the current gift milestone (100, then 1,000, 10,000 ...). */
export const GIFT_TARGETS = [100, 1000, 10000, 100000, 1000000];
export const giftTarget = (gifts) => GIFT_TARGETS.find((t) => gifts < t) ?? 1000000;
export function arcFor(day, gifts) {
  const target = giftTarget(gifts), name = day <= 10 ? "The first 100" : day <= 20 ? "The first 1,000" : day <= 30 ? "What 30 days made" : null;
  return { day, gifts, target, name, line: `Day ${day} \u00b7 ${gifts.toLocaleString("en-US")} of ${target.toLocaleString("en-US")} ${gifts === 1 && target === 1 ? "gift" : "gifts"}` };
}

const norm = (s) => s.replace(/\d+/g, "#").toLowerCase();
/** Picks one episode's narration: a style, then one variant per part, honouring the anti-repetition rules.
 *  history: earlier episodes [{date, style, ids, opening, text}] (newest last). Returns scenes plus the record to store. */
export function pickNarration(ev, c, hook, history = [], ok = () => true) {
  const past = history.filter((e) => e.date < c.date).sort((a, b) => (a.date < b.date ? -1 : 1));
  const last = past[past.length - 1], last7 = past.slice(-7), last14 = past.slice(-14);
  const obsAll = observations(ev, c, hook), cumAll = cumulatives(ev, c);
  const recent = past.slice(-2).map((e) => e.style);
  const order = shuffled(`${c.date}|${ev.id}|style`, STYLES).sort((a, b) => recent.lastIndexOf(a) - recent.lastIndexOf(b)); // least recently used first
  const quietShare = shuffled(`${c.date}|share`, SHARE_LINES).find((x) => x !== (last || {}).share) || SHARE_LINES[0]; // quiet days: written on the card only
  const quietEv = !hook.weekly && ["quiet", "status", "baseline"].includes(ev.id);
  const gen = (quietDay) => { // quietDay: short wording, at most 30 spoken words (15-18 s); a day whose facts do not fit falls back to the full wording
  const cands = [];
  for (const style of order) {
    const hs = HOOKS[style], os = quietDay ? [""] : obsAll[style], cs = cumAll[style], ls = quietDay ? [quietShare] : SHARE_LINES, ds = quietDay ? DISC_SHORT : DISC;
    const combos = [];
    hs.forEach((_, hi) => os.forEach((_, oi) => cs.forEach((_, ci) => ls.forEach((_, li) => ds.forEach((_, di) => combos.push([hi, oi, ci, li, di]))))));
    const wc = ([hi, oi, ci, li, di]) => hs[hi](c, hook).split(" ").length + os[oi].split(" ").length + cs[ci].split(" ").length + ds[di].split(" ").length;
    const ordered = shuffled(`${c.date}|${ev.id}|${style}`, combos);
    if (quietDay) ordered.sort((x, y) => wc(x) - wc(y)); // quiet days run 15-18 s: the shortest wordings first (stable, so the hash still orders ties)
    for (const [hi, oi, ci, li, di] of ordered) {
      const code = lead[style], ids = [`${code}.hook.${hi}`, (quietDay ? `${code}.obs.none` : `${code}.obs.${ev.id}.${oi}`), `${code}.cum.${ci}`, `${code}.disc.${di}`, quietDay ? `${code}.close.card` : `${code}.close.${li}`];
      const scenes = [{ key: "open", narration: openerLine(c.day) }, { key: "hook", narration: hs[hi](c, hook) }, ...(quietDay ? [] : [{ key: "obs", narration: os[oi] }]), { key: "cum", narration: cs[ci] }, { key: "disc", narration: ds[di] }, { key: "url", narration: quietDay ? "purplelink dot L L C." : `${ls[li]} purplelink dot L L C.`, urlLead: ls[li], share: ls[li] }];
      if (quietDay && scenes.map((x) => x.narration).join(" ").split(/\s+/).length > QUIET_WORDS) continue; // quiet days: 15-18 s means at most 30 spoken words
      if (!ok(scenes)) continue; // a wording the guards refuse for today's numbers is skipped, never spoken
      cands.push({ style, ids, scenes, short: quietDay, structure: ids.join("|"), opening: norm(scenes[1].narration), text: norm(scenes.slice(1).map((s) => s.narration).join(" ")) });
    }
  }
  return cands;
  };
  const noRepeat = (k) => (x) => !k.some((e) => e.structure === x.structure || e.text === x.text);
  const okOpening = (x) => !last || (x.ids[0] !== (last.ids || [])[0] && x.opening !== last.opening && x.scenes[x.scenes.length - 1].share !== last.share); // the event beat is rotated, and so is the share line (the fixed opener is exempt)
  const choose = (cands) => cands.find((x) => okOpening(x) && noRepeat(last14)(x)) || cands.find((x) => okOpening(x) && noRepeat(last7)(x));
  const pick = (quietEv && choose(gen(true))) || choose(gen(false));
  if (!pick) throw new Error("no narration variant satisfies the anti-repetition rules");
  return { ...pick, short: !!pick.short, record: { date: c.date, share: pick.scenes[pick.scenes.length - 1].share, style: pick.style, ids: pick.ids, structure: pick.structure, opening: pick.opening, text: pick.text } };
}

// ---------------------------------------------------------------- guards
/** Numbers a narration may speak: the day, the snapshot fields, and values derived from the snapshots (listed here, not guessed). */
export function allowedNumbers(c, ev) {
  const t = c.today, ok = new Set([c.day, t.visitors, t.contributors, t.refunds, 7, 100]);
  for (const x of [t.feesCents, t.netCents, t.grossCents]) { ok.add(Math.floor(x / 100)); ok.add(x % 100); ok.add(x); }
  if (c.delta) for (const [k, v] of Object.entries(c.delta)) { ok.add(Math.abs(v)); if (["gross", "fees", "net"].includes(k)) { ok.add(Math.floor(Math.abs(v) / 100)); ok.add(Math.abs(v) % 100); } }
  if (c.yesterdayDelta) ok.add(c.yesterdayDelta.visitors);
  if (c.conv !== null) ok.add(c.conv);
  if (ev.params && ev.params.milestone) ok.add(ev.params.milestone);
  if (ev.params && ev.params.from) ok.add(ev.params.from);
  if (c.week) { const w = c.week; for (const v of [w.visitors, w.gifts, w.net, w.index, w.conv, w.prevVisitors, w.prevGifts]) if (Number.isFinite(v)) ok.add(Math.abs(v)); ok.add(Math.floor(Math.max(0, w.net) / 100)); ok.add(Math.max(0, w.net) % 100); }
  return ok;
}
const PROCESSORS = /stripe|buy ?me ?a ?coffee|\bbmc\b|paypal|apple pay|google pay|\bsquare\b/i;
/** Problems in a set of scenes (empty when clean). */
export function checkScenes(scenes, c, ev) {
  const ok = allowedNumbers(c, ev), bad = [], t = c.today;
  for (const sc of scenes) {
    if (sc.key === "open") { if (sc.narration !== openerLine(c.day)) bad.push("open: the fixed opener was altered"); continue; } // the only line that may say a million
    if (/\bmillion\b/i.test(sc.narration)) bad.push(`${sc.key}: a million is spoken outside the fixed opener`);
    if (sc.key !== "disc" && /\b(charity|charitable|prizes?|raffles?|lottery|giveaway|win|wins|winner|tax|deductible|donat\w*|guarantee\w*|invest\w*|returns?|profit\w*|becomes?|multipl\w+|double[sd]?|rewards?|perks?)\b/i.test(sc.narration)) bad.push(`${sc.key}: a promise, prize, charity or return word`);
    if (/\b(like (if|this)|comment below|smash|follow (me|for))\b/i.test(sc.narration)) bad.push(`${sc.key}: engagement bait`);
    const text = sc.narration.replace(URL_SPOKEN, "").replace("purplelink dot L L C", "");
    for (const m of text.match(/\d+/g) || []) if (!ok.has(Number(m))) bad.push(`${sc.key}: number ${m} is not in the snapshot or derived from it`);
    if (ev.id !== "first_stranger_gift" && t.contributors <= c.owner + 1 && /\b(people|strangers|someone|anyone|donors?|supporters?|folks|everyone)\b[^.]*\b(gave|given|donated|paid|giving)\b/i.test(text)) bad.push(`${sc.key}: implies people gave while contributors <= ${c.owner + 1}`);
    if (/for every 100 visitors/i.test(text) && !(t.contributors > c.owner)) bad.push(`${sc.key}: a gifts-per-visitor rate that would count only the owner's own gift`);
    if (/\bstrangers?\b|\bsomeone (we do not know|other than the owner)\b/i.test(text) && ev.id !== "first_stranger_gift") bad.push(`${sc.key}: calls a gift a stranger's outside the first-stranger-gift event`);
    if (/\bstrangers?\b/i.test(text) && !(t.contributors > c.owner)) bad.push(`${sc.key}: stranger claim while contributors <= 1`);
    if (PROCESSORS.test(text)) bad.push(`${sc.key}: names a payment processor`);
    if (!c.delta && /\b(today|yesterday|since yesterday|new)\b/i.test(text)) bad.push(`${sc.key}: a day-over-day claim without yesterday's snapshot`);
    if (/\bday ([0-9]+)\b/i.test(text)) for (const m of text.matchAll(/\bday ([0-9]+)\b/gi)) if (Number(m[1]) !== c.day) bad.push(`${sc.key}: wrong day number ${m[1]}`);
  }
  return bad;
}

// ---------------------------------------------------------------- the whole episode
/** Everything the renderer and the posters need, or a thrown Error (no video). */
export function planEpisode(date, rawStats, snaps, history, opts = {}) {
  const today = pickStats(rawStats);
  const c = buildContext(date, today, snaps, opts);
  const ev = classify(c), hook = hookFor(ev, c);
  const m = chooseMotif(ev, c, !!hook.weekly), nar = pickNarration(ev, c, hook, history, (sc) => checkScenes(sc, c, ev).length === 0);
  const problems = checkScenes(nar.scenes, c, ev);
  { const disc = nar.scenes.filter((x) => x.key === "disc"); if (disc.length !== 1 || !DISCLOSURE.test(disc[0].narration)) problems.push("disc: the 'my company, not a charity' disclosure must be spoken exactly once"); }
  if (!nar.scenes[0] || nar.scenes[0].key !== "open") problems.push("open: the fixed opener is not the first scene");
  if (hook.statement && /stranger/i.test(hook.statement) && ev.id !== "first_stranger_gift") problems.push("hook: stranger claim outside the first-stranger-gift event");
  if (problems.length) throw new Error(`script check failed:\n${problems.join("\n")}`);
  const quiet = nar.short;
  return { date, day: c.day, opener: { line: openerLine(c.day), progress: progressLine(today.netCents) }, arc: arcFor(c.day, today.contributors), share: nar.scenes[nar.scenes.length - 1].share, disclosure: DISCLOSURE_CARD, event: ev, hook, today, prev: c.prev, delta: c.delta, motif: m, motifData: motifData(m.motif, c), variation: variationFor(date, ev.id), style: nar.style, scenes: nar.scenes, narrationText: nar.scenes.map((s) => s.narration).join(" "), record: nar.record, quiet, weekly: !!hook.weekly, retro: c.retro, conv: c.conv };
}

// ---------------------------------------------------------------- platform text (links are filled in by the poster)
const LINKS = "{link:youtube}";
export function platformTexts(p) {
  const t = p.today, first = OPENER_TITLE(p.day), opener = openerLine(p.day);
  const full = `${first}: ${p.hook.title}`, title = full.length <= 100 ? full : first;
  const obs = (p.scenes.find((s) => s.key === "obs") || p.scenes.find((s) => s.key === "cum")).narration;
  const kept = `$${(t.netCents / 100).toFixed(2)}`;
  const tags = "#OneDollarExperiment #SocialExperiment #Transparency";
  const arcText = `${p.arc ? `${p.arc.name ? `${p.arc.name}: ` : ""}${p.arc.gifts} of ${p.arc.target.toLocaleString("en-US")} gifts.` : ""}`.trim();
  const observation = obs.replace(/\s+/g, " ").trim();
  const factsLine = `Daily experiment update, Day ${p.day}. ${t.visitors} ${plural(t.visitors, "visitor", "visitors")}, ${gifts(t.contributors)}, ${kept} retained.`;
  return {
    youtube: { title, description: `${opener} ${observation}\n\n${factsLine} ${arcText}\n\nThis is my company, not a charity. Gifts are not tax deductible.\n\n${LINKS}\n\n${tags}\n` },
    instagram: { note: "built by the social pipeline from the YouTube title and description (Link in bio)", intended: `${opener} ${observation} Follow the experiment as it unfolds.\n\n${tags}` },
    facebook: { note: "the same Reel through the social pipeline, with the tagged link", intended: factsLine },
    tiktok: { caption: `${opener} ${p.hook.title}. Would you give $1 and get absolutely nothing? {link:tiktok} #OneDollarExperiment #SocialExperiment` },
  };
}
