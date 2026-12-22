// Thank-you pages: one optional question, "How did you first hear about us?". It was on Stripe's payment page until
// 2026-12-21; asking after the order keeps the payment page short. The answer goes to netlify/functions/heard.mjs with
// the order's session id. Same codes as netlify/lib/heard.mjs: never rename or reuse one.
(() => {
  const OPTIONS = [
    ["Search engine", "search"],
    ["AI assistant (ChatGPT and others)", "ai"],
    ["Reddit", "reddit"],
    ["LinkedIn", "linkedin"],
    ["YouTube", "youtube"],
    ["MacUpdate", "macupdate"],
    ["A directory or app list", "directory"],
    ["An email from Purplelink", "email"],
    ["A friend or colleague", "friend"],
    ["A university or library page", "library"],
    ["Other", "other"],
  ];
  const sessionId = new URLSearchParams(location.search).get("session_id") || "";
  const main = document.querySelector("main");
  if (!main || !/^cs_(live|test)_[A-Za-z0-9]{10,200}$/.test(sessionId)) return;
  const KEY = "pl_heard_" + sessionId.slice(-12);
  try { if (localStorage.getItem(KEY)) return; } catch (e) { /* storage blocked: the question shows again next time */ }

  const show = () => {
    const form = document.createElement("form");
    form.className = "buyer-offer heard-form";
    const label = document.createElement("label");
    label.htmlFor = "heard-select";
    label.textContent = "How did you first hear about us? (optional)";
    const row = document.createElement("div");
    row.className = "heard-row";
    const select = document.createElement("select");
    select.id = "heard-select";
    select.required = true;
    select.append(new Option("Choose one", ""));
    for (const [text, value] of OPTIONS) select.append(new Option(text, value));
    const send = document.createElement("button");
    send.type = "submit";
    send.className = "btn btn-ghost";
    send.textContent = "Send";
    const status = document.createElement("p");
    status.className = "heard-status";
    status.setAttribute("role", "status");
    row.append(select, send);
    form.append(label, row, status);
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if (!select.value) return;
      send.disabled = true;
      fetch("/.netlify/functions/heard", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, answer: select.value }),
      }).then((r) => {
        if (!r.ok) throw new Error(String(r.status));
        try { localStorage.setItem(KEY, "1"); } catch (e) { /* ignore */ }
        label.remove();
        row.remove();
        status.textContent = "Thank you. That helps me see what brings people here.";
      }).catch(() => {
        send.disabled = false;
        status.textContent = "That did not save. You can try again, or leave it. Your order is not affected.";
      });
    });
    main.append(form);
  };
  // An order with an added app moves to the Suite page (buyer-offers.js), so wait for that before asking.
  setTimeout(show, 1500);
})();
