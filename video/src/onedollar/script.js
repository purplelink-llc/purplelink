// The One Dollar live-counter Short: day number and narration, built only from the public stats endpoint
// (https://purplelink.llc/.netlify/functions/one-dollar?stats). Pure functions, no I/O; build-one-dollar.mjs does the rest.
// Rules (Ben 2026-12-16): facts only from the endpoint, never invented. Gift #1 was the owner's own test gift, so the script says
// "gifts so far" and never "people gave" until live.contributors is above 1. Fees are "payment fees": gifts arrive by Apple Pay or
// Google Pay (Stripe) and by Buy Me a Coffee, so the script never names a processor.
export const DAY_ONE = "2026-12-16";
export const URL_TEXT = "purplelink.llc/labs/one-dollar";
export const URL_SPOKEN = "purplelink dot L L C, slash labs, slash one dollar";

export function dayNumber(dateStr, dayOne = DAY_ONE) {
  const ms = (s) => Date.parse(`${s}T00:00:00Z`);
  if (!Number.isFinite(ms(dateStr))) throw new Error(`bad date ${dateStr}`);
  const n = Math.round((ms(dateStr) - ms(dayOne)) / 86400000) + 1;
  if (n < 1) throw new Error(`date ${dateStr} is before day 1 (${dayOne})`);
  return n;
}

const whole = (v, name) => {
  if (!Number.isInteger(v) || v < 0) throw new Error(`stats field ${name} is missing or not a whole number: ${JSON.stringify(v)}`);
  return v;
};

/** Pull and validate the only fields the video uses. Throws when any is missing: a number is never guessed. */
export function pickStats(raw) {
  const live = raw && raw.live;
  if (!live) throw new Error("stats has no live block");
  if (raw.mode && raw.mode !== "live") throw new Error(`stats mode is ${raw.mode}, not live`);
  return {
    visitors: whole(raw.visitors, "visitors"),
    contributors: whole(live.contributors, "live.contributors"),
    grossCents: whole(live.grossCents, "live.grossCents"),
    feesCents: whole(live.feesCents, "live.feesCents"),
    netCents: whole(live.netCents, "live.netCents"),
    refunds: whole(live.refunds, "live.refunds"),
  };
}

const plural = (n, one, many) => (n === 1 ? one : many);
/** 33 -> "33 cents", 100 -> "1 dollar", 250 -> "2 dollars and 50 cents" */
export function cents(c) {
  const d = Math.floor(c / 100), r = c % 100;
  if (d === 0) return `${r} ${plural(r, "cent", "cents")}`;
  const dollars = `${d} ${plural(d, "dollar", "dollars")}`;
  return r === 0 ? dollars : `${dollars} and ${r} ${plural(r, "cent", "cents")}`;
}
export const money = (c) => `$${(c / 100).toFixed(2)}`;

/** Scenes: [{ key, narration }]. The last scene carries the URL. */
export function buildScenes(s, day) {
  const out = [{ key: "day", narration: `Day ${day} of the One Dollar Experiment.` }];
  out.push({ key: "visitors", narration: `${s.visitors} ${plural(s.visitors, "person has", "people have")} visited.` });
  if (s.contributors === 0) out.push({ key: "gifts", narration: "No gifts yet." });
  else if (s.contributors === 1) out.push({ key: "gifts", narration: "1 gift so far." });
  else out.push({ key: "gifts", narration: `${s.contributors} gifts so far, ${cents(s.grossCents)} in all.` });
  if (s.contributors > 0) out.push({ key: "fees", narration: `Payment fees took ${cents(s.feesCents)}, and ${cents(s.netCents)} was kept.` });
  if (s.refunds > 0) out.push({ key: "refunds", narration: `${s.refunds} ${plural(s.refunds, "gift was", "gifts were")} refunded.` });
  out.push({ key: "url", narration: `Follow along at ${URL_SPOKEN}.` });
  return out;
}

/** Every number spoken must trace to the stats or the day count. Returns problems (empty when clean). */
export function checkScenes(scenes, s, day) {
  const ok = new Set([day, s.visitors, s.contributors, s.refunds]);
  for (const c of [s.feesCents, s.netCents, s.grossCents]) { ok.add(Math.floor(c / 100)); ok.add(c % 100); ok.add(c); }
  const bad = [];
  for (const sc of scenes) {
    for (const m of sc.narration.replace(URL_SPOKEN, "").match(/\d+/g) || []) if (!ok.has(Number(m))) bad.push(`${sc.key}: number ${m} is not in the stats`);
    if (s.contributors <= 1 && /\b(people|strangers?|someone|anyone|donors?|supporters?)\b[^.]*\b(gave|given|donated|paid)\b/i.test(sc.narration)) bad.push(`${sc.key}: implies people gave while contributors <= 1`);
    if (/stripe|buy me a coffee/i.test(sc.narration)) bad.push(`${sc.key}: names a payment processor`);
  }
  return bad;
}
