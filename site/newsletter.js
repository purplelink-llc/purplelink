// Spam check for every public form on the site (Cloudflare Turnstile). It is here because this file is on every page
// that has one. window.plHuman(form, action) resolves to a token for the function to verify, or to "" when the check is
// off, blocked or failed; the server decides what that means (netlify/lib/turnstile.mjs). Nothing is loaded from
// Cloudflare until someone presses Send. Most people see nothing; a box appears under the form only when Cloudflare
// wants a click. SITE_KEY is public, and must match the one in netlify/lib/turnstile.mjs. Empty means off.
(function () {
  var SITE_KEY = "";
  var SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
  var WAIT_MS = 15000;
  var loading = null;

  function load() {
    if (window.turnstile) return Promise.resolve();
    if (!loading) {
      loading = new Promise(function (resolve, reject) {
        var s = document.createElement("script");
        s.src = SRC;
        s.async = true;
        s.onload = resolve;
        s.onerror = function () { loading = null; s.remove(); reject(new Error("blocked")); };
        document.head.appendChild(s);
      });
    }
    return loading;
  }

  window.plHuman = function (form, action) {
    if (!SITE_KEY) return Promise.resolve("");
    return new Promise(function (resolve) {
      var box = document.createElement("div");
      var note = document.createElement("p");
      var slot = document.createElement("div");
      box.setAttribute("role", "group");
      box.setAttribute("aria-label", "Spam check");
      note.setAttribute("role", "status");
      box.append(note, slot);
      var id = null;
      var over = false;
      // A fresh widget for each send, removed afterwards: a token works once and lasts five minutes.
      function finish(token) {
        if (over) return;
        over = true;
        clearTimeout(timer);
        setTimeout(function () {
          try { if (id !== null) window.turnstile.remove(id); } catch (_) { /* already gone */ }
          box.remove();
        }, 0);
        resolve(token || "");
      }
      function fail() { finish(""); return true; }
      var timer = setTimeout(fail, WAIT_MS);
      load().then(function () {
        if (over) return;
        form.insertAdjacentElement("afterend", box);
        id = window.turnstile.render(slot, {
          sitekey: SITE_KEY,
          action: action,
          appearance: "interaction-only",
          theme: document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark",
          size: form.clientWidth && form.clientWidth < 300 ? "compact" : "flexible",
          retry: "never",
          "response-field": false,
          callback: finish,
          "error-callback": fail,
          "timeout-callback": fail,
          "unsupported-callback": fail,
          // Someone is being asked to click: stop the clock, say so, and bring the box into view once it has a height.
          "before-interactive-callback": function () {
            clearTimeout(timer);
            note.textContent = "One quick check before this sends:";
            setTimeout(function () { box.scrollIntoView({ block: "center" }); }, 300);
          },
        });
      }).catch(fail);
    });
  };
})();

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
      window.plHuman(form, "newsletter").then(function (token) {
        return fetch("/.netlify/functions/newsletter-signup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: email, page: location.pathname, website: trap ? trap.value : "", human: token }),
        });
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
