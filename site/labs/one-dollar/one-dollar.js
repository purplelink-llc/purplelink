// The One Dollar Experiment: visitor id, referral link, live counter, $1 checkout, thanks-page receipt.
// The server (netlify/functions/one-dollar.mjs) does the counting; this file only reports and displays.
(() => {
  "use strict";
  const API = "/.netlify/functions/one-dollar";
  const PAGE = "https://purplelink.llc/labs/one-dollar/";
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);

  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: counts as a new visitor */ } },
  };

  // Random browser id. The first 8 characters are this browser's referral code.
  let vid = store.get("od-vid");
  if (!vid || !/^[a-f0-9]{16,32}$/.test(vid)) {
    const b = new Uint8Array(12);
    crypto.getRandomValues(b);
    vid = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
    store.set("od-vid", vid);
  }
  const myRef = vid.slice(0, 8);

  // Keep the first referral code seen, so a later plain visit does not erase it.
  const incoming = params.get("r");
  if (incoming && /^[a-f0-9]{8}$/.test(incoming) && incoming !== myRef && !store.get("od-ref")) store.set("od-ref", incoming);
  const ref = store.get("od-ref") || "";
  // ?qa=1 marks this browser as our own testing, so it never enters the visitor count.
  if (params.get("qa") === "1") store.set("od-qa", "1");
  const qa = store.get("od-qa") === "1";
  // First utm_source seen, kept like the referral code.
  const utmIn = (params.get("utm_source") || "").trim().toLowerCase();
  if (/^[a-z0-9][a-z0-9_-]{0,31}$/.test(utmIn) && !store.get("od-utm")) store.set("od-utm", utmIn);
  const utm = store.get("od-utm") || "";

  const usd = (cents) => `$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const num = (n) => n.toLocaleString("en-US");
  const pct = (x) => (x == null ? "n/a" : `${(x * 100).toFixed(1)}%`);
  const maybe = (x, f) => (x == null ? "n/a" : f(x));
  function fillRows(id, rows, cols, empty) {
    const body = $(id);
    if (!body) return;
    body.replaceChildren();
    const list = rows.length ? rows : [null];
    for (const r of list) {
      const tr = document.createElement("tr");
      if (!r) { const td = document.createElement("td"); td.colSpan = cols.length; td.textContent = empty; tr.append(td); }
      else for (const c of cols) { const td = document.createElement("td"); td.textContent = c(r); tr.append(td); }
      body.append(tr);
    }
  }
  const regionName = (() => { try { const d = new Intl.DisplayNames(["en"], { type: "region" }); return (cc) => (cc === "Other" ? "Other" : d.of(cc) || cc); } catch { return (cc) => cc; } })();
  const setText = (id, v) => { const el = $(id); if (el) el.textContent = v; };

  const link = $("od-link");
  if (link) link.value = `${PAGE}?r=${myRef}`;
  const copy = $("od-copy");
  if (copy) copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(link.value); setText("od-copied", "Copied."); }
    catch { link.select(); setText("od-copied", "Press Command-C or Ctrl-C to copy."); }
  });

  const post = (body) => fetch(API, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

  function render(s) {
    const dollars = s.live.grossCents / 100;
    setText("od-raised", usd(s.live.grossCents).replace(/\.00$/, ""));
    const bar = $("od-progress");
    if (bar) { bar.value = Math.min(dollars, s.goal); bar.textContent = `${((dollars / s.goal) * 100).toFixed(4)}%`; }
    setText("od-contributors", num(s.live.contributors));
    setText("d-visitors", num(s.visitors));
    setText("d-contributors", num(s.live.contributors));
    setText("d-conversion", `${(s.conversion * 100).toFixed(2)}%`);
    setText("d-npv", maybe(s.netPerVisitorCents, (c) => `${c.toFixed(2)}¢`));
    const ab = s.mode === "live" ? s.live.abandonment : s.test.abandonment;
    setText("d-abandon", pct(ab));
    setText("d-viral", maybe(s.live.viral, (v) => v.toFixed(2)));
    setText("d-spend", usd(s.spend.cents));
    setText("d-remaining", usd(s.spend.remainingCents));
    setText("d-cpv", maybe(s.spend.perVisitorCents, (c) => `${c.toFixed(2)}¢`));
    setText("d-cpg", maybe(s.spend.perGiftCents, usd));
    setText("d-result", (s.spend.resultCents < 0 ? "−" : "") + usd(Math.abs(s.spend.resultCents)));
    setText("d-chmode", s.channelGiftsMode === "live" ? "gifts" : "test gifts");
    const attr = s.giftAttribution !== false;
    if (!attr) setText("d-chmode", "gifts not traceable through Buy Me a Coffee");
    fillRows("d-channels", s.channels, [(r) => r.channel, (r) => num(r.visitors), (r) => (attr ? num(r.gifts) : "n/a"), (r) => (attr ? pct(r.conversion) : "n/a")], "No data yet");
    fillRows("d-countries", s.countries, [(r) => regionName(r.country), (r) => num(r.visitors)], "No data yet");
    setText("d-gross", usd(s.live.grossCents));
    setText("d-fees", usd(s.live.feesCents));
    setText("d-net", usd(s.live.netCents));
    setText("d-starts", num(s.checkoutStarts));
    setText("d-refvisitors", num(s.referredVisitors));
    setText("d-refcontrib", s.giftAttribution === false ? "n/a" : num(s.live.referred));
    setText("d-refunds", num(s.live.refunds));
    setText("d-test", num(s.test.contributors));
    setText("d-updated", new Date(s.updated).toLocaleTimeString());
    const banner = $("od-mode");
    const give = $("od-give");
    if (banner) {
      if (s.mode === "test") { banner.textContent = "Test mode: no real money moves. Use Stripe's test card 4242 4242 4242 4242."; banner.hidden = false; }
      else if (s.mode === "off" && s.provider === "bmc") { banner.textContent = "Giving opens soon. The counts already update."; banner.hidden = false; }
      else if (s.mode === "off") { banner.textContent = "Checkout is closed for now. The counts still update."; banner.hidden = false; }
      else banner.hidden = true;
    }
    if (give) give.disabled = s.mode === "off";
  }

  async function refresh() {
    try { const r = await fetch(`${API}?stats`); if (r.ok) render(await r.json()); } catch { /* keep the last numbers */ }
  }

  function showError(msg) { const el = $("od-error"); if (el) { el.textContent = msg; el.hidden = false; } }

  const give = $("od-give");
  if (give) give.addEventListener("click", async () => {
    give.disabled = true;
    give.textContent = "Opening…";
    try {
      const r = await post({ action: "checkout", vid, ref, utm, qa });
      const data = await r.json().catch(() => ({}));
      if (r.ok && data.url && /^https:\/\/(checkout\.stripe\.com|(www\.)?buymeacoffee\.com)\//.test(data.url)) { location.assign(data.url); return; }
      showError(data.error || "Checkout could not start. Try again.");
    } catch { showError("No connection. Try again."); }
    give.disabled = false;
    give.textContent = "Give $1";
  });

  if (params.get("cancelled") === "1") showError("Checkout was cancelled. Nothing was charged.");

  if (document.querySelector('[data-page="thanks"]')) {
    const session = params.get("session_id") || "";
    let tries = 0;
    const check = async () => {
      tries += 1;
      try {
        const r = await fetch(`${API}?receipt=${encodeURIComponent(session)}`);
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.number) {
          setText("od-receipt", d.mode === "test" ? `Test payment received. You are test contributor #${num(d.number)}. No real money moved.` : `Your dollar arrived. You are contributor #${num(d.number)}.`);
          return;
        }
        if (r.ok && d.refunded) { setText("od-receipt", "This dollar was refunded."); return; }
      } catch { /* retry below */ }
      if (tries < 10) setTimeout(check, 2000);
      else setText("od-receipt", "Stripe has not confirmed yet. Your number will appear here if you reload in a minute.");
    };
    if (session) check(); else setText("od-receipt", "Thank you for taking part.");
  } else {
    if (!qa) post({ action: "visit", vid, ref, utm }).catch(() => {});
    refresh();
    setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  }
})();
