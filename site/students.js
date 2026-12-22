// Student discount form on /students/. Posts to netlify/functions/student-discount.mjs, which checks the address is a
// university one and emails a link; the code itself is shown only after the link's button is pressed. Nothing is
// stored in the browser.
(function () {
  // The spam check lives in newsletter.js, which is on every page with this form.
  function human(form, action) { return window.plHuman ? window.plHuman(form, action) : Promise.resolve(""); }
  var box = document.querySelector("[data-student-signup]");
  if (!box) return;
  var form = box.querySelector("form");
  var status = box.querySelector("[data-student-status]");
  var input = form && form.querySelector("input[type=email]");
  var check = form && form.querySelector("input[name=student]");
  var trap = form && form.querySelector("input[name=website]");
  var btn = form && form.querySelector("button[type=submit]");
  if (!form || !status || !input || !check || !btn) return;

  var MESSAGES = {
    not_academic: "That address does not end in .edu, .edu plus a country or .ac plus a country. If it is a university address, email ben@purplelink.llc from it.",
    not_student: "Tick the box to confirm you are a student.",
    invalid_email: "That address does not look complete.",
    rate_limited: "Too many tries today. Try again tomorrow, or email ben@purplelink.llc.",
    unavailable: "The student discount is paused right now. Email ben@purplelink.llc and I will help.",
  };

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var email = input.value.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { status.textContent = MESSAGES.invalid_email; input.focus(); return; }
    if (!check.checked) { status.textContent = MESSAGES.not_student; check.focus(); return; }
    btn.disabled = true;
    status.textContent = "Sending…";
    human(form, "student").then(function (token) {
      return fetch("/.netlify/functions/student-discount", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email, student: true, website: trap ? trap.value : "", human: token }),
      });
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (data) { return { ok: r.ok, data: data }; });
      })
      .then(function (res) {
        if (res.ok) {
          status.textContent = "Sent. Open the email we just sent to " + email + " and press the button to see your code.";
          input.disabled = true;
          check.disabled = true;
          return;
        }
        btn.disabled = false;
        status.textContent = MESSAGES[res.data && res.data.error] || "That did not go through. Try again in a minute, or email ben@purplelink.llc.";
      })
      .catch(function () {
        btn.disabled = false;
        status.textContent = "That did not go through. Try again in a minute, or email ben@purplelink.llc.";
      });
  });
})();
