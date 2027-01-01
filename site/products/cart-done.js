// Loaded by the success pages: a paid order takes what it bought out of the store's cart (site/products/shop.js) and leaves
// anything added since. Stripe sends a buyer here with a session_id only after payment.
(function () {
  if (!new URLSearchParams(location.search).get("session_id")) return;
  try {
    var out = JSON.parse(localStorage.getItem("pl_cart_out") || "null");
    if (!out || !Array.isArray(out.apps)) return;
    localStorage.removeItem("pl_cart_out");
    if (!(Date.now() - out.at < 24 * 3600 * 1000)) return;
    var cart = JSON.parse(localStorage.getItem("pl_cart") || "null");
    if (!cart || !Array.isArray(cart.apps)) return;
    cart.apps = cart.apps.filter(function (a) { return out.apps.indexOf(a) === -1; });
    if (cart.apps.length) localStorage.setItem("pl_cart", JSON.stringify(cart));
    else localStorage.removeItem("pl_cart");
  } catch (e) { /* storage is off: there is no cart to clear */ }
})();
