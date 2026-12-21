// The /products/ storefront: a Buy button on every product sold here, and an "Add to bundle" tray for the Mac apps.
// Checkout takes one product per Stripe session, so there is no mixed cart. Each Buy link points at the product's own
// page and works without JavaScript; with it, the click goes straight to Stripe Checkout. The tray builds the same
// pick-your-own bundle as /suite/ (2 apps 20% off, 3 apps 30% off, 4 to 10 apps 30% off up to the Suite's price). The server prices every
// order (netlify/lib/bundles.mjs); the tables below are only for showing the price, and a test keeps them equal to the
// server's and to site/suite/bundle.js.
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

  // The named sets (Academic, Mac desk, Private AI) are presets for the tray below: each is just a list of parts. The
  // price shown on a set is worked out by the same bundleCents() the tray uses, never typed in.
  var SETS = {
    "academic": ["moderntex", "modernpaper", "tapefolio"],
    "desk": ["panely", "summonly", "keyfeel"],
    "private-ai": ["outbound-veil", "tapefolio"]
  };

  var CHECKOUT_URL = "/.netlify/functions/checkout";
  var referralCode = new URLSearchParams(window.location.search).get("ref") || "";

  function money(cents) {
    return "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  // POST one checkout request; resolves with the Stripe URL or rejects with {detail}.
  function startCheckout(payload) {
    return fetch(CHECKOUT_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (resp) {
        if (!resp.ok) {
          return resp.json().then(
            function (p) { throw p; },
            function () { throw { detail: "Could not start checkout." }; }
          );
        }
        return resp.json();
      })
      .then(function (data) {
        if (!data || !data.url) throw { detail: "Checkout did not return a redirect URL." };
        return data.url;
      });
  }

  // ---- Single-product Buy buttons -------------------------------------------------------------------------------
  function statusFor(btn) {
    var box = btn.closest("[data-shop-row]");
    return box ? box.querySelector(".shop-status") : null;
  }
  function setBusy(btn, busy) {
    if (busy) {
      if (!btn.dataset.label) btn.dataset.label = btn.textContent;
      btn.textContent = "Opening checkout…";
      btn.setAttribute("aria-disabled", "true");
      btn.classList.add("is-busy");
    } else {
      if (btn.dataset.label) btn.textContent = btn.dataset.label;
      btn.removeAttribute("aria-disabled");
      btn.classList.remove("is-busy");
    }
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest("a[data-buy]");
    if (!btn) return;
    // A modified click (new tab, new window) keeps the plain link to the product page.
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    if (btn.classList.contains("is-busy")) return;
    var status = statusFor(btn);
    if (status) { status.textContent = ""; status.classList.remove("shop-error"); }
    setBusy(btn, true);
    startCheckout({ product: btn.getAttribute("data-buy"), ref: referralCode, src: "store" })
      .then(function (url) { window.location.assign(url); })
      .catch(function (err) {
        setBusy(btn, false);
        if (status) {
          status.textContent = (err && err.detail) || "Could not start checkout.";
          status.classList.add("shop-error");
        }
      });
  });

  // ---- Bundle tray -----------------------------------------------------------------------------------------------
  var tray = document.getElementById("shop-tray");
  var addButtons = Array.prototype.slice.call(document.querySelectorAll("button[data-bundle]"));
  var chosen = [];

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
    var sel = chosen.slice();
    var n = sel.length;
    var separate = sel.reduce(function (sum, slug) { return sum + (PART_PRICE[slug] || 0); }, 0);
    if (n === 0) return { parts: ["Choose two or more apps."], product: null, label: "Choose your apps" };
    if (n === 1) return { parts: ["Choose one more. Two apps are " + BUNDLE_PERCENT["2"] + "% off, three are " + BUNDLE_PERCENT["3"] + "% off, and four or more are " + BUNDLE_PERCENT["4"] + "% off, never more than the Suite's " + money(SUITE_CENTS) + "."], product: null, label: "Choose one more" };
    var price = n >= 11 ? SUITE_CENTS : bundleCents(sel);
    if (price >= SUITE_CENTS) {
      return { parts: [n + " apps come to " + money(separate) + " at list. At the Suite's " + money(SUITE_CENTS) + " you get all eleven" + (separate > SUITE_CENTS ? ", saving " + money(separate - SUITE_CENTS) : "") + "."],
               product: "app-suite", label: "Buy the Suite, " + money(SUITE_CENTS) };
    }
    var parts = priceLine(n, separate, price, sel);
    var more = nextAppLine(sel, price);
    if (more) parts.push(more);
    return { parts: parts, product: "bundle-" + (n >= 4 ? 4 : n), label: "Buy these " + n + ", " + money(price), apps: sel.slice() };
  }

  if (tray && addButtons.length) {
    var chipList = tray.querySelector(".shop-tray-chips");
    var summary = tray.querySelector(".shop-tray-summary");
    var trayBuy = tray.querySelector(".shop-tray-buy");
    var clearBtn = tray.querySelector(".shop-tray-clear");
    var trayStatus = tray.querySelector(".shop-tray-status");
    var countEl = tray.querySelector(".shop-tray-count");

    // Keep the chat launcher above the tray while the tray is open.
    var syncHeight = function () {
      document.documentElement.style.setProperty("--shop-tray-h", tray.offsetHeight + "px");
    };
    if ("ResizeObserver" in window) new ResizeObserver(syncHeight).observe(tray);

    var renderTray = function () {
      var s = state();
      var open = chosen.length > 0;
      tray.classList.toggle("is-open", open);
      tray.setAttribute("aria-hidden", open ? "false" : "true");
      tray.inert = !open;
      document.body.classList.toggle("shop-tray-open", open);
      if (countEl) countEl.textContent = chosen.length === 1 ? "1 app" : chosen.length + " apps";

      chipList.textContent = "";
      chosen.forEach(function (slug) {
        var li = document.createElement("li");
        var chip = document.createElement("button");
        chip.type = "button";
        chip.className = "shop-chip";
        chip.setAttribute("data-remove", slug);
        chip.setAttribute("aria-label", "Remove " + PART_NAME[slug] + " from the bundle");
        chip.textContent = PART_NAME[slug];
        li.appendChild(chip);
        chipList.appendChild(li);
      });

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
      trayBuy.textContent = s.label;
      trayBuy.disabled = !s.product;

      addButtons.forEach(function (b) {
        var on = chosen.indexOf(b.getAttribute("data-bundle")) !== -1;
        b.setAttribute("aria-pressed", on ? "true" : "false");
        b.textContent = on ? "In your bundle" : "Add to bundle";
      });
      syncHeight();
    };

    var toggle = function (slug) {
      if (!PART_PRICE[slug]) return;
      var i = chosen.indexOf(slug);
      if (i === -1) chosen.push(slug); else chosen.splice(i, 1);
      trayStatus.textContent = "";
      trayStatus.classList.remove("shop-error");
      renderTray();
    };

    addButtons.forEach(function (b) {
      b.addEventListener("click", function () { toggle(b.getAttribute("data-bundle")); });
    });
    chipList.addEventListener("click", function (e) {
      var chip = e.target.closest("[data-remove]");
      if (!chip) return;
      var slug = chip.getAttribute("data-remove");
      toggle(slug);
      // Removing a chip destroys the focused button; move focus somewhere that still exists.
      var next = chipList.querySelector(".shop-chip") || trayBuy;
      if (!chosen.length) {
        var origin = document.querySelector('button[data-bundle="' + slug + '"]');
        if (origin) origin.focus();
      } else if (next) {
        next.focus();
      }
    });
    clearBtn.addEventListener("click", function () {
      var first = chosen[0];
      chosen = [];
      trayStatus.textContent = "";
      renderTray();
      var origin = first && document.querySelector('button[data-bundle="' + first + '"]');
      if (origin) origin.focus();
    });
    trayBuy.addEventListener("click", function () {
      var s = state();
      if (!s.product) return;
      trayBuy.disabled = true;
      trayStatus.classList.remove("shop-error");
      trayStatus.textContent = "Opening checkout…";
      var payload = { product: s.product, ref: referralCode, src: "store" };
      if (s.apps) payload.apps = s.apps;
      startCheckout(payload)
        .then(function (url) { window.location.assign(url); })
        .catch(function (err) {
          trayStatus.textContent = (err && err.detail) || "Could not start checkout.";
          trayStatus.classList.add("shop-error");
          renderTray();
        });
    });

    // Set buttons: fill the tray with the set's parts (replacing what was there). ?set=academic does the same on load,
    // which is how the "pairs well with" lines on the app pages link here.
    var applySet = function (key) {
      var parts = SETS[key];
      if (!parts) return false;
      chosen = parts.slice();
      trayStatus.textContent = "";
      trayStatus.classList.remove("shop-error");
      renderTray();
      return true;
    };
    Array.prototype.forEach.call(document.querySelectorAll("button[data-set]"), function (b) {
      b.addEventListener("click", function () {
        applySet(b.getAttribute("data-set"));
        trayBuy.focus();
      });
    });
    var wanted = new URLSearchParams(window.location.search).get("set");
    renderTray();
    if (wanted) applySet(wanted);
  }

  // The price line on each set card: separate total struck through, the bundle price, the percent off and the dollars saved.
  Array.prototype.forEach.call(document.querySelectorAll("[data-set-price]"), function (el) {
    var parts = SETS[el.getAttribute("data-set-price")];
    if (!parts) return;
    var separate = parts.reduce(function (sum, slug) { return sum + PART_PRICE[slug]; }, 0);
    var price = bundleCents(parts);
    var strike = document.createElement("s");
    strike.textContent = money(separate);
    el.textContent = "";
    el.append(strike, " " + money(price) + ", " + BUNDLE_PERCENT[String(parts.length)] + "% off, you save " + money(separate - price));
  });

  // Coming back from Stripe with the Back button restores the page from the cache, busy labels and all.
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    Array.prototype.forEach.call(document.querySelectorAll("a[data-buy].is-busy"), function (b) { setBusy(b, false); });
    if (tray) {
      var b = tray.querySelector(".shop-tray-buy");
      var st = tray.querySelector(".shop-tray-status");
      if (st) st.textContent = "";
      if (b) b.disabled = chosen.length < 2;
    }
  });
})();
