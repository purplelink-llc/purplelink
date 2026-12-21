// /moderntex/ with ?from=trial (the app's Buy link): a quiet second option under the main Buy button, ModernTex and
// ModernPaper as a pair. Checkout is the same bundle-2 request the products page and the success-page offer send
// (netlify/lib/bundles.mjs prices it). PERCENT below only fills in the label, and
// netlify/tests/trial-pair.test.mjs keeps it equal to the server's. The page shows a percentage, never a price.
(function () {
  var APPS = ["moderntex", "modernpaper"];
  var PERCENT = 20;
  var q = new URLSearchParams(window.location.search);
  if (q.get("from") !== "trial") return;
  var box = document.getElementById("trial-pair");
  var buy = document.getElementById("trial-pair-buy");
  var statusEl = document.getElementById("checkout-status");
  if (!box || !buy) return;

  buy.textContent = "Or get ModernTex with ModernPaper as a pair, " + PERCENT + "% off.";
  box.hidden = false;

  buy.addEventListener("click", function () {
    if (buy.disabled) return;
    buy.disabled = true;
    if (statusEl) statusEl.textContent = "Opening checkout…";
    // src names the button (analytics.js counts the click as bundle-2+trial-pair); the from=trial first touch is
    // added to the request by analytics.js, the same as for the main Buy button.
    var payload = { product: "bundle-2", apps: APPS.slice(), ref: q.get("ref") || "", src: "trial-pair" };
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
        if (statusEl) statusEl.textContent = (err && err.detail) || "Could not start checkout. Try again, or use the Buy button above.";
      });
  });

  window.addEventListener("pageshow", function (e) {
    if (e.persisted) { buy.disabled = false; if (statusEl) statusEl.textContent = ""; }
  });
})();
