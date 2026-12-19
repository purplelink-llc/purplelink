// The ModernTex trial pair option (site/moderntex/trial-pair.js): shown only for ?from=trial, under the Buy button, and
// it sends the server's own bundle-2 request for ModernTex + ModernPaper, tagged so analytics can tell it apart.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/trial-pair.test.mjs

import { readFileSync } from "node:fs";
import vm from "node:vm";
import { test, mock } from "node:test";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ get: async () => null, set: async () => {}, list: async () => ({ blobs: [] }) }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => undefined } };

const lib = await import("../lib/bundles.mjs");
const root = new URL("../../site/", import.meta.url);
const js = readFileSync(new URL("moderntex/trial-pair.js", root), "utf8");
const page = readFileSync(new URL("moderntex/index.html", root), "utf8");

function run(search) {
  const listeners = {};
  const box = { hidden: true };
  const buy = { textContent: "", disabled: false, addEventListener: (t, f) => { listeners[t] = f; } };
  const status = { textContent: "" };
  const calls = [];
  const ctx = {
    URLSearchParams,
    document: { getElementById: (id) => ({ "trial-pair": box, "trial-pair-buy": buy, "checkout-status": status })[id] || null },
    window: { location: { search, assign: (u) => { ctx.went = u; } }, addEventListener() {} },
    fetch: (url, init) => { calls.push({ url, body: JSON.parse(init.body) }); return Promise.resolve({ ok: true, json: async () => ({ url: "https://checkout.example/x" }) }); },
  };
  vm.runInNewContext(js, ctx);
  return { box, buy, status, calls, ctx, listeners };
}

test("the pair option is hidden unless the visit came from the trial app", () => {
  for (const s of ["", "?from=other", "?utm_source=moderntex-app"]) {
    const r = run(s);
    assert.equal(r.box.hidden, true, s);
    assert.equal(r.listeners.click, undefined, s);
  }
  const r = run("?from=trial&d=3");
  assert.equal(r.box.hidden, false);
  assert.equal(r.buy.textContent, "Or get ModernTex with ModernPaper as a pair, ModernTex at half price.");
});

test("the label is true under the server's price floor, and no price is typed on the page", () => {
  // ModernPaper is the priciest, so ModernTex is the half-price app.
  assert.ok(lib.PART_CENTS.modernpaper > lib.PART_CENTS.moderntex);
  assert.equal(lib.bundleCents(["moderntex", "modernpaper"]), lib.PART_CENTS.modernpaper + Math.ceil(lib.PART_CENTS.moderntex / 2));
  assert.deepEqual(JSON.parse(js.match(/var APPS = (\[[^\]]*\]);/)[1]), ["moderntex", "modernpaper"]);
  assert.ok(lib.bundleCents(["moderntex", "modernpaper"]) > 0);
  assert.doesNotMatch(js.match(/buy\.textContent = [^;]*;/)[0], /\$\d/);
});

test("clicking sends bundle-2 for ModernTex + ModernPaper, tagged trial-pair, with the ref", async () => {
  const r = run("?from=trial&d=3&ref=abc123");
  r.listeners.click();
  assert.equal(r.buy.disabled, true);
  assert.equal(r.calls.length, 1);
  assert.equal(r.calls[0].url, "/.netlify/functions/checkout");
  assert.deepEqual(r.calls[0].body, { product: "bundle-2", apps: ["moderntex", "modernpaper"], ref: "abc123", src: "trial-pair" });
  assert.match(r.calls[0].body.src, /^[a-z0-9_-]{1,20}$/); // the shape analytics.js accepts for "+src"
  assert.deepEqual(lib.parseBundleParts(r.calls[0].body.apps, 2), ["moderntex", "modernpaper"]);
  await new Promise((res) => setTimeout(res, 10));
  assert.equal(r.ctx.went, "https://checkout.example/x");
});

test("a failed checkout frees the button and says so", async () => {
  const r = run("?from=trial");
  r.ctx.fetch = () => Promise.resolve({ ok: false, json: async () => ({ detail: "Nope." }) });
  r.listeners.click();
  await new Promise((res) => setTimeout(res, 10));
  assert.equal(r.buy.disabled, false);
  assert.equal(r.status.textContent, "Nope.");
});

test("the page: the pair sits after the buy buttons, hidden by default, tracked, no inline style, main button unchanged", () => {
  const m = page.match(/<!-- trial-pair:start -->(<p class="buy-pair" id="trial-pair" hidden>.*?<\/p>)<!-- trial-pair:end -->/s);
  assert.ok(m, "trial-pair block missing");
  assert.match(m[1], /id="trial-pair-buy" data-track="home_cta" data-track-meta="trial-pair"/);
  assert.doesNotMatch(m[1], / style=|\$\d/);
  assert.ok(page.indexOf('id="checkout-btn"') < page.indexOf("trial-pair:start"));
  assert.ok(page.indexOf("trial-pair:end") < page.indexOf('class="buy-assurance"'));
  assert.match(page, /<button type="button" class="btn btn-primary pr-checkout-btn" id="checkout-btn" data-product="moderntex">Buy ModernTex, \$19\.99<\/button>/);
  assert.match(page, /<script src="\/moderntex\/trial-pair\.js(\?v=\w+)?" defer><\/script>/);
});
