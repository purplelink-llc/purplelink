// First-party analytics beacon (purplelink).
// Sends a pageview on load, exposes window.plTrack(type, meta), and wraps fetch
// so every call to the LaTeX-tools Modal backend is recorded as a "tool_use"
// event (tagged by the tool page). This is what Cloudflare Web Analytics can't
// tell you: which tools are actually run (tool_use, plus tool_outcome and offer_view/offer_click for the per-tool counts in track.mjs), and which affiliate links are clicked (affiliate_click: program and page, never the destination). No fingerprinting. Cookies are set by the server only, never by this
// script: pl_attr (an ad or campaign visitor downloading the ModernTex trial, see the trial link code at the bottom),
// pl_vid (a random visitor id, once the visitor allows it where consent is required, or by default elsewhere) and
// pl_consent (the choice). The first beacon of a page waits for the server's answer, which says whether to show the
// consent prompt (EEA, UK, Switzerland, unknown country) and whether the "how you arrived" record may be kept in local storage. Honors Do Not Track and Global Privacy Control. Same-origin only (no CSP change, no third-party load).
(function () {
  // The trial id from the Mac app's Buy link (?tid=<uuid>). Removed from the address bar at once (site/tid-strip.js does it
  // earlier, in the head, on the buy page), held in memory only, and added to the checkout request below. Never stored.
  var TID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
  var tid = "";
  try {
    tid = window.__plTid || "";
    try { delete window.__plTid; } catch (e) { window.__plTid = undefined; }
    var tq = new URLSearchParams(location.search);
    if (tq.has("tid")) {
      if (!tid) tid = tq.get("tid") || "";
      tq.delete("tid");
      var qs = tq.toString();
      if (history.replaceState) history.replaceState(history.state, "", location.pathname + (qs ? "?" + qs : "") + location.hash);
    }
    if (!TID_RE.test(tid)) tid = "";
  } catch (e) { tid = ""; }
  var dnt = navigator.doNotTrack || window.doNotTrack || navigator.msDoNotTrack;
  if (dnt === "1" || dnt === "yes") return;
  var gpcOn = navigator.globalPrivacyControl === true;
  if (gpcOn) tid = "";

  var ENDPOINT = "/.netlify/functions/track";
  var TOOL_API_HOST = "purplelink-latextools-web.modal.run";
  var CHECKOUT_FN = "/.netlify/functions/checkout";

  function refHost() {
    try {
      if (!document.referrer) return "";
      var u = new URL(document.referrer);
      if (u.host === location.host) return "";
      return u.host;
    } catch (e) { return ""; }
  }
  function utmSource() {
    try {
      var q = new URLSearchParams(location.search);
      // ?from= tags internal referrals such as the ModernTex trial's Buy button.
      // ?ref=vitae / vitae-card tag visits from the Vitae app's sidebar card
      // (the privacy page says these are counted). Other ?ref= values are
      // personal referral codes and are deliberately not recorded.
      var ref = q.get("ref");
      var appRef = (ref === "vitae" || ref === "vitae-card") ? "ref:" + ref : "";
      // Some mail clients leave quoted-printable "=3D" in a link, so utm_source=email
      // arrives as "3Demail". Strip that prefix so those visits count as email.
      var src = (q.get("utm_source") || "").replace(/^3D(?=[a-z])/i, "");
      return src || (q.get("from") ? "from:" + q.get("from") : "") || appRef;
    }
    catch (e) { return ""; }
  }
  // Where visits come from, remembered so a later purchase can say which
  // channel led to it: the first arrival and the most recent one that was not
  // direct (a referring site, a campaign tag, or a Google ad click, as a yes/no
  // flag only, never the click id). Kept in local storage for 90 days and sent
  // only with a checkout request, where it is attached to the Stripe order.
  // Direct visits, Stripe's return trip and hops within the site never
  // overwrite it. The privacy page's clear button removes it (pl_ prefix).
  var ATTR_KEY = "pl_attr";
  var ATTR_DAYS = 90;
  function clip(v, n) { return String(v || "").replace(/[^\w.\-:\/ ]/g, "").slice(0, n); }
  // The in-app Buy link may carry the trial day as ?from=trial&d=<0-7>. Only a single digit 0 to 7 counts,
  // and only with from=trial; anything else is ignored. It is recorded as the campaign field "trial-day-N"
  // so the first-touch source stays "from:trial" and existing reports keep matching.
  function trialDay(q) {
    if (q.get("from") !== "trial") return "";
    var d = q.get("d");
    return d !== null && /^[0-7]$/.test(d) ? "trial-day-" + d : "";
  }
  function arrival() {
    try {
      var q = new URLSearchParams(location.search);
      var r = refHost();
      if (/(^|\.)(stripe\.com|purplelink\.llc)$/.test(r)) r = "";
      var t = {
        s: clip(utmSource(), 60), m: clip(q.get("utm_medium"), 40), c: clip(q.get("utm_campaign") || trialDay(q), 80),
        t: clip(q.get("utm_content"), 60),
        r: clip(r, 80), g: (q.get("gclid") || q.get("gbraid") || q.get("wbraid")) ? 1 : 0,
        l: clip(location.pathname, 120), d: new Date().toISOString().slice(0, 10)
      };
      return (t.s || t.r || t.g) ? t : null;
    } catch (e) { return null; }
  }
  // Reddit ad click id (?rdt_cid=), kept like the first arrival (90 days, first one wins, "pl_" prefix so the privacy
  // page's clear button removes it) and sent only with a ModernTex checkout, so the server can report that sale to Reddit.
  var RDT_KEY = "pl_rdt";
  var today = function () { return new Date().toISOString().slice(0, 10); };
  function readStored(key) { try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (e) { return null; } }
  function writeStored(key, v) {
    try { if (v) localStorage.setItem(key, JSON.stringify(v)); else localStorage.removeItem(key); } catch (e) { /* storage blocked: the sale just shows as direct */ }
  }
  // The arrival record, worked out in memory; nothing is written here. `kept` says whether to build on the stored copy.
  function buildAttr(kept) {
    var a = (kept && readStored(ATTR_KEY)) || {};
    var cutoff = new Date(Date.now() - ATTR_DAYS * 864e5).toISOString().slice(0, 10);
    if (a.first && !(a.first.d >= cutoff)) a.first = null;
    if (a.last && !(a.last.d >= cutoff)) a.last = null;
    var now = arrival();
    // A first visit with no campaign tag, outside referrer or ad click is recorded too, as a placeholder (x: 1) holding
    // only the landing page and date, so an order from a direct visitor shows where they landed instead of nothing
    // (2026-10-28: 6 of 13 site orders since 09-28 had no record). A later tagged arrival still replaces it, so the
    // first-touch channel means what it meant before; checkout.mjs keeps l and d and drops the marker.
    // u: 1 marks a visitor who came here from another page of this site with nothing stored (no choice made yet in the
    // consent area, for example): how they first arrived is unknown, which is not the same as direct.
    if (now) { if (!a.first || a.first.x) a.first = now; a.last = now; }
    else if (!a.first) {
      a.first = { x: 1, l: clip(location.pathname, 120), d: today() };
      if (fromThisSite()) a.first.u = 1;
    }
    return a;
  }
  function fromThisSite() {
    try { return !!document.referrer && new URL(document.referrer).host === location.host; } catch (e) { return false; }
  }
  function buildRdt(kept) {
    var r = kept ? readStored(RDT_KEY) : null;
    var cutoff = new Date(Date.now() - ATTR_DAYS * 864e5).toISOString().slice(0, 10);
    if (r && !(r.d >= cutoff)) r = null;
    try {
      var c = new URLSearchParams(location.search).get("rdt_cid");
      c = c ? String(c).replace(/[^\w.\-:=]/g, "").slice(0, 128) : "";
      if (c && !r) r = { c: c, d: today() };
    } catch (e) { /* ignore */ }
    return r;
  }
  // Whether the arrival record and the Reddit click id may be kept is the server's answer to the first beacon (`cs`, see
  // netlify/lib/visitor-cookie.mjs). Until it comes, both are held in memory for this page and nothing is written.
  //   granted, implied   written to local storage
  //   none               consent area, not asked yet: an earlier copy is removed, this page's own arrival stays in memory
  //   declined, gpc      an earlier copy is removed and no label is sent
  //   anything else      (no answer, a bot, another host) nothing is written
  var attr = {}, rdtKept = null, rdtClick = "", labelOff = false;
  function holdLabel(kept) { labelOff = false; attr = buildAttr(kept); rdtKept = buildRdt(kept); rdtClick = rdtKept ? rdtKept.c : ""; }
  function dropLabel() { labelOff = true; attr = {}; rdtKept = null; rdtClick = ""; writeStored(ATTR_KEY, null); writeStored(RDT_KEY, null); }
  function applyState(cs) {
    if (gpcOn || cs === "gpc" || cs === "declined") dropLabel();
    else if (cs === "none") { writeStored(ATTR_KEY, null); writeStored(RDT_KEY, null); holdLabel(false); }
    else if (cs === "granted" || cs === "implied") {
      holdLabel(true);
      writeStored(ATTR_KEY, { first: attr.first || null, last: attr.last || null });
      writeStored(RDT_KEY, rdtKept);
    }
  }
  if (gpcOn) dropLabel(); else holdLabel(true);

  // LinkedIn reaches us under several names: www.linkedin.com and other linkedin.com hosts, the lnkd.in short
  // link, the Android app (android-app://com.linkedin.android, or com.linkedin.android as a bare host) and
  // utm_source=linkedin in any case. They are one channel, "linkedin". Only the host is looked at, so a page
  // that merely mentions linkedin in its path or query string does not count. The same rule is applied to
  // old stored records in netlify/functions/stats.mjs (keep the two in step).
  function isLinkedin(v) {
    var h = String(v || "").toLowerCase().replace(/^[a-z][a-z0-9+.\-]*:\/\//, "").split(/[\/?#]/)[0].replace(/:\d+$/, "");
    return h === "linkedin" || h === "lnkd.in" || /(^|\.)linkedin\.com$/.test(h) || /^com\.linkedin\.android(\.[a-z]+)?$/.test(h);
  }

  // The free tool pages carry one offer card whose link is tagged utm_source=tool-<slug>. That is channel "tool", with
  // the slug as the detail: the label reads "tool:<slug>". Only the campaign source is read, never the referrer, so a
  // referring site that merely has "tool" in its name is unaffected. A paid click (below) still reads "paid:..." first.
  // Mirrored in netlify/functions/stats.mjs (toolChannel), which folds the same names in stored records.
  function toolChannel(src) {
    var m = /^tool-([a-z0-9][a-z0-9-]{0,39})$/i.exec(String(src || ""));
    return m ? "tool:" + m[1].toLowerCase() : "";
  }

  // A short label for how this visitor first arrived ("google", "chatgpt.com", a campaign tag, or "direct"; "unknown" when
  // it is not known or may not be used), for counting sign-ups by channel. Nothing is stored with an account; the label goes out once, as an event in our own statistics.
  window.plFirstTouch = function () {
    var f = attr.first || attr.last;
    if (labelOff || (f && f.u)) return "unknown";
    var label = (f && (f.s || f.r)) || (f && f.g ? "google ads" : "direct");
    return (f && toolChannel(f.s)) || (isLinkedin(label) ? "linkedin" : label);
  };

  // The first-touch channel as a short label for the funnel events below only (product-page views, trial
  // downloads, buy clicks), so cost per trial and per sale can be worked out per channel. Paid clicks
  // (a Google, Microsoft or other ad click id, or utm_medium=cpc/ppc/paid) read "paid:<source>"; otherwise the
  // campaign source, the referring site, or "direct". Same arrival record as above; no id leaves the browser. Empty when
  // the label may not be used (Global Privacy Control, declined) or is not known, and the event then carries none.
  function channel() {
    var f = attr.first || attr.last;
    if (labelOff || (f && f.u)) return "";
    if (!f) return "direct";
    var med = String(f.m || "").toLowerCase();
    if (f.g || med === "cpc" || med === "ppc" || med === "paid" || med === "paidsocial") return clip("paid:" + (f.s || "google"), 40);
    var tool = toolChannel(f.s);
    if (tool) return clip(tool, 40);
    var label = f.s || f.r || "direct";
    return isLinkedin(label) ? "linkedin" : clip(label, 40);
  }
  // reddit-pixel.js reads this to load Reddit's pixel only for visitors who first came from a Reddit ad.
  window.plChannel = channel;
  // The tag naming the one link that brought the first arrival (utm_content, for example a single directory listing
  // or one email batch), so a placement can be counted on its own rather than shared with its whole channel. Sent with
  // the same funnel events as the channel label, never alone. Empty when the link carried none.
  function contentTag() {
    var f = attr.first || attr.last;
    return f && f.t ? clip(f.t, 60) : "";
  }
  // The same first-touch details for site/send-to-mac.js, which sends them with a "Send to my Mac" request so the
  // link in that email carries the channel to the visitor's Mac. Not defined under Do Not Track (this file stops above).
  window.plAttribution = function () {
    return { ft: channel(), fc: contentTag(), rdt: rdtClick || "" };
  };
  var FUNNEL = /^(checkout_click|download|send_to_mac|trial_download|ov_trial_download|lg_trial_download|kf_trial_download|tf_trial_download|pn_trial_download|sm_trial_download|vt_trial_download|porch_trial_download|nee_trial_download|lenses_trial_download|lcb_trial_download|mp_trial_download|guide_mtx_trial|ball_lab_play|ball_lab_share|ball_lab_games|ball_lab_follow)$/;

  // The first beacon of a page is a fetch the page waits on: the server answers whether to show the consent prompt and, when a
  // cookie is allowed, sets it on THAT response, so the first event already carries it. Later beacons wait for that answer
  // (at most 3 s), then go as before; if the page is hidden first, the waiting ones go by sendBeacon so none is lost.
  var helloDone = false, sentFirst = false, waiting = [];
  function post(body) {
    try {
      if (navigator.sendBeacon) {
        navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "application/json" }));
      } else {
        fetch(ENDPOINT, { method: "POST", headers: { "Content-Type": "application/json" }, body: body, keepalive: true });
      }
    } catch (e) { /* analytics must never break the page */ }
  }
  function flush() { helloDone = true; var q = waiting; waiting = []; for (var i = 0; i < q.length; i++) post(q[i]); }
  function send(payload) {
    try {
      var body = JSON.stringify(payload);
      if (helloDone || typeof fetch !== "function") { post(body); return; }
      if (sentFirst) { waiting.push(body); return; }
      sentFirst = true;
      var timer = setTimeout(flush, 3000);
      var pending = fetch(ENDPOINT, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "x-pl-hello": "1" }, body: body, keepalive: true });
      if (!pending || !pending.then) { clearTimeout(timer); flush(); post(body); return; }
      // A network failure of the fetch itself sends the event once more by beacon; a bad answer does not (it arrived).
      pending
        .then(function (r) { return r.ok ? r.json().then(function (j) { return j; }, function () { return null; }) : null; },
          function () { post(body); return null; })
        .then(function (j) { clearTimeout(timer); if (j && !chosen) applyState(j.cs); if (j && j.prompt) openConsent(); flush(); });
    } catch (e) { flush(); post(body); }
  }
  try {
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "hidden" && waiting.length) flush(); });
    window.addEventListener("pagehide", function () { if (waiting.length) flush(); });
  } catch (e) { /* older browser: held beacons still go after the first answer or 3 s */ }

  // The consent prompt and the footer's "Cookie choices" button. The choice is stored by the server (functions/consent.mjs)
  // in pl_consent; allowing also sets pl_vid. Both buttons look the same, so declining is as easy as allowing. Not shown
  // under Global Privacy Control, which already means no cookie.
  var consentBar = null;
  var chosen = false; // a choice made on this page outranks a first answer that arrives after it
  function consentPost(choice, done) {
    chosen = true;
    if (choice === "decline") dropLabel(); // at once, whatever the server answers
    try {
      fetch("/.netlify/functions/consent", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ choice: choice }) })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { if (j && choice === "allow") applyState(j.cs); done(); }, function () { done(); });
    } catch (e) { done(); }
  }
  function closeConsent(returnFocus) {
    if (consentBar && consentBar.parentNode) consentBar.parentNode.removeChild(consentBar);
    consentBar = null;
    if (returnFocus && returnFocus.focus) { try { returnFocus.focus(); } catch (e) { /* ignore */ } }
  }
  function openConsent(opener) {
    if (consentBar || gpcOn || !document.body) return;
    var bar = document.createElement("section");
    bar.className = "consent-bar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Cookie choice");
    bar.innerHTML = '<p class="consent-text">I would like to set one cookie, a random number that shows me which pages lead to a download or a purchase, and to remember in your browser which site or link brought you here. ' +
      '<a href="/privacy/#cookies">What it holds and how long</a></p>' +
      '<div class="consent-actions"><button type="button" class="btn btn-secondary" data-consent="allow">Allow</button>' +
      '<button type="button" class="btn btn-secondary" data-consent="decline">Decline</button></div>';
    bar.addEventListener("click", function (e) {
      var t = e.target && e.target.closest ? e.target.closest("[data-consent]") : null;
      if (!t) return;
      var choice = t.getAttribute("data-consent");
      consentPost(choice, function () { closeConsent(opener); });
    });
    document.body.appendChild(bar);
    consentBar = bar;
    if (opener) { var first = bar.querySelector("button"); if (first) first.focus(); }
  }
  function footerLink() {
    if (gpcOn) return;
    var host = document.querySelector(".footer-bottom");
    if (!host || host.querySelector("[data-consent-open]")) return;
    var b = document.createElement("button");
    b.type = "button";
    b.className = "consent-link";
    b.setAttribute("data-consent-open", "");
    b.textContent = "Cookie choices";
    b.addEventListener("click", function () { openConsent(b); });
    host.appendChild(b);
  }
  try {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", footerLink); else footerLink();
  } catch (e) { /* no footer button */ }

  // Link checkers and preview fetchers that run JavaScript click the trial link within a moment of loading the page
  // and never touch it. Trial beacons therefore carry how long the page had been open (dwell_ms) and whether the
  // visitor had pressed, typed or scrolled before the click (interacted). The server labels the quick, untouched
  // ones "suspect" and counts them apart; nothing is dropped. Two numbers and a flag, no identifier, nothing stored here.
  var pageStart = (window.performance && performance.now) ? performance.now() : 0;
  var interacted = false;
  ["pointerdown", "keydown", "scroll"].forEach(function (n) {
    try { window.addEventListener(n, function () { interacted = true; }, { capture: true, passive: true, once: true }); } catch (e) { /* older browser: no flag */ }
  });

  window.plTrack = function (type, meta) {
    var ev = { t: type || "event", p: location.pathname, h: location.hostname, r: refHost(), u: utmSource(), m: meta || "" };
    if (/_?trial_download$/.test(type || "") && window.performance && performance.now) {
      ev.dwell_ms = Math.max(0, Math.round(performance.now() - pageStart));
      ev.interacted = interacted;
    }
    if (type === "pageview" || FUNNEL.test(type || "")) { var ft = channel(); if (ft) ev.ft = ft; var fc = contentTag(); if (ft && fc) ev.fc = fc; }
    send(ev);
  };

  // Pageview on load (covers article reads and tool-page visits).
  // A page the browser loads ahead of a click is not a visit yet: count it when the visitor arrives.
  if (document.prerendering) {
    document.addEventListener("prerenderingchange", function () { window.plTrack("pageview"); }, { once: true });
  } else {
    window.plTrack("pageview");
  }

  // Wrap fetch: any call to the tools' Modal backend is a real tool run.
  try {
    var _fetch = window.fetch;
    if (typeof _fetch === "function") {
      window.fetch = function (input, init) {
        var toolCall = false;
        try {
          var url = typeof input === "string" ? input : (input && input.url) || "";
          if (url.indexOf(TOOL_API_HOST) !== -1) {
            var path = "";
            try { path = new URL(url).pathname; } catch (e) { path = url.split("modal.run")[1] || ""; }
            window.plTrack("tool_use", (path || "").split("?")[0]);
            toolCall = true;
          } else if (url.indexOf("/.netlify/functions/purchases-recover") !== -1) {
            window.plTrack("recover_request", "");
          } else if (url.indexOf(CHECKOUT_FN) !== -1) {
            // Someone pressed a buy button. Fires on intent, before Stripe is
            // reached, which is the number that was missing: 24 people landed
            // on /kits/clip-pipeline/ in a month and Stripe recorded no session
            // at all, and there was no way to tell whether they never clicked
            // or clicked and something failed.
            var product = "";
            try {
              var body = init && init.body;
              if (typeof body === "string") {
                var parsed = JSON.parse(body) || {};
                product = parsed.product || "";
                // A button may name where on the page it sits (for example "preview"), counted as <product>+<src>.
                if (typeof parsed.src === "string" && /^[a-z0-9_-]{1,20}$/.test(parsed.src)) product += "+" + parsed.src;
                if (!gpcOn && !parsed.rdt && (rdtClick || channel() === "paid:reddit")) {
                  parsed.rdt = rdtClick ? { c: rdtClick } : {};
                  init = Object.assign({}, init, { body: JSON.stringify(parsed) });
                }
                if (tid && !parsed.tid) {
                  parsed.tid = tid;
                  init = Object.assign({}, init, { body: JSON.stringify(parsed) });
                }
                if ((attr.last || (attr.first && !attr.first.u)) && !parsed.attr) {
                  parsed.attr = { first: attr.first || null, last: attr.last || null };
                  init = Object.assign({}, init, { body: JSON.stringify(parsed) });
                }
              }
            } catch (e) { /* meta is optional; never break checkout for it */ }
            window.plTrack("checkout_click", product);
          }
        } catch (e) { /* ignore */ }
        var pending = _fetch.call(this, input, init);
        // How the run ended, for the per-tool counts, as one class (2026-12-11; before that a bare "error" mixed all of
        // these): ok; limit (the tool refused because of its size, time or daily limit: 408, 413, 429, 504, or a body
        // that says timeout); user_input (400, 415 or 422, the document itself failed: a compile error, a file that is
        // not LaTeX, bad input); server (every other answer: 5xx, a route that is missing or refused, or a network
        // failure). Counts only; the response body is never kept, and a read for the timeout flag happens on a clone
        // so the tool's own code still gets the untouched response.
        if (toolCall) {
          pending.then(function (resp) {
            try {
              var st = resp.status, kind = "server";
              if (resp.ok) kind = "ok";
              else if (st === 408 || st === 413 || st === 429 || st === 504) kind = "limit";
              else if (st === 400 || st === 415 || st === 422) kind = "user_input";
              if (kind !== "user_input" || !/json/.test(resp.headers.get("content-type") || "")) { window.plTrack("tool_outcome", kind); return; }
              resp.clone().json().then(function (j) {
                window.plTrack("tool_outcome", j && j.error === "timeout" ? "limit" : "user_input");
              }, function () { window.plTrack("tool_outcome", "user_input"); });
            } catch (e) { /* ignore */ }
          }, function () { window.plTrack("tool_outcome", "server"); });
        }
        return pending;
      };
    }
  } catch (e) { /* leave fetch untouched on any error */ }

  // Tool pages show one offer card (<aside data-offer="<app>">). Count it once per page view, when at least half of it
  // is on screen. The counts are per tool and per day on the server, with nothing that identifies the visitor.
  try {
    var offer = document.querySelector("[data-offer]");
    if (offer && "IntersectionObserver" in window) {
      var seen = new IntersectionObserver(function (entries) {
        for (var i = 0; i < entries.length; i++) {
          if (entries[i].isIntersecting) {
            seen.disconnect();
            window.plTrack("offer_view", offer.getAttribute("data-offer") || "");
            return;
          }
        }
      }, { threshold: 0.5 });
      seen.observe(offer);
    }
  } catch (e) { /* the page works the same without it */ }

  // Affiliate links (rel="sponsored", stamped data-aff="<program>" by scripts/affiliates.py): which program, from
  // which page. Counted like any other event; the destination URL is never sent.
  // Links that already carry data-track (the /desk/ book cards send affiliate_click with an ISBN) are counted by the
  // data-track handler instead.
  function countAffiliate(ev) {
    var s = ev.target && ev.target.closest && ev.target.closest('a[rel~="sponsored"]');
    if (!s || s.hasAttribute("data-track")) return;
    var prog = s.getAttribute("data-aff") || "";
    if (!prog) { try { prog = new URL(s.href).hostname.replace(/^www\./, ""); } catch (e) { prog = "unknown"; } }
    var slug = location.pathname.replace(/\/+$/, "").split("/").pop() || "home";
    window.plTrack("affiliate_click", (prog + " " + slug).slice(0, 110));
  }
  // A middle click opens the link in a new tab and fires auxclick, never click. Count it for paid links only; the
  // data-track book cards on /desk/ are counted the same way so both kinds of paid link agree.
  document.addEventListener("auxclick", function (ev) {
    try {
      if (ev.button !== 1) return;
      countAffiliate(ev);
      var t = ev.target && ev.target.closest && ev.target.closest('a[rel~="sponsored"][data-track]');
      if (t) window.plTrack(t.getAttribute("data-track"), t.getAttribute("data-track-meta") || "");
    } catch (e) { /* never interfere with the link */ }
  }, true);

  // At the moment of the click, add the first-touch channel label (ach), the Reddit click id (arc), the first link's
  // tag (atg, its utm_content, which names one ad) and the day first seen (ad) to the ModernTex trial link. The server turns them into the first-party pl_attr cookie so a purchase after
  // the 7-day trial can still be credited (Safari drops script-written storage after 7 days). Nothing is added for a
  // direct visitor with no ad click, and this file does nothing at all under Do Not Track.
  function tagTrialLink(a) {
    try {
      var ch = channel().replace(/[^\w.\-:]/g, "").slice(0, 40);
      var rc = rdtClick ? String(rdtClick).replace(/[^\w.\-:=]/g, "").slice(0, 128) : "";
      if (!rc && (!ch || ch === "direct")) return;
      var f = attr.first || attr.last;
      var u = new URL(a.href, location.href);
      if (u.origin !== location.origin) return;
      var tg = contentTag().replace(/[^\w.\-]/g, "");
      u.searchParams.delete("ach"); u.searchParams.delete("arc"); u.searchParams.delete("atg"); u.searchParams.delete("ad");
      if (ch) u.searchParams.set("ach", ch);
      if (rc) u.searchParams.set("arc", rc);
      if (tg) u.searchParams.set("atg", tg);
      if (f && f.d) u.searchParams.set("ad", String(f.d).slice(0, 10));
      a.setAttribute("href", u.pathname + u.search);
    } catch (e) { /* never interfere with the download */ }
  }

  // The ModernTex trial is a plain download link, not a fetch, so the wrapper
  // above never sees it. Count the click: trial downloads against later
  // checkout_click/sales is the whole funnel the trial exists to measure.
  // The path a link leads to on this site, without a trailing slash; "" for another site or an address that cannot be read.
  function ownPath(a) {
    try {
      var u = new URL(a.getAttribute("href"), location.href);
      return u.origin === location.origin ? u.pathname.replace(/\/$/, "") : "";
    } catch (e) { return ""; }
  }
  document.addEventListener("click", function (ev) {
    try {
      var a = ev.target && ev.target.closest && ev.target.closest("a[href]");
      // On a page with "Send to my Mac" (site/send-to-mac.js), a trial click by a visitor who is not on a Mac points
      // at the email form and downloads nothing. It is still sent as the same event, so the hero test's count keeps
      // its meaning, but the meta says "<app>-not-mac" and the funnel counts it apart from real downloads.
      var nm = a && a.getAttribute("data-s2m-intercept") === "1" ? "-not-mac" : "";
      // A real download by a visitor who first arrived from a "Send to my Mac" email (utm_campaign=send-to-mac) reads
      // "<app>-s2m", so trials started on the Mac after that email can be counted.
      var f0 = attr.first || attr.last;
      if (!nm && f0 && f0.c === "send-to-mac") nm = "-s2m";
      if (a && a.getAttribute("href").indexOf("moderntex-download?trial=1") !== -1) {
        window.plTrack("trial_download", "moderntex" + nm);
        if (nm !== "-not-mac") tagTrialLink(a);
      }
      // The trial button in a guide (?src=guide&trial=1) counts itself through data-track (guide_mtx_trial), so it only
      // needs the arrival tags here, or a sale that follows the trial has no source.
      if (a && /moderntex-download\?src=guide&trial=1/.test(a.getAttribute("href"))) tagTrialLink(a);
      if (a && a.getAttribute("href").indexOf("outbound-veil-download?trial=1") !== -1) {
        window.plTrack("ov_trial_download", "outbound-veil" + nm);
      }
      if (a && a.getAttribute("href").indexOf("legroom-download?trial=1") !== -1) {
        window.plTrack("lg_trial_download", "legroom" + nm);
      }
      // Keyfeel's page links ?download=1 (since 1.1.0 there is one download); ?trial=1 is the old link, kept so cached pages still count.
      if (a && /keyfeel-download\?(download|trial)=1/.test(a.getAttribute("href"))) {
        window.plTrack("kf_trial_download", "keyfeel" + nm);
      }
      if (a && /tapefolio-download\?(download|trial)=1/.test(a.getAttribute("href"))) {
        window.plTrack("tf_trial_download", "tapefolio" + nm);
      }
      if (a && /panely-download\?(download|trial)=1/.test(a.getAttribute("href"))) {
        window.plTrack("pn_trial_download", "panely" + nm);
      }
      if (a && /summonly-download\?(download|trial)=1/.test(a.getAttribute("href"))) {
        window.plTrack("sm_trial_download", "summonly" + nm);
      }
      // Vitae's link is a path on this site, /vitae/download, not a function address with ?trial=1.
      if (a && ownPath(a) === "/vitae/download") {
        window.plTrack("vt_trial_download", "vitae" + nm);
      }
      if (a && a.getAttribute("href").indexOf("nee-download?trial=1") !== -1) {
        window.plTrack("nee_trial_download", "nee" + nm);
      }
      if (a && a.getAttribute("href").indexOf("lenses-download?trial=1") !== -1) {
        window.plTrack("lenses_trial_download", "lenses" + nm);
      }
      if (a && /lenscrib-download\?(download|trial)=1/.test(a.getAttribute("href"))) {
        window.plTrack("lcb_trial_download", "lenscrib" + nm);
      }
      if (a && /\/porchlight-download\?download=1(&|#|$)/.test(a.getAttribute("href"))) {
        window.plTrack("porch_trial_download", "porchlight" + nm);
      }
      if (a && /modernpaper-download\?(download|trial)=1/.test(a.getAttribute("href"))) {
        window.plTrack("mp_trial_download", "modernpaper" + nm);
      }
      countAffiliate(ev);
      // Anything else marked data-track="<event>" (optional data-track-meta):
      // template downloads, the phone sticky bar.
      var t = ev.target && ev.target.closest && ev.target.closest("[data-track]");
      if (t) window.plTrack(t.getAttribute("data-track"), t.getAttribute("data-track-meta") || "");
    } catch (e) { /* never interfere with the download */ }
  }, true);

  // Behaviour counts (netlify/lib/behaviour.mjs): where people click on a page, how far they scroll, how long the price,
  // the buy button and the trial link are on screen, how long until the first buy or trial click, and whether a mouse
  // pointer rests on those buttons without a click. On about 15 in 100 page views, the mouse position is also sampled
  // about 10 times a second (at most 600 samples) and counted into a coarse 10 x 25 grid here in the browser; only the
  // grid counts are sent, never a path. No cursor grid with Global Privacy Control on or a European time zone (the server
  // also drops it for the EEA, UK and Switzerland). Nothing is sent from a page view with no press, key, scroll or mouse movement.
  // Outside European time zones, and never with Global Privacy Control or Do Not Track on (the server also drops these for
  // the EEA, UK and Switzerland), three more counts: each buy button and trial link on its own (seen, ms on screen, mouse
  // rested on it, clicked); the order of moves between the price, the FAQ, the refund terms, and the buy and trial clicks,
  // each order once per page view; and the first kind of input used with the width class of the window. No visitor ID.
  // Redaction: no key, input or selection listener is added here; a click inside a form field, or on anything inside one,
  // is ignored; elements are named by data-track, id, or tag and position only, never by their text, link or value.
  // Everything is held in memory and sent (sendBeacon) each time the page is hidden or left, as what changed since the last batch.
  try {
    (function () {
      var doc = document, win = window;
      if (!doc.querySelectorAll || !doc.documentElement || !win.addEventListener) return;
      var now = function () { return win.performance && performance.now ? performance.now() : Date.now(); };
      var FIELD = "input, textarea, select, option, [contenteditable], [contenteditable] *";
      var INTERACTIVE = "a[href], button, input, select, textarea, label, summary, details, [role=button], [role=link], [role=tab], [tabindex], [data-track], [onclick]";
      var BX_BUDGET = 3800;
      var BUY = "#checkout-btn, .pr-checkout-btn, .pl-buy, button[data-product]";
      var TRIAL = 'a[href*="-download?trial=1"], a[href*="-download?download=1"]';
      var FAQ = "#faq, [data-bx=faq], .faq-section, .tool-faq, .faq-list";
      var tz = "";
      try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { tz = ""; }
      var gpc = navigator.globalPrivacyControl === true;
      var outsideEurope = !gpc && !/^(Europe\/|Atlantic\/(Reykjavik|Canary|Madeira|Azores|Faroe)$)/.test(tz);
      var sampled = outsideEurope && Math.random() < 0.15;
      var extras = outsideEurope;   // Do Not Track never gets this far
      // Ids present when this runs are the page's own. Ids added later (a tool rendering pasted text, for example) could
      // carry a visitor's words, so they are never used in a name.
      var ownIds = {};
      try { var idl = doc.querySelectorAll("[id]"); for (var q = 0; q < idl.length; q++) ownIds[idl[q].id] = 1; } catch (e) { /* none */ }
      // A batch is sent after a press, key or scroll (the interaction flag above) or a real mouse movement, so a visitor who
      // only rests the mouse on the buy button and leaves still counts toward hesitation.
      var mouseSeen = false;

      var st = { n: 1, s: [], c: [], r: [], d: [], w: { pricing: 0, buy: 0, trial: 0 }, f: {}, hv: {}, m: {} };
      var sentMarks = {}, maxMark = 0, firstClick = {}, hover = { buy: null, trial: null }, msamples = 0;
      // The extra counts live outside st: a placement that did not fit in one batch waits for the next.
      var places = [], steps = [], stepSeen = {}, orders = [], firstInput = "", deviceSent = false;

      function inField(el) { try { return !!(el && el.closest && el.closest(FIELD)); } catch (e) { return true; } }
      function kindOf(el) {
        if (!el || !el.closest) return "";
        if (el.closest(BUY)) return "buy";
        if (el.closest(TRIAL)) return "trial";
        return "";
      }
      // data-track name, else the nearest id, else tag:nth path (at most 6 steps). Never text, href or value.
      function nameOf(el) {
        var t = el.closest && el.closest("[data-track]");
        if (t) { var v = String(t.getAttribute("data-track") || "").toLowerCase().replace(/[^a-z0-9_:-]/g, "").slice(0, 48); if (v) return "dt:" + v; }
        var steps = [], cur = el;
        while (cur && cur.nodeType === 1 && cur !== doc.body && steps.length < 6) {
          if (cur.id && ownIds[cur.id] === 1 && /^[A-Za-z][\w-]{0,47}$/.test(cur.id)) { steps.unshift("#" + cur.id); break; }
          var tag = String(cur.tagName || "").toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 10) || "x";
          var i = 1, sib = cur;
          while ((sib = sib.previousElementSibling)) if (sib.tagName === cur.tagName) i++;
          steps.unshift(i > 1 ? tag + ":" + Math.min(i, 99) : tag);
          cur = cur.parentElement;
        }
        if (!steps.length) return "body";
        while (steps.length > 1 && steps.join(">").length > 64) steps.shift();
        return steps.join(">");
      }
      // Every buy button and trial link on the page when this runs, each under a name of its own (two buttons can share a data-track).
      function findPlaces() {
        var used = {};
        [["b", BUY], ["t", TRIAL]].forEach(function (pair) {
          var els = doc.querySelectorAll(pair[1]);
          for (var i = 0; i < els.length && places.length < 40; i++) {
            var name = nameOf(els[i]), base = name.indexOf("dt:") === 0 ? name.slice(0, 48) : "dt:" + (pair[0] === "b" ? "buy" : "trial"), n = 1;
            while (used[pair[0] + name]) name = base + ":" + (++n);
            used[pair[0] + name] = 1;
            places.push({ el: els[i], k: pair[0], name: name, on: null, ms: 0, over: null, exposed: 0, rested: 0, clicked: 0, sent: {} });
          }
        });
      }
      function placeOf(el) {
        var hit = el && el.closest && (el.closest(BUY) || el.closest(TRIAL));
        for (var i = 0; hit && i < places.length; i++) if (places[i].el === hit) return places[i];
        return null;
      }
      function settleRest(pl) { if (pl.over != null && now() - pl.over >= 500) pl.rested = 1; }
      // The last two steps, and the last three when the visitor came back to where they were, each kept once per page view.
      function step(k) {
        var len = steps.length;
        if (!extras || steps[len - 1] === k) return;
        steps.push(k);
        var found = len ? [steps[len - 1] + ">" + k] : [];
        if (len > 1 && steps[len - 2] === k) found.push(k + ">" + steps[len - 1] + ">" + k);
        found.forEach(function (o) { if (!stepSeen[o]) { stepSeen[o] = 1; orders.push(o); } });
      }
      function input(kind) { if (!firstInput) firstInput = kind; }
      function placeRows() {
        var rows = [];
        places.forEach(function (pl) {
          settleRest(pl);
          var now1 = { exposed: pl.exposed, rested: pl.rested, clicked: pl.clicked, both: pl.rested && pl.clicked ? 1 : 0 };
          var row = [pl.k, pl.name], any = pl.ms >= 1;
          ["exposed", "ms", "rested", "clicked", "both"].forEach(function (f) {
            if (f === "ms") { row.push(Math.round(pl.ms)); return; }
            var fresh = now1[f] && !pl.sent[f] ? 1 : 0;
            if (fresh) any = true;
            row.push(fresh);
          });
          if (any) rows.push({ pl: pl, row: row, w: row[4] + row[5] + row[6] });
        });
        // At most 8 in a batch, the ones used first; the rest wait.
        return rows.sort(function (a, b) { return b.w - a.w || b.row[2] - a.row[2]; }).slice(0, 8);
      }
      function pageCell(x, y) {
        var w = win.innerWidth || 1, h = Math.max(doc.documentElement.scrollHeight || 1, 1);
        var cx = Math.min(9, Math.max(0, Math.floor((10 * x) / w)));
        var cy = Math.min(24, Math.max(0, Math.floor((25 * (y + (win.scrollY || 0))) / h)));
        return cy * 10 + cx;
      }

      // Clicks: element and position, rage (3 within 600 ms near one spot), dead (a picture or heading, or anything showing
      // a hand pointer, that does nothing when clicked), and time to the first buy or trial click.
      var recent = [];
      doc.addEventListener("click", function (ev) {
        try {
          var el = ev.target;
          if (!el || el.nodeType !== 1 || inField(el) || typeof ev.clientX !== "number") return;
          var name = nameOf(el), r = el.getBoundingClientRect ? el.getBoundingClientRect() : null, cell = null;
          if (r && r.width > 0 && r.height > 0) {
            var ex = Math.min(2, Math.max(0, Math.floor((3 * (ev.clientX - r.left)) / r.width)));
            var ey = Math.min(2, Math.max(0, Math.floor((3 * (ev.clientY - r.top)) / r.height)));
            cell = ey * 3 + ex;
          }
          if (st.c.length < 40) st.c.push([name, cell, pageCell(ev.clientX, ev.clientY)]);
          var t = now();
          recent = recent.filter(function (c) { return t - c.t < 600 && Math.abs(c.x - ev.clientX) < 40 && Math.abs(c.y - ev.clientY) < 40; });
          recent.push({ t: t, x: ev.clientX, y: ev.clientY });
          if (recent.length === 3 && st.r.length < 10) st.r.push(name);
          if (!el.closest(INTERACTIVE)) {
            var tag = String(el.tagName || "").toLowerCase(), cursor = "";
            try { cursor = win.getComputedStyle(el).cursor; } catch (e) { cursor = ""; }
            if ((/^(img|svg|path|picture|video|h1|h2|h3)$/.test(tag) || cursor === "pointer") && st.d.length < 10) st.d.push(name);
          }
          var k = kindOf(el);
          if (k) {
            if (!(k in firstClick)) { firstClick[k] = 1; st.f[k] = Math.round(t - pageStart); }
            if (hover[k]) hover[k].clicked = 1;
          }
          if (extras) {
            input(ev.detail === 0 ? "key" : ev.pointerType === "touch" || ev.pointerType === "pen" ? "touch" : "mouse");
            var pl = placeOf(el);
            if (pl) { settleRest(pl); pl.clicked = 1; pl.exposed = 1; }
            if (k) step(k);
            else {
              // Opening the refund terms: our own heading is checked here and only the word "refund" is counted.
              var terms = el.closest("summary, [data-bx=refund]");
              if (terms && /refund/i.test(terms.textContent || "")) step("refund");
            }
          }
        } catch (e) { /* never interfere with the click */ }
      }, { capture: true, passive: true });

      // Scroll depth: the share of the page that has been on screen, at 25, 50, 75 and 100 percent.
      function onScroll() {
        try {
          var h = doc.documentElement.scrollHeight || 1;
          var seen = Math.min(1, ((win.scrollY || 0) + (win.innerHeight || 0)) / h);
          [25, 50, 75, 100].forEach(function (m) { if (seen * 100 >= m - 1 && !sentMarks[m]) { sentMarks[m] = 1; st.s.push(m); } });
        } catch (e) { /* ignore */ }
      }
      win.addEventListener("scroll", onScroll, { passive: true });
      win.addEventListener("load", onScroll);

      // Dwell: ms each of the price, buy button and trial link was at least half on screen while the tab was visible.
      if ("IntersectionObserver" in win) {
        var targets = { buy: doc.querySelector(BUY), trial: doc.querySelector(TRIAL) };
        // The price block: an element marked as such, else the section or box holding the buy button (on ModernTex, the hero's #buy).
        targets.pricing = doc.querySelector("#price, #pricing, [data-bx=pricing]") || (targets.buy && (targets.buy.closest("section, aside") || targets.buy.parentElement));
        var since = {};
        var io = new IntersectionObserver(function (entries) {
          entries.forEach(function (e) {
            var k = e.target.getAttribute("data-bx-k");
            // At least half of it on screen, or (for a block taller than the screen) at least half the screen filled by it.
            var vh = (e.rootBounds && e.rootBounds.height) || win.innerHeight || 1;
            var on = e.isIntersecting && (e.intersectionRatio >= 0.5 || (e.intersectionRect && e.intersectionRect.height >= 0.5 * vh));
            if (on) { if (since[k] == null) since[k] = now(); }
            else if (since[k] != null) { st.w[k] += now() - since[k]; since[k] = null; }
          });
        }, { threshold: [0, 0.1, 0.2, 0.3, 0.4, 0.5] });
        ["pricing", "buy", "trial"].forEach(function (k) {
          var el = targets[k];
          if (el && !el.hasAttribute("data-bx-k")) { el.setAttribute("data-bx-k", k); io.observe(el); }
        });
        // While the tab is hidden nothing counts: a flush stops the clocks and showing the tab again restarts them.
        var paused = false;
        st.stopDwell = function () { if (paused) return; paused = true; for (var k in since) if (since[k] != null) st.w[k] += now() - since[k]; };
        st.resumeDwell = function () { paused = false; for (var k in since) if (since[k] != null) since[k] = now(); };

        // The extra counts: every placement by itself, and the price and FAQ as steps once they have been on screen for a second.
        if (extras) {
          var held = false;
          findPlaces();
          var parts = [{ k: "pricing", el: targets.pricing }, { k: "faq", el: doc.querySelector(FAQ) }].filter(function (x) { return x.el; });
          var wait = function (x) {
            clearTimeout(x.timer);
            x.timer = setTimeout(function () { if (x.on && !x.done && doc.visibilityState !== "hidden") { x.done = 1; step(x.k); } }, 1000);
          };
          var io2 = new IntersectionObserver(function (entries) {
            entries.forEach(function (e) {
              var vh = (e.rootBounds && e.rootBounds.height) || win.innerHeight || 1;
              var on = !!(e.isIntersecting && (e.intersectionRatio >= 0.5 || (e.intersectionRect && e.intersectionRect.height >= 0.5 * vh)));
              places.forEach(function (pl) {
                if (pl.el !== e.target) return;
                if (on) { pl.exposed = 1; if (pl.on == null) pl.on = now(); }
                else if (pl.on != null) { if (!held) pl.ms += now() - pl.on; pl.on = null; }
              });
              parts.forEach(function (x) {
                if (x.el !== e.target || on === !!x.on) return;
                x.on = on; x.done = 0;
                if (on) wait(x); else clearTimeout(x.timer);
              });
            });
          }, { threshold: [0, 0.1, 0.2, 0.3, 0.4, 0.5] });
          places.forEach(function (pl) { io2.observe(pl.el); });
          parts.forEach(function (x) { if (!places.some(function (pl) { return pl.el === x.el; })) io2.observe(x.el); });
          st.stopPlaces = function () {
            if (held) return;
            held = true;
            places.forEach(function (pl) { if (pl.on != null) pl.ms += now() - pl.on; settleRest(pl); pl.over = null; });
            parts.forEach(function (x) { clearTimeout(x.timer); });
          };
          st.resumePlaces = function () {
            held = false;
            places.forEach(function (pl) { if (pl.on != null) pl.on = now(); });
            parts.forEach(function (x) { if (x.on && !x.done) wait(x); });
          };
        }
      }

      // Hesitation: a mouse pointer resting 500 ms or more on the buy button or trial link, and whether it was clicked.
      doc.addEventListener("pointerover", function (ev) {
        try {
          if (ev.pointerType !== "mouse") return;
          mouseSeen = true;
          var over = extras && placeOf(ev.target);
          if (over && over.over == null) over.over = now();
          var k = kindOf(ev.target);
          if (k && kindOf(ev.relatedTarget) === k) return;
          if (k && !hover[k]) hover[k] = { t: now(), long: 0, clicked: firstClick[k] ? 1 : 0 };
          else if (k && hover[k] && !hover[k].long) hover[k].t = now();
          if (k) hover[k].in = 1;
        } catch (e) { /* ignore */ }
      }, { passive: true });
      doc.addEventListener("pointerout", function (ev) {
        try {
          var left = extras && placeOf(ev.target);
          if (left && placeOf(ev.relatedTarget) !== left) { settleRest(left); left.over = null; }
          var k = kindOf(ev.target);
          if (k && kindOf(ev.relatedTarget) === k) return; // moved onto a part of the same button
          if (k && hover[k] && !hover[k].long && now() - hover[k].t >= 500) hover[k].long = 1;
          if (k && hover[k]) hover[k].in = 0;
        } catch (e) { /* ignore */ }
      }, { passive: true });

      doc.addEventListener("pointermove", function (ev) { if (ev.pointerType === "mouse") { mouseSeen = true; input("mouse"); } }, { passive: true });
      if (extras) doc.addEventListener("pointerdown", function (ev) { input(ev.pointerType === "mouse" ? "mouse" : "touch"); }, { passive: true });

      // Cursor grid, sampled page views only: the last mouse position, read about 10 times a second while it moves.
      if (sampled) {
        var lastMove = null, lastTake = 0;
        doc.addEventListener("pointermove", function (ev) {
          if (ev.pointerType !== "mouse" || msamples >= 600) return;
          lastMove = ev;
          var t = now();
          if (t - lastTake < 100) return;
          lastTake = t;
          var c = pageCell(ev.clientX, ev.clientY);
          st.m[c] = (st.m[c] || 0) + 1;
          msamples++;
        }, { passive: true });
      }

      function flush() {
        try {
          // A fault in the button counts must not cost the older counts their batch.
          try { if (st.stopPlaces) st.stopPlaces(); } catch (e) { extras = false; }
          if (!interacted && !mouseSeen) return;
          if (st.stopDwell) st.stopDwell();
          for (var k in hover) {
            var h = hover[k];
            if (h && h.in && !h.long && now() - h.t >= 500) h.long = 1;
            if (h && h.long && !h.sent) { st.hv[k] = [1, h.clicked ? 1 : 0]; h.sent = 1; }
          }
          var v = { n: st.n, s: st.s, c: st.c, r: st.r, d: st.d, w: {}, f: st.f, hv: st.hv };
          ["pricing", "buy", "trial"].forEach(function (k) { if (st.w[k] >= 1) v.w[k] = Math.round(st.w[k]); });
          var cells = [];
          for (var c in st.m) cells.push((+c).toString(36) + ":" + Math.min(st.m[c], 50).toString(36));
          if (cells.length) v.m = cells.join(",");
          var rows = extras ? placeRows() : [], sentOrders = orders.slice(0, 12);
          if (rows.length) v.pl = rows.map(function (r) { return r.row; });
          if (sentOrders.length) v.sq = sentOrders;
          if (extras && !deviceSent) {
            var ww = win.innerWidth || 0;
            // Scrolled with no pointer or click yet: a phone or tablet by its pointer, else the keyboard or wheel of a computer.
            var coarse = false;
            try { coarse = !!(win.matchMedia && win.matchMedia("(pointer: coarse)").matches); } catch (e) { coarse = false; }
            v.dv = (firstInput || (coarse ? "touch" : "mouse")) + "-" + (ww < 768 ? "s" : ww < 1200 ? "m" : "l");
          }
          var empty = !v.n && !v.pl && !v.sq && !v.dv && !v.s.length && !v.c.length && !v.r.length && !v.d.length && !v.m
            && !Object.keys(v.w).length && !Object.keys(v.f).length && !Object.keys(v.hv).length;
          // Keep the batch under BX_BUDGET bytes (the server takes up to 4096): drop the last clicks, then the cursor grid, then the order of moves.
          var body = { t: "bx", p: location.pathname, h: location.hostname, v: v };
          while (JSON.stringify(body).length > BX_BUDGET && v.c.length) v.c.pop();
          if (JSON.stringify(body).length > BX_BUDGET) delete v.m;
          if (JSON.stringify(body).length > BX_BUDGET && v.sq) { delete v.sq; sentOrders = []; }
          if (!empty && JSON.stringify(body).length <= BX_BUDGET) {
            send(body);
            rows.forEach(function (r) {
              r.pl.ms = 0;
              ["exposed", null, "rested", "clicked", "both"].forEach(function (f, i) { if (f && r.row[i + 2]) r.pl.sent[f] = 1; });
            });
            orders = orders.slice(sentOrders.length);
            if (v.dv) deviceSent = true;
          }
          st.n = 0; st.s = []; st.c = []; st.r = []; st.d = []; st.w = { pricing: 0, buy: 0, trial: 0 }; st.f = {}; st.hv = {}; st.m = {};
        } catch (e) { /* analytics must never break the page */ }
      }
      win.addEventListener("pagehide", flush);
      doc.addEventListener("visibilitychange", function () {
        if (doc.visibilityState === "hidden") flush();
        else {
          if (st.resumeDwell) st.resumeDwell();
          if (st.resumePlaces) st.resumePlaces();
        }
      });
    })();
  } catch (e) { /* the page works the same without it */ }
})();
