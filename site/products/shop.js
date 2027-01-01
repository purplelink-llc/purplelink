// The /products/ storefront: a Buy button on every product sold here, and a cart for the eleven Mac apps.
// Each Buy link points at the product's own page and works without JavaScript; with it, the click goes straight to
// Stripe Checkout. Checkout takes one product per session, so only the Mac apps, which the server sells as one bundle
// (2 apps 20% off, 3 apps 30% off, 4 to 10 apps 30% off up to the Suite's price), can go in the cart. The server prices
// every order (netlify/lib/bundles.mjs); the tables below are only for showing the price, and a test keeps them equal to
// the server's and to site/suite/bundle.js.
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
  var PART_NAME = {"moderntex":"ModernTex","outbound-veil":"Penpause","legroom":"Legroom","keyfeel":"Keyfeel","tapefolio":"Tapefolio","panely":"Panely","summonly":"Summonly","nee":"Née","lenses":"Lenses","modernpaper":"ModernPaper","vitae-plus":"Vitae"};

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
    var card = btn.closest("[data-app]");
    markOut(card ? [card.getAttribute("data-app")] : btn.getAttribute("data-buy") === "app-suite" ? Object.keys(PART_PRICE) : []);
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

  // ---- The Mac cart ----------------------------------------------------------------------------------------------
  // One app checks out as that app, 2 to 10 as a bundle, and the Suite takes over once the price reaches it. The list of
  // apps is kept in this browser only. /products/cart-done.js takes the bought apps out after a paid order.
  var CART_KEY = "pl_cart";
  var OUT_KEY = "pl_cart_out";
  var KEEP_MS = 60 * 24 * 3600 * 1000;
  var panel = document.getElementById("cart-panel");
  var bar = document.getElementById("cart-bar");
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
  // The piece of the summary about the next app.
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
  function dollars(slugs) { return slugs.reduce(function (t, slug) { return t + PART_PRICE[slug]; }, 0); }
  // Everything the panel shows for a selection, and what checkout is asked for.
  function quote(sel) {
    var n = sel.length;
    var separate = dollars(sel);
    if (n === 0) return { price: 0, separate: 0, note: "" };
    if (n === 1) {
      return { price: separate, separate: separate, product: sel[0] === "vitae-plus" ? "vitae" : sel[0],
               note: "Add a second app and both are " + BUNDLE_PERCENT["2"] + "% off. With three or more, every app is at least " + BUNDLE_PERCENT["3"] + "% off." };
    }
    var price = n >= 11 ? SUITE_CENTS : bundleCents(sel);
    if (price >= SUITE_CENTS) {
      return { price: SUITE_CENTS, separate: separate, product: "app-suite", suite: true, offLabel: "Suite price",
               note: n >= 11 ? "This is the whole Mac Suite." : "At this price you get the whole Mac Suite: these " + n + " apps and the other " + (11 - n) + "." };
    }
    var research = isResearchSuite(sel) && price === RESEARCH_SUITE_CENTS;
    var floored = price > Math.round(separate * (100 - tierPercent(n)) / 100);
    return { price: price, separate: separate, product: "bundle-" + (n >= 4 ? 4 : n), apps: sel.slice(),
             offLabel: research ? "Research Suite price" : floored ? "Bundle price" : "Bundle discount, " + tierPercent(n) + "%",
             note: nextAppLine(sel, price).trim() };
  }

  // What is on its way to checkout. Coming back to the store without paying forgets it.
  function markOut(apps) {
    try {
      if (apps.length) localStorage.setItem(OUT_KEY, JSON.stringify({ apps: apps, at: Date.now() }));
      else localStorage.removeItem(OUT_KEY);
    } catch (e) { /* private window */ }
  }
  markOut([]);

  function readCart() {
    try {
      var saved = JSON.parse(localStorage.getItem(CART_KEY) || "null");
      if (!saved || !Array.isArray(saved.apps) || !(Date.now() - saved.at < KEEP_MS)) return [];
      return known(saved.apps);
    } catch (e) { return []; }
  }
  function saveCart() {
    try {
      if (chosen.length) localStorage.setItem(CART_KEY, JSON.stringify({ apps: chosen, at: Date.now() }));
      else localStorage.removeItem(CART_KEY);
    } catch (e) { /* private window: the cart lasts as long as the page */ }
  }
  // Only apps sold today, each once.
  function known(list) {
    return list.filter(function (slug, i) { return Object.prototype.hasOwnProperty.call(PART_PRICE, slug) && list.indexOf(slug) === i; });
  }
  function names(slugs) {
    var n = slugs.map(function (s) { return PART_NAME[s]; });
    return n.length < 2 ? n.join("") : n.slice(0, -1).join(", ") + " and " + n[n.length - 1];
  }
  function track(meta) { if (window.plTrack) window.plTrack("home_cta", meta); }

  if (panel && bar && typeof panel.showModal === "function") {
    var $ = function (sel) { return panel.querySelector(sel); };
    var live = document.getElementById("cart-live");
    var status = $(".cart-status");
    var incoming = null;  // apps from a shared link or set, waiting for a choice
    var undo = null;      // the cart before the last removal
    var inApps = true;    // the Mac section is on screen
    var cardOf = {};
    Array.prototype.forEach.call(document.querySelectorAll(".app-card[data-app]"), function (c) { cardOf[c.getAttribute("data-app")] = c; });

    // A disk image is no use on a phone or a PC: there the trial link opens the app's page, which can send it to a Mac.
    var nav = window.navigator;
    var onMac = /Macintosh|Mac OS X/.test(nav.userAgent || "") && !/iPhone|iPad|iPod/.test(nav.userAgent || "") && !(nav.maxTouchPoints > 1);
    var trialHref = {};
    Array.prototype.forEach.call(document.querySelectorAll("a[data-trial]"), function (a) {
      trialHref[a.getAttribute("data-trial")] = a.getAttribute("href");
      if (!onMac) a.setAttribute("href", a.getAttribute("data-page"));
    });
    $(".cart-trials-mac").hidden = !onMac;
    $(".cart-trial-list").hidden = !onMac;
    $(".cart-trials-away").hidden = onMac;

    var node = function (tag, cls, text) {
      var el = document.createElement(tag);
      if (cls) el.className = cls;
      if (text) el.textContent = text;
      return el;
    };

    var renderBar = function () {
      var show = chosen.length > 0 && inApps;
      bar.hidden = !show;
      document.documentElement.style.setProperty("--cart-bar-h", show ? bar.offsetHeight + 24 + "px" : "0px");
      document.body.classList.toggle("cart-bar-open", show);
    };

    var render = function () {
      var q = quote(chosen);
      var n = chosen.length;
      var count = n === 1 ? "1 app" : n + " apps";

      document.getElementById("cart-button").textContent = "Mac cart (" + n + ")";
      bar.querySelector(".cart-bar-title").textContent = count + ", " + money(q.price);
      bar.querySelector(".cart-bar-line").textContent = q.separate > q.price
        ? "You save " + money(q.separate - q.price) + ". Buy or try them together."
        : "Add a second app and both are " + BUNDLE_PERCENT["2"] + "% off.";

      Object.keys(cardOf).forEach(function (slug) {
        var card = cardOf[slug];
        var on = chosen.indexOf(slug) !== -1;
        var buy = card.querySelector(".shop-buy");
        var add = card.querySelector(".shop-add");
        card.classList.toggle("is-in-cart", on);
        card.querySelector(".app-card-view").hidden = !on;
        if (!buy.classList.contains("is-busy")) {
          if (!buy.dataset.price) buy.dataset.price = buy.textContent.replace("Buy, ", "");
          buy.textContent = (on ? "Buy alone, " : "Buy, ") + buy.dataset.price;
          delete buy.dataset.label;
        }
        buy.classList.toggle("btn", !on);
        buy.classList.toggle("btn-primary", !on);
        buy.classList.toggle("cart-link", on);
        add.textContent = on ? "Remove" : "Add to cart";
        add.setAttribute("aria-label", on ? "Remove " + PART_NAME[slug] + " from the cart" : "Add " + PART_NAME[slug] + " to the cart");
      });

      var items = $(".cart-items");
      items.textContent = "";
      chosen.forEach(function (slug) {
        var li = node("li");
        var icon = node("img");
        icon.src = cardOf[slug].querySelector("img").getAttribute("src");
        icon.alt = ""; icon.width = 40; icon.height = 40;
        var x = node("button", "cart-remove", "\u00d7");
        x.type = "button";
        x.setAttribute("data-remove", slug);
        x.setAttribute("aria-label", "Remove " + PART_NAME[slug] + " from the cart");
        li.append(icon, node("span", "cart-item-name", PART_NAME[slug]), node("span", "cart-item-price", money(PART_PRICE[slug])), x);
        items.appendChild(li);
      });

      $(".cart-empty").hidden = n > 0 || !!incoming;
      $(".cart-full").hidden = n === 0;
      $(".cart-undo").hidden = !undo;
      $(".cart-incoming").hidden = !incoming;
      if (incoming) $(".cart-incoming p").textContent = "This link brings " + names(incoming) + ". Your cart already has " + names(chosen) + ".";

      var saves = q.separate > q.price;
      $(".cart-sum-separate").hidden = !saves;
      $(".cart-sum-off").hidden = !saves;
      $(".cart-sum-separate dd").textContent = money(q.separate);
      $(".cart-sum-off dt").textContent = q.offLabel || "";
      $(".cart-sum-off dd").textContent = "\u2212" + money(q.separate - q.price);
      $(".cart-sum-total dd").textContent = money(q.price);
      $(".cart-note").textContent = q.note;
      $(".cart-checkout").textContent = q.suite ? "Buy all eleven apps, " + money(q.price) : "Check out, " + money(q.price);

      var trials = $(".cart-trial-list");
      var got = {};
      Array.prototype.forEach.call(trials.querySelectorAll(".is-got"), function (a) { got[a.getAttribute("data-get")] = true; });
      trials.textContent = "";
      chosen.forEach(function (slug) {
        var li = node("li");
        var a = node("a", "btn btn-ghost" + (got[slug] ? " is-got" : ""), "Download " + PART_NAME[slug]);
        a.href = trialHref[slug];
        a.setAttribute("data-get", slug);
        a.setAttribute("aria-label", "Download " + PART_NAME[slug] + ", free trial" + (got[slug] ? ", already started" : ""));
        li.appendChild(a);
        trials.appendChild(li);
      });
      renderBar();
    };

    var setCart = function (next, say) {
      chosen = known(next);
      status.textContent = "";
      status.classList.remove("shop-error");
      saveCart();
      render();
      if (say) live.textContent = say + (chosen.length ? " Total " + money(quote(chosen).price) + "." : " Your cart is empty.");
    };
    var openCart = function () {
      if (!panel.open) { panel.showModal(); track("cart-open"); }
    };
    var remove = function (slug) {
      undo = chosen.slice();
      $(".cart-undo span").textContent = PART_NAME[slug] + " removed.";
      setCart(chosen.filter(function (s) { return s !== slug; }), PART_NAME[slug] + " removed.");
    };
    var add = function (list) {
      undo = null;
      var fresh = list.filter(function (s) { return chosen.indexOf(s) === -1; });
      setCart(chosen.concat(fresh), fresh.length ? names(fresh) + " added." : "Already in your cart.");
    };

    // The buttons ship hidden, so a page without JavaScript shows only what works there.
    Array.prototype.forEach.call(document.querySelectorAll(".shop-add, .shop-set-btn, #cart-button"), function (b) { b.hidden = false; });

    document.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-bundle], button[data-set], [data-cart-open]");
      if (!b) return;
      if (b.hasAttribute("data-cart-open")) { openCart(); return; }
      if (b.hasAttribute("data-set")) { add(SETS[b.getAttribute("data-set")] || []); openCart(); return; }
      var slug = b.getAttribute("data-bundle");
      if (chosen.indexOf(slug) === -1) { add([slug]); track("cart-add-" + slug); } else remove(slug);
    });

    $(".cart-items").addEventListener("click", function (e) {
      var x = e.target.closest("[data-remove]");
      if (!x) return;
      remove(x.getAttribute("data-remove"));
      $(".cart-undo-btn").focus(); // the pressed button is gone; Undo is the next useful thing
    });
    $(".cart-undo-btn").addEventListener("click", function () {
      var before = undo; undo = null;
      setCart(before || chosen, "Put back.");
      $(".cart-close").focus();
    });
    $(".cart-clear").addEventListener("click", function () {
      undo = chosen.slice();
      $(".cart-undo span").textContent = "Cart emptied.";
      setCart([], "Cart emptied.");
      $(".cart-undo-btn").focus();
    });
    $(".cart-close").addEventListener("click", function () { panel.close(); });
    panel.addEventListener("click", function (e) { if (e.target === panel) panel.close(); });
    panel.addEventListener("close", function () { undo = null; incoming = null; render(); });
    $(".cart-trial-list").addEventListener("click", function (e) {
      var a = e.target.closest("[data-get]");
      if (a) { a.classList.add("is-got"); a.setAttribute("aria-label", a.getAttribute("aria-label").replace(", already started", "") + ", already started"); }
    });

    $(".cart-in-add").addEventListener("click", function () { var l = incoming; incoming = null; add(l); $(".cart-close").focus(); });
    $(".cart-in-replace").addEventListener("click", function () { var l = incoming; incoming = null; undo = null; setCart(l, "Cart replaced."); $(".cart-close").focus(); });
    $(".cart-in-skip").addEventListener("click", function () { incoming = null; render(); $(".cart-close").focus(); });

    $(".cart-share").addEventListener("click", function () {
      var url = location.origin + "/products/?cart=" + chosen.join(",");
      var copied = function () { status.textContent = "Link copied. Open it on your Mac."; };
      track("cart-share");
      if (nav.share) { nav.share({ title: "Mac app trials from Purplelink", url: url }).catch(function () {}); return; }
      var manual = function () { status.textContent = "Open this on your Mac: " + url; };
      if (nav.clipboard) nav.clipboard.writeText(url).then(copied, manual); else manual();
    });

    $(".cart-checkout").addEventListener("click", function () {
      var q = quote(chosen);
      var btn = this;
      if (!q.product || btn.disabled) return;
      btn.disabled = true;
      status.classList.remove("shop-error");
      status.textContent = "Opening checkout\u2026";
      track("cart-checkout-" + chosen.length);
      var payload = { product: q.product, ref: referralCode, src: "store" };
      if (q.apps) payload.apps = q.apps;
      markOut(q.suite ? Object.keys(PART_PRICE) : chosen);
      startCheckout(payload)
        .then(function (url) { window.location.assign(url); })
        .catch(function (err) {
          btn.disabled = false;
          status.textContent = (err && err.detail) || "Could not start checkout.";
          status.classList.add("shop-error");
        });
    });

    // The bar belongs to the Mac section; over the other departments it would cover things that cannot go in the cart.
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) { inApps = entries[entries.length - 1].isIntersecting; renderBar(); })
        .observe(document.getElementById("store-apps"));
    }
    window.addEventListener("storage", function (e) { if (e.key === CART_KEY) { chosen = readCart(); render(); } });

    // ?set=academic (the "pairs well with" lines on the app pages) and ?cart=a,b (a shared list). They never overwrite a
    // cart that is already there: the panel asks.
    chosen = readCart();
    var params = new URLSearchParams(window.location.search);
    var wanted = known(SETS[params.get("set")] || (params.get("cart") || "").split(","));
    if (wanted.length) {
      if (!chosen.length) setCart(wanted);
      else if (wanted.some(function (s) { return chosen.indexOf(s) === -1; })) incoming = wanted;
      // A reload must not ask again.
      params.delete("set"); params.delete("cart");
      var rest = params.toString();
      history.replaceState(null, "", location.pathname + (rest ? "?" + rest : "") + location.hash);
    }
    render();
    if (wanted.length) openCart();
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
    markOut([]);
    Array.prototype.forEach.call(document.querySelectorAll("a[data-buy].is-busy"), function (b) { setBusy(b, false); });
    var out = document.querySelector(".cart-checkout");
    if (out) out.disabled = false;
    var st = document.querySelector(".cart-status");
    if (st) st.textContent = "";
  });
})();
