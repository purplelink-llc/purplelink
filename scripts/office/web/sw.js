// The Office app's worker on Ben's iPhone. Two jobs: show an alert (iPhones before 18.4; newer ones show it themselves),
// and show a page that says "turn on Tailscale" when the office cannot be reached. The office page itself is never
// stored: it carries the key to the office.
const KEEP = "office-offline-1";
const FILES = ["/offline.html", "/static/office.css", "/static/app.css", "/static/offline.js", "/static/art/corgi-sleep.webp",
  "/fonts/fraunces-latin.woff2", "/fonts/plus-jakarta-sans-latin.woff2"];
const WAIT_MS = 8000;

self.addEventListener("install", (e) => e.waitUntil(caches.open(KEEP).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys()
  .then((all) => Promise.all(all.filter((k) => k !== KEEP).map((k) => caches.delete(k)))).then(() => self.clients.claim())));

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (e.request.mode === "navigate") {
    const late = new Promise((_, no) => setTimeout(() => no(new Error("late")), WAIT_MS));
    e.respondWith(Promise.race([fetch(e.request), late]).then((r) => { if (r.status >= 500) throw new Error("down"); return r; })
      .catch(async () => (await caches.match("/offline.html")) || Response.error()));
  } else if (FILES.includes(url.pathname)) {
    e.respondWith(fetch(e.request).catch(async () => (await caches.match(url.pathname)) || Response.error()));
  }
});

self.addEventListener("push", (e) => {
  const d = e.data.json(), n = d.notification, badge = self.navigator.setAppBadge;
  e.waitUntil(Promise.all([self.registration.showNotification(n.title, { body: n.body, data: n.navigate }),
    badge ? self.navigator.setAppBadge(d.app_badge).catch(() => {}) : null]));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = e.notification.data;
  e.waitUntil(self.clients.matchAll({ type: "window" }).then(async ([c]) => {
    if (c) try { await c.navigate(url); return await c.focus(); } catch (err) { /* gone: open a new one */ }
    return self.clients.openWindow(url);
  }));
});
