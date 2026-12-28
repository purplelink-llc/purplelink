// Shared landing-page checkout button for adjacent paid tools.
// Each landing page sets data-product="..." on the checkout button.
//
// Self-contained on purpose. This used to call the global escapeHtml() from
// tools/tools.js, which the adjacent-tool pages happen to load and /moderntex/
// and /kits/ do not. On those pages the first click threw a ReferenceError
// after the button had already been disabled, so the buy button died on click
// and never came back.
(function () {
  function escapeHtml(s) {
    var d = document.createElement("div");
    d.textContent = s;
    return d.innerHTML;
  }

  var statusEl = document.getElementById("checkout-status");
  var referralCode = new URLSearchParams(window.location.search).get("ref") || "";

  function setStatus(msg, isError) {
    if (!statusEl) return;
    if (isError) statusEl.innerHTML = '<span class="bib-err">' + escapeHtml(msg) + "</span>";
    else statusEl.innerHTML = '<span class="tool-spinner" aria-hidden="true"></span>' + escapeHtml(msg);
  }

  // #checkout-btn is the page's main buy button. A page can offer a second
  // product with any other button marked data-checkout (the Response Review
  // page sells drafting this way); each button sends its own data-product.
  function bind(btn) {
    var product = btn.dataset.product || "paper-review-standard";
    btn.addEventListener("click", function () {
      btn.disabled = true;
      // Anything that throws before the request is sent must not leave the buyer
      // staring at a permanently dead button.
      try {
        setStatus("Opening checkout…", false);
      } catch (e) {
        /* status is cosmetic; never block the sale on it */
      }
      fetch("/.netlify/functions/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product: product, ref: referralCode }),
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
          btn.disabled = false;
        });
    });
    // Back from Stripe: the browser can restore this page as it was left, with the button still disabled.
    window.addEventListener("pageshow", function (ev) {
      if (!ev.persisted) return;
      btn.disabled = false;
      if (statusEl) statusEl.innerHTML = "";
    });
  }

  var main = document.getElementById("checkout-btn");
  if (main) bind(main);
  Array.prototype.forEach.call(document.querySelectorAll("button[data-checkout]"), function (b) {
    if (b !== main) bind(b);
  });
})();
