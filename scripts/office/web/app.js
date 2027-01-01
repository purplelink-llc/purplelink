// The Office as an app on Ben's iPhone: the worker behind it, alerts on or off, and the number on its icon.
// mode(): pure, tested with node. Everything else needs a browser.
(function (root) {
  "use strict";
  // none: nothing to offer here. install: Safari on an iPhone, the page is not on the home screen yet. ask, on, blocked.
  function mode(x) {
    if (!x.ready) return "none";
    if (!x.standalone) return x.ios ? "install" : "none";
    if (!x.push) return "none";
    return x.permission === "granted" ? "on" : x.permission === "denied" ? "blocked" : "ask";
  }
  const FAILED = "The iPhone did not set up alerts. Close the app, open it again and try once more.";
  const bytes = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  root.OfficeAppRules = { mode };
  if (typeof document === "undefined") return;

  const standalone = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
  const ios = /iPhone|iPad/.test(navigator.userAgent) || (/Mac/.test(navigator.platform) && navigator.maxTouchPoints > 1);
  const st = { mode: "none", info: null, api: null, changed: () => {}, note: "", synced: 0, badge: null };
  const box = document.createElement("section");
  box.className = "app-card";
  box.hidden = true;
  box.setAttribute("aria-label", "Alerts on this iPhone");

  const el = (tag, cls, ...kids) => { const n = document.createElement(tag); if (cls) n.className = cls; n.append(...kids); return n; };
  function button(label, cls, run) {
    const b = el("button", `btn ${cls}`, label);
    b.type = "button";
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { await run(); } catch (e) { st.note = e.message || "That did not work"; }
      draw();
    });
    return b;
  }
  function draw() {
    const note = st.note ? el("p", "small app-note", st.note) : "";
    if (note) note.setAttribute("role", "status");
    const body = {
      install: () => [el("h3", "", "Make this an app"), el("p", "muted", "Alerts come to the home screen app only."),
        el("ol", "app-steps", el("li", "", "In Safari, tap the three dots, then Share"), el("li", "", "Tap View More, then Add to Home Screen"), el("li", "", "Open Office from its icon"))],
      ask: () => [el("h3", "", "Hear when you are needed"), el("p", "muted", "Questions come in four rounds a day. Customer problems ring at once."),
        button("Turn on alerts", "btn-primary btn-wide", turnOn)],
      on: () => [el("h3", "", "Alerts are on"), button("Send a test alert", "", test)],
      blocked: () => [el("h3", "", "Alerts are blocked"), el("p", "muted", "Turn them on in Settings, Notifications, Office. Then open this app again.")],
      none: () => [],
    }[st.mode]();
    box.hidden = !body.length;
    box.dataset.mode = st.mode;
    box.replaceChildren(...body, note);
  }
  async function subscribe() {
    const reg = await navigator.serviceWorker.ready, key = bytes(st.info.key);
    let sub = await reg.pushManager.getSubscription();
    const had = sub && sub.options && sub.options.applicationServerKey;
    if (had && String(new Uint8Array(had)) !== String(key)) { await sub.unsubscribe(); sub = null; }    // the office has a new key
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    const j = sub.toJSON();
    await st.api("POST", "/api/push", { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth });
    st.synced = Date.now();
    return sub;
  }
  async function turnOn() {
    st.note = "";
    const ok = await Notification.requestPermission();      // first, while the tap still counts
    if (ok !== "granted") { look(); return; }
    try { await subscribe(); } catch (e) { throw new Error(FAILED); }     // the iPhone's own words ("denied") would mislead
    look();
    await test();
  }
  async function test() {
    const ring = (sub) => st.api("POST", "/api/push/test", { endpoint: sub.endpoint });
    const sub = await subscribe();
    try { await ring(sub); } catch (e) { await sub.unsubscribe(); await ring(await subscribe()); }     // Apple dropped the old address
    st.note = "Sent";
  }
  function look() {
    const was = st.mode;
    st.mode = mode({ ready: !!(st.info && st.info.ready), standalone, ios, push: "PushManager" in window && "Notification" in window,
      permission: "Notification" in window ? Notification.permission : "denied" });
    draw();
    if (st.mode !== was) st.changed();
  }
  // Each visit tells the office this phone is still there, and hands over a new address if the iPhone changed it.
  async function sync() {
    look();
    if (st.mode !== "on") return;
    try { await subscribe(); st.note = ""; } catch (e) {      // allowed, but no address: never say alerts are on
      st.mode = "ask"; st.note = FAILED; st.changed();
    }
    draw();
  }
  async function start(o) {
    Object.assign(st, o);
    if (!("serviceWorker" in navigator) || !(ios || standalone)) return;
    try {
      await navigator.serviceWorker.register("/sw.js");
      st.info = await st.api("GET", "/api/push");
    } catch (e) { return; }
    await sync();
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !st.info) return;
    if (Date.now() - st.synced > 6 * 3600 * 1000 || st.mode === "blocked") sync();
  });
  function badge(n) {
    if (n === st.badge || !navigator.setAppBadge) return;
    st.badge = n;
    (n ? navigator.setAppBadge(n) : navigator.clearAppBadge()).catch(() => {});
  }
  root.OfficeApp = { start, badge, box, standalone, mode: () => st.mode, seen: () => { st.badge = null; } };
})(typeof window !== "undefined" ? window : globalThis);
