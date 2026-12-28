// The page's link to the daemon, kept apart so it can be tested with node (test_office.py). The daemon makes a new
// token at every start and it restarts itself after each merge, so an open page must be able to pick up the new one:
// call(): a request with the token; a 401 was refused before anything ran, so it is safe to renew and send once more.
// Nothing else is ever sent twice. stream(): the live feed; when the browser gives up on it (a 401 or a dead server
// closes an EventSource for good) the token is renewed and the feed opened again, every few seconds until it works.
(function (root) {
  "use strict";
  const RETRY_MS = 3000;
  function tokenIn(html) {
    const m = /<meta name="office-token" content="([^"]+)"/.exec(html || "");
    return m ? m[1] : null;
  }
  function make(o) {
    const later = o.later || ((f, ms) => setTimeout(f, ms));
    let token = o.token, renewing = null;
    async function read() {
      try {
        const r = await o.fetch("/", { cache: "no-store" });
        const t = r.ok ? tokenIn(await r.text()) : null;
        if (t) token = t;
        return !!t;
      } catch (e) { return false; }           // still down: the caller tries again or reports it
    }
    const renew = () => renewing || (renewing = read().finally(() => { renewing = null; }));
    async function call(path, opts) {
      const send = () => o.fetch(path, { ...opts, headers: { ...(opts || {}).headers, "X-Office-Token": token } });
      const used = token, r = await send();
      if (r.status !== 401) return r;
      if (token === used && !(await renew())) return r;
      return token === used ? r : send();
    }
    const url = (path) => `${path}?token=${encodeURIComponent(token)}`;
    function stream(path, on) {
      const es = o.source(url(path));
      es.onopen = () => on.up();
      es.onmessage = on.message;
      es.onerror = () => {
        on.down();
        if (es.readyState !== 2) return;       // the browser is still retrying by itself
        const again = async () => { if (await renew()) stream(path, on); else later(again, RETRY_MS); };
        later(again, RETRY_MS);
      };
    }
    return { call, url, stream, renew };
  }
  root.Live = { make, tokenIn, RETRY_MS };
  if (typeof document !== "undefined") {
    root.OfficeLive = make({ token: document.querySelector('meta[name="office-token"]').content,
      fetch: (p, i) => fetch(p, i), source: (u) => new EventSource(u) });
  }
})(typeof window !== "undefined" ? window : globalThis);
