// Newsletter signup (the footer form written by scripts/apply_layout.py, and any other form marked
// data-news-signup). It posts to netlify/functions/newsletter-signup.mjs, which emails a confirmation link: nobody
// is on the list until they press the button behind that link (double opt-in). Nothing is stored in the browser.
(function () {
  var forms = Array.prototype.slice.call(document.querySelectorAll("[data-news-signup]"));
  forms.forEach(function (form) {
    var status = form.querySelector("[data-news-status]");
    var btn = form.querySelector("button[type=submit]");
    var input = form.querySelector("input[type=email]");
    var trap = form.querySelector("input[name=website]");
    if (!status || !btn || !input) return;

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var email = input.value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        status.textContent = "That address does not look complete.";
        input.focus();
        return;
      }
      btn.disabled = true;
      status.textContent = "Sending…";
      fetch("/.netlify/functions/newsletter-signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email, page: location.pathname, website: trap ? trap.value : "" }),
      })
        .then(function (r) {
          if (r.status === 429) throw new Error("rate");
          if (!r.ok) throw new Error("http");
          return r.json();
        })
        .then(function (data) {
          status.textContent = data && data.already
            ? "That address is already on the list."
            : "Almost done. Press the button in the email we just sent to " + email + ".";
          input.disabled = true;
        })
        .catch(function (err) {
          btn.disabled = false;
          status.textContent = err && err.message === "rate"
            ? "Too many tries today. Try again tomorrow, or email ben@purplelink.llc."
            : "That did not go through. Try again in a minute, or email ben@purplelink.llc.";
        });
    });
  });
})();
