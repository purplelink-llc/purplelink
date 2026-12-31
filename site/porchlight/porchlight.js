// /porchlight/ and /porchlight/buy/.
(function () {
  // Say that nothing was charged after a closed payment page.
  var status = document.getElementById("checkout-status");
  if (status && new URLSearchParams(window.location.search).get("checkout") === "canceled") {
    status.textContent = "The payment page was closed. Nothing was charged.";
  }
})();
