// /moderntex/success/: the two-app offer (ModernPaper and Tapefolio). Checkout is the same bundle-2 request the
// products page sends (netlify/lib/bundles.mjs prices it). The tables below only show the price, and
// netlify/tests/products-shop.test.mjs keeps them equal to the server's.
(function () {
  var APPS = ["modernpaper", "tapefolio"];
  var PART_PRICE = {"modernpaper":4900,"tapefolio":2999};
  var priceEl = document.getElementById("pair-price");
  var buy = document.getElementById("pair-buy");
  var statusEl = document.getElementById("pair-status");
  if (!priceEl || !buy) return;

  function money(cents) {
    return "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  var separate = APPS.reduce(function (sum, slug) { return sum + PART_PRICE[slug]; }, 0);
  // The priciest app full price plus half of the other (netlify/lib/bundles.mjs).
  var top = Math.max(PART_PRICE.modernpaper, PART_PRICE.tapefolio);
  var price = top + Math.ceil((separate - top) / 2);

  priceEl.textContent = "ModernPaper " + money(PART_PRICE.modernpaper) + " and Tapefolio " + money(PART_PRICE.tapefolio) +
    " come to " + money(separate) + ". As a pair they are " + money(price) + ", you save " + money(separate - price) + ".";
  priceEl.hidden = false;
  buy.textContent = "Buy both, " + money(price);
  buy.hidden = false;

  buy.addEventListener("click", function () {
    if (buy.disabled) return;
    buy.disabled = true;
    statusEl.textContent = "Opening checkout…";
    var payload = { product: "bundle-2", apps: APPS.slice(), ref: new URLSearchParams(window.location.search).get("ref") || "" };
    fetch("/.netlify/functions/checkout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
      .then(function (resp) {
        return resp.json().then(function (b) {
          if (!resp.ok || !b || !b.url) throw b || {};
          return b.url;
        }, function () { throw {}; });
      })
      .then(function (url) { window.location.assign(url); })
      .catch(function (err) {
        buy.disabled = false;
        statusEl.textContent = (err && err.detail) || "Could not start checkout. Try again, or use the links above.";
      });
  });

  window.addEventListener("pageshow", function (e) {
    if (e.persisted) { buy.disabled = false; statusEl.textContent = ""; }
  });
})();
