// Success pages: the Mac Suite for its price less what this order paid (netlify/functions/suite-upgrade-offer.mjs).
// Nothing is shown unless the server says this order qualifies. The price on the button is only a label: checkout
// reads the order again and sets the price itself.
(() => {
  const slot = document.querySelector("[data-suite-upgrade]");
  const sessionId = new URLSearchParams(location.search).get("session_id") || "";
  if (!slot || !/^cs_(live|test)_[A-Za-z0-9]{10,200}$/.test(sessionId)) return;
  const MONEY = /^\$\d+\.\d{2}$/;

  const show = (o) => {
    const section = document.createElement("section");
    section.className = "buyer-offer";
    section.setAttribute("aria-labelledby", "suite-upgrade-heading");
    const h = document.createElement("h2");
    h.id = "suite-upgrade-heading";
    h.className = "tools-section-heading";
    h.textContent = `Get the whole Mac Suite for ${o.price}`;
    const p = document.createElement("p");
    const link = document.createElement("a");
    link.href = "/suite/";
    link.textContent = "Mac Suite";
    p.append("The ", link, ` is eleven apps for life, each with its own license key. It costs ${o.suite}, and the ${o.paid} ` +
      `you paid for ${o.app} comes off that price. This works once per order and does not combine with other codes.`);
    const buy = document.createElement("button");
    buy.type = "button";
    buy.className = "btn btn-primary";
    buy.textContent = `Upgrade to the Suite, ${o.price}`;
    const status = document.createElement("p");
    status.className = "heard-status";
    status.setAttribute("aria-live", "polite");
    buy.addEventListener("click", () => {
      buy.disabled = true;
      status.textContent = "Opening checkout…";
      if (typeof window.plTrack === "function") window.plTrack("upsell_click", "app-suite");
      fetch("/.netlify/functions/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product: "app-suite", upgrade_session: sessionId }),
      })
        .then((r) => r.json())
        .then((d) => {
          if (!d || !d.url) throw d;
          location.assign(d.url);
        })
        .catch((err) => {
          status.textContent = (err && err.detail) || "Could not start checkout. Try again in a minute.";
          buy.disabled = false;
        });
    });
    // Back from Stripe: the browser can restore this page as it was left, with the button still disabled.
    window.addEventListener("pageshow", (ev) => {
      if (!ev.persisted) return;
      buy.disabled = false;
      status.textContent = "";
    });
    section.append(h, p, buy, status);
    slot.append(section);
  };

  fetch(`/.netlify/functions/suite-upgrade-offer?session_id=${encodeURIComponent(sessionId)}`, { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .then((b) => {
      const o = b && b.offer;
      if (o && typeof o.app === "string" && MONEY.test(o.paid) && MONEY.test(o.suite) && MONEY.test(o.price)) show(o);
    })
    .catch(() => { /* the page works without it */ });
})();
