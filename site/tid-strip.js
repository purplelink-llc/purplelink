// Runs first, in the <head> of the buy page, before any other script. The Mac app opens /moderntex/buy/?tid=<id>, where
// the id is the random number the app made when the trial started. This removes it from the address bar at once (so it
// is not in the history, a bookmark, a shared link or a referrer) and keeps it in memory for analytics.js, which adds it to
// the checkout request and then forgets it. Nothing is stored. Other query parameters are left alone.
(function () {
  try {
    var q = new URLSearchParams(location.search);
    if (!q.has("tid")) return;
    var t = q.get("tid") || "";
    q.delete("tid");
    var qs = q.toString();
    if (history.replaceState) history.replaceState(history.state, "", location.pathname + (qs ? "?" + qs : "") + location.hash);
    if (/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(t)) {
      Object.defineProperty(window, "__plTid", { value: t, configurable: true, writable: true, enumerable: false });
    }
  } catch (e) { /* the page works without it */ }
})();
