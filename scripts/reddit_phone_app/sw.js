// Keeps the last copy of the app on the phone, so saved replies open without the Mac. Newest first, saved after 4 s.
const SHELL = 'shell-1';
self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(['/', '/app.css', '/app.js', '/icon.png'])));
});
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url), page = e.request.mode === 'navigate';
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (!page && !['/app.css', '/app.js', '/icon.png'].includes(url.pathname)) return;
  const key = page ? '/' : url.pathname;
  const net = fetch(e.request).then(async r => {
    if (r.ok) await (await caches.open(SHELL)).put(key, r.clone());
    return r;
  });
  net.catch(() => {});
  const saved = () => caches.match(key);
  e.respondWith(Promise.race([net, new Promise((_, no) => setTimeout(no, 4000))])
    .catch(async () => await saved() || net));
});
// Newer iPhones show the push themselves; older ones hand it to this worker.
self.addEventListener('push', e => {
  const d = e.data.json(), n = d.notification;
  e.waitUntil(Promise.all([self.registration.showNotification(n.title, {body: n.body, data: n.navigate}),
    self.navigator.setAppBadge?.(d.app_badge)]));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = e.notification.data;
  e.waitUntil(self.clients.matchAll({type: 'window'}).then(async ([c]) => {
    if (c) try { await c.navigate(url); return await c.focus(); } catch {}
    return self.clients.openWindow(url);
  }));
});
