// The server's answer to the first beacon, for tests that run site/analytics.js in a stubbed page. The arrival label is
// written to local storage only once that answer allows it, so a page without an answer stores nothing. The promise is
// replaced by one that settles at once, which keeps those tests synchronous.
const now = (v) => (v && typeof v.then === "function" ? v : { then: (f) => now(f ? f(v) : v) });
export const hello = (cs = "implied") => ({
  fetch: () => now({ ok: true, json: () => now({ cs, prompt: false }) }),
  setTimeout: () => 0, clearTimeout() {},
});
