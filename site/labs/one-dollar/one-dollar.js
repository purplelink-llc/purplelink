// The One Dollar Experiment: visitor id, referral link, live counter, $1 button, thanks-page receipt.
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
  const shareBtn = $("od-share-btn");
  if (shareBtn && typeof navigator.share === "function") {
    shareBtn.hidden = false;
    shareBtn.addEventListener("click", async () => {
      try { await navigator.share({ title: "The One Dollar Experiment", text: "Give $1. Get nothing. Watch what happens.", url: link.value }); }
      catch { /* dismissed or unsupported: nothing to report */ }
    });
  }

  const post = (body) => fetch(API, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

  function render(s) {
    const counter = $("od-counter");
    const count = $("od-count");
    const n = num(s.live.contributors);
    // The count element is role="status", so a change after the first fill is announced politely.
    if (count && count.textContent !== n) count.textContent = n;
    if (counter) counter.setAttribute("aria-busy", "false");
    setText("od-raised", usd(s.live.grossCents).replace(/\.00$/, ""));
    const raisedLine = $("od-raised-line");
    if (raisedLine) raisedLine.hidden = false;
    setText("od-updated", new Date(s.updated).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    const isolated = s.giftsIsolated === true;
    if (s.wallet && (s.wallet.mode === "live" || qa)) startWallet(s.wallet);
    if (walletOn) setText("od-source", "Gifts come from Stripe's and Buy Me a Coffee's signed payment notices and this site's own counter. The Buy Me a Coffee page also takes occasional tips from my free tools, so the count includes those.");
    else setText("od-source", isolated
      ? "Gifts come from Buy Me a Coffee's signed payment notices and this site's own counter. Other tips on the same page are separated out and not counted here."
      : "Gifts come from Buy Me a Coffee's signed payment notices and this site's own counter. The same page also takes occasional tips from my free tools, so the count includes those.");
    setText("d-visitors", num(s.visitors));
    setText("d-contributors", num(s.live.contributors));
    setText("d-gross", usd(s.live.grossCents));
    setText("d-net", usd(s.live.netCents));
    setText("d-fees", usd(s.live.feesCents));
    setText("d-conversion", s.visitors ? `${(s.conversion * 100).toFixed(2)}%` : "n/a");
    setText("d-npv", maybe(s.netPerVisitorCents, (c) => `${c.toFixed(2)}¢`));
    const ab = s.mode === "live" ? s.live.abandonment : s.test.abandonment;
    setText("d-abandon", pct(ab));
    setText("d-viral", maybe(s.live.viral, (v) => v.toFixed(2)));
    setText("d-spend", usd(s.spend.cents));
    setText("d-remaining", usd(s.spend.remainingCents));
    setText("d-cpv", maybe(s.spend.perVisitorCents, (c) => `${c.toFixed(2)}¢`));
    setText("d-cpg", maybe(s.spend.perGiftCents, usd));
    setText("d-result", (s.spend.resultCents < 0 ? "−" : "") + usd(Math.abs(s.spend.resultCents)));
    const spendGroup = $("d-spend-group");
    if (spendGroup) spendGroup.hidden = !(s.spend.cents > 0);
    const testTile = $("d-test-tile");
    if (testTile) testTile.hidden = !(s.test.contributors > 0);
    setText("d-test", num(s.test.contributors));
    const attr = s.giftAttribution !== false;
    setText("d-chmode", attr ? (s.channelGiftsMode === "live" ? "gifts" : "test gifts") : "gifts cannot be traced to a channel");
    fillRows("d-channels", s.channels, [(r) => r.channel, (r) => num(r.visitors), (r) => (attr ? num(r.gifts) : "n/a"), (r) => (attr ? pct(r.conversion) : "n/a")], "No data yet");
    fillRows("d-countries", s.countries, [(r) => regionName(r.country), (r) => num(r.visitors)], "No data yet");
    renderNotes(s.notes);
    setText("d-starts", num(s.checkoutStarts));
    setText("d-refvisitors", num(s.referredVisitors));
    setText("d-refcontrib", attr ? num(s.live.referred) : "n/a");
    setText("d-refunds", num(s.live.refunds));
    const banner = $("od-mode");
    const give = $("od-give");
    if (banner) {
      let msg = "";
      if (walletOn && walletTest) msg = "Wallet test mode: no real money moves.";
      else if (s.mode === "test") msg = s.provider === "bmc" ? "Test mode: no real money moves." : "Test mode: no real money moves. Use Stripe's test card 4242 4242 4242 4242.";
      else if (s.mode === "off" && s.provider === "bmc") msg = "Giving opens soon. The counts already update.";
      else if (s.mode === "off") msg = "Giving is closed for now. The counts still update.";
      if (msg) setText("od-mode", msg);
      banner.classList.toggle("is-on", Boolean(msg));
    }
    const off = s.mode === "off";
    const pre = $("od-pre");
    if (pre) {
      pre.textContent = walletOn
        ? `${walletName} gives $1 in one tap. The other button opens Buy Me a Coffee in a new tab, where you type 1.`
        : s.provider === "bmc"
          ? "The button opens Buy Me a Coffee in a new tab. Type 1 in the amount box and leave monthly off."
          : "The button opens a secure checkout page in a new tab.";
      pre.hidden = off;
    }
    const fee = $("od-fee");
    if (fee) {
      if (walletOn) fee.textContent = `Of each $1 paid with ${walletName}, about 33 cents goes to Stripe's fee and about 67 cents reaches Purplelink. Through Buy Me a Coffee, fees take about 38 cents.`;
      fee.hidden = off && !walletOn;
    }
    if (give && !busy) {
      give.disabled = off;
      give.setAttribute("aria-describedby", off ? "od-mode" : "od-pre");
    }
  }

  // Public notes from givers who ticked the consent box. Text goes in through textContent only.
  function renderNotes(notes) {
    const box = $("od-notes"), list = $("od-notelist");
    if (!box || !list) return;
    list.replaceChildren();
    const rows = Array.isArray(notes) ? notes : [];
    for (const n of rows) {
      if (!n || typeof n.why !== "string" || !n.why) continue;
      const li = document.createElement("li");
      const why = document.createElement("p");
      why.className = "od-note-why";
      why.textContent = n.why;
      li.append(why);
      const by = [typeof n.name === "string" ? n.name : "", typeof n.place === "string" ? n.place : ""].filter(Boolean).join(", ");
      if (by) { const p = document.createElement("p"); p.className = "od-note-by"; p.textContent = by; li.append(p); }
      list.append(li);
    }
    box.hidden = list.children.length === 0;
  }

  let loaded = false;
  async function refresh() {
    try { const r = await fetch(`${API}?stats`); if (r.ok) { render(await r.json()); loaded = true; return; } } catch { /* keep the last numbers */ }
    if (!loaded) {
      const counter = $("od-counter");
      if (counter) counter.setAttribute("aria-busy", "false");
      setText("od-count", "Unavailable");
      setText("od-updated", "not yet");
    }
  }

  function showError(msg) { setText("od-error", msg); }

  // True while a checkout request is in flight, so a stats refresh does not re-enable the button early.
  let busy = false;

  const give = $("od-give");
  if (give) give.addEventListener("click", async () => {
    busy = true;
    give.disabled = true;
    give.textContent = "Opening…";
    setText("od-error", "");
    setText("od-opened", "");
    // Open the tab now, inside the click, so pop-up blockers allow it. It is pointed at Buy Me a Coffee below.
    const tab = window.open("about:blank", "_blank");
    if (tab) tab.opener = null;
    let opened = false;
    try {
      const r = await post({ action: "checkout", vid, ref, utm, qa });
      const data = await r.json().catch(() => ({}));
      if (r.ok && data.url && /^https:\/\/(checkout\.stripe\.com|(www\.)?buymeacoffee\.com)\//.test(data.url)) {
        if (tab) { tab.location.href = data.url; opened = true; setText("od-opened", "Buy Me a Coffee should be open in another tab. Type 1 there to finish."); }
        else { resetGive(); location.assign(data.url); return; }
      } else showError(data.error || "The button could not start. Try again.");
    } catch { showError("No connection. Try again."); }
    if (tab && !opened) tab.close();
    resetGive();
  });
  function resetGive() {
    busy = false;
    if (!give) return;
    give.disabled = false;
    give.textContent = walletOn ? "Pay another way" : "Give $1";
  }

  // Wallet button: Apple Pay or Google Pay on this page, through Stripe. It appears only when the server has the
  // route open (?stats carries wallet) and Stripe reports a wallet in this browser; otherwise the BMC button stays.
  let walletStarted = false, walletOn = false, walletTest = false, walletName = "Apple Pay";
  function startWallet(w) {
    if (walletStarted || !/^pk_(test|live)_[A-Za-z0-9]{10,200}$/.test(w.key)) return;
    walletStarted = true;
    walletTest = w.mode === "test";
    const box = $("od-wallet");
    if (!box) return;
    const tag = document.createElement("script");
    tag.src = "https://js.stripe.com/v3/";
    tag.async = true;
    tag.addEventListener("load", () => mountWallet(w.key, box));
    document.head.append(tag);
  }
  function mountWallet(key, box) {
    if (typeof window.Stripe !== "function") return;
    const stripe = window.Stripe(key);
    const light = document.documentElement.dataset.theme === "light";
    const elements = stripe.elements({ mode: "payment", amount: 100, currency: "usd" });
    const button = elements.create("expressCheckout", {
      buttonHeight: 48,
      buttonType: { applePay: "plain", googlePay: "plain" },
      buttonTheme: { applePay: light ? "black" : "white", googlePay: light ? "black" : "white" },
      paymentMethods: { applePay: "always", googlePay: "always", link: "never", amazonPay: "never", paypal: "never", klarna: "never" },
    });
    button.on("ready", ({ availablePaymentMethods: m }) => {
      if (!m || !(m.applePay || m.googlePay)) return;
      walletName = m.applePay ? "Apple Pay" : "Google Pay";
      walletOn = true;
      box.hidden = false;
      if (give) {
        give.classList.remove("btn-primary");
        give.classList.add("btn-secondary");
        if (!busy) give.textContent = "Pay another way";
      }
      refresh();
    });
    // A bad key or an unreachable Stripe: drop the wallet quietly; the Buy Me a Coffee button still works.
    button.on("loaderror", () => { box.hidden = true; });
    button.on("click", (e) => e.resolve({ lineItems: [{ name: "One dollar, nothing in return", amount: 100 }] }));
    button.on("confirm", async (e) => {
      setText("od-error", "");
      const fail = (msg) => { e.paymentFailed({ reason: "fail" }); showError(msg); };
      const { error: submitError } = await elements.submit();
      if (submitError) { fail(submitError.message || "The payment could not start."); return; }
      let data = {};
      try {
        const r = await post({ action: "intent", vid, ref, utm, qa });
        data = await r.json().catch(() => ({}));
        if (!r.ok || !data.clientSecret) { fail(data.error || "The payment could not start. Try again."); return; }
      } catch { fail("No connection. Try again."); return; }
      const { error, paymentIntent } = await stripe.confirmPayment({
        elements, clientSecret: data.clientSecret,
        confirmParams: { return_url: `${PAGE}thanks/` }, redirect: "if_required",
      });
      if (error) { showError(error.message || "The payment did not go through. Nothing was charged."); return; }
      location.assign(`${PAGE}thanks/?session_id=${encodeURIComponent(paymentIntent.id)}`);
    });
    button.mount(box);
  }
  // A page restored from the back/forward cache must not keep a dead button.
  window.addEventListener("pageshow", (e) => { if (e.persisted) resetGive(); });

  if (params.get("cancelled") === "1") showError("Checkout was cancelled. Nothing was charged.");

  // Optional note on the thanks page. It appears only once the receipt shows a recorded gift, and the receipt never waits for it.
  let noteBound = false;
  function showNoteForm(session) {
    const sec = $("od-note-section"), form = $("od-note-form");
    if (!sec || !form || noteBound) return;
    noteBound = true;
    sec.hidden = false;
    const why = $("od-n-why"), left = $("od-n-why-count"), heard = $("od-n-heard");
    const count = () => { const n = 280 - Array.from(why.value).length; left.textContent = `${n} character${n === 1 ? "" : "s"} left`; };
    why.addEventListener("input", count);
    heard.addEventListener("change", () => { $("od-n-other-wrap").hidden = heard.value !== "other"; });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const send = $("od-n-send");
      setText("od-n-ok", "");
      setText("od-n-err", "");
      send.disabled = true;
      const fields = {
        name: $("od-n-name").value, place: $("od-n-place").value, why: why.value,
        heard: heard.value, other: $("od-n-other").value, consent: $("od-n-consent").checked,
      };
      try {
        const r = await post({ action: "note", session_id: session, fields });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.saved) setText("od-n-ok", d.public ? "Saved. Thank you. It will show on the page within a minute." : "Saved. Thank you.");
        else setText("od-n-err", r.status === 400 && d.error === "Nothing to save." ? "There is nothing to send yet. You can skip this." : d.error || "It could not be saved. Try again.");
      } catch { setText("od-n-err", "No connection. Try again."); }
      send.disabled = false;
    });
  }

  if (document.querySelector('[data-page="thanks"]')) {
    // The Buy Me a Coffee route never lands here. Only a Stripe session or payment intent id can show a receipt.
    // A wallet payment that needed a redirect comes back with Stripe's payment_intent parameter instead.
    const session = params.get("session_id") || params.get("payment_intent") || "";
    let tries = 0;
    const check = async () => {
      tries += 1;
      try {
        const r = await fetch(`${API}?receipt=${encodeURIComponent(session)}`);
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.number) {
          showNoteForm(session);
          setText("od-receipt", d.mode === "test" ? `Test payment received. You are test contributor #${num(d.number)}. No real money moved.` : `Your dollar arrived. You are contributor #${num(d.number)}.`);
          return;
        }
        if (r.ok && d.refunded) { setText("od-receipt", "This dollar was refunded."); return; }
      } catch { /* retry below */ }
      if (tries < 10) setTimeout(check, 2000);
    };
    if (session) check();
    refresh();
    setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  } else {
    if (!qa) post({ action: "visit", vid, ref, utm }).catch(() => {});
    refresh();
    setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  }
})();
