// Pick-your-own bundles on /suite/: any 2 parts 20% off their combined price, any 3 30% off, 4 to 10 30% off up to the Suite's price,
// whichever parts are chosen. The server prices the order from the chosen parts and the tier (netlify/lib/bundles.mjs); these tables
// are only for showing the price, and a test keeps them equal to the server's. Once the discounted price reaches the Suite's, the picker sends the buyer to the whole Suite.
(function () {
  var BUNDLE_PERCENT = {"2":20,"3":30,"4":30};
  var SUITE_NEAR_CENTS = 1500; // the Suite is promoted only when it is under $15 more
  var SUITE_CENTS = 9999;
  // The Research Suite: exactly these three at a fixed price (netlify/lib/bundles.mjs, panel 2026-12-21).
  var RESEARCH_SUITE_PARTS = ["moderntex","modernpaper","vitae-plus"];
  var RESEARCH_SUITE_CENTS = 5999;
  function isResearchSuite(slugs) {
    return slugs.length === RESEARCH_SUITE_PARTS.length && RESEARCH_SUITE_PARTS.every(function (p) { return slugs.indexOf(p) !== -1; });
  }
  // What each part costs on its own today (Vitae is its one-time price).
  var PART_PRICE = {"moderntex":1999,"outbound-veil":2999,"legroom":999,"keyfeel":999,"tapefolio":2999,"panely":999,"summonly":999,"nee":1499,"lenses":499,"modernpaper":4900,"vitae-plus":2499};
  var PART_NAME = {"moderntex":"ModernTex","outbound-veil":"Outbound Veil","legroom":"Legroom","keyfeel":"Keyfeel","tapefolio":"Tapefolio","panely":"Panely","summonly":"Summonly","nee":"Née","lenses":"Lenses","modernpaper":"ModernPaper","vitae-plus":"Vitae"};

  var form = document.getElementById("bundle-form");
  if (!form) return;
  var summary = document.getElementById("bundle-summary");
  var buy = document.getElementById("bundle-buy");
  var statusEl = document.getElementById("bundle-status");
  var referralCode = new URLSearchParams(window.location.search).get("ref") || "";

  function money(cents) {
    return "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function picks() {
    return Array.prototype.map.call(form.querySelectorAll('input[name="apps"]:checked'), function (i) { return i.value; });
  }
  function setStatus(msg, isError) {
    statusEl.textContent = msg;
    statusEl.classList.toggle("bundle-error", Boolean(isError));
  }
  function tierPercent(n) { return BUNDLE_PERCENT[n >= 4 ? "4" : String(n)]; }
  // 2 apps 20% off, 3 apps 30% off, 4 to 10 apps 30% off but never more than the Suite, and never below the priciest
  // app alone (netlify/lib/bundles.mjs, Ben 2026-12-19).
  function bundleCents(slugs) {
    var sum = slugs.reduce(function (t, slug) { return t + PART_PRICE[slug]; }, 0);
    var top = Math.max.apply(null, slugs.map(function (slug) { return PART_PRICE[slug]; }));
    var price = Math.round(sum * (100 - tierPercent(slugs.length)) / 100);
    if (slugs.length >= 4) price = Math.min(price, SUITE_CENTS);
    if (isResearchSuite(slugs)) price = Math.min(price, RESEARCH_SUITE_CENTS);
    return Math.max(price, top);
  }
  // The piece of the summary with the separate total struck through: [text, {s: "$49.98"}, text, ...].
  function priceLine(n, separate, price, chosen) {
    if (chosen && isResearchSuite(chosen) && price === RESEARCH_SUITE_CENTS) {
      return ["The Research Suite (ModernTex, ModernPaper and Vitae): ", { s: money(separate) }, " " + money(price) + ", you save " + money(separate - price) + "."];
    }
    var pct = tierPercent(n);
    var floored = price > Math.round(separate * (100 - pct) / 100);
    return [n + " apps: ", { s: money(separate) }, " " + money(price) + (floored ? ", the priciest app's price, " : ", " + pct + "% off, ") + "you save " + money(separate - price) + "."];
  }
  // What one more app costs, worked out by the same bundleCents() as checkout, and the Suite when it is close.
  function nextAppLine(picked, price) {
    var line = "";
    if (picked.length < 10) {
      var cheapest = null;
      Object.keys(PART_PRICE).forEach(function (slug) {
        if (picked.indexOf(slug) === -1 && (cheapest === null || PART_PRICE[slug] < PART_PRICE[cheapest])) cheapest = slug;
      });
      var more = bundleCents(picked.concat([cheapest]));
      var delta = more - price;
      var label = PART_NAME[cheapest] + " (" + money(PART_PRICE[cheapest]) + ")";
      if (more >= SUITE_CENTS) line = " Add " + label + " and the price is the Suite's " + money(SUITE_CENTS) + ", with all eleven apps.";
      else if (delta > 0) line = " Add " + label + " for " + money(delta) + " more.";
      else if (delta === 0) line = " Add " + label + " at no extra cost.";
      else line = " Add " + label + " and your total drops by " + money(-delta) + ".";
    }
    var gap = SUITE_CENTS - price;
    if (gap > 0 && gap < SUITE_NEAR_CENTS) line += " The Suite, all eleven apps, is only " + money(gap) + " more.";
    return line;
  }
  function state() {
    var chosen = picks();
    var n = chosen.length;
    var separate = chosen.reduce(function (sum, slug) { return sum + (PART_PRICE[slug] || 0); }, 0);
    if (n === 0) return { parts: ["Choose two or more parts."], product: null, label: "Choose your parts" };
    if (n === 1) return { parts: ["Choose one more. Two apps are " + BUNDLE_PERCENT["2"] + "% off, three are " + BUNDLE_PERCENT["3"] + "% off, and four or more are " + BUNDLE_PERCENT["4"] + "% off, never more than the Suite's " + money(SUITE_CENTS) + "."], product: null, label: "Choose one more" };
    var price = n >= 11 ? SUITE_CENTS : bundleCents(chosen);
    if (price >= SUITE_CENTS) {
      return { parts: [n + " apps come to " + money(separate) + " at list. At the Suite's " + money(SUITE_CENTS) + " you get all eleven" + (separate > SUITE_CENTS ? ", saving " + money(separate - SUITE_CENTS) : "") + "."],
               product: "app-suite", label: "Buy the Suite, " + money(SUITE_CENTS) };
    }
    var parts = priceLine(n, separate, price, chosen);
    var more = nextAppLine(chosen, price);
    if (more) parts.push(more);
    return { parts: parts, product: "bundle-" + (n >= 4 ? 4 : n), label: "Buy these " + n + ", " + money(price), apps: chosen };
  }

  function refresh() {
    var s = state();
    summary.textContent = "";
    s.parts.forEach(function (piece) {
      if (typeof piece === "string") {
        summary.appendChild(document.createTextNode(piece));
      } else {
        var el = document.createElement("s");
        el.textContent = piece.s;
        summary.appendChild(el);
      }
    });
    buy.textContent = s.label;
    buy.disabled = !s.product;
  }

  form.addEventListener("change", refresh);
  var research = document.getElementById("bundle-research");
  if (research) research.addEventListener("click", function () {
    Array.prototype.forEach.call(form.querySelectorAll('input[name="apps"]'), function (i) { i.checked = RESEARCH_SUITE_PARTS.indexOf(i.value) !== -1; });
    refresh();
    buy.focus();
  });
  buy.addEventListener("click", function () {
    var s = state();
    if (!s.product) return;
    buy.disabled = true;
    setStatus("Opening checkout…", false);
    var payload = { product: s.product, ref: referralCode };
    if (s.apps) payload.apps = s.apps;
    fetch("/.netlify/functions/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (resp) {
        if (!resp.ok) return resp.json().then(function (p) { throw p; });
        return resp.json();
      })
      .then(function (data) {
        if (!data || !data.url) throw { detail: "Checkout did not return a redirect URL." };
        window.location.assign(data.url);
      })
      .catch(function (err) {
        setStatus((err && err.detail) || "Could not start checkout.", true);
        refresh();
      });
  });

  // Back from Stripe: the browser can restore this page as it was left, with the button still disabled.
  window.addEventListener("pageshow", function (ev) {
    if (!ev.persisted) return;
    setStatus("", false);
    refresh();
  });
  refresh();
})();

// ModernTex owners upgrade to the Suite (netlify/lib/suite-upgrade.mjs): the key is posted to checkout, checked there
// against the public key, and never put in a URL.
(function () {
  var form = document.getElementById("upgrade-form");
  if (!form) return;
  var input = document.getElementById("upgrade-key");
  var buy = document.getElementById("upgrade-buy");
  var statusEl = document.getElementById("upgrade-status");
  function setStatus(msg, isError) {
    statusEl.textContent = msg;
    statusEl.classList.toggle("bundle-error", Boolean(isError));
  }
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var key = (input.value || "").trim();
    if (!/^MTX1/i.test(key.replace(/\s/g, ""))) { setStatus("Paste the ModernTex key from your purchase email; it starts with MTX1-.", true); input.focus(); return; }
    buy.disabled = true;
    setStatus("Checking your key and opening checkout…", false);
    fetch("/.netlify/functions/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ product: "app-suite", upgrade_key: key }),
    })
      .then(function (resp) {
        if (!resp.ok) return resp.json().then(function (p) { throw p; });
        return resp.json();
      })
      .then(function (data) {
        if (!data || !data.url) throw { detail: "Checkout did not return a redirect URL." };
        window.location.assign(data.url);
      })
      .catch(function (err) {
        setStatus((err && err.detail) || "Could not start checkout.", true);
        buy.disabled = false;
      });
  });

  // Back from Stripe: the browser can restore this page as it was left, with the button still disabled.
  window.addEventListener("pageshow", function (ev) {
    if (!ev.persisted) return;
    buy.disabled = false;
    setStatus("", false);
  });
})();
