// site/analytics.js and site/tid-strip.js in a stubbed browser: the trial id is removed from the address bar and added to
// the checkout request only (never stored, never sent under GPC); the first beacon is a fetch that waits for the server's
// answer, later beacons wait for it; the consent prompt appears only when the server asks and has Allow and Decline as
// equal buttons; GPC and Do Not Track show nothing and send nothing.
//
// Run with: node --test netlify/tests/analytics-consent-client.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SRC = readFileSync(new URL("../../site/analytics.js", import.meta.url), "utf8");
const STRIP = readFileSync(new URL("../../site/tid-strip.js", import.meta.url), "utf8");
const TID = "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b";

function browser({ search = "", dnt = null, gpc = false, helloReply = { cs: "implied", prompt: false }, hasFooter = true, store = {}, referrer = "", consentReply = {} } = {}) {
  const calls = [], beacons = [], replaced = [], appended = [], listeners = {};
  const footer = { children: [], querySelector: () => null, appendChild(el) { this.children.push(el); } };
  const mkEl = (tag) => ({ tag, className: "", attrs: {}, children: [], listeners: {}, setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(t, f) { this.listeners[t] = f; }, appendChild(c) { this.children.push(c); }, querySelector() { return { focus() {} }; }, parentNode: null, set innerHTML(v) { this._html = v; }, get innerHTML() { return this._html; } });
  const body = { appendChild(el) { el.parentNode = body; appended.push(el); }, removeChild(el) { appended.splice(appended.indexOf(el), 1); el.parentNode = null; } };
  const location = { pathname: "/moderntex/buy/", search, hash: "", hostname: "purplelink.llc", host: "purplelink.llc" };
  const win = {
    location, history: { state: null, replaceState: (_s, _t, url) => { replaced.push(url); const i = url.indexOf("?"); location.search = i < 0 ? "" : url.slice(i); } },
    addEventListener: (t, f) => { (listeners[t] ||= []).push(f); }, setTimeout, clearTimeout, performance: { now: () => 100 },
  };
  win.window = win;
  const fetchCalls = [];
  const fetchFn = async (url, init = {}) => {
    fetchCalls.push({ url: String(url), init });
    if (String(url).includes("/functions/track")) return { ok: true, json: async () => helloReply };
    if (String(url).includes("/functions/checkout")) return { ok: true, json: async () => ({ url: "x" }) };
    if (String(url).includes("/functions/consent")) return { ok: true, json: async () => consentReply };
    return { ok: true, json: async () => ({}) };
  };
  win.fetch = fetchFn;
  const doc = {
    readyState: "complete", referrer, visibilityState: "visible", body, documentElement: {}, prerendering: false,
    addEventListener: (t, f) => { (listeners[t] ||= []).push(f); },
    querySelector: (s) => (s === ".footer-bottom" && hasFooter ? footer : null), querySelectorAll: () => [],
    createElement: mkEl,
  };
  const nav = { doNotTrack: dnt, globalPrivacyControl: gpc, sendBeacon: (u, b) => { beacons.push({ u, b }); return true; } };
  const ctx = vm.createContext({ window: win, document: doc, navigator: nav, location, history: win.history, fetch: fetchFn, URL, URLSearchParams, Blob, JSON, Date, Math, Object, setTimeout, clearTimeout, console, Intl, localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } }, IntersectionObserver: undefined });
  Object.assign(ctx, win, { window: win });
  return { ctx, win, fetchCalls, beacons, replaced, appended, footer, listeners, location, run: () => vm.runInContext(SRC, ctx), strip: () => vm.runInContext(STRIP, ctx) };
}
const tick = () => new Promise((r) => setTimeout(r, 10));
const trackBodies = (b) => b.fetchCalls.filter((c) => c.url.includes("/functions/track")).map((c) => JSON.parse(c.init.body));

test("tid-strip.js removes tid from the address bar, keeps other parameters, and hands the id on without enumerating it", () => {
  const b = browser({ search: `?utm_source=moderntex-app&tid=${TID}` });
  b.strip();
  assert.deepEqual(b.replaced, ["/moderntex/buy/?utm_source=moderntex-app"]);
  assert.equal(b.win.__plTid, TID);
  assert.equal(Object.keys(b.win).includes("__plTid"), false);
});

test("tid-strip.js hands on nothing for a malformed id, and still removes it", () => {
  const b = browser({ search: "?tid=not-a-uuid" });
  b.strip();
  assert.deepEqual(b.replaced, ["/moderntex/buy/"]);
  assert.equal(b.win.__plTid, undefined);
});

test("analytics.js adds the tid to a checkout request, once the strip script has run, and forgets it", async () => {
  const b = browser({ search: `?tid=${TID}` });
  b.strip(); b.run(); await tick();
  assert.equal(b.win.__plTid, undefined);
  await b.win.fetch("/.netlify/functions/checkout", { method: "POST", body: JSON.stringify({ product: "moderntex" }) });
  const sent = b.fetchCalls.find((c) => c.url.includes("/functions/checkout"));
  assert.equal(JSON.parse(sent.init.body).tid, TID);
});

test("analytics.js alone (no strip script) also strips the address bar and still sends the tid", async () => {
  const b = browser({ search: `?tid=${TID}` });
  b.run(); await tick();
  assert.deepEqual(b.replaced, ["/moderntex/buy/"]);
  await b.win.fetch("/.netlify/functions/checkout", { method: "POST", body: JSON.stringify({ product: "moderntex" }) });
  assert.equal(JSON.parse(b.fetchCalls.find((c) => c.url.includes("/functions/checkout")).init.body).tid, TID);
});

test("under Global Privacy Control the tid is stripped from the address bar but never sent", async () => {
  const b = browser({ search: `?tid=${TID}`, gpc: true });
  b.run(); await tick();
  assert.deepEqual(b.replaced, ["/moderntex/buy/"]);
  await b.win.fetch("/.netlify/functions/checkout", { method: "POST", body: JSON.stringify({ product: "moderntex" }) });
  assert.equal(JSON.parse(b.fetchCalls.find((c) => c.url.includes("/functions/checkout")).init.body).tid, undefined);
});

test("under Do Not Track nothing is sent and no prompt is shown, but the tid is still removed from the address bar", async () => {
  const b = browser({ search: `?tid=${TID}`, dnt: "1" });
  b.run(); await tick();
  assert.deepEqual(b.replaced, ["/moderntex/buy/"]);
  assert.equal(b.fetchCalls.length, 0);
  assert.equal(b.beacons.length, 0);
  assert.equal(b.appended.length, 0);
});

test("a malformed tid is never added to checkout", async () => {
  const b = browser({ search: "?tid=zzz" });
  b.run(); await tick();
  await b.win.fetch("/.netlify/functions/checkout", { method: "POST", body: JSON.stringify({ product: "moderntex" }) });
  assert.equal(JSON.parse(b.fetchCalls.find((c) => c.url.includes("/functions/checkout")).init.body).tid, undefined);
});

test("the first beacon is a fetch with the hello header and credentials; later ones wait for its answer", async () => {
  const b = browser();
  b.run();
  const first = b.fetchCalls.find((c) => c.url.includes("/functions/track"));
  assert.equal(first.init.headers["x-pl-hello"], "1");
  assert.equal(first.init.credentials, "same-origin");
  assert.equal(JSON.parse(first.init.body).t, "pageview");
  b.win.plTrack("tool_use", "/x");
  assert.equal(b.beacons.length, 0, "held until the first answer");
  await tick();
  assert.equal(b.beacons.length, 1, "released after it");
});

test("the consent prompt appears only when the server says so, with Allow and Decline as equal buttons", async () => {
  const quiet = browser({ helloReply: { cs: "implied", prompt: false } });
  quiet.run(); await tick();
  assert.equal(quiet.appended.length, 0);
  const ask = browser({ helloReply: { cs: "none", prompt: true } });
  ask.run(); await tick();
  assert.equal(ask.appended.length, 1);
  const html = ask.appended[0].innerHTML;
  assert.match(html, /data-consent="allow"/);
  assert.match(html, /data-consent="decline"/);
  assert.equal((html.match(/class="btn btn-secondary"/g) || []).length, 2, "both buttons share one style");
  assert.match(html, /href="\/privacy\/#cookies"/);
  assert.equal(ask.appended[0].attrs.role, "region");
});

test("choosing posts to the consent function and closes the prompt", async () => {
  const ask = browser({ helloReply: { cs: "none", prompt: true } });
  ask.run(); await tick();
  const bar = ask.appended[0];
  bar.listeners.click({ target: { closest: () => ({ getAttribute: () => "decline" }) } });
  await tick();
  const c = ask.fetchCalls.find((x) => x.url.includes("/functions/consent"));
  assert.deepEqual(JSON.parse(c.init.body), { choice: "decline" });
  assert.equal(ask.appended.length, 0);
});

test("the footer gets a Cookie choices button, except under GPC", () => {
  const a = browser(); a.run();
  assert.equal(a.footer.children.length, 1);
  assert.equal(a.footer.children[0].textContent, "Cookie choices");
  const g = browser({ gpc: true }); g.run();
  assert.equal(g.footer.children.length, 0);
});

// ---- the arrival label ("how you arrived") and the Reddit click id: where they may be kept ----
const AD = "?utm_source=reddit&utm_medium=paid&utm_content=ad-7&rdt_cid=TEST_CLICK_ID.not-real";
const day = new Date().toISOString().slice(0, 10);
const kept = () => ({ pl_attr: JSON.stringify({ first: { s: "newsletter", d: day }, last: null }), pl_rdt: JSON.stringify({ c: "OLD_TEST_ID", d: day }) });
const checkoutBody = async (b) => {
  await b.win.fetch("/.netlify/functions/checkout", { method: "POST", body: JSON.stringify({ product: "moderntex" }) });
  return JSON.parse(b.fetchCalls.filter((c) => c.url.includes("/functions/checkout")).at(-1).init.body);
};
const press = async (b, choice) => {
  b.appended[0].listeners.click({ target: { closest: () => ({ getAttribute: () => choice, setAttribute() {} }) }, preventDefault() {} });
  await tick();
};

test("label, elsewhere: nothing is written before the server's answer, then it is kept", async () => {
  const store = {};
  const b = browser({ search: AD, store });
  b.run();
  assert.deepEqual(store, {});
  await tick();
  assert.equal(JSON.parse(store.pl_attr).first.s, "reddit");
  assert.equal(JSON.parse(store.pl_rdt).c, "TEST_CLICK_ID.not-real");
  assert.equal(trackBodies(b)[0].ft, "paid:reddit");
});

test("label, Global Privacy Control: an earlier copy is removed, and no event, checkout or helper carries one", async () => {
  const store = kept();
  const b = browser({ search: AD, store, gpc: true, helloReply: { cs: "gpc", prompt: false } });
  b.run();
  assert.deepEqual(store, {});
  await tick();
  assert.deepEqual(store, {});
  for (const e of trackBodies(b)) assert.ok(!("ft" in e) && !("fc" in e), JSON.stringify(e));
  const c = await checkoutBody(b);
  assert.ok(!c.attr && !c.rdt);
  assert.equal(b.win.plFirstTouch(), "unknown");
});

test("label, consent area: held in memory for the page, an earlier copy removed, and still sent with a checkout", async () => {
  const store = kept();
  const b = browser({ search: AD, store, helloReply: { cs: "none", prompt: true } });
  b.run(); await tick();
  assert.deepEqual(store, {});
  assert.equal((await checkoutBody(b)).attr.first.s, "reddit");
});

test("label, consent area: Allow keeps it", async () => {
  const store = {};
  const b = browser({ search: AD, store, helloReply: { cs: "none", prompt: true }, consentReply: { cs: "granted" } });
  b.run(); await tick();
  await press(b, "allow");
  assert.equal(JSON.parse(store.pl_attr).first.s, "reddit");
});

test("label: Decline keeps nothing and clears the one in memory, whatever the server answers", async () => {
  const store = {};
  const b = browser({ search: AD, store, helloReply: { cs: "none", prompt: true }, consentReply: { cs: "granted" } });
  b.run(); await tick();
  await press(b, "decline");
  assert.deepEqual(store, {});
  assert.ok(!(await checkoutBody(b)).attr);
});

test("label: a visitor who declined earlier has any copy removed", async () => {
  const store = kept();
  const b = browser({ store, helloReply: { cs: "declined", prompt: false } });
  b.run(); await tick();
  assert.deepEqual(store, {});
});

test("label: no usable answer means nothing is written", async () => {
  for (const helloReply of [null, {}, { cs: "na" }]) {
    const store = {};
    const b = browser({ search: AD, store, helloReply });
    b.run(); await tick();
    assert.deepEqual(store, {}, JSON.stringify(helloReply));
  }
});

test("label: a second page with nothing kept is unknown, not direct, and claims no landing page", async () => {
  const b = browser({ referrer: "https://purplelink.llc/guides/x/", helloReply: { cs: "none", prompt: true } });
  b.run(); await tick();
  assert.ok(!("ft" in trackBodies(b)[0]));
  assert.equal(b.win.plFirstTouch(), "unknown");
  assert.ok(!(await checkoutBody(b)).attr);
});

test("label: an unknown first arrival is only a placeholder, and the next real arrival replaces it", async () => {
  const store = {};
  const second = browser({ store, referrer: "https://purplelink.llc/guides/x/", helloReply: { cs: "none", prompt: true }, consentReply: { cs: "granted" } });
  second.run(); await tick();
  await press(second, "allow");
  const f = JSON.parse(store.pl_attr).first;
  assert.equal(f.x, 1);
  assert.equal(f.u, 1);
  const later = browser({ search: "?utm_source=newsletter", store, helloReply: { cs: "granted", prompt: false } });
  later.run(); await tick();
  assert.equal(JSON.parse(store.pl_attr).first.s, "newsletter");
  assert.equal(later.win.plFirstTouch(), "newsletter");
});
