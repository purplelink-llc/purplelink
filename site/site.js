// Accessibility — WAI-ARIA APG keyboard support for [role="tablist"].
// Runs regardless of reduced-motion. Wires arrow / Home / End navigation,
// maintains roving tabindex, and triggers click on the target tab so each
// page's own tab-switch handler still runs.
(() => {
  const init = (tablist) => {
    const tabs = [...tablist.querySelectorAll('[role="tab"]')];
    if (!tabs.length) return;

    const setActive = (idx, focus = true) => {
      tabs.forEach((t, i) => {
        t.tabIndex = i === idx ? 0 : -1;
      });
      if (focus) tabs[idx].focus();
      tabs[idx].click();
    };

    // Initial roving-tabindex state: 0 on the currently-selected tab, -1 elsewhere.
    let initial = tabs.findIndex(t => t.getAttribute('aria-selected') === 'true');
    if (initial < 0) initial = 0;
    tabs.forEach((t, i) => { t.tabIndex = i === initial ? 0 : -1; });

    tablist.addEventListener('keydown', (e) => {
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      let target = null;
      switch (e.key) {
        case 'ArrowLeft':  target = (i - 1 + tabs.length) % tabs.length; break;
        case 'ArrowRight': target = (i + 1) % tabs.length; break;
        case 'Home':       target = 0; break;
        case 'End':        target = tabs.length - 1; break;
      }
      if (target === null) return;
      e.preventDefault();
      setActive(target);
    });
  };

  document.querySelectorAll('[role="tablist"]').forEach(init);
})();

(() => {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  if (reduceMotion.matches) return;
  // No IntersectionObserver means nothing would ever un-hide these elements.
  if (!('IntersectionObserver' in window)) return;

  const SELECTORS = [
    '.service-item',
    '.product-item-link',
    '.feature-item',
    '.flagship-head',
    '.flagship-shot',
    '.flagship-point',
    '.scholar-inner',
    '.tools-inner',
    '.fact',
    '.blog-post-item',
    '.changelog-entry',
    '.oss-copy',
    '.section-top',
    '.waitlist-section h2',
    '.waitlist-section p',
    '.waitlist-section .waitlist-form',
    '.screenshots-section h2',
    '.screenshot-grid',
    '.post-hero',
  ];

  const hidden = new Set();

  const io = new IntersectionObserver(
    entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('is-visible');
        hidden.delete(entry.target);
        io.unobserve(entry.target);
      });
    },
    { threshold: 0.07, rootMargin: '0px 0px -28px 0px' }
  );

  const viewH = window.innerHeight;

  // Measure every candidate first, then write: a read and a write per element forces a layout each time.
  const targets = [];
  SELECTORS.forEach(sel => document.querySelectorAll(sel).forEach(el => targets.push([el, sel])));
  const bottoms = targets.map(([el]) => el.getBoundingClientRect().bottom);
  targets.forEach(([el, sel], n) => {
    // skip elements already fully in viewport on load
    if (bottoms[n] < viewH * 0.85) return;

    el.classList.add('will-reveal');

    // stagger siblings within the same parent
    const siblings = el.parentElement
      ? [...el.parentElement.querySelectorAll(sel)]
      : [];
    const idx = siblings.indexOf(el);
    if (idx > 0) {
      // Short and capped: a fast scroll should never meet a blank block waiting its turn.
      el.style.transitionDelay = `${Math.min(idx * 0.04, 0.12)}s`;
    }

    io.observe(el);
    hidden.add(el);
  });

  // The observer only fires for a page that is actually being drawn. A
  // background tab, a headless renderer or a screenshot service runs this
  // script, gets the elements hidden, and never gets them back — the section
  // ships blank. Reveal anything still waiting after a beat, so the animation
  // stays an enhancement rather than a precondition for seeing the content.
  const revealRest = () => {
    hidden.forEach(el => {
      el.classList.add('is-visible');
      io.unobserve(el);
    });
    hidden.clear();
  };
  setTimeout(revealRest, 2000);
  if (document.visibilityState === 'hidden') revealRest();
  // Reduced motion switched on mid-visit: show everything still waiting at once.
  if (reduceMotion.addEventListener) reduceMotion.addEventListener('change', e => { if (e.matches) revealRest(); });
})();

// ModernTex: someone who pressed "Buy" inside the trial app (?from=trial), or
// who downloaded the trial from this browser in the last 14 days, already has
// it, so lead with the buy button instead of offering the trial again.
(() => {
  let recent = false;
  try {
    const at = Number(localStorage.getItem("pl_mtx_trial") || 0);
    recent = at > 0 && Date.now() - at < 14 * 86400000;
  } catch (e) { /* storage blocked */ }
  const fromApp = new URLSearchParams(location.search).get("from") === "trial";
  if (!fromApp && !recent) return;
  const buy = document.getElementById("checkout-btn");
  const trial = document.getElementById("trial-download");
  if (!buy || !trial) return;
  buy.classList.replace("btn-ghost", "btn-primary");
  trial.classList.replace("btn-primary", "btn-ghost");
  trial.parentNode.insertBefore(buy, trial);
  if (!fromApp) trial.textContent = "Download the trial again";
})();

// Remembered choices. A control marked data-remember="<key>" keeps its last
// value in localStorage: the LaTeX engine, the Word style, the Paper Review
// tier and field. Restored after every deferred page script has run, with a
// change event, so each page's own handlers (prices, labels) see the value.
// Storage can be missing or throw (private windows); the page works without it.
(() => {
  const KEY = "pl_prefs";
  let prefs = {};
  try { prefs = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { prefs = {}; }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch (e) { /* ignore */ } };

  const restore = () => {
    document.querySelectorAll("select[data-remember]").forEach((sel) => {
      const k = sel.dataset.remember;
      const v = prefs[k];
      if (v && sel.value !== v && [...sel.options].some((o) => o.value === v)) {
        sel.value = v;
        sel.dispatchEvent(new Event("change", { bubbles: true }));
      }
      sel.addEventListener("change", () => { prefs[k] = sel.value; save(); });
    });

    document.querySelectorAll('input[type="radio"][data-remember]').forEach((radio) => {
      const k = radio.dataset.remember;
      if (prefs[k] === radio.value && !radio.checked) {
        radio.checked = true;
        radio.dispatchEvent(new Event("change", { bubbles: true }));
      }
      radio.addEventListener("change", () => { if (radio.checked) { prefs[k] = radio.value; save(); } });
    });
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", restore);
  else restore();

  // A link marked data-set-pref="key=value" records that choice when clicked,
  // so the field pages preselect their profile on the Paper Review upload page.
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("[data-set-pref]");
    if (!a) return;
    const [k, v] = a.dataset.setPref.split("=");
    if (k && v) { prefs[k] = v; save(); }
  });
})();

// Recently used tools. Each visit to a tool page is remembered (last six, in
// this browser only), and pages with a [data-recent-tools] slot list them so a
// returning visitor is one click from the tool they came back for.
(() => {
  const KEY = "pl_recent_tools";
  let list = [];
  try { list = JSON.parse(localStorage.getItem(KEY) || "[]") || []; } catch (e) { list = []; }
  if (!Array.isArray(list)) list = [];

  const m = location.pathname.match(/^\/tools\/([a-z0-9-]+)\/$/);
  const h1 = document.querySelector(".tools-hero h1");
  if (m && h1) {
    const href = "/tools/" + m[1] + "/";
    const title = h1.textContent.replace(/\s+/g, " ").trim().slice(0, 60);
    list = [{ href, title }].concat(list.filter((t) => t && t.href !== href)).slice(0, 6);
    try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) { /* ignore */ }
  }

  document.querySelectorAll("[data-recent-tools]").forEach((slot) => {
    const items = list.filter((t) => t && typeof t.href === "string" && /^\/tools\/[a-z0-9-]+\/$/.test(t.href) && t.href !== location.pathname);
    if (!items.length) return;
    const label = document.createElement("span");
    label.className = "recent-tools-label";
    label.textContent = "Recently used";
    slot.appendChild(label);
    items.forEach((t) => {
      const a = document.createElement("a");
      a.className = "tool-chip";
      a.href = t.href;
      a.textContent = t.title;
      slot.appendChild(a);
    });
    slot.hidden = false;
  });
})();

// Blog index topic filter. The chips stay hidden without JavaScript, so every
// post is listed; with it, one click narrows the list to a topic.
(() => {
  const bar = document.querySelector("[data-blog-filter]");
  if (!bar) return;
  const items = [...document.querySelectorAll(".blog-post-item[data-topic]")];
  const buttons = [...bar.querySelectorAll("button[data-filter]")];
  // An empty status node goes into the page first and gets its text later, so screen readers announce the change.
  const live = document.createElement("p");
  live.className = "visually-hidden";
  live.setAttribute("role", "status");
  bar.insertAdjacentElement("afterend", live);
  const apply = (topic) => {
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === topic)));
    let shown = 0;
    items.forEach((it) => {
      it.hidden = topic !== "all" && it.dataset.topic !== topic;
      if (!it.hidden) shown++;
    });
    live.textContent = topic === "all" ? "" : `${shown} ${shown === 1 ? "post" : "posts"} shown`;
  };
  buttons.forEach((b) => b.addEventListener("click", () => apply(b.dataset.filter)));
  bar.hidden = false;
})();

// Copy button on code blocks in guides and templates (four or more lines).
(() => {
  if (!navigator.clipboard) return;
  document.querySelectorAll(".post-body pre").forEach((pre) => {
    if ((pre.textContent.match(/\n/g) || []).length < 3) return;
    // Read the code before the button goes in, or its label is copied too.
    const text = pre.innerText;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "code-copy";
    btn.textContent = "Copy";
    const live = document.createElement("span");
    live.className = "visually-hidden";
    live.setAttribute("role", "status");
    btn.addEventListener("click", () => {
      navigator.clipboard.writeText(text).then(() => {
        btn.textContent = "Copied";
        live.textContent = "Copied to clipboard";
        setTimeout(() => { btn.textContent = "Copy"; live.textContent = ""; }, 1600);
      }, () => { btn.textContent = "Select and copy"; live.textContent = "Could not copy. Select the code and copy it."; });
    });
    pre.classList.add("has-copy");
    pre.appendChild(btn);
    pre.appendChild(live);
  });
})();

// "Clear what this browser remembers" on /privacy/: removes every key the
// site writes (saved choices, recent tools, checklist ticks, unsent drafts).
(() => {
  const btn = document.querySelector("[data-clear-prefs]");
  if (!btn) return;
  const status = document.querySelector("[data-clear-prefs-status]");
  btn.addEventListener("click", () => {
    let n = 0;
    try {
      Object.keys(localStorage).forEach((k) => {
        if (k.startsWith("pl_") || k.startsWith("purplelink-")) { localStorage.removeItem(k); n++; }
      });
      if (status) status.textContent = n ? "Cleared. Nothing from this site is stored in this browser now." : "There was nothing stored.";
    } catch (e) {
      if (status) status.textContent = "This browser blocks site storage, so nothing was stored.";
    }
  });
})();

// In-page filter for the tools and guides indexes. The input names the items
// it filters (data-list-filter="<selector>"); sections left with no match are
// hidden too. "/" focuses the box, Escape clears it.
(() => {
  const input = document.querySelector("[data-list-filter]");
  if (!input) return;
  const items = [...document.querySelectorAll(input.dataset.listFilter)];
  const status = input.parentElement.querySelector(".list-filter-status");
  const sections = [...new Set(items.map((el) => el.closest("section")).filter(Boolean))];
  const norm = (t) => t.toLowerCase().replace(/\s+/g, " ");
  // Price words make "free" and "paid" work as filters: a card's price label
  // decides, and cards without one take data-list-default (free, on /tools/).
  const priceWord = (el) => {
    const price = el.querySelector("[class$='-price']");
    if (!price) return input.dataset.listDefault || "";
    return /free/i.test(price.textContent) ? "free" : "paid";
  };
  const text = new Map(items.map((el) => [el, norm(el.textContent + " " + priceWord(el) + " " + (el.getAttribute("href") || el.querySelector("a")?.getAttribute("href") || ""))]));
  // Words people type that the cards phrase differently.
  const SYNONYMS = { reference: ["cit", "bib"], references: ["cit", "bib"], word: ["docx"], cv: ["resume", "vitae"], doi: ["bib", "cit"], editor: ["moderntex"] };
  const matches = (hay, t) => hay.includes(t) || (SYNONYMS[t] || []).some((alt) => hay.includes(alt));
  const apply = () => {
    const terms = norm(input.value).trim().split(" ").filter(Boolean);
    let shown = 0;
    items.forEach((el) => {
      const hit = terms.every((t) => matches(text.get(el), t));
      el.hidden = !hit;
      if (hit) shown++;
    });
    sections.forEach((sec) => { sec.hidden = !items.some((el) => !el.hidden && sec.contains(el)); });
    if (status) {
      status.textContent = !terms.length ? "" : shown ? `${shown} ${shown === 1 ? "match" : "matches"}` : "Nothing matches. Try another word, or email ben@purplelink.llc and say what you were looking for.";
    }
  };
  input.addEventListener("input", apply);
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") { input.value = ""; apply(); } });
  // On a phone the keyboard covers the results; lift the box to the top.
  input.addEventListener("focus", () => {
    if (window.innerWidth > 700) return;
    const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setTimeout(() => input.scrollIntoView({ block: "start", behavior: smooth ? "smooth" : "auto" }), 250);
  });
  document.addEventListener("keydown", (e) => {
    // A single printable key would fire while someone types elsewhere or dictates (WCAG 2.1.4), so the shortcut
    // needs a modifier: Cmd+K on a Mac, Ctrl+K elsewhere.
    if (e.key.toLowerCase() !== "k" || !(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return;
    e.preventDefault();
    input.focus();
  });
})();

// ModernTex trial: after someone clicks a trial download, offer (never
// require) a setup email and a reminder before the trial ends. The form
// nearest the clicked link is revealed; the backend sends at most three
// emails and answers the same way for any address.
(() => {
  const forms = [...document.querySelectorAll("[data-trial-signup]")];
  if (!forms.length) return;
  const API = "https://ben-ampel--purplelink-latextools-web.modal.run/lifecycle/trial";
  // iPadOS Safari reports itself as a Mac; touch points tell them apart.
  const ua = navigator.userAgent;
  const onMac = /Macintosh/.test(ua) && !/iPhone|iPad|iPod/.test(ua) && !(navigator.maxTouchPoints > 1);
  document.querySelectorAll('a[href*="moderntex-download?trial=1"]').forEach((a) => {
    a.addEventListener("click", (e) => {
      // On a page with "Send to my Mac", site/send-to-mac.js handles a non-Mac visitor's click instead.
      if (a.getAttribute("data-s2m-intercept") === "1") return;
      const scope = a.closest("section, .app-hero-copy") || document;
      const form = scope.querySelector("[data-trial-signup]") || forms[0];
      form.hidden = false;
      if (onMac || a.dataset.anyway) {
        try { localStorage.setItem("pl_mtx_trial", String(Date.now())); } catch (err) { /* ignore */ }
        return;
      }
      // A disk image is no use on a phone or a PC: offer to send the link
      // to open on the Mac instead, with the download still one tap away.
      e.preventDefault();
      const head = form.querySelector(".trial-remind-head");
      head.textContent = "ModernTex runs on a Mac. Enter your email and I will send the download link, with a setup guide, to open there.";
      const note = form.querySelector("[data-trial-status]");
      if (!form.querySelector("[data-trial-anyway]")) {
        const p = document.createElement("p");
        p.className = "trial-remind-note";
        p.dataset.trialAnyway = "";
        const link = document.createElement("a");
        link.href = a.href;
        link.dataset.anyway = "1";
        link.textContent = "Download it here anyway";
        p.append(link, " (15 MB disk image).");
        note.after(p);
      }
      form.email.focus();
      if (window.plTrack) window.plTrack("trial_email_offer", /iPhone|iPad|Android/.test(ua) || navigator.maxTouchPoints > 1 ? "mobile" : "other");
    });
  });
  forms.forEach((form) => {
    const status = form.querySelector("[data-trial-status]");
    const btn = form.querySelector("button[type=submit]");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = form.email.value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        status.textContent = "That address doesn't look complete.";
        form.email.focus();
        return;
      }
      btn.disabled = true;
      status.textContent = "Sending…";
      try {
        const r = await fetch(API, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, website: form.website.value }),
        });
        if (r.status === 429) throw new Error("rate");
        if (!r.ok) throw new Error("http");
        status.textContent = "Thanks. If " + email + " is new to the list, the setup email is on its way.";
        form.email.disabled = true;
      } catch (err) {
        btn.disabled = false;
        status.textContent = "That didn't go through. Try again in a minute, or email ben@purplelink.llc.";
      }
    });
  });
})();

// Submission checklist: an optional single email a week before a deadline.
// The date must be 2 to 366 days out (the backend checks the same range).
(() => {
  const form = document.querySelector("[data-deadline-signup]");
  if (!form) return;
  const API = "https://ben-ampel--purplelink-latextools-web.modal.run/lifecycle/deadline";
  const status = form.querySelector("[data-deadline-status]");
  const btn = form.querySelector("button[type=submit]");
  const iso = (d) => d.toISOString().slice(0, 10);
  const day = 86400000;
  form.deadline.min = iso(new Date(Date.now() + 2 * day));
  form.deadline.max = iso(new Date(Date.now() + 366 * day));
  const say = (text, field) => {
    status.textContent = text;
    if (field) field.focus();
  };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const deadline = form.deadline.value;
    const email = form.email.value.trim();
    if (!deadline || deadline < form.deadline.min || deadline > form.deadline.max) {
      say("Pick a deadline between two days and a year from now.", form.deadline);
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      say("That address doesn't look complete.", form.email);
      return;
    }
    btn.disabled = true;
    say("Saving…");
    try {
      const r = await fetch(API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, deadline, venue: form.venue.value.trim(), kind: form.dataset.deadlineKind || "submission", website: form.website.value }),
      });
      if (r.status === 429) throw new Error("rate");
      if (!r.ok) throw new Error("http");
      const when = new Date(Date.parse(deadline + "T00:00:00Z") - 7 * day);
      const sendOn = when.getTime() < Date.now() ? "within a day" : "on " + when.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
      say("Done. The reminder goes to " + email + " " + sendOn + ", with an unsubscribe link.");
      form.querySelectorAll("input").forEach((i) => { i.disabled = true; });
      if (window.plTrack) window.plTrack("deadline_signup", "");
    } catch (err) {
      btn.disabled = false;
      say("That didn't go through. Try again in a minute, or email ben@purplelink.llc.");
    }
  });
})();

// Free tools: a one-line next step under the result, revealed once a result
// is on screen and not when the run ended in an error.
(() => {
  document.querySelectorAll("[data-tool-next]").forEach((line) => {
    const target = document.querySelector(line.dataset.toolNext);
    if (!target || !("MutationObserver" in window)) return;
    const check = () => {
      const failed = target.querySelector(".tool-error, [role=alert]");
      const shown = !target.hidden && target.textContent.trim().length > 0 && !failed;
      if (shown) line.hidden = false;
    };
    new MutationObserver(check).observe(target, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["hidden"] });
  });
  // The error-case line: shown while the run's result is an error, hidden again when a later run succeeds or the
  // result is cleared for a new run.
  document.querySelectorAll("[data-tool-next-error]").forEach((line) => {
    const target = document.querySelector(line.dataset.toolNextError);
    if (!target || !("MutationObserver" in window)) return;
    const check = () => { line.hidden = !target.querySelector(".tool-error, [role=alert]"); };
    new MutationObserver(check).observe(target, { childList: true, subtree: true });
  });
})();

// A buyer's cross-sell code (netlify/lib/buyer-codes.mjs): 30% off one other product, once. It arrives as ?code=
// from the purchase email or is remembered by a success page (buyer-offers.js). While it is valid, a note says so
// and every checkout request carries it; checkout.mjs decides whether it applies. A refusal (wrong product, used,
// expired) comes back as code_not_valid with a plain reason that the buy button shows, and the code is forgotten
// here so the next press goes through at the full price. Nothing is sent anywhere until a buy button is pressed.
// A friend's referral link (?ref=<10 hex>, netlify/lib/referrals.mjs) is remembered the same way for 30 days and
// sent as `ref`; checkout.mjs takes 20% off a first order when the code is a real buyer's and there is no buyer code.
(() => {
  const KEY = "pl_buyer_code";
  const REF_KEY = "pl_paper_ref";
  const REF_RE = /^[0-9a-f]{10}$/;
  const RE = /^PL-[2-9A-HJKMNP-Z]{8}$/;
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { saved = null; }
  const q = new URLSearchParams(location.search);
  const fromUrl = (q.get("code") || "").trim().toUpperCase();
  let code = "";
  if (RE.test(fromUrl)) {
    code = fromUrl;
    // The expiry is checked at checkout; keep a link's code for 30 days at most in this browser.
    const keep = saved && saved.code === fromUrl && saved.expires ? saved.expires : new Date(Date.now() + 30 * 86400000).toISOString();
    try { localStorage.setItem(KEY, JSON.stringify({ code, expires: keep })); } catch (e) { /* the code still works on this page */ }
  } else if (saved && RE.test(saved.code || "") && Date.parse(saved.expires) > Date.now()) {
    code = saved.code;
  } else if (saved) {
    try { localStorage.removeItem(KEY); } catch (e) { /* ignore */ }
  }
  let ref = "";
  const refFromUrl = (q.get("ref") || "").trim().toLowerCase();
  if (REF_RE.test(refFromUrl)) {
    ref = refFromUrl;
    try { localStorage.setItem(REF_KEY, JSON.stringify({ code: ref, at: Date.now() })); } catch (e) { /* this page still sends it */ }
  } else {
    let savedRef = null;
    try { savedRef = JSON.parse(localStorage.getItem(REF_KEY) || "null"); } catch (e) { savedRef = null; }
    if (savedRef && REF_RE.test(savedRef.code || "") && Date.now() - Number(savedRef.at) < 30 * 86400000) ref = savedRef.code;
    else if (savedRef) { try { localStorage.removeItem(REF_KEY); } catch (e) { /* ignore */ } }
  }
  if (!code && !ref) return;
  const forget = () => { code = ""; try { localStorage.removeItem(KEY); } catch (e) { /* ignore */ } };

  const realFetch = window.fetch;
  if (typeof realFetch === "function") {
    window.fetch = function (input, init) {
      const url = typeof input === "string" ? input : (input && input.url) || "";
      if ((!code && !ref) || url.indexOf("/.netlify/functions/checkout") === -1 || !init || typeof init.body !== "string") {
        return realFetch.apply(this, arguments);
      }
      let parsed = null;
      try { parsed = JSON.parse(init.body); } catch (e) { parsed = null; }
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return realFetch.apply(this, arguments);
      const addCode = code && !parsed.code;
      const addRef = ref && !parsed.ref;
      if (!addCode && !addRef) return realFetch.apply(this, arguments);
      if (addCode) parsed.code = code;
      if (addRef) parsed.ref = ref;
      return realFetch.call(this, input, Object.assign({}, init, { body: JSON.stringify(parsed) })).then((resp) => {
        if (resp.status === 400) {
          resp.clone().json().then((d) => { if (d && d.error === "code_not_valid") forget(); }).catch(() => {});
        }
        return resp;
      });
    };
  }

  // Only on pages that sell something: a buy button or a product's checkout script.
  const show = () => {
    const main = document.querySelector("main");
    const sells = location.pathname === "/products/" || document.querySelector("#checkout-btn, .pr-checkout-btn, .pl-buy, [data-product]");
    if (!main || !sells) return;
    if (!code && document.getElementById("ref-note")) return;   // Paper Review shows its own referral note
    const note = document.createElement("div");
    note.className = "buyer-code-note";
    note.setAttribute("role", "status");
    const p = document.createElement("p");
    if (code) {
      const strong = document.createElement("strong");
      strong.textContent = code;
      p.append("Your code ", strong, " takes 30% off one product at checkout. It does not apply to bundles, seat packs, subscriptions or the kind of product you bought to get it.");
    } else {
      p.append("You came through a Purplelink buyer's referral link. Your first order gets 20% off at checkout on products from $7, " +
        "not bundles, seat packs or subscriptions. Stripe shows the discount before you pay.");
    }
    note.append(p);
    main.prepend(note);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", show);
  else show();
})();

// Back from a closed Stripe checkout (?checkout=canceled): say that nothing
// was charged and where to ask, once, then drop the flag from the address.
(() => {
  const q = new URLSearchParams(location.search);
  if (q.get("checkout") !== "canceled") return;
  q.delete("checkout");
  history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
  const main = document.querySelector("main");
  if (!main) return;
  const note = document.createElement("div");
  note.className = "checkout-canceled";
  note.setAttribute("role", "status");
  const p = document.createElement("p");
  p.append("Checkout closed, and nothing was charged. If a question stopped you, email ");
  const mail = document.createElement("a");
  mail.href = "mailto:ben@purplelink.llc?subject=Question%20before%20buying";
  mail.textContent = "ben@purplelink.llc";
  p.append(mail, "; every price is also on the ");
  const pricing = document.createElement("a");
  pricing.href = "/pricing/";
  pricing.textContent = "pricing page";
  p.append(pricing, ".");
  const close = document.createElement("button");
  close.type = "button";
  close.className = "checkout-canceled-close";
  close.setAttribute("aria-label", "Dismiss");
  close.textContent = "\u00d7";
  close.addEventListener("click", () => note.remove());
  // Insert the empty status node first and fill it a moment later: many screen readers skip a live region
  // that arrives with its text already inside.
  main.prepend(note);
  setTimeout(() => note.append(p, close), 100);
  if (window.plTrack) window.plTrack("checkout_canceled", location.pathname);
})();

// Mac-only downloads (data-mac-download="App name"): on a phone, tablet or
// PC, show where the app runs and offer to email the page to yourself (a
// plain mailto, nothing sent to Purplelink), with the download one tap away.
(() => {
  const ua = navigator.userAgent;
  const onMac = /Macintosh/.test(ua) && !/iPhone|iPad|iPod/.test(ua) && !(navigator.maxTouchPoints > 1);
  if (onMac) return;
  document.querySelectorAll("a[data-mac-download]").forEach((a) => {
    a.addEventListener("click", (e) => {
      if (a.dataset.anyway) return;
      e.preventDefault();
      const box = a.closest("div");
      let note = box.parentNode.querySelector(".mac-only-note");
      if (!note) {
        const app = a.dataset.macDownload;
        note = document.createElement("p");
        note.className = "mac-only-note";
        note.setAttribute("role", "status");
        note.append(app + " runs on a Mac with " + (a.dataset.macReq || "a recent macOS") + ". ");
        const mail = document.createElement("a");
        mail.href = "mailto:?subject=" + encodeURIComponent(app + " for Mac") + "&body=" + encodeURIComponent("Download " + app + " on your Mac: " + location.origin + location.pathname);
        mail.textContent = "Email yourself the link";
        const again = document.createElement("a");
        again.href = a.href;
        again.dataset.anyway = "1";
        again.textContent = "download it here anyway";
        note.append(mail, " to open it there, or ", again, ".");
        box.insertAdjacentElement("afterend", note);
        if (window.plTrack) window.plTrack("mac_only_note", app);
      }
      note.querySelector("a").focus();
    });
  });
})();

// A slim bar with the page's main action, shown once the hero's buttons have
// scrolled away and hidden again while any of its data-hide-when targets is
// on screen. Driven by IntersectionObserver only, and dismissible for the
// rest of the visit.
(() => {
  const bar = document.querySelector("[data-sticky-cta]");
  if (!bar || !("IntersectionObserver" in window)) return;
  const targets = [...document.querySelectorAll(bar.dataset.hideWhen || "")];
  if (!targets.length) return;
  let dismissed = false;
  try { dismissed = sessionStorage.getItem("sticky-cta-off") === "1"; } catch (e) { /* storage blocked */ }
  if (dismissed) return;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "sticky-cta-close";
  close.setAttribute("aria-label", "Dismiss");
  close.textContent = "\u00d7";
  bar.appendChild(close);
  const onScreen = new Set();
  let pastFirst = false;
  // The bar leaves the way it came in (motion.css .is-leaving), then is hidden; under reduced motion it just hides.
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  let leaveTimer = 0;
  const update = () => {
    const show = !dismissed && pastFirst && onScreen.size === 0;
    document.body.classList.toggle("has-sticky-cta", show);
    clearTimeout(leaveTimer);
    bar.classList.remove("is-leaving");
    if (show) { bar.hidden = false; return; }
    if (bar.hidden) return;
    if (reduce.matches) { bar.hidden = true; return; }
    bar.classList.add("is-leaving");
    leaveTimer = setTimeout(() => { bar.hidden = true; bar.classList.remove("is-leaving"); }, 280);
  };
  const io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) onScreen.add(e.target); else onScreen.delete(e.target);
      if (e.target === targets[0]) pastFirst = !e.isIntersecting && e.boundingClientRect.bottom < 0;
    });
    update();
  });
  targets.forEach((t) => io.observe(t));
  close.addEventListener("click", () => {
    dismissed = true;
    try { sessionStorage.setItem("sticky-cta-off", "1"); } catch (e) { /* storage blocked */ }
    io.disconnect();
    update();
  });
})();

// /tools/paper-review/packs/?pack=20 opens with that pack selected.
(() => {
  const want = new URLSearchParams(location.search).get("pack");
  if (!want || !/^\d{1,3}$/.test(want)) return;
  const pick = () => {
    const r = document.querySelector(`input[type="radio"][name="pack"][value$="-${want}"]`);
    if (r && !r.checked) { r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true })); }
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", pick);
  else pick();
})();

// Signature: every post-style page (blog, guides, templates, digest issues)
// ends with the Purplelink mark, the studio name and the author, so a page that
// is shared or printed on its own still says who made it. Added here rather
// than in each page so the cron-written digest issues get it without a commit.
(() => {
  const add = () => {
    const body = document.querySelector("article.post-body");
    if (!body || document.querySelector(".post-signature")) return;
    const sig = document.createElement("aside");
    sig.className = "post-signature";
    sig.setAttribute("aria-label", "About the author");
    sig.innerHTML =
      '<a class="post-signature-mark" href="/" aria-label="Purplelink LLC home">' +
      '<img src="/assets/purplelink-mark.svg" alt="" width="48" height="48" loading="lazy"></a>' +
      '<div class="post-signature-text">' +
      '<p class="post-signature-name"><a href="/">Purplelink LLC</a></p>' +
      '<p class="post-signature-line">Written by <a href="/about/" rel="author">Benjamin Ampel</a>. ' +
      'Mac apps and manuscript tools for researchers. <a href="/">purplelink.llc</a></p>' +
      "</div>";
    body.insertAdjacentElement("afterend", sig);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", add);
  else add();
})();

// Post hero: a kicker above the title and a banner image under it, on every
// post-style page (blog, guides, templates, digest issues). The title styling
// is CSS; this adds the two bits CSS cannot. Product posts show the real app
// capture and the prints post shows one of Ben's photographs (the site's own
// watermarked copy). Pages with no fitting image, digest issues included, get
// the kicker and the styled title only. Added here, not in each page, so
// the cron-written digest issues get it without a commit.
(() => {
  const PHOTOS = [{"s":"skogafoss","a":"Skógafoss waterfall falling from a green cliff, with a rainbow in the spray at its base","c":"Skógafoss, Iceland","f":[62,40],"w":1400,"h":934}];
  const SHOTS = {"mt":{"src":"/assets/moderntex-screens/01-editor-clean-1440.webp","w":1440,"h":792},"tikz":{"src":"/assets/moderntex-screens/07-tikz-editor-1440.webp","w":1440,"h":919},"pr":{"src":"/assets/tool-shots/paper-review-sample.webp","w":1440,"h":522},"vit":{"src":"/assets/vitae-screens/papers-1440.webp","w":1440,"h":1051},"gp":{"src":"/assets/globepin-screens/03-globe-800.webp","w":800,"h":1739},"haea":{"src":"/assets/haea-screens/01-today-800.webp","w":800,"h":1739}};
  // slug -> screenshot key (product posts) or photo slug (travel posts)
  const BY_SLUG = {
    "the-latex-editor-academics-want": "mt", "best-mac-latex-editors": "mt",
    "the-co-author-who-writes-in-word": "mt",
    "latex-track-changes": "mt", "compile-latex-project-to-pdf-online": "mt",
    "tikz-and-tables-without-the-syntax": "tikz",
    "retracted-papers-paper-review-test": "pr", "paper-review": "pr", "use-paper-review-before-submitting": "pr",
    "running-your-manuscript-through-paper-review": "pr", "get-feedback-on-a-paper-before-submitting": "pr",
    "methodology-problems-peer-reviewers-flag": "pr", "desk-reject-recovery": "pr",
    "reviewer-says-novelty-is-limited": "pr", "how-to-respond-to-reviewer-2": "pr",
    "catch-ai-hallucinated-citations": "pr", "what-stays-in-a-blinded-manuscript": "pr",
    "where-your-academic-record-actually-lives": "vit", "track-academic-cv-tenure-case": "vit",
    "globepin-vs-polarsteps": "gp", "what-globepin-does-differently": "gp",
    "why-haea-is-on-device": "haea", "best-on-device-health-apps": "haea",
    "travel-photographs-as-prints": "skogafoss"
  };
  const ALT = {
    mt: "ModernTex with a LaTeX source on the left and the compiled PDF on the right",
    tikz: "ModernTex TikZ designer showing a flowchart and the generated TikZ code",
    pr: "A Paper Review report excerpt listing critical blind spots with quoted passages",
    vit: "The Vitae dashboard showing submissions, grants and deadlines",
    gp: "GlobePin showing a 3D globe with places visited", haea: "haea showing the Today view with sleep and activity"
  };
  const PHONE = { gp: 1, haea: 1 };

  const kind = () => {
    const p = location.pathname;
    if (p.indexOf("/blog/digest/") === 0) return "Daily Digest";
    if (p.indexOf("/guides/") === 0) return "Guide";
    if (p.indexOf("/templates/") === 0) return "Template";
    if (p.indexOf("/latex-errors/") === 0) return "LaTeX errors";
    return "Blog";
  };
  const pick = (hero) => {
    const slug = location.pathname.replace(/\/index\.html$/, "").replace(/\.html$/, "").split("/").filter(Boolean).pop() || "";
    const key = BY_SLUG[slug];
    if (key && SHOTS[key]) return { shot: key };
    const wanted = key && PHOTOS.find((p) => p.s === key);
    if (wanted) return { photo: wanted };
    return null;
  };
  const el = (tag, cls, attrs) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    Object.keys(attrs || {}).forEach((k) => n.setAttribute(k, attrs[k]));
    return n;
  };
  const build = () => {
    const hero = document.querySelector(".post-hero");
    if (!hero || document.querySelector(".post-kicker")) return;
    const title = hero.querySelector(".post-title");
    if (title) {
      const k = el("p", "post-kicker");
      k.innerHTML = '<img src="/assets/purplelink-mark.svg" alt="" width="18" height="18"><span></span>';
      k.lastChild.textContent = kind();
      title.insertAdjacentElement("beforebegin", k);
      const dup = hero.querySelector(".post-date");
      if (dup && dup.textContent.trim().toLowerCase() === kind().toLowerCase()) dup.remove();
    }
    const choice = pick(hero);
    if (!choice) return;
    const fig = el("figure", "post-banner" + (choice.shot ? (PHONE[choice.shot] ? " post-banner-phone" : " post-banner-shot") : " post-banner-photo"));
    let img;
    if (choice.photo) {
      const p = choice.photo;
      img = el("img", "", { src: "/assets/photography/" + p.s + "-1400.webp", alt: p.a, width: p.w, height: p.h, decoding: "async", fetchpriority: "high" });
      img.style.objectPosition = p.f[0] + "% " + p.f[1] + "%";
      fig.appendChild(img);
      const cap = el("figcaption", "post-banner-caption");
      cap.textContent = p.c + ". A photograph by Benjamin Ampel.";
      fig.appendChild(cap);
    } else {
      const s = SHOTS[choice.shot];
      img = el("img", "", { src: s.src, alt: ALT[choice.shot], width: s.w, height: s.h, decoding: "async", fetchpriority: "high" });
      fig.appendChild(img);
    }
    hero.insertAdjacentElement("afterend", fig);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();

// Link to this tool: on every page whose <main> holds a .tool-app, append a
// small block after the app with a ready-made sentence and a Copy button, so
// a reader can paste the tool into a lab wiki or a course page. Skipped on
// noindex pages (the paid upload and success pages carry a .tool-app too).
// Pages that load /tools/tools.js send the file to the backend, so their
// sentence says "files are not stored" rather than "runs in your browser".
(() => {
  const build = () => {
    const main = document.querySelector("main");
    if (!main) return;
    const app = main.querySelector(".tool-app");
    if (!app || document.querySelector(".tool-link")) return;
    const robots = document.querySelector('meta[name="robots"]');
    if (robots && /noindex/i.test(robots.getAttribute("content") || "")) return;
    const canonical = document.querySelector('link[rel="canonical"]');
    const h1 = main.querySelector("h1") || document.querySelector("h1");
    if (!canonical || !h1) return;
    const url = canonical.href;
    const name = (h1.textContent || "").replace(/\s+/g, " ").trim();
    if (!url || !name) return;
    const onServer = !!document.querySelector('script[src^="/tools/tools.js"]');
    const text = name + (onServer ? ", free, no account, files are not stored: " : ", free and runs in your browser: ") + url;

    const el = (tag, cls, attrs) => {
      const n = document.createElement(tag);
      if (cls) n.className = cls;
      Object.keys(attrs || {}).forEach((k) => n.setAttribute(k, attrs[k]));
      return n;
    };
    const box = el("aside", "tool-link", { "aria-labelledby": "tool-link-heading" });
    const head = el("h2", "tool-link-head", { id: "tool-link-heading" });
    head.textContent = "Link to this tool";
    const row = el("div", "tool-link-row");
    const input = el("input", "tool-link-input", { type: "text", readonly: "", "aria-label": "Text to paste when linking to this tool", spellcheck: "false" });
    input.value = text;
    const btn = el("button", "btn btn-ghost tool-link-copy", { type: "button" });
    btn.textContent = "Copy";
    const status = el("p", "tool-link-status", { role: "status", "aria-live": "polite" });
    row.appendChild(input);
    row.appendChild(btn);
    box.appendChild(head);
    box.appendChild(row);
    box.appendChild(status);
    app.insertAdjacentElement("afterend", box);

    let timer = null;
    const say = (msg) => {
      status.textContent = msg;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => { status.textContent = ""; }, 4000);
    };
    const selectAll = () => {
      input.focus();
      input.select();
      try { input.setSelectionRange(0, input.value.length); } catch (_) {}
    };
    const fallback = () => {
      selectAll();
      let ok = false;
      try { ok = document.execCommand && document.execCommand("copy"); } catch (_) { ok = false; }
      say(ok ? "Copied." : "Selected. Press Command-C or Ctrl-C to copy.");
    };
    input.addEventListener("focus", () => { input.select(); });
    btn.addEventListener("click", () => {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => { say("Copied."); }, fallback);
      } else {
        fallback();
      }
    });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();

// Researcher list: the submission checklist PDF by email, then a note when a
// tool changes. One block, added after the article on guides and blog posts
// (before the signature) and after "Link to this tool" on tool pages. Not on
// digest issues, waitlist, success or noindex pages, and not shown again to a
// browser that has signed up. /checklist/ carries the same form in its own
// markup; this wires it up too. The function is checklist-signup.mjs.
(() => {
  const API = "/.netlify/functions/checklist-signup";
  const PDF = "/assets/downloads/submission-checklist.pdf";
  const KEY = "pl_checklist_signup";
  const EMAIL = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$/;

  const signedUp = () => {
    try { return localStorage.getItem(KEY) === "1"; } catch (_) { return false; }
  };
  const remember = () => {
    try { localStorage.setItem(KEY, "1"); } catch (_) { /* private mode: ask again next time */ }
  };

  const markup =
    '<h2 class="list-signup-head" id="list-signup-h">The submission checklist, by email</h2>' +
    '<p class="list-signup-lede">Twelve checks reviewers run first, as a one-page PDF, plus one note when a tool changes. No daily mail.</p>' +
    '<form class="list-signup-form" novalidate>' +
    '<div class="list-signup-field">' +
    '<label for="list-signup-email">Email</label>' +
    '<input type="email" id="list-signup-email" name="email" autocomplete="email" inputmode="email" spellcheck="false" placeholder="you@university.edu" required>' +
    "</div>" +
    '<input type="text" name="website" class="visually-hidden" tabindex="-1" autocomplete="off" aria-hidden="true">' +
    '<button type="submit" class="btn btn-primary">Send me the checklist</button>' +
    "</form>" +
    '<p class="list-signup-status" data-list-signup-status role="status" aria-live="polite"></p>' +
    '<p class="list-signup-fine">Unsubscribe from any email with one click. <a href="/privacy/">Privacy</a>.</p>';

  const pdfLink = (text) => {
    const a = document.createElement("a");
    a.href = PDF;
    a.setAttribute("download", "");
    a.textContent = text;
    return a;
  };

  const wire = (box) => {
    const form = box.querySelector("form");
    const status = box.querySelector("[data-list-signup-status]");
    if (!form || !status) return;
    const input = form.querySelector('input[type="email"]');
    const btn = form.querySelector('button[type="submit"]');
    const label = btn.textContent;
    const say = (text, isError, withLink) => {
      status.textContent = text;
      status.classList.toggle("is-error", !!isError);
      if (withLink) {
        status.appendChild(document.createTextNode(" "));
        status.appendChild(pdfLink("Download the checklist (PDF)"));
        status.appendChild(document.createTextNode("."));
      }
    };
    const done = (already) => {
      // Hold the height so nothing below the block jumps when the form goes.
      box.style.minHeight = box.offsetHeight + "px";
      box.classList.add("is-done");
      [...box.children].forEach((child) => {
        if (child !== status && !child.matches(".list-signup-head")) child.remove();
      });
      status.classList.remove("is-error");
      status.textContent = already
        ? "That address already got the checklist today. Check your inbox. You can also "
        : "Check your email to confirm. The checklist is sent when you click the link. You can also ";
      status.appendChild(pdfLink("download it now"));
      status.appendChild(document.createTextNode("."));
      status.setAttribute("tabindex", "-1");
      status.focus({ preventScroll: true });
    };
    input.addEventListener("input", () => {
      if (status.classList.contains("is-error")) say("");
      input.removeAttribute("aria-invalid");
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (btn.disabled) return;
      const email = input.value.trim();
      if (!EMAIL.test(email)) {
        say("That address doesn't look complete.", true);
        input.setAttribute("aria-invalid", "true");
        input.focus();
        return;
      }
      btn.disabled = true;
      btn.textContent = "Sending…";
      say("");
      try {
        const human = window.plHuman ? await window.plHuman(form, "checklist") : "";  // newsletter.js
        const r = await fetch(API, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, page: location.pathname, website: form.website.value, human }),
        });
        if (!r.ok) throw new Error(String(r.status));
        const data = await r.json().catch(() => ({}));
        remember();
        done(!!data.already);
        if (window.plTrack) window.plTrack("checklist_signup", "");
      } catch (err) {
        btn.disabled = false;
        btn.textContent = label;
        const why = err && err.message === "429"
          ? "Too many requests from here today, so the email was not sent."
          : "The email didn't go through. Try again in a minute.";
        say(why, true, true);
      }
    });
  };

  const build = () => {
    // A form already in the page (the /checklist/ page) is wired, never doubled.
    const present = document.querySelector("[data-list-signup]");
    if (present) { wire(present); return; }

    const path = location.pathname;
    if (/^\/checklist(\/|$)/.test(path) || /^\/blog\/digest(\/|$)/.test(path)) return;
    if (/(^|\/)(waitlist|success)(\/|\.html|$)/.test(path)) return;
    if (document.body.hasAttribute("data-no-list-signup")) return;  // pages written for another audience
    const robots = document.querySelector('meta[name="robots"]');
    if (robots && /noindex/i.test(robots.getAttribute("content") || "")) return;
    if (signedUp()) return;

    let anchor = null;
    let variant = "";
    // Most posts are <article class="post-body">; older guides use a div in <main>.
    const main = document.querySelector("main");
    const article = document.querySelector("article.post-body") || (main && main.querySelector(".post-body"));
    // Tool pages no longer carry it: the researcher-list experiment closed 2026-11-15 (1 sign-up in 6 weeks).
    if (article && /^\/(guides|blog)\/./.test(path)) {
      anchor = article;
      variant = "list-signup--post";
    }
    if (!anchor) return;

    const box = document.createElement("aside");
    box.className = "list-signup " + variant;
    box.setAttribute("data-list-signup", "");
    box.setAttribute("aria-labelledby", "list-signup-h");
    box.innerHTML = markup;
    anchor.insertAdjacentElement("afterend", box);
    wire(box);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();

// House promo: one small card for one of Purplelink's own apps. On a guide or tool page it shows the app the page
// itself links to most (matchPage below), and on a guide it sits after the first section. Everywhere else it is
// picked at random on each page load and placed above the footer. Skipped on checkout, receipt and account-management pages, hidden for the rest of
// the visit once dismissed, and never promotes the app a page is already about.
(() => {
  const path = location.pathname;
  if (/\/(success|recover|manage|upload|packs|setup)\//.test(path) || path.startsWith('/stats/')) return;
  // Not on the scam-help pages: someone who was just scammed should not meet an unrelated offer.
  if (/^\/(porchlight|guides\/(porchlight-|i-think-i-was-scammed))/.test(path)) return;
  try { if (sessionStorage.getItem('pl-promo-hidden') === '1') return; } catch (_) { /* storage blocked: show it */ }

  const APPS = [
    { id: 'moderntex', name: 'ModernTex', href: '/moderntex/', icon: '/assets/moderntex-icon-2.webp', cta: 'Try it free',
      text: 'A native LaTeX editor for Mac. Free for 7 days, then $19.99 once, with every update included.', own: ['/moderntex/', '/suite/'] },
    { id: 'outbound-veil', name: 'Penpause', href: '/penpause/', icon: '/assets/outbound-veil-icon.webp', cta: 'Try it free',
      text: 'Checks what you type for personal information before you send it. Free 7-day trial, then $29.99.', own: ['/penpause/', '/suite/'] },
    { id: 'legroom', name: 'Legroom', href: '/legroom/', icon: '/assets/legroom-icon.webp', cta: 'Try it free',
      text: 'Shows your free disk space and cleans the folders you choose, after you approve a preview. Free 7-day trial, then $9.99.', own: ['/legroom/', '/suite/'] },
    { id: 'keyfeel', name: 'Keyfeel', href: '/keyfeel/', icon: '/assets/keyfeel-icon-128.webp', cta: 'Try it free',
      text: 'Recorded keyboard, click and scroll sounds for your Mac, with optional trackpad haptics. Free 7-day trial, then $9.99.', own: ['/keyfeel/', '/suite/'] },
    { id: 'tapefolio', name: 'Tapefolio', href: '/tapefolio/', icon: '/assets/tapefolio-icon-128.webp', cta: 'Try it free',
      text: 'Transcribes interviews and reads scanned pages on your Mac, and your files are not uploaded. Free 7-day trial, then $29.99.', own: ['/tapefolio/', '/suite/'] },
    { id: 'panely', name: 'Panely', href: '/panely/', icon: '/assets/panely-icon-128.webp', cta: 'Try it free',
      text: 'Snaps windows to halves, thirds and corners and saves a layout for each monitor setup. Free 7-day trial, then $9.99.', own: ['/panely/', '/suite/'] },
    { id: 'summonly', name: 'Summonly', href: '/summonly/', icon: '/assets/summonly-icon-128.webp', cta: 'Try it free',
      text: 'Finds files, apps and clipboard history from one box, using a private index of the folders you choose. Free 7-day trial, then $9.99.', own: ['/summonly/', '/suite/'] },
    { id: 'nee', name: 'Née', href: '/nee/', icon: '/assets/nee-icon-128.webp', cta: 'Try it free',
      text: 'Converts files from a ring at the pointer: hold Option while dragging, drop on an action. Free 7-day trial, then $14.99.', own: ['/nee/', '/suite/'] },
    { id: 'batterymeter', name: 'BatteryMeter', href: '/batterymeter/', icon: '/assets/batterymeter-icon-128.webp', cta: 'Get it free',
      text: 'Shows battery percent, power in watts and cycle count in the Mac menu bar. Free, with no account.', own: ['/batterymeter/'] },
    { id: 'vitae', name: 'Vitae', href: '/vitae/', icon: '/assets/vitae-icon.webp', cta: 'Try it free',
      text: 'Track submissions, grants and your CV in one place. Free for 7 days, then $24.99 once.', own: ['/vitae/'] },
    { id: 'paper-review', name: 'Paper Review', href: '/tools/paper-review/', icon: '/assets/purplelink-logo-64.png', cta: 'See how it works',
      text: 'AI reviewers read your manuscript the way a journal would, before you submit. From $14.', own: ['/tools/paper-review/'] },
    { id: 'scholar-utility-belt', name: 'Scholar Utility Belt', href: '/scholar-utility-belt/', icon: '/assets/scholar-utility-belt-icon.webp', cta: 'Add to Chrome',
      text: 'Journal rankings, h-index and retraction alerts inside Google Scholar. A free Chrome extension.', own: ['/scholar-utility-belt/'] },
    { id: 'mac-suite', name: 'Mac Suite', href: '/suite/', icon: '/assets/moderntex-icon-2.webp', cta: 'See the bundle',
      text: 'ModernTex, Penpause, Legroom, Keyfeel, Tapefolio, Panely, Summonly, Née, Lenses, ModernPaper and Vitae together for $99.99, once.', own: ['/suite/', '/moderntex/', '/penpause/', '/legroom/', '/keyfeel/', '/tapefolio/', '/panely/', '/summonly/', '/nee/', '/lenses/', '/vitae/plus/'] },
    { id: 'globepin', name: 'GlobePin', href: '/globepin/', icon: '/assets/globepin-icon.webp', cta: 'Get it free',
      text: 'Mark every place you have been on a map. Free for iPhone.', own: ['/globepin/'] },
  ];

  // Guides and tools (2026-12-27): the random card above the footer got 1 click from 4,261 page loads in 28 days, and
  // on the most-read guide 0.4% of views reach the end. The links and trial buttons already in <main> say which app fits. Returns
  // { app, after }, or null for the random card above the footer: pages with no app link, and pages that already carry a
  // hand-written app card or a buy button. `after` is null when the card stays above the footer. Tool pages always do,
  // because their rail and result line already show the app.
  const NO_CARD = ['/modernpaper/', '/lenses/', '/lenscrib/', '/buddy/'];  // counted, so they can win a page, but have no card
  const matchPage = (pool) => {
    if (!/^\/(guides|tools)\/[^/]+\/$/.test(path)) return null;
    const main = document.querySelector('main');
    if (!main || main.querySelector('.guide-app-card, .guide-mtx-card, #checkout-btn')) return null;
    const counts = new Map();
    main.querySelectorAll('a[href]').forEach((a) => {
      if (a.closest('nav')) return;
      const to = (a.getAttribute('href') || '').split(/[?#]/)[0];
      const door = to.match(/^\/\.netlify\/functions\/(.+)-download$/);
      const app = APPS.find((x) => (door ? x.id === door[1] : x.href === to));
      const key = app ? app.id : (NO_CARD.includes(door ? '/' + door[1] + '/' : to) ? to : '');
      if (key) counts.set(key, (counts.get(key) || 0) + 1);
    });
    let top = '';
    counts.forEach((n, key) => { if (!top || n > counts.get(top)) top = key; });  // a tie goes to the first link
    const app = pool.find((x) => x.id === top);
    if (!app) return null;
    // After the first section of a guide, so the short answer comes before the card.
    const body = path.startsWith('/guides/') ? main.querySelector('.post-body') : null;
    const heads = body ? [...body.children].filter((c) => c.tagName === 'H2') : [];
    return { app, after: heads.length > 1 ? heads[1].previousElementSibling : null };
  };

  const place = () => {
    const footer = document.querySelector('footer.footer');
    if (!footer || document.querySelector('.house-promo')) return;
    const pool = APPS.filter((a) => !a.own.some((p) => path.startsWith(p)));
    if (!pool.length) return;
    const match = matchPage(pool);
    const app = match ? match.app : pool[Math.floor(Math.random() * pool.length)];

    const box = document.createElement('aside');
    const after = match && match.after;
    box.className = after ? 'house-promo house-promo--inline' : 'house-promo';
    box.setAttribute('aria-label', 'About one of our apps');
    const card = document.createElement('div');
    card.className = 'house-promo-card';
    const img = document.createElement('img');
    img.src = app.icon; img.alt = ''; img.width = 48; img.height = 48; img.loading = 'lazy'; img.decoding = 'async';
    const body = document.createElement('div');
    body.className = 'house-promo-body';
    const tag = document.createElement('span');
    tag.className = 'house-promo-tag';
    tag.textContent = 'From Purplelink';
    const text = document.createElement('p');
    const strong = document.createElement('strong');
    strong.textContent = app.name;
    text.appendChild(strong);
    text.appendChild(document.createTextNode(' ' + app.text));
    body.appendChild(tag); body.appendChild(text);
    const link = document.createElement('a');
    link.className = 'btn btn-ghost house-promo-cta';
    link.href = app.href;
    link.textContent = app.cta;
    link.addEventListener('click', () => { try { window.plTrack && window.plTrack('promo_click', app.id); } catch (_) { /* ignore */ } });
    const hide = document.createElement('button');
    hide.type = 'button';
    hide.className = 'house-promo-hide';
    hide.setAttribute('aria-label', 'Hide this suggestion');
    hide.textContent = 'Hide';
    hide.addEventListener('click', () => {
      box.remove();
      try { sessionStorage.setItem('pl-promo-hidden', '1'); } catch (_) { /* ignore */ }
    });
    card.appendChild(img); card.appendChild(body); card.appendChild(link); card.appendChild(hide);
    box.appendChild(card);
    if (after) after.insertAdjacentElement('afterend', box);
    else footer.parentNode.insertBefore(box, footer);
    window.setTimeout(() => { try { window.plTrack && window.plTrack('promo_view', app.id); } catch (_) { /* ignore */ } }, 1200);
    // promo_view above fires on every page load, card on screen or not, so clicks / views understates the click rate.
    // promo_seen fires once, when half the card has been on screen (kept apart so promo_view's history stays comparable).
    if ('IntersectionObserver' in window) {
      const io = new IntersectionObserver((entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        io.disconnect();
        try { window.plTrack && window.plTrack('promo_seen', app.id); } catch (_) { /* ignore */ }
      }, { threshold: 0.5 });
      io.observe(box);
    }
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', place); else place();
})();

// Experiment trial-link-in-header (day-level switchback, 2026-10-19 to 2026-12-27; see /exp-trial-link.js).
// Loads the experiment script on every page that has this file; stops requesting it after 2027-01-01.
(() => {
  if (Date.now() >= Date.UTC(2027, 0, 1)) return;
  const s = document.createElement('script');
  s.src = '/exp-trial-link.js';
  s.async = true;
  document.head.appendChild(s);
})();
