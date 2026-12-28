/* Buddy chat panel (docs/designs/buddy-chat.md, sections 2-6). Loaded by loader.js on the first click.
   Model text is never parsed as HTML: it goes in with textContent, and only allow-listed purplelink.llc paths
   become links. */
(function () {
  "use strict";

  var API = "https://ben-ampel--purplelink-latextools-web.modal.run";
  var BASE = "/buddy-chat/";
  var MOCK = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  var MAX_LEN = 1500;           // the server's limit too (MAX_MESSAGE_CHARS in backend/latextools/buddy.py)
  var WAIT_MS = 30000;          // a request that takes longer is given up, so a stalled line never locks the chat
  var TAB_KEY = "buddy-chat-tab";
  var TAB_MS = 3600000;         // the server forgets a conversation after an hour, so the tab does too
  var SOUND_KEY = "buddy-chat-sound";

  var panel, log, input, sendBtn, soundBtn, avatar, launcher, counter, again;
  var turns = [];
  var restoring = false;
  var items = [];               // what is on screen, [who, text], kept for this tab only (see keep)
  var busy = false;
  var round = 0;                // goes up when the visitor starts over, so a late answer to the old chat is dropped
  var lastAt = 0;
  // How one opening of the panel ended, sent as chat_close when it closes or the page is left (counts only, no text):
  // "sent" (typed a message), "chip" (used a button only), "typed-not-sent", or "nothing"; then how long it was open.
  var visit = null;
  function endVisit(how) {
    if (!visit) return;
    var secs = (Date.now() - visit.at) / 1000;
    var out = visit.sent ? "sent" : visit.chip ? "chip" : visit.typed ? "typed-not-sent" : "nothing";
    track("chat_close", out + " " + (secs < 5 ? "under 5s" : secs < 30 ? "5-30s" : "30s+") + (how ? " " + how : ""));
    visit = null;
  }
  window.addEventListener("pagehide", function () { endVisit("left page"); });
  var formTs = "";
  var allowed = null;

  function track(type, meta) { try { if (window.plTrack) window.plTrack(type, meta || ""); } catch (e) {} }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  // ---- sounds (section 3) -------------------------------------------------------------------------------------
  var Sound = (function () {
    var ctx = null, buffers = { down: [], up: [], space: [], enter: [] }, loaded = false;
    var FILES = {
      down: ["down-1", "down-2", "down-3", "down-4", "down-5", "down-6"],
      up: ["up-1", "up-2", "up-3", "up-4", "up-5", "up-6"],
      space: ["space-1"],
      enter: ["enter-1"]
    };
    var want = true;
    try { want = localStorage.getItem(SOUND_KEY) !== "off"; } catch (e) {}
    function on() { return want; }
    function set(v) { want = v; try { localStorage.setItem(SOUND_KEY, v ? "on" : "off"); } catch (e) {} }
    function ext() {
      var a = document.createElement("audio");
      return a.canPlayType('audio/webm; codecs="opus"') ? ".webm" : ".m4a";
    }
    function load() {
      if (loaded || !window.AudioContext && !window.webkitAudioContext) return;
      loaded = true;
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      var e = ext();
      Object.keys(FILES).forEach(function (role) {
        FILES[role].forEach(function (name) {
          fetch(BASE + "sounds/" + name + e)
            .then(function (r) { return r.ok ? r.arrayBuffer() : Promise.reject(); })
            .then(function (b) { return new Promise(function (ok, no) { ctx.decodeAudioData(b, ok, no); }); })
            .then(function (buf) { buffers[role].push(buf); })
            .catch(function () {});
        });
      });
    }
    function play(role) {
      if (!on() || !ctx) return;
      var list = buffers[role].length ? buffers[role] : buffers.down;
      if (!list.length) return;
      if (ctx.state === "suspended") ctx.resume();
      var src = ctx.createBufferSource();
      src.buffer = list[Math.floor(Math.random() * list.length)];
      src.playbackRate.value = 0.97 + Math.random() * 0.06;
      var g = ctx.createGain();
      g.gain.value = 0.35;
      src.connect(g).connect(ctx.destination);
      src.start();
    }
    return { on: on, set: set, load: load, play: play };
  })();

  // ---- links (section 4) --------------------------------------------------------------------------------------
  var ANCHORS = { "#buy": "#buy", "#departments": "#departments", "#changelog": "#changelog", "#pack": "#pack", "#which": "#which" };
  var allowedReady = null;
  function loadAllowed() {
    var late = new Promise(function (ok) { setTimeout(ok, 4000, []); }); // never hold an answer back for this list
    allowedReady = Promise.race([fetch(BASE + "links.json").then(function (r) { return r.ok ? r.json() : []; }), late])
      .then(function (list) {
        allowed = new Map();
        (Array.isArray(list) ? list : []).forEach(function (p) {
          if (typeof p === "string" && /^\/[a-z0-9\/._-]*$/i.test(p)) allowed.set(p, p);
        });
      })
      .catch(function () { allowed = new Map(); });
  }
  // The href is always the allow-list's own string (from links.json), never text from the model.
  function safeLink(raw) {
    var u;
    try { u = new URL(raw); } catch (e) { return null; }
    // Buddy (the Mac app) downloads from its own GitHub repository.
    if (u.protocol === "https:" && u.hostname === "github.com" && /^\/purplelink-llc\/[A-Za-z0-9._-]+/.test(u.pathname) &&
        !u.search && !u.username && !u.password) {
      return { href: u.href, label: "github.com" + u.pathname };
    }
    // The iPhone apps' own App Store pages. The server only lets through addresses the site gives.
    if (u.protocol === "https:" && u.hostname === "apps.apple.com" && /^\/us\/app\/[a-z0-9-]+\/id\d+$/.test(u.pathname) &&
        !u.search && !u.username && !u.password) {
      return { href: u.href, label: "apps.apple.com" + u.pathname };
    }
    if (u.protocol !== "https:" || u.hostname !== "purplelink.llc" || u.search || u.username || u.password) return null;
    var listed = allowed && allowed.get(u.pathname.replace(/\/?$/, "/"));
    var hash = Object.prototype.hasOwnProperty.call(ANCHORS, u.hash) ? ANCHORS[u.hash] : "";
    return listed ? { href: listed + hash, label: "purplelink.llc" + listed.replace(/\/$/, "") + hash } : null;
  }
  function renderText(node, text) {
    var re = /https:\/\/(?:purplelink\.llc|github\.com\/purplelink-llc|apps\.apple\.com\/us\/app)[^\s<>"')\]]*/g, last = 0, m;
    while ((m = re.exec(text))) {
      var raw = m[0].replace(/[.,;:!?]+$/, "");
      var link = safeLink(raw);
      node.appendChild(document.createTextNode(text.slice(last, m.index)));
      if (link) {
        var a = el("a", null, link.label);
        a.href = link.href;
        countLink(a, "reply");
        node.appendChild(a);
      } else {
        node.appendChild(document.createTextNode(raw));
      }
      last = m.index + raw.length;
      re.lastIndex = last;
    }
    node.appendChild(document.createTextNode(text.slice(last)));
  }

  // ---- face states ----------------------------------------------------------------------------------------------
  var blinkTimer = null;
  function blinkLoop() {
    clearTimeout(blinkTimer);
    blinkTimer = setTimeout(function () {
      avatar.classList.add("bc-blink");
      setTimeout(function () { avatar.classList.remove("bc-blink"); }, 200);
      blinkLoop();
    }, 3000 + Math.random() * 3000);
  }
  function mood(name) {
    avatar.classList.toggle("is-thinking", name === "thinking");
    avatar.classList.toggle("is-happy", name === "happy");
  }

  // ---- messages -------------------------------------------------------------------------------------------------
  function say(who, text) {
    var p = el("p", "bc-msg bc-msg--" + who);
    if (who === "buddy") { renderText(p, text); if (!allowed) relink(p, text); } else p.textContent = text;
    log.appendChild(p);
    log.scrollTop = log.scrollHeight;
    if (who !== "wait") { items.push([who, text]); if (turns.length && !restoring) keep(); }
    return p;
  }
  // An answer put back before links.json has loaded gets its links when it has.
  function relink(p, text) {
    if (allowedReady && text.indexOf("https://") >= 0) allowedReady.then(function () { p.textContent = ""; renderText(p, text); });
  }
  // The conversation stays in this browser tab for an hour after the last message, so opening a page Buddy linked does not lose it.
  // sessionStorage only: it never leaves the browser and goes when the tab closes (privacy page, "Buddy").
  var forgetTimer = 0;
  function keep() {
    lastAt = Date.now();
    clearTimeout(forgetTimer);
    forgetTimer = setTimeout(expire, TAB_MS);
    try {
      sessionStorage.setItem(TAB_KEY, JSON.stringify({ at: Date.now(), session: session, formTs: formTs,
        items: items.slice(-40), turns: turns.slice(-8) }));
    } catch (e) {}
    if (again) again.hidden = false;
  }
  function forget() { try { sessionStorage.removeItem(TAB_KEY); } catch (e) {} }
  // The hour is up: the chat goes from the screen too, not only from storage. A half-written message stays.
  function expire() {
    if (!busy && turns.length && Date.now() - lastAt >= TAB_MS) startOver(true);
  }
  function restore() {
    var k = null;
    try { k = JSON.parse(sessionStorage.getItem(TAB_KEY) || "null"); } catch (e) {}
    if (!k || !(Date.now() - k.at < TAB_MS) || !Array.isArray(k.items) || !Array.isArray(k.turns)) { forget(); return false; }
    turns = k.turns.filter(function (t) { return t && typeof t.text === "string"; });
    session = typeof k.session === "string" ? k.session : "";
    formTs = typeof k.formTs === "string" ? k.formTs : "";
    lastAt = k.at;
    forgetTimer = setTimeout(expire, Math.max(0, k.at + TAB_MS - Date.now()));
    restoring = true; // reading it back must not restart its hour
    var last = null, asked = "";
    k.items.forEach(function (i) {
      if (!i || typeof i[1] !== "string") return;
      last = { you: i[0] === "you", text: i[1], node: say(i[0] === "you" ? "you" : "buddy", i[1]) };
      if (last.you) asked = i[1];
      if (i[2] === "coupon") { items[items.length - 1][2] = last.offer = "coupon"; }
    });
    restoring = false;
    again.hidden = false;
    if (last && last.you) { // the page was left before the answer came
      items.pop();
      turns.pop();
      retryRow(last.text, [last.node]);
    } else if (last && asked) {
      allowedReady.then(function () { if (log.lastChild !== last.node) return;
        if (last.offer) couponButtons(); else followUps(last.text, asked, true);
      });
    }
    return true;
  }
  // Put the start of the last exchange at the top, so a long answer is read from its first line.
  function showFrom(node) {
    log.scrollTop += node.getBoundingClientRect().top - log.getBoundingClientRect().top - 12;
  }
  // Pre-sale buttons on the paid Mac-app pages (design doc, "Conversion pass", section 2), keyed by the first path
  // segment after any locale prefix.
  var APPS = {
    "moderntex": "ModernTex", "penpause": "Penpause", "legroom": "Legroom", "keyfeel": "Keyfeel",
    "tapefolio": "Tapefolio", "panely": "Panely", "summonly": "Summonly", "lenscrib": "Lenscrib", "nee": "N\u00e9e",
    "modernpaper": "ModernPaper", "suite": "the Mac Suite", "lenses": "Lenses"
  };
  // Other things on the site a visitor can buy or run. Only the next-step buttons use these.
  var OTHERS = {
    "vitae": "Vitae", "tools/paper-review": "Paper Review", "tools/citation-gap": "Citation Gap",
    "publication-suite": "the Publication Suite", "globepin": "GlobePin", "batterymeter": "BatteryMeter",
    "scholar-utility-belt": "Scholar Utility Belt", "rubblefront": "RubbleFront"
  };
  // Pages where people arrive with an order, a key or a refund on their mind.
  var ORDER_PAGES = { "support": 1, "terms": 1 };
  var LOCALES = { "de": 1, "fr": 1, "ja": 1, "pt-br": 1, "zh-cn": 1 };
  function pathParts() {
    var parts = location.pathname.split("/").filter(function (p) { return p && p !== "index.html"; });
    if (parts.length && LOCALES[parts[0].toLowerCase()]) parts.shift();
    return parts;
  }
  function appOfPage() {
    var p = pathParts()[0] || "", has = Object.prototype.hasOwnProperty;
    return has.call(APPS, p) ? APPS[p] : p === "vitae" ? OTHERS.vitae : "";
  }
  // Which product page this is, for a question like "how much is it?". A page under a product (its Pro page, its
  // changelog) counts as that product. The server knows a fixed list of product keys and ignores anything else; the
  // key is not stored.
  function pageKey() {
    var p = pathParts();
    if (p[0] !== "tools") return p[0] || "";
    return p.slice(0, p[2] === "packs" ? 3 : 2).join("/");
  }
  // Pages for people writing papers: the LaTeX and paper tools, LaTeX errors, the Publication Suite and templates.
  function paperPage() {
    var parts = pathParts();
    if (/^(latex-errors|publication-suite|templates)$/.test(parts[0] || "")) return true;
    return parts[0] === "tools" && /latex|bib|citation|paper|word-to|diff|review|tex/.test(parts[1] || "");
  }
  function greeting() {
    var app = appOfPage(), first = pathParts()[0] || "";
    if (first === "suite") return "Hi, I'm Buddy. I can tell you what's in the Mac Suite and when it costs less than buying the apps one by one.";
    if (app) return "Hi, I'm Buddy. Ask me anything about " + app + ": the price, the free trial, or which Macs it runs on.";
    if (ORDER_PAGES[first]) return "Hi, I'm Buddy. I can explain refunds, help you find a license key, or tell you what to do if an order hasn't arrived. I can't look up your order.";
    if (paperPage()) return "Hi, I'm Buddy. Working on a paper? I can run a free Citation Gap check on a draft, or help with a LaTeX error.";
    return "Hi, I'm Buddy. I can help you pick an app, check a price, or sort out an order or a LaTeX error. What do you need?";
  }
  var STUDENT = ["student", "Is there a student price?"];
  var FREE = ["free_check", "Free Citation Gap check"];
  var LATEX = ["latex", "Help with a LaTeX error"];
  var ORDERS = [["order_missing", "I paid but nothing arrived"], ["lost_key", "I lost my license key"], ["refund", "How do refunds work?"]];
  function chipList() {
    var app = appOfPage(), first = pathParts()[0] || "";
    if (first === "suite") return [["what", "What's in the Mac Suite?"], ["price", "Is it cheaper than buying the apps separately?"],
                                   ["macs", "Which Macs does it run on?"], STUDENT];
    if (app) return [["price", "What does " + app + " cost?"], ["trial", "How does the free trial work?"],
                     ["macs", "Which Macs does it run on?"]].concat(app === "Vitae" ? [] : [STUDENT]);
    if (ORDER_PAGES[first]) return ORDERS;
    if (paperPage()) return [FREE, ["review_fit", "Which review do I need?"], ["refs", "Are my references real?"], LATEX];
    return [["app_fit", "Which app fits me?"], STUDENT, ["order", "Help with an order"], FREE];
  }
  // Two buttons have a fixed answer, so they are answered here at once, with no call to the model.
  function local(key) {
    if (key === "latex") {
      say("buddy", "Paste the first error from the log and the few lines around it. Leave out names and anything private.");
      if (!touch()) input.focus();
    } else {
      say("buddy", "What went wrong? I can't look up an order, but these are the usual fixes.");
      chips(ORDERS, true);
    }
  }
  function chips(list, ben) {
    var row = el("div", "bc-chips");
    list.forEach(function (c) {
      var b = el("button", "bc-chip", c[1]);
      b.type = "button";
      b.addEventListener("click", function () {
        if (busy) return;
        if (visit) visit.chip = true;
        track("chat_offer", c[0]);
        if (c[0] === "free_check") freeCheckForm();
        else if (c[0] === "latex" || c[0] === "order") local(c[0]);
        else send(c[1], "chip");
      });
      row.appendChild(b);
    });
    if (ben) row.appendChild(linkChip("Write to Ben", "/support/", "ben"));
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
  }

  function post(path, body) {
    if (MOCK) return mockPost(path, body);
    var stop = window.AbortController ? new AbortController() : null;
    var timer = setTimeout(function () { if (stop) stop.abort(); }, WAIT_MS);
    return fetch(API + path, {
      method: "POST",
      signal: stop ? stop.signal : undefined,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(function (d) { clearTimeout(timer); return d; }, function (e) { clearTimeout(timer); throw e; });
  }
  function touch() { return !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches); }
  // A payment card number is stopped before it is sent, also with an expiry date after it. Same rule as has_card on the
  // server: 16 digits (or 15 for Amex) from the start of a group, a card's first digits, and a valid check digit.
  function hasCard(text) {
    return (text.match(/\d(?:[\s.-]*\d){12,}/g) || []).some(function (run) {
      var groups = run.match(/\d+/g), digits = groups.join(""), at = 0;
      return groups.some(function (g) {
        var here = at;
        at += g.length;
        return [[16, /^(4|5[1-5]|2[2-7]|6)/], [15, /^3[47]/]].some(function (kind) {
          var d = digits.substr(here, kind[0]);
          if (d.length !== kind[0] || !kind[1].test(d)) return false;
          for (var sum = 0, i = 0; i < d.length; i++) {
            var n = +d.charAt(d.length - 1 - i);
            sum += i % 2 ? (n > 4 ? n * 2 - 9 : n * 2) : n;
          }
          return sum % 10 === 0;
        });
      });
    });
  }

  // One question to the server. A session lasts an hour; when the server says it has ended, get a new one and ask once more.
  function ask(path, body, renewed) {
    return ready()
      .then(function () { body.session = session; return post(path, body); })
      .then(function (res) {
        if (res && res.error === "no_session" && !renewed) { session = ""; sessionReady = null; return ask(path, body, true); }
        return res;
      });
  }
  // Returns false when the message was not taken, so the caller leaves it in the box.
  function send(text, via) {
    text = (text || "").trim();
    if (!text || busy || text.length > MAX_LEN) return false;
    expire(); // a laptop that slept through the hour never ran the timer
    if (hasCard(text)) {
      warn("That looks like a card number, so I didn't send it. Please take it out. Buddy never needs one.");
      return false;
    }
    if (visit) { if (via === "chip") visit.chip = true; else visit.sent = true; }
    busy = true;
    sendBtn.disabled = true;
    var before = items.length;
    turns.push({ text: text });
    var mine = say("you", text);
    track("chat_message", via === "chip" ? "chip" : "typed");
    var wait = say("wait", "Buddy is thinking");
    wait.className = "bc-msg bc-msg--buddy bc-msg--wait";
    mood("thinking");
    var failed = false, mineRound = round;
    Promise.all([ask("/buddy/chat", { turns: turns.slice(-8), page: pageKey() }), allowedReady])
      .then(function (r) {
        if (r[0] && r[0].reply) return r[0];
        failed = true;
        return { reply: "Something went wrong. You can try again, or write to Ben." };
      })
      .catch(function (e) {
        if (e === "off") return { reply: "Buddy is taking a nap and will be back tomorrow. You can write to Ben instead.", none: true };
        if (e === "limited") return { reply: "That is a lot of chats for one day. You can write to Ben instead.", none: true };
        failed = true;
        return { reply: "I could not reach the server. You can try again, or write to Ben." };
      })
      .then(function (res) {
        if (round !== mineRound) return; // started over while waiting
        wait.remove();
        busy = false;
        countLeft();
        mood("idle");
        var theirs = say("buddy", res.reply);
        if (failed || res.none || res.off || res.limited) { // a question with no answer is not part of the conversation
          turns.pop();
          items.length = before;
          if (turns.length) keep(); else forget();
          retryRow(text, [mine, theirs], !failed);
        }
        else if (res.offer === "coupon") { items[items.length - 1][2] = "coupon"; keep(); couponButtons(); }
        else followUps(res.reply, text);
        showFrom(mine.offsetHeight > log.clientHeight / 3 ? theirs : mine); // a long pasted log would push the answer out of sight
        // Back to the box only for someone still in it: on a phone this would bring the keyboard up over the answer.
        var on = document.activeElement;
        if (!panel.hidden && !touch() && (!on || on === document.body || on === sendBtn)) input.focus();
      });
    return true;
  }
  function retryRow(text, old, noRetry) {
    var row = el("div", "bc-chips"), b = el("button", "bc-chip", "Try again");
    b.type = "button";
    b.hidden = !!noRetry;
    b.addEventListener("click", function () {
      if (busy) return;
      row.remove();
      old.forEach(function (n) { n.remove(); });
      send(text, "typed");
    });
    row.appendChild(b);
    row.appendChild(linkChip("Write to Ben", "/support/", "ben"));
    log.appendChild(row);
  }
  function warn(text) { counter.textContent = text || ""; counter.hidden = !text; }
  function countLeft() {
    var n = input.value.trim().length;
    sendBtn.disabled = busy || n > MAX_LEN;
    warn(n > MAX_LEN ? n.toLocaleString("en-US") + " of 1,500 characters. Please shorten it. For a LaTeX error, the first error and a few lines are enough." :
         n > MAX_LEN - 300 ? n.toLocaleString("en-US") + " of 1,500 characters" : "");
  }

  // ---- free Citation Gap check (section 6) -----------------------------------------------------------------------
  // The next step after a reply. The code picks it, never the model: at most two buttons, only to pages on this site.
  // When the answer is a "no", or the visitor asked about a refund or a fault, no product button is drawn. The link in
  // the text stays either way, so leaving a button out costs little.
  var FAULT = /\b(refund\w*|money back|cancel\w*|uninstall\w*|charged|crash\w*|bugs?|not working|won't (open|start|launch|run)|already (own|bought|paid)|(lost|find|forgot|resend)\b.{0,24}\bkey|(paid|bought|ordered|purchased)\b.{0,60}\b(nothing|never|didn't|no (email|key|report|link)))\b/i;
  var NEGATIVE = /^(no|not|unfortunately|sorry)\b|\b(cannot|can't|does not|doesn't|do not|don't|is not|isn't|are not|aren't|will not|won't|not (supported|available|recommended))\b/i;
  function productKey(path) {
    var seg = path.split("/").filter(Boolean);
    if (seg.length && LOCALES[seg[0]]) seg.shift();
    var key = seg.slice(0, seg[0] === "tools" ? 2 : 1).join("/");
    return productName(key) && (seg[0] === "tools" ? seg.length === 2 : seg.length === 1) ? key : "";
  }
  function productName(key) {
    var has = Object.prototype.hasOwnProperty;
    return (has.call(APPS, key) ? APPS[key] : has.call(OTHERS, key) ? OTHERS[key] : "").replace(/^the /, "");
  }
  function isNo(reply) {
    // The first sentence carries the yes or no. "I don't have their price" is about Buddy, not about the product.
    var first = reply.split(/[.!?](?:\s|$)/)[0].replace(/\u2019/g, "'").replace(/\bI (don't|do not|can't|cannot)\b(?! know)/gi, "I");
    return NEGATIVE.test(first);
  }
  // links: the reply's checked links, in order. here: this page's path. hasBuy: this page has a #buy row.
  function nextSteps(reply, question, links, here, hasBuy) {
    var steps = [], own = productKey(here), used = {};
    var quiet = FAULT.test(String(question || "").replace(/\u2019/g, "'")) || isNo(reply);
    function product(key) {
      if (quiet || used[key]) return;
      used[key] = 1;
      if (key !== own) steps.push({ label: "Open " + productName(key), href: "/" + key + "/", kind: "product" });
      else if (hasBuy) steps.push({ label: key === "suite" || !(APPS[key] || key === "vitae") ? "Go to the price" : "Get the free trial", href: "#buy", kind: "trial" });
    }
    links.forEach(function (href) {
      var key = productKey(href);
      if (key) { product(key); return; }
      if (href === "/support/" || href === here || used[href]) return;
      used[href] = 1;
      steps.push({ label: /\/guides\/./.test(href) ? "Read the guide" : /\/recover\/$/.test(href) ? "Get my key again" : "Open this page", href: href, kind: "page" });
    });
    // Buddy points people to the free check by the name of its button, so put that button here.
    var free = !quiet && /free citation (gap )?check/i.test(reply);
    if (free) steps.push({ label: "Free Citation Gap check", href: "", kind: "free_check" });
    if (!links.length && !free && !/\?\s*$/.test(reply)) {
      // No link, but the reply is about exactly one product.
      var named = Object.keys(APPS).concat(Object.keys(OTHERS)).filter(function (k) { return reply.indexOf(productName(k)) >= 0; });
      if (named.length === 1) product(named[0]);
    }
    return steps.slice(0, 2);
  }
  function followUps(reply, question, quietly) {
    var row = el("div", "bc-chips"), links = [], re = /https:\/\/purplelink\.llc[^\s<>"')\]]*/g, m, shown = {};
    while ((m = re.exec(reply))) {
      var link = safeLink(m[0].replace(/[.,;:!?]+$/, ""));
      if (link) links.push(link.href);
    }
    var steps = nextSteps(reply, question, links, location.pathname, !!document.getElementById("buy"));
    if (/^(I only help with|Something went wrong|I could not reach)/.test(reply) ||
        /\b(do(es)? not|don't|doesn't) (know|say)\b/i.test(reply.replace(/\u2019/g, "'")) ||
        /\b(real person|human|contact|talk to|speak to)\b/i.test(question) || FAULT.test(question.replace(/\u2019/g, "'"))) {
      steps.push({ label: "Write to Ben", href: "/support/", kind: "ben" });
    }
    steps.forEach(function (s) {
      var a = s.href ? linkChip(s.label, s.href, s.kind) : el("button", "bc-chip", s.label);
      if (s.href === "#buy") a.addEventListener("click", hide);
      if (s.kind === "free_check") {
        a.type = "button";
        a.addEventListener("click", function () { track("chat_followup", s.kind); freeCheckForm(); });
      }
      row.appendChild(a);
      // Counted once a reply for each kind, so clicks (chat_followup) have something to be a share of.
      if (!quietly && !shown[s.kind]) { shown[s.kind] = 1; track("chat_step_shown", s.kind); }
    });
    if (row.childNodes.length) { log.appendChild(row); log.scrollTop = log.scrollHeight; }
  }
  function linkChip(label, href, kind) {
    var a = el("a", "bc-chip", label);
    a.href = href;
    a.addEventListener("click", function () { track("chat_followup", kind); });
    countLink(a, "chip");
    return a;
  }
  // Which page a chat link led to: "reply:/moderntex/" from the text, "chip:/moderntex/" from a button under it.
  // The path is always our own (links.json or a fixed one), so nothing a visitor typed can end up in the count.
  function countLink(a, from) {
    a.addEventListener("click", function () { track("chat_link", from + ":" + a.pathname); });
  }

  // One small email form for the free check and the emailed code: honeypot, signed form stamp, same checks.
  function emailForm(o) {
    var open = panel.querySelector(".bc-form");
    if (open && open.dataset.path === o.path) { open.querySelector("input").focus(); return; }
    if (open) open.remove(); // the other form: the visitor just asked for this one
    var f = el("form", "bc-form");
    f.dataset.path = o.path;
    f.noValidate = true;
    f.appendChild(el("p", null, o.intro));
    var lab = el("label", null, "Email");
    lab.htmlFor = "bc-email";
    var email = el("input", "bc-field");
    email.type = "email"; email.id = "bc-email"; email.autocomplete = "email"; email.required = true;
    var hp = el("input", "bc-hp");
    hp.name = "website"; hp.tabIndex = -1; hp.autocomplete = "off"; hp.setAttribute("aria-hidden", "true");
    var go = el("button", "bc-send", o.button);
    go.type = "submit";
    var err = el("p", "bc-problem");
    err.id = "bc-email-problem";
    err.setAttribute("role", "alert");
    err.hidden = true;
    email.setAttribute("aria-describedby", err.id);
    function problem(text) {
      err.textContent = text; err.hidden = !text;
      if (text) email.setAttribute("aria-invalid", "true"); else email.removeAttribute("aria-invalid");
    }
    f.appendChild(lab); f.appendChild(email); f.appendChild(err); f.appendChild(hp);
    if (o.note) f.appendChild(el("p", null, o.note));
    f.appendChild(go);
    f.addEventListener("submit", function (e) {
      e.preventDefault();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim())) { problem("Please enter a full email address."); email.focus(); return; }
      problem("");
      var mineRound = round;
      go.disabled = true;
      track(o.event, o.meta);
      ready()
        .then(function () { return ask(o.path, { email: email.value.trim(), website: hp.value, form_ts: formTs }); })
        .then(function (res) {
          if (round !== mineRound) return;
          if (!res || res.ok !== true) { // say so and leave the form as it was: only a real yes says "check your inbox"
            go.disabled = false;
            problem((res && res.message) || "That did not go through. Please try again.");
            return;
          }
          f.remove();
          say("buddy", res.message || o.done);
          mood("happy"); setTimeout(function () { mood("idle"); }, 2500);
        })
        .catch(function () { if (round === mineRound) { go.disabled = false; problem("That did not go through. Please try again."); } });
    });
    log.appendChild(f);
    log.scrollTop = log.scrollHeight;
    email.focus();
  }
  function freeCheckForm() {
    emailForm({ intro: "Citation Gap looks for papers your draft should cite and doesn't. One free check per email. I'll email you a link to upload your PDF.",
                note: "Your PDF goes to Anthropic for analysis. Anthropic keeps API inputs for up to 30 days for abuse monitoring, or longer if they are flagged for a policy violation, and does not train on them. We don't keep it.",
                button: "Send me the link", event: "free_check_requested", path: "/buddy/free-check",
                done: "Check your inbox for the upload link. It works for 3 days." });
  }

  // ---- the 20% code (docs/designs/buddy-coupon.md): shown only after the visitor asks, made by the server ---------
  function couponButtons() {
    track("coupon_offer");
    var row = el("div", "bc-chips");
    [["Get my code", getCode], ["Email me a 20% code instead", couponEmailForm]].forEach(function (c) {
      var b = el("button", "bc-chip", c[0]);
      b.type = "button";
      b.addEventListener("click", function () { row.remove(); c[1](); });
      row.appendChild(b);
    });
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
  }
  function getCode() {
    var mineRound = round;
    ask("/buddy/coupon", {})
      .then(function (res) {
        if (round !== mineRound) return;
        if (!res || !res.ok) { say("buddy", (res && res.message) || "I could not make a code just now."); return; }
        track("coupon_issued", "ask");
        codeBox(res.code, res.expires_at);
      })
      .catch(function () { if (round === mineRound) say("buddy", "I could not reach the server. You can write to Ben instead."); });
  }
  function codeBox(code, expiresAt) {
    var until = "";
    try { until = new Date(expiresAt * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); } catch (e) {}
    var p = el("div", "bc-msg bc-msg--buddy bc-code-box");
    p.appendChild(el("p", null, "Your code:"));
    var c = el("code", "bc-code", code);
    p.appendChild(c);
    var copy = el("button", "bc-chip", "Copy");
    copy.type = "button";
    copy.addEventListener("click", function () {
      try { navigator.clipboard.writeText(code).then(function () { copy.textContent = "Copied"; setTimeout(function () { copy.textContent = "Copy"; }, 1600); }); } catch (e) {}
    });
    p.appendChild(copy);
    p.appendChild(el("p", null, "Enter it at checkout under Add promotion code within 10 minutes" +
      (until ? " (until " + until + ")" : "") + ". It takes 20% off one order and works once."));
    log.appendChild(p);
    log.scrollTop = log.scrollHeight;
    mood("happy"); setTimeout(function () { mood("idle"); }, 2500);
  }
  function couponEmailForm() {
    emailForm({ intro: "One code per email. It takes 20% off one order and works for 24 hours.",
                note: "We send this one email and don't add you to any list.",
                button: "Email me the code", event: "coupon_requested", meta: "email", path: "/buddy/coupon-email",
                done: "Check your inbox. The code works for 24 hours." });
  }


  // ---- panel ----------------------------------------------------------------------------------------------------
  function build() {
    panel = el("section", "bc-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Chat with Buddy");
    panel.hidden = true;

    var head = el("div", "bc-head-row");
    avatar = el("div", "bc-avatar");
    avatar.innerHTML = window.__buddyFace;
    var title = el("div", "bc-title");
    title.appendChild(el("p", "bc-name", "Buddy"));
    var note = el("p", "bc-note", "AI answers. Can be wrong. ");
    var ben = el("a", null, "Write to Ben");
    ben.href = "/support/";
    ben.className = "bc-ben";
    note.appendChild(ben);
    title.appendChild(note);

    soundBtn = el("button", "bc-icon-btn");
    soundBtn.type = "button";
    soundBtn.setAttribute("aria-label", "Key sounds");
    soundBtn.setAttribute("aria-pressed", String(Sound.on()));
    soundBtn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9z"/>' +
      '<path class="bc-wave" d="M16.5 8.5a5 5 0 0 1 0 7"/><path class="bc-mute" d="M17 9l5 6M22 9l-5 6"/></svg>';
    soundBtn.addEventListener("click", function () {
      var v = !Sound.on();
      Sound.set(v);
      soundBtn.setAttribute("aria-pressed", String(v));
    });
    var close = el("button", "bc-icon-btn");
    close.type = "button";
    close.setAttribute("aria-label", "Close chat");
    close.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
    close.addEventListener("click", hide);

    head.appendChild(avatar); head.appendChild(title); head.appendChild(soundBtn); head.appendChild(close);

    log = el("div", "bc-log");
    log.setAttribute("role", "log");
    log.setAttribute("aria-label", "Conversation");
    log.setAttribute("aria-live", "polite");
    log.tabIndex = 0; // it scrolls, so a keyboard must reach it

    var compose = el("form", "bc-compose");
    var row = el("div", "bc-compose-row");
    input = el("textarea", "bc-field");
    input.rows = 1;
    input.placeholder = "Ask a question";
    input.setAttribute("aria-label", "Message");
    sendBtn = el("button", "bc-send", "Send");
    sendBtn.type = "submit";
    row.appendChild(input); row.appendChild(sendBtn);
    var credit = el("p", "bc-credit", "Key sounds from ");
    var kf = el("a", null, "Keyfeel");
    kf.href = "/keyfeel/?utm_source=site&utm_medium=chat&utm_content=buddy-chat-sound";
    credit.appendChild(kf);
    counter = el("p", "bc-count");
    counter.setAttribute("role", "status");
    counter.hidden = true;
    again = el("button", "bc-again", "Start over");
    again.type = "button";
    again.hidden = true;
    again.addEventListener("click", function () { startOver(); });
    var foot = el("div", "bc-foot");
    foot.appendChild(credit); foot.appendChild(again);
    compose.appendChild(row); compose.appendChild(counter); compose.appendChild(foot);

    compose.addEventListener("submit", function (e) { e.preventDefault(); if (send(input.value, "typed")) { input.value = ""; countLeft(); } });
    input.addEventListener("input", function () { if (visit && input.value.trim()) visit.typed = true; countLeft(); });
    input.addEventListener("keydown", function (e) {
      if (e.isComposing || e.keyCode === 229) return; // Enter that picks a Japanese or Chinese word is not Send
      Sound.load();
      if (!e.repeat) Sound.play(e.key === " " ? "space" : e.key === "Enter" ? "enter" : "down");
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); compose.requestSubmit(); }
    });
    input.addEventListener("keyup", function (e) { if (e.key !== " " && e.key !== "Enter") Sound.play("up"); });

    panel.appendChild(head); panel.appendChild(log); panel.appendChild(compose);
    panel.tabIndex = -1;
    panel.addEventListener("keydown", function (e) { if (e.key === "Escape" && !e.isComposing) hide(); });
    fitKeyboard();
    document.body.appendChild(panel);

    loadAllowed();
    if (!restore()) hello();
    ready().catch(function () {}); // solve the puzzle while the visitor types; a failure is told when they send
  }
  function hello() {
    say("buddy", greeting());
    chips(chipList());
    log.scrollTop = 0;
  }
  function startOver(expired) {
    forget();
    round++;
    turns = []; items = []; session = ""; sessionReady = null; busy = false;
    if (!expired) input.value = "";
    countLeft();
    log.textContent = "";
    again.hidden = true;
    mood("idle");
    hello();
    if (expired) return; // nobody pressed anything: no focus change, and the next message gets a session
    ready().catch(function () {});
    if (touch()) panel.focus(); else input.focus();
  }
  // On a phone the keyboard covers the page without resizing it, so the panel follows the part that can be seen.
  function fitKeyboard() {
    var v = window.visualViewport;
    if (!v) return;
    var fit = function () {
      var hidden = Math.max(0, window.innerHeight - v.height - v.offsetTop);
      var up = touch() && v.scale < 1.05 && hidden > 80;
      panel.classList.toggle("bc-keyboard", up);
      if (up) {
        panel.style.setProperty("--bc-seen", Math.round(v.height) + "px");
        panel.style.setProperty("--bc-under", Math.round(hidden) + "px");
      }
    };
    v.addEventListener("resize", fit);
    v.addEventListener("scroll", fit);
  }

  // ---- session: a small proof-of-work puzzle, solved once per chat (design doc, "Guard rails, second pass") ----
  var session = "";
  var sessionReady = null;

  function leadingZeroBits(bytes) {
    var n = 0;
    for (var i = 0; i < bytes.length; i++) {
      if (bytes[i] === 0) { n += 8; continue; }
      for (var b = 7; b >= 0 && !(bytes[i] >> b & 1); b--) n++;
      break;
    }
    return n;
  }
  function solve(challenge, bits) {
    var enc = new TextEncoder();
    var i = 0;
    function batch() {
      var tries = [];
      for (var k = 0; k < 256; k++, i++) tries.push(String(i));
      return Promise.all(tries.map(function (nonce) {
        return crypto.subtle.digest("SHA-256", enc.encode(challenge + ":" + nonce)).then(function (d) {
          return leadingZeroBits(new Uint8Array(d)) >= bits ? nonce : null;
        });
      })).then(function (found) {
        var hit = found.filter(Boolean)[0];
        return hit != null ? hit : i < 4000000 ? batch() : Promise.reject();
      });
    }
    return batch();
  }
  function getSession() {
    var mineRound = round;
    if (MOCK) { formTs = "mock"; session = "mock"; return Promise.resolve(); }
    if (session) return Promise.resolve(); // kept from the last page in this tab
    return post("/buddy/status", {}).then(function (s) {
      if (s.enabled === false) throw "off";
      if (!s.challenge) throw "failed";
      formTs = s.form_ts || "";
      return solve(s.challenge, s.bits || 16).then(function (nonce) {
        return post("/buddy/session", { challenge: s.challenge, nonce: nonce });
      });
    }).then(function (r) {
      if (!r || !r.session) throw r && (r.error === "off" || r.error === "limited") ? r.error : "failed";
      if (round !== mineRound) throw "failed"; // a session for a chat that was started over
      session = r.session;
    });
  }
  // One session at a time; a failed one is dropped, so the next message tries again instead of leaving the chat dead.
  function ready() {
    if (!sessionReady) {
      var mine = sessionReady = getSession();
      mine.catch(function () { if (sessionReady === mine) sessionReady = null; });
    }
    return sessionReady;
  }

  var closeTimer = 0;
  function finishClose(e) {
    if (e && e.target !== panel) return; // ignore child animations bubbling up
    clearTimeout(closeTimer);
    closeTimer = 0;
    panel.removeEventListener("animationend", finishClose);
    panel.classList.remove("is-closing");
    panel.hidden = true;
  }
  function show() {
    if (closeTimer) finishClose();
    expire();
    panel.hidden = false;
    launcher.setAttribute("aria-expanded", "true");
    blinkLoop();
    if (touch()) panel.focus(); else input.focus(); // no keyboard over the greeting on a phone
    track("chat_open", location.pathname);
    visit = { at: Date.now(), typed: false, sent: false, chip: false };
  }
  function hide() {
    var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (calm) panel.hidden = true;
    else if (!closeTimer) {
      // short exit toward the launcher; the timeout guarantees the panel ends hidden even if animationend never fires
      panel.classList.add("is-closing");
      panel.addEventListener("animationend", finishClose);
      closeTimer = setTimeout(finishClose, 160);
    }
    clearTimeout(blinkTimer);
    endVisit("");
    launcher.setAttribute("aria-expanded", "false");
    launcher.focus();
  }

  // ---- canned replies for the local mock (no server) -----------------------------------------------------------
  function mockPost(path, body) {
    return new Promise(function (ok) {
      setTimeout(function () {
        var last = body && body.turns && body.turns.length ? body.turns[body.turns.length - 1].text : "";
        if (path === "/buddy/free-check") ok({ ok: true, message: "Check your inbox for the upload link. It works for 3 days." });
        else if (path === "/buddy/coupon") ok({ ok: true, code: "BUDDY-MOCK42", expires_at: Math.floor(Date.now() / 1000) + 600 });
        else if (path === "/buddy/coupon-email") ok({ ok: true, message: "If that address can get a code, it is on its way. It works for 24 hours." });
        else if (/coupon|discount|promo|voucher/i.test(last)) ok({ reply: "I can make you a one-time 20% code. It takes 20% off one order, and you enter it at checkout within 10 minutes of getting it.", offer: "coupon" });
        else ok({ reply: "ModernTex is a native Mac LaTeX editor: $19.99 once, with a 7-day trial. " +
          "If you write in Overleaf today, it opens the same projects and compiles offline. See https://purplelink.llc/moderntex/" });
      }, 900);
    });
  }

  window.BuddyChat = {
    nextSteps: nextSteps, hasCard: hasCard, pageKey: pageKey, safeLink: safeLink,   // for the tests
    toggle: function (btn) {
      launcher = btn;
      if (!panel) build();
      if (panel.hidden || panel.classList.contains("is-closing")) show(); else hide();
    }
  };
})();
