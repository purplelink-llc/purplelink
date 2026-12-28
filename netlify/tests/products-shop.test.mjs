// The /products/ storefront (site/products/index.html + shop.js): every Buy button names a real catalog key, shows that
// key's price, and falls back to a page that exists; the bundle tray's display tables equal the server's.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/products-shop.test.mjs

import { readFileSync, existsSync } from "node:fs";
import { test, mock } from "node:test";
import vm from "node:vm";
import assert from "node:assert/strict";

const blobsModule = { getStore: () => ({ get: async () => null, set: async () => {}, list: async () => ({ blobs: [] }) }) };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => undefined } };

const { PRODUCT_CATALOG } = await import("../functions/checkout.mjs");
const lib = await import("../lib/bundles.mjs");

const root = new URL("../../site/", import.meta.url);
const html = readFileSync(new URL("products/index.html", root), "utf8");
const shopJs = readFileSync(new URL("products/shop.js", root), "utf8");

// Catalog entries priced only by a Stripe Price id carry no inline amount; their prices as sold today.
const ENV_PRICED = {
  "kit-faceless": 4900, "kit-monetization": 2900, "kit-clip": 1000, "kit-social": 3900, "kit-bundle": 5900,
  "outbound-veil": 2999, "legroom": 999, "vitae-plus-monthly": 299, "vitae-plus-annual": 2399,
  "cover-letter": 200, "anonymity-check": 200, "citation-gap": 300, "resume-review": 500,
};
const cents = (key) => PRODUCT_CATALOG[key].amount ?? ENV_PRICED[key];
const dollars = (s) => Math.round(parseFloat(s.replace(/,/g, "")) * 100);

const buys = [...html.matchAll(/<a class="[^"]*shop-buy[^"]*" href="([^"]+)" data-buy="([^"]+)">([^<]+)<\/a>/g)]
  .map((m) => ({ href: m[1], key: m[2], label: m[3], at: m.index }));

test("every data-buy anchor is a well-formed shop-buy link", () => {
  assert.equal(buys.length, (html.match(/data-buy=/g) || []).length);
  assert.ok(buys.length >= 40, `only ${buys.length} Buy buttons`);
  assert.doesNotMatch(html, /id="checkout-btn"|data-checkout/);
});

test("every Buy key is in PRODUCT_CATALOG and shows its price", () => {
  for (const b of buys) {
    assert.ok(PRODUCT_CATALOG[b.key], `${b.key} is not a catalog key`);
    const want = cents(b.key);
    assert.ok(Number.isInteger(want), `no known price for ${b.key}`);
    let shown = b.label.match(/\$([\d,.]+)/);
    if (!shown) {
      // A trial button ("Try 7 days free") takes its price from the shelf item's price line.
      const li = html.lastIndexOf('<li class="shop-shelf-item"', b.at);
      const price = html.slice(li, b.at).match(/class="shop-shelf-price">[^<]*\$([\d,.]+)/);
      assert.ok(price, `${b.key}: no price shown`);
      shown = price;
    }
    assert.equal(dollars(shown[1]), want, `${b.key} shows $${shown[1]}`);
  }
});

test("every Buy link falls back to a page that exists", () => {
  for (const b of buys) {
    const path = b.href.split("#")[0];
    assert.match(path, /^\/[a-z0-9/-]*\/$/, `${b.key}: ${b.href}`);
    assert.ok(existsSync(new URL(`.${path}index.html`, root)), `${b.key}: ${path} has no page`);
  }
});

test("every paid app, the Suite and Vitae can be bought from the store", () => {
  const keys = new Set(buys.map((b) => b.key));
  for (const k of [...lib.BUNDLE_SLUGS.filter((s) => s !== "vitae-plus"), "app-suite", "vitae"]) {
    assert.ok(keys.has(k), `no Buy button for ${k}`);
  }
  const bundled = new Set([...html.matchAll(/data-bundle="([^"]+)"/g)].map((m) => m[1]));
  assert.deepEqual([...bundled].sort(), [...lib.BUNDLE_SLUGS].sort());
});

test("shop.js display tables equal bundles.mjs", () => {
  const table = (name) => JSON.parse(shopJs.match(new RegExp(`var ${name} = (\\{[^;]*\\});`))[1]);
  assert.deepEqual(table("PART_PRICE"), lib.PART_CENTS);
  assert.deepEqual(Object.keys(table("PART_NAME")).sort(), [...lib.BUNDLE_SLUGS].sort());
  const pct = Object.fromEntries(Object.values(lib.BUNDLES).map((b) => [String(b.count), b.percent]));
  assert.deepEqual(table("BUNDLE_PERCENT"), pct);
  assert.equal(Number(shopJs.match(/var SUITE_CENTS = (\d+);/)[1]), PRODUCT_CATALOG["app-suite"].amount ?? 5999);
});

test("named sets are real bundles, priced by the tray's own code, and the app pages point to them", () => {
  const sets = JSON.parse(shopJs.match(/var SETS = (\{[^;]*\});/)[1]);
  assert.deepEqual(sets, {
    "academic": ["moderntex", "modernpaper", "tapefolio"],
    "desk": ["panely", "summonly", "keyfeel"],
    "private-ai": ["outbound-veil", "tapefolio"],
  });
  for (const [key, parts] of Object.entries(sets)) {
    assert.ok(lib.bundleCents(parts) > 0, `${key} is not a valid bundle`);
    assert.ok(html.includes(`data-set="${key}"`), `${key} has no button`);
    assert.ok(html.includes(`data-set-price="${key}"`), `${key} has no price slot`);
    assert.match(html, new RegExp(`data-set="${key}" data-track="home_cta"`), `${key} button is not tracked`);
  }
  assert.doesNotMatch(html, /shop-set-price"[^>]*>\s*\$/, "set prices must come from shop.js, not the HTML");
  assert.equal(lib.bundleCents(sets["academic"]), 6929); // (1999 + 4900 + 2999) * 0.7
});

test("the ModernTex success page offers ModernPaper + Tapefolio as bundle-2 at the server's price", () => {
  const offer = readFileSync(new URL("moderntex/success-offer.js", root), "utf8");
  const page = readFileSync(new URL("moderntex/success/index.html", root), "utf8");
  const table = JSON.parse(offer.match(/var PART_PRICE = (\{[^;]*\});/)[1]);
  assert.deepEqual(table, { modernpaper: lib.PART_CENTS.modernpaper, tapefolio: lib.PART_CENTS.tapefolio });
  assert.equal(Number(offer.match(/var PERCENT = (\d+);/)[1]), lib.BUNDLES["bundle-2"].percent);
  assert.match(offer, /product: "bundle-2", apps: APPS\.slice\(\)/);
  assert.match(offer, /var APPS = \["modernpaper", "tapefolio"\];/);
  assert.equal(lib.bundleCents(["modernpaper", "tapefolio"]), 6319); // (4900 + 2999) * 0.8, rounded
  assert.match(page, /src="\/moderntex\/success-offer\.js(\?v=\w+)?"/);
  assert.match(page, /id="pair-buy" data-track="home_cta"/);
  assert.doesNotMatch(page, /<[^>]+ style=/);
});

test("every bundle's displayed price, in the /products/ tray and the /suite/ picker, is what checkout charges", () => {
  // shop.js once lacked the Research Suite's fixed price and showed $65.79 for a $59.99 order.
  const suiteJs = readFileSync(new URL("suite/bundle.js", root), "utf8");
  const slugs = lib.BUNDLE_SLUGS;
  for (const [name, src] of [["products/shop.js", shopJs], ["suite/bundle.js", suiteJs]]) {
    const part = (from, to) => src.slice(src.indexOf(from), src.indexOf(to, src.indexOf(from)));
    const code = part("var BUNDLE_PERCENT", "var PART_NAME") + part("function tierPercent", "// The piece of the summary");
    const shown = vm.runInNewContext(`${code}; bundleCents`);
    let checked = 0;
    for (let mask = 1; mask < 2 ** slugs.length; mask++) {
      const parts = slugs.filter((_, i) => mask & (1 << i));
      if (parts.length < 2 || parts.length === slugs.length) continue;
      assert.equal(shown(parts), lib.bundleCents(parts), `${name}: ${parts.join(" + ")}`);
      checked++;
    }
    assert.equal(checked, 2 ** slugs.length - slugs.length - 2);
  }
});

test("the ModernPaper page loads site.js, which carries a buyer's code or referral into checkout", () => {
  // upsell.mjs sends ModernTex buyers to /modernpaper/?code=...; without site.js the code was dropped.
  assert.match(readFileSync(new URL("modernpaper/index.html", root), "utf8"), /<script src="\/site\.js(\?v=[^"]*)?" defer>/);
});
