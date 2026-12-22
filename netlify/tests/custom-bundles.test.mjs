// Custom bundles of the Mac Suite (any 2 parts 20% off, any 3 parts 30% off, 4 to 10 parts 30% off up to the Suite price): the price table and its copy on the page,
// checkout validation, which download doors a bundle opens, which keys it gets, the purchase email, the success-page
// key endpoint and the recovery email. Stripe, Resend and Blobs are stubbed; the signing keys are throwaways.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/custom-bundles.test.mjs

import { readFileSync } from "node:fs";
import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHmac, generateKeyPairSync } from "node:crypto";

const store = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => store.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { store.set(`${name}/${k}`, v); },
    list: async () => ({ blobs: [...store.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
    getWithMetadata: async (k) => (store.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { privateKey } = generateKeyPairSync("ed25519");
const jwk = privateKey.export({ format: "jwk" });
const b64 = (s) => Buffer.from(s.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString("base64");
const env = {
  STRIPE_SECRET_KEY: "sk_test_dummy", STRIPE_WEBHOOK_SECRET: "whsec_test", BACKEND_WEBHOOK_SECRET: "backend", RESEND_API_KEY: "re_dummy",
  MODERNTEX_LICENSE_PRIVATE_KEY: Buffer.from(jwk.d, "base64url").toString("base64"),
  PURPLELINK_LICENSE_PRIVATE_KEY: b64(jwk.d), PURPLELINK_LICENSE_PUBLIC_KEY: b64(jwk.x),
  KEYFEEL_LICENSE_PRIVATE_KEY: Buffer.alloc(32, 9).toString("base64"),
};
globalThis.Netlify = { env: { get: (k) => env[k] } };

const lib = await import("../lib/bundles.mjs");
const { default: checkout } = await import("../functions/checkout.mjs");
const { default: webhook, licenseKeysForSession, BLOB_DELIVERED_PRODUCTS } = await import("../functions/stripe-webhook.mjs");
const { default: purchaseLicense } = await import("../functions/purchase-license.mjs");
const { default: legroomDl } = await import("../functions/legroom-download.mjs");
const { default: keyfeelDl } = await import("../functions/keyfeel-download.mjs");
const { default: tapefolioDl } = await import("../functions/tapefolio-download.mjs");
const { default: ovDl } = await import("../functions/outbound-veil-download.mjs");
const { default: mtxDl } = await import("../functions/moderntex-download.mjs");
const { recoveryEmail } = await import("../functions/purchases-recover.mjs");

let calls;
let session;
beforeEach(() => {
  store.clear();
  calls = [];
  session = null;
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url: String(url), opts });
    const u = String(url);
    if (u.includes("api.stripe.com/v1/checkout/sessions") && opts.method === "POST") {
      return new Response(JSON.stringify({ id: "cs_test_1", url: "https://checkout.stripe.com/pay/cs_test_1" }), { status: 200 });
    }
    if (session && u.startsWith("https://api.stripe.com/v1/checkout/sessions/")) return new Response(JSON.stringify(session), { status: 200 });
    return new Response("{}", { status: 200 });
  };
});

const SID = "cs_live_bundle_0123456789";
const bundle = (product, apps, over = {}) => ({ id: SID, status: "complete", payment_status: "paid", amount_total: 3749,
  customer_details: { email: "buyer@example.com" }, metadata: { product, apps }, ...over });

// ---- the price table and the helper ----

test("three tiers, and the eleven parts are the Suite's eleven", () => {
  assert.deepEqual(lib.BUNDLES, {
    "bundle-2": { min: 2, max: 2, count: 2, percent: 20 },
    "bundle-3": { min: 3, max: 3, count: 3, percent: 30 },
    "bundle-4": { min: 4, max: 10, count: 4, percent: 30, cap: 9999 },
  });
  assert.equal(lib.SUITE_CENTS, 9999);
  assert.deepEqual(lib.BUNDLE_SLUGS, ["moderntex", "outbound-veil", "legroom", "keyfeel", "tapefolio", "panely", "summonly", "nee", "lenses", "modernpaper", "vitae-plus"]);
  assert.deepEqual(Object.keys(lib.PART_CENTS), lib.BUNDLE_SLUGS);
  // The eleven parts add up to the Suite's own first-year price stack ($213.90, shown as "$214" on /suite/).
  assert.equal(Object.values(lib.PART_CENTS).reduce((a, b) => a + b, 0), 21390);
  assert.ok(Object.values(lib.PART_CENTS).reduce((a, b) => a + b, 0) > 9999, "the Suite is cheaper than the parts");
});

test("bundleCents: a pair is 20% off the two prices, a triple 30% off the three, four or more 30% off up to the Suite", () => {
  assert.equal(lib.bundleCents(["moderntex", "outbound-veil"]), 3998, "$49.98 less 20% = 39.984");
  assert.equal(lib.bundleCents(["outbound-veil", "moderntex"]), 3998, "order does not matter");
  assert.equal(lib.bundleCents(["moderntex", "outbound-veil", "tapefolio"]), 5598, "$79.97 less 30% = 55.979");
  assert.equal(lib.bundleCents(["legroom", "keyfeel", "lenses"]), 1748, "$24.97 less 30% = 17.479");
  assert.equal(lib.bundleCents(["moderntex", "modernpaper", "tapefolio"]), 6929, "the Academic set, $98.98 less 30%");
  assert.equal(lib.bundleCents(["modernpaper", "outbound-veil", "tapefolio", "vitae-plus"]), 9378, "four dear apps: $133.97 less 30%, just under the Suite");
  assert.equal(lib.bundleCents(["legroom", "keyfeel", "panely", "lenses"]), 2447, "four cheap apps: $34.96 less 30% = 24.472");
  assert.equal(lib.bundleCents(["modernpaper", "outbound-veil", "tapefolio", "vitae-plus", "moderntex"]), 9999, "30% off $153.96 is $107.77: capped at the Suite price");
});

test("bundleCents: a cheap pair the old fixed price blocked is now sold", () => {
  assert.equal(lib.bundleCents(["lenses", "legroom"]), 1198, "$14.98 less 20% = 11.984");
  assert.ok(lib.bundleCents(["lenses", "legroom"]) < 499 + 999, "always cheaper than buying separately");
});

test("bundleCents: ModernPaper + Lenses is exactly $49.00, the floor (the priciest app alone)", () => {
  assert.equal(lib.bundleCents(["modernpaper", "lenses"]), 4900, "20% off $53.99 would be $43.19, under ModernPaper alone");
  assert.equal(lib.bundleCents(["modernpaper", "lenses", "legroom"]), 4900, "30% off $63.98 would be $44.79");
});

test("bundleCents table: every pair, trio and 4 to 10 set: at least the priciest app, at most the parts' total, at most the Suite for 4+, with the tier's discount math", () => {
  const slugs = lib.BUNDLE_SLUGS;
  const counts = { 2: 0, 3: 0, 4: 0 }, bound = { 2: 0, 3: 0, 4: 0 }, capped = { n: 0 };
  const check = (set) => {
    const prices = set.map((x) => lib.PART_CENTS[x]);
    const sum = prices.reduce((t, c) => t + c, 0);
    const top = Math.max(...prices);
    const c = lib.bundleCents(set);
    const pct = set.length === 2 ? 20 : 30;
    let tier = Math.round(sum * (100 - pct) / 100);
    if (set.length >= 4) tier = Math.min(tier, 9999);
    assert.ok(Number.isInteger(c), set.join("+"));
    assert.ok(c >= top, `${set.join("+")} is below its priciest app`);
    assert.ok(c <= sum, `${set.join("+")} costs more than the parts separately`);
    if (set.length >= 4) assert.ok(c <= 9999, `${set.join("+")} costs more than the Suite`);
    const expected = lib.isResearchSuite(set) ? Math.max(Math.min(tier, lib.RESEARCH_SUITE_CENTS), top) : Math.max(tier, top);
    assert.equal(c, expected, `${set.join("+")}: the tier's discount math (the Research Suite's fixed price for its trio), unless the floor is higher`);
    assert.equal(c, lib.bundleCents([...set].reverse()), "order does not matter");
    const k = Math.min(set.length, 4);
    counts[k]++;
    if (c > tier) bound[k]++;
    if (set.length >= 4 && sum * 0.7 >= 9999) capped.n++;
  };
  const rec = (start, cur) => {
    if (cur.length >= 2 && cur.length <= 10) check(cur);
    if (cur.length === 10) return;
    for (let i = start; i < slugs.length; i++) rec(i + 1, [...cur, slugs[i]]);
  };
  rec(0, []);
  assert.deepEqual(counts, { 2: 55, 3: 165, 4: 330 + 462 + 462 + 330 + 165 + 55 + 11 });
  assert.ok(capped.n > 0, "some big sets hit the Suite cap");
  console.log(`# floor binds on ${bound[2]} of 55 pairs, ${bound[3]} of 165 trios, ${bound[4]} of ${counts[4]} larger sets; the Suite cap binds on ${capped.n}`);
});

test("bundleCents: invalid input has no price", () => {
  for (const bad of [[], ["moderntex"], ["moderntex", "moderntex"], ["moderntex", "nope"], ["moderntex", 5], "moderntex,legroom", null, undefined, {},
    ["moderntex", "moderntex", "legroom"], lib.BUNDLE_SLUGS]) {
    assert.equal(lib.bundleCents(bad), null, JSON.stringify(bad));
  }
});

test("the page's tables are the server's", () => {
  const src = readFileSync(new URL("../../site/suite/bundle.js", import.meta.url), "utf8");
  const percent = JSON.parse(src.match(/var BUNDLE_PERCENT = (\{.*?\});/)[1]);
  assert.deepEqual(percent, { 2: lib.BUNDLES["bundle-2"].percent, 3: lib.BUNDLES["bundle-3"].percent, 4: lib.BUNDLES["bundle-4"].percent });
  assert.equal(Number(src.match(/var SUITE_CENTS = (\d+);/)[1]), 9999);
  const parts = JSON.parse(src.match(/var PART_PRICE = (\{.*?\});/)[1]);
  assert.deepEqual(parts, lib.PART_CENTS);
  assert.deepEqual(Object.keys(parts), lib.BUNDLE_SLUGS);
  // The Suite message names the Suite's part count; it said "all six" after the Suite grew to eight.
  const words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven"];
  const said = src.match(/you get all (\w+)/)[1];
  assert.equal(said, words[lib.BUNDLE_SLUGS.length], `the Suite message says "all ${said}"`);
  assert.equal(Number(src.match(/var SUITE_NEAR_CENTS = (\d+);/)[1]), 1500);
  const html = readFileSync(new URL("../../site/suite/index.html", import.meta.url), "utf8");
  for (const slug of lib.BUNDLE_SLUGS) assert.ok(html.includes(`name="apps" value="${slug}"`), `${slug} is a choice on the page`);
  assert.ok(html.includes("Any 2:</strong> 20% off") && html.includes("Any 3:</strong> 30% off") && html.includes("Any 4 to 10:</strong> 30% off") && html.includes("$99.99"));
  assert.ok(!html.includes("$34.99") && !html.includes("$44.99"), "the old fixed prices are gone");
  const checkout = readFileSync(new URL("../functions/checkout.mjs", import.meta.url), "utf8");
  assert.match(checkout, /"bundle-2":\s+\{ bundle: true,/);
  assert.match(checkout, /bundleCents\(bundleParts\)/);
});

test("parsing: exactly the right number of different, known parts, in the canonical order", () => {
  assert.deepEqual(lib.parseBundleParts(["legroom", "moderntex"], 2), ["moderntex", "legroom"]);
  assert.deepEqual(lib.parseBundleParts("vitae-plus, keyfeel,tapefolio", 3), ["keyfeel", "tapefolio", "vitae-plus"]);
  for (const bad of [[], ["moderntex"], ["moderntex", "moderntex"], ["moderntex", "nope"], ["moderntex", 5], "moderntex", null, undefined, {}, ["moderntex", "legroom", "keyfeel"]]) {
    assert.equal(lib.parseBundleParts(bad, 2), null, JSON.stringify(bad));
  }
  assert.equal(lib.parseBundleParts(["moderntex", "legroom"], 3), null);
  assert.equal(lib.parseBundleParts(["moderntex", "moderntex", "legroom"], 3), null, "a duplicate cannot pad the count");
});

test("entitlements: the Suite is all eleven, a bundle its parts, a single app itself, a mismatched bundle nothing", () => {
  assert.equal(lib.entitledParts("app-suite", {}).size, 11);
  assert.deepEqual([...lib.entitledParts("bundle-2", { apps: "legroom,keyfeel" })], ["legroom", "keyfeel"]);
  assert.deepEqual([...lib.entitledParts("legroom", {})], ["legroom"]);
  assert.deepEqual([...lib.entitledParts("moderntex-seats", {})], ["moderntex"]);
  assert.equal(lib.entitledParts("bundle-2", { apps: "legroom,keyfeel,tapefolio" }).size, 0, "three parts on a pick-2 order entitle nothing");
  assert.equal(lib.entitledParts("bundle-3", { apps: "" }).size, 0);
  assert.equal(lib.entitledParts("digest-monthly", { apps: "legroom,keyfeel" }).size, 0);
  assert.equal(lib.bundleHasPart("bundle-2", { apps: "legroom,keyfeel" }, "keyfeel"), true);
  assert.equal(lib.bundleHasPart("bundle-2", { apps: "legroom,keyfeel" }, "tapefolio"), false);
  assert.equal(lib.bundleHasPart("app-suite", {}, "tapefolio"), false, "the Suite is handled by its own check, not this one");
  assert.equal(lib.partsSentence(["moderntex", "legroom", "vitae-plus"]), "ModernTex, Legroom and Vitae");
});

// ---- checkout ----

const post = (body, ip = "203.0.113.9") => checkout(new Request("https://purplelink.llc/.netlify/functions/checkout", {
  method: "POST", headers: { "Content-Type": "application/json", "x-nf-client-connection-ip": ip }, body: JSON.stringify(body),
}));
const stripeParams = () => new URLSearchParams(calls.find((c) => c.url.includes("/checkout/sessions")).opts.body);

test("checkout prices a bundle from the chosen parts, names the discount and the parts, and records them", async () => {
  const res = await post({ product: "bundle-2", apps: ["outbound-veil", "moderntex"], amount: 1, unit_amount: 1 });
  assert.equal(res.status, 200);
  const p = stripeParams();
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "3998");
  assert.equal(p.get("line_items[0][quantity]"), "1");
  assert.equal(p.get("metadata[product]"), "bundle-2");
  assert.equal(p.get("metadata[apps]"), "moderntex,outbound-veil");
  assert.match(p.get("line_items[0][price_data][product_data][name]"), /^Purplelink Mac Suite bundle, 20% off: ModernTex and Outbound Veil$/);
  assert.match(p.get("success_url"), /\/suite\/success\/\?session_id=/);
  assert.equal(p.get("mode"), "payment");
});

test("a pick-3 is 30% off the three chosen prices, so it follows the parts", async () => {
  const sets = [[["keyfeel", "legroom", "moderntex"], 2798], [["outbound-veil", "tapefolio", "vitae-plus"], 5948], [["moderntex", "outbound-veil", "tapefolio"], 5598]];
  for (const [i, [apps, cents]] of sets.entries()) {
    calls = [];
    assert.equal((await post({ product: "bundle-3", apps }, `198.51.100.${i + 1}`)).status, 200);
    const p = stripeParams();
    assert.equal(p.get("line_items[0][price_data][unit_amount]"), String(cents));
    assert.equal(cents, lib.bundleCents(apps));
    assert.match(p.get("line_items[0][price_data][product_data][name]"), /^Purplelink Mac Suite bundle, 30% off: /);
  }
});

test("a price sent by the client is ignored, and a cheap pair the old fixed price blocked can be bought", async () => {
  assert.equal((await post({ product: "bundle-2", apps: ["lenses", "legroom"], amount: 1, unit_amount: 1, cents: 1 }, "198.51.100.30")).status, 200);
  assert.equal(stripeParams().get("line_items[0][price_data][unit_amount]"), "1198");
});

test("a bundle of 4 to 10 parts is bundle-4: 30% off up to the Suite price, priced and recorded from the parts", async () => {
  const sets = [[["legroom", "keyfeel", "panely", "lenses"], 2447], [["modernpaper", "outbound-veil", "tapefolio", "vitae-plus"], 9378],
    [["modernpaper", "outbound-veil", "tapefolio", "vitae-plus", "moderntex"], 9999]];
  for (const [i, [apps, cents]] of sets.entries()) {
    calls = [];
    assert.equal((await post({ product: "bundle-4", apps, amount: 1 }, `198.51.101.${i + 1}`)).status, 200);
    const p = stripeParams();
    assert.equal(p.get("line_items[0][price_data][unit_amount]"), String(cents));
    assert.equal(cents, lib.bundleCents(apps));
    assert.equal(p.get("metadata[product]"), "bundle-4");
    assert.equal(p.get("metadata[apps]"), lib.BUNDLE_SLUGS.filter((x) => apps.includes(x)).join(","));
    assert.match(p.get("line_items[0][price_data][product_data][name]"), /^Purplelink Mac Suite bundle, 30% off: /);
  }
  for (const apps of [["moderntex", "legroom", "keyfeel"], lib.BUNDLE_SLUGS]) {
    calls = [];
    const res = await post({ product: "bundle-4", apps }, "198.51.101.50");
    assert.equal(res.status, 400, apps.length + " parts is not a bundle-4");
  }
});

test("checkout refuses a wrong count, a duplicate, an unknown part or no parts, and creates no session", async () => {
  const cases = [
    ["bundle-2", ["moderntex"]], ["bundle-2", ["moderntex", "legroom", "keyfeel"]], ["bundle-3", ["moderntex", "legroom"]], ["bundle-3", ["moderntex", "legroom", "keyfeel", "panely"]],
    ["bundle-2", ["moderntex", "moderntex"]], ["bundle-2", ["moderntex", "paper-review"]], ["bundle-2", undefined], ["bundle-3", []],
    ["bundle-2", "moderntex,legroom,keyfeel"], ["bundle-2", [1, 2]],
  ];
  for (const [i, [product, apps]] of cases.entries()) {
    calls = [];
    const res = await post({ product, apps }, `198.51.100.${40 + i}`);
    assert.equal(res.status, 400, JSON.stringify([product, apps]));
    assert.equal((await res.json()).error, "invalid_apps");
    assert.equal(calls.some((c) => c.url.includes("/checkout/sessions")), false);
  }
});

test("the Suite and the single apps are unchanged by bundles", async () => {
  await post({ product: "app-suite", apps: ["moderntex", "legroom"] }, "198.51.100.80");
  let p = stripeParams();
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "9999");
  assert.equal(p.get("metadata[apps]"), null);
  calls = [];
  await post({ product: "keyfeel", apps: ["moderntex", "legroom"] }, "198.51.100.81");
  p = stripeParams();
  assert.equal(p.get("line_items[0][price_data][unit_amount]"), "999");
  assert.equal(p.get("metadata[apps]"), null);
});

// ---- the download doors ----

const callDoor = (handler, name) => handler(new Request(`https://purplelink.llc/.netlify/functions/${name}?session_id=${SID}`, {
  headers: { "x-nf-client-connection-ip": "198.51.100.5" } }), {});

test("a bundle opens the doors of the apps it names and closes the others", async () => {
  session = bundle("bundle-3", "legroom,keyfeel,vitae-plus", { amount_total: 3298 });
  store.set("legroom-files/Legroom-1.1.0.dmg", "x");
  const open = await callDoor(legroomDl, "legroom-download");
  assert.equal(open.status, 200);
  assert.equal((await open.json()).files[0].key, "Legroom-1.1.0.dmg");
  const keyfeelOpen = await callDoor(keyfeelDl, "keyfeel-download");
  assert.notEqual((await keyfeelOpen.json()).error, "not_entitled", "Keyfeel is in the bundle, so it is not refused as not entitled");
  for (const [handler, name] of [[tapefolioDl, "tapefolio-download"], [ovDl, "outbound-veil-download"], [mtxDl, "moderntex-download"]]) {
    const res = await callDoor(handler, name);
    assert.equal(res.status, 403, name);
    assert.equal((await res.json()).error, "not_entitled", name);
  }
});

test("a bundle whose metadata does not match its count opens nothing", async () => {
  session = bundle("bundle-2", "legroom,keyfeel,tapefolio");
  for (const [handler, name] of [[legroomDl, "legroom-download"], [keyfeelDl, "keyfeel-download"], [tapefolioDl, "tapefolio-download"]]) {
    assert.equal((await callDoor(handler, name)).status, 403, name);
  }
  session = bundle("bundle-2", "legroom,keyfeel", { payment_status: "unpaid" });
  assert.equal((await callDoor(legroomDl, "legroom-download")).status, 403, "an unpaid bundle opens nothing");
});

test("the Suite still opens every door", async () => {
  session = { id: SID, payment_status: "paid", metadata: { product: "app-suite" } };
  for (const [handler, name] of [[legroomDl, "legroom-download"], [keyfeelDl, "keyfeel-download"], [tapefolioDl, "tapefolio-download"], [ovDl, "outbound-veil-download"], [mtxDl, "moderntex-download"]]) {
    const res = await callDoor(handler, name);
    assert.notEqual((await res.json()).error, "not_entitled", name);
  }
});

// ---- keys ----

test("a bundle gets keys only for its apps, and they are the Suite's keys for that session", () => {
  const suite = Object.fromEntries(licenseKeysForSession("app-suite", SID).map((k) => [k.slug, k.key]));
  const mine = licenseKeysForSession("bundle-3", SID, { apps: "moderntex,legroom,vitae-plus" });
  assert.deepEqual(mine.map((k) => k.slug), ["moderntex", "legroom"]);
  for (const k of mine) assert.equal(k.key, suite[k.slug]);
  assert.deepEqual(licenseKeysForSession("bundle-2", SID, { apps: "keyfeel,tapefolio" }), [], "Keyfeel and Tapefolio keys come from the buyer's address, not the session");
  assert.deepEqual(licenseKeysForSession("bundle-2", SID, { apps: "outbound-veil,vitae-plus" }).map((k) => k.slug), ["outbound-veil"]);
  assert.deepEqual(licenseKeysForSession("bundle-2", SID, { apps: "nonsense" }), []);
});

test("purchase-license returns a bundle's keys and its parts, and the Suite's keys with no parts", async () => {
  const ask = () => purchaseLicense(new Request(`https://purplelink.llc/.netlify/functions/purchase-license?session_id=${SID}`, {
    headers: { "x-nf-client-connection-ip": "203.0.113.50" } }));
  session = bundle("bundle-2", "moderntex,legroom");
  let body = await (await ask()).json();
  assert.deepEqual(body.parts, ["moderntex", "legroom"]);
  assert.deepEqual(body.keys.map((k) => k.product), ["moderntex", "legroom"]);
  session = bundle("bundle-2", "keyfeel,tapefolio");
  body = await (await ask()).json();
  assert.deepEqual(body.parts, ["keyfeel", "tapefolio"]);
  assert.deepEqual(body.keys, []);
  session = { id: SID, payment_status: "paid", metadata: { product: "app-suite" } };
  body = await (await ask()).json();
  assert.equal(body.parts, undefined);
  assert.equal(body.keys.length, 6, "ModernTex, Outbound Veil, Legroom, Née, Lenses and ModernPaper");
  session = bundle("bundle-2", "moderntex,legroom,keyfeel");
  assert.equal((await ask()).status, 403, "a bundle with a bad parts list is refused");
});

// ---- the purchase email ----

function signed(event) {
  const body = JSON.stringify(event);
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", env.STRIPE_WEBHOOK_SECRET).update(`${t}.${body}`).digest("hex");
  return new Request("https://purplelink.llc/.netlify/functions/stripe-webhook", { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body });
}
const sentMail = () => JSON.parse(calls.find((c) => c.url.startsWith("https://api.resend.com/")).opts.body);

test("both bundles are blob-delivered on the Suite page", () => {
  for (const k of ["bundle-2", "bundle-3", "bundle-4"]) assert.equal(BLOB_DELIVERED_PRODUCTS.get(k).successPath, "/suite/success/");
});

test("the email for a bundle carries only the chosen parts' keys and says what the page holds", async () => {
  const event = { id: "evt_b1", type: "checkout.session.completed", data: { object: bundle("bundle-3", "moderntex,keyfeel,vitae-plus", { amount_total: 3298 }) } };
  const res = await webhook(signed(event));
  assert.equal((await res.json()).status, "delivered_by_blobs");
  const mail = sentMail();
  assert.deepEqual(mail.to, ["buyer@example.com"]);
  assert.match(mail.subject, /custom bundle/);
  assert.match(mail.text, /\/suite\/success\/\?session_id=cs_live_bundle_0123456789/);
  assert.match(mail.text, /Your bundle: ModernTex, Keyfeel and Vitae\./);
  assert.match(mail.text, /lifetime Vitae key/);
  assert.match(mail.text, /MTX1-/);
  assert.match(mail.text, /KFL1-/);
  assert.doesNotMatch(mail.text, /Outbound Veil|Legroom|Tapefolio|TFL1|OV1-|LG1-/);
  assert.doesNotMatch(mail.text, /—|–/);
  // A duplicate delivery of the same event sends nothing more.
  calls = [];
  await webhook(signed(event));
  assert.equal(calls.some((c) => c.url.startsWith("https://api.resend.com/")), false);
});

test("a bundle of two apps with no signed key still gets its page link", async () => {
  const event = { id: "evt_b2", type: "checkout.session.completed", data: { object: bundle("bundle-2", "outbound-veil,legroom") } };
  await webhook(signed(event));
  const mail = sentMail();
  assert.match(mail.text, /Your bundle: Outbound Veil and Legroom\./);
  assert.match(mail.text, /the Outbound Veil and Legroom downloads/);
  // Key prefixes must start a token: a random Legroom key can contain "MTX1" mid-string.
  assert.doesNotMatch(mail.text, /Vitae|\bMTX1-|\bKFL1-|Keyfeel|ModernTex/);
});

// ---- recovery ----

test("the recovery email lists a bundle's parts and keeps the keys of the others out", () => {
  const purchases = [{ sessionId: SID, product: "bundle-2", created: 1, seats: 0, apps: "moderntex,legroom" }];
  const keysBySession = new Map([[SID, licenseKeysForSession("bundle-2", SID, { apps: "moderntex,legroom" }).filter((k) => k.slug !== "moderntex")]]);
  const mail = recoveryEmail(purchases, "MTX1-TESTKEY", "KFL1-SHOULD-NOT-APPEAR", keysBySession, "TFL1-SHOULD-NOT-APPEAR");
  assert.match(mail.text, /Your bundle: ModernTex and Legroom\./);
  assert.match(mail.text, /\/suite\/success\/\?session_id=cs_live_bundle_0123456789/);
  assert.match(mail.text, /ModernTex license key[^\n]*MTX1-TESTKEY/);
  assert.match(mail.text, /Legroom: LG1-/);
  assert.doesNotMatch(mail.text, /KFL1-SHOULD|TFL1-SHOULD/);
});

// ---- the picker on /suite/ ----

import vm from "node:vm";
// A small fake DOM: text nodes and elements, with textContent that flattens, and <s> kept visible as "~~x~~".
const textNode = (t) => ({ nodeType: 3, text: t });
function fakeEl(tag = "div") {
  const el = { tag, children: [], disabled: false, classList: { toggle() {} }, _text: "", addEventListener: () => {} };
  Object.defineProperty(el, "textContent", {
    get() { return el.children.length ? el.children.map((c) => (c.nodeType === 3 ? c.text : c.tag === "s" ? `~~${c.textContent}~~` : c.textContent)).join("") : el._text; },
    set(v) { el.children = []; el._text = v; },
  });
  el.appendChild = (c) => { el.children.push(c); return c; };
  return el;
}
function runPicker(picked) {
  const handlers = {};
  const clicks = [];
  const mk = () => { const e = fakeEl(); e.addEventListener = (t, f) => { clicks.push([t, f]); }; return e; };
  const summary = mk(), buy = mk(), statusEl = mk();
  const form = {
    addEventListener: (t, f) => { handlers[t] = f; },
    querySelectorAll: () => picked.map((value) => ({ value })),
  };
  const sent = [];
  const ctx = {
    document: {
      getElementById: (id) => ({ "bundle-form": form, "bundle-summary": summary, "bundle-buy": buy, "bundle-status": statusEl })[id] || null,
      createElement: (tag) => fakeEl(tag), createTextNode: textNode,
    },
    window: { addEventListener() {}, location: { search: "", assign: (u) => sent.push(["assign", u]) } },
    URLSearchParams, Array, Math, Boolean, Promise, JSON, Number, String, Object,
    fetch: (url, opts) => { sent.push([url, JSON.parse(opts.body)]); return Promise.resolve({ ok: true, json: () => Promise.resolve({ url: "https://checkout.stripe.com/x" }) }); },
  };
  vm.runInNewContext(readFileSync(new URL("../../site/suite/bundle.js", import.meta.url), "utf8"), ctx);
  return { summary, buy, sent, click: () => clicks.find(([t]) => t === "click")[1]() };
}

test("the picker: nothing or one part cannot be bought, and one part names the discounts", () => {
  assert.equal(runPicker([]).buy.disabled, true);
  const one = runPicker(["moderntex"]);
  assert.equal(one.buy.disabled, true);
  assert.match(one.summary.textContent, /Choose one more\. Two apps are 20% off, three are 30% off, and four or more are 30% off, never more than the Suite's \$99\.99\./);
});

test("the picker: a pair shows the struck-through separate total, the price, the dollars saved and the exact cost of one more app", async () => {
  const pair = runPicker(["moderntex", "outbound-veil"]);
  assert.equal(pair.buy.disabled, false);
  assert.equal(pair.buy.textContent, "Buy these 2, $39.98");
  assert.ok(pair.summary.textContent.startsWith("2 apps: ~~$49.98~~ $39.98, 20% off, you save $10.00."), pair.summary.textContent);
  assert.equal(pair.summary.children.filter((c) => c.tag === "s").length, 1);
  assert.ok(pair.summary.children.every((c) => c.nodeType === 3 || c.tag === "s"));
  // Lenses ($4.99) is the lowest-priced app left; the three cost $38.48, so adding it lowers the total by $1.50.
  assert.match(pair.summary.textContent, /Add Lenses \(\$4\.99\) and your total drops by \$1\.50\./);
  assert.doesNotMatch(pair.summary.textContent, /Suite/, "the Suite is $60.01 away: not promoted");
  pair.click();
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(pair.sent[0], ["/.netlify/functions/checkout", { product: "bundle-2", ref: "", apps: ["moderntex", "outbound-veil"] }]);
});

test("the picker: a cheap pair is sold too, and the next-app line skips an app already chosen", () => {
  const cheap = runPicker(["lenses", "legroom"]);
  assert.equal(cheap.buy.disabled, false);
  assert.equal(cheap.buy.textContent, "Buy these 2, $11.98");
  assert.ok(cheap.summary.textContent.startsWith("2 apps: ~~$14.98~~ $11.98, 20% off, you save $3.00."), cheap.summary.textContent);
  assert.match(cheap.summary.textContent, /Add Keyfeel \(\$9\.99\) for \$5\.50 more\./, "Lenses is taken, so the next cheapest is a $9.99 app");
});

test("the picker: the floor is said in plain words", () => {
  const floor = runPicker(["modernpaper", "lenses"]);
  assert.equal(floor.buy.textContent, "Buy these 2, $49.00");
  assert.ok(floor.summary.textContent.startsWith("2 apps: ~~$53.99~~ $49.00, the priciest app's price, you save $4.99."), floor.summary.textContent);
});

test("the picker: a triple shows 30% off, the dollars saved and what a fourth app adds", () => {
  const triple = runPicker(["moderntex", "outbound-veil", "vitae-plus"]);
  assert.equal(triple.buy.textContent, "Buy these 3, $52.48");
  assert.equal(triple.summary.textContent, "3 apps: ~~$74.97~~ $52.48, 30% off, you save $22.49. Add Lenses ($4.99) for $3.49 more.");
});

test("the picker: four or more are 30% off up to the Suite, and the Suite is promoted only when it is under $15 more", async () => {
  const cheap = runPicker(["legroom", "keyfeel", "panely", "lenses"]);
  assert.equal(cheap.buy.textContent, "Buy these 4, $24.47");
  assert.ok(cheap.summary.textContent.startsWith("4 apps: ~~$34.96~~ $24.47, 30% off, you save $10.49."), cheap.summary.textContent);
  assert.doesNotMatch(cheap.summary.textContent, /Suite/);
  cheap.click();
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(cheap.sent[0], ["/.netlify/functions/checkout", { product: "bundle-4", ref: "", apps: ["legroom", "keyfeel", "panely", "lenses"] }]);
  const near = runPicker(["modernpaper", "outbound-veil", "tapefolio", "vitae-plus"]);
  assert.equal(near.buy.textContent, "Buy these 4, $93.78");
  assert.match(near.summary.textContent, /you save \$40\.19\./);
  assert.match(near.summary.textContent, /The Suite, all eleven apps, is only \$6\.21 more\.$/);
  const exact = runPicker(["moderntex", "outbound-veil", "tapefolio", "modernpaper"]);
  assert.match(exact.summary.textContent, /only \$9\.71 more\./);
  const far = runPicker(["moderntex", "outbound-veil", "tapefolio", "keyfeel"]);
  assert.doesNotMatch(far.summary.textContent, /only \$/, "the Suite is more than $15 away: not promoted");
});

test("the picker: a selection whose price reaches the Suite's is sent to the Suite", async () => {
  const big = runPicker(["modernpaper", "outbound-veil", "tapefolio", "vitae-plus", "moderntex"]);
  assert.equal(big.buy.disabled, false);
  assert.equal(big.buy.textContent, "Buy the Suite, $99.99");
  assert.equal(big.summary.textContent, "5 apps come to $153.96 at list. At the Suite's $99.99 you get all eleven, saving $53.97.");
  big.click();
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(big.sent[0], ["/.netlify/functions/checkout", { product: "app-suite", ref: "" }]);
});

test("every set of two or more apps costs less than its apps bought alone, as the app pages say", () => {
  const { BUNDLE_SLUGS, PART_CENTS, SUITE_CENTS, bundleCents } = lib;
  let sets = 0;
  for (let mask = 1; mask < 1 << BUNDLE_SLUGS.length; mask++) {
    const parts = BUNDLE_SLUGS.filter((_, i) => mask & (1 << i));
    if (parts.length < 2) continue;
    sets++;
    const alone = parts.reduce((sum, p) => sum + PART_CENTS[p], 0);
    // All of them together is the Suite, not a bundle.
    const price = parts.length === BUNDLE_SLUGS.length ? SUITE_CENTS : bundleCents(parts);
    assert.ok(Number.isInteger(price) && price < alone, `${parts.join(" + ")} saves nothing`);
  }
  assert.equal(sets, 2 ** BUNDLE_SLUGS.length - BUNDLE_SLUGS.length - 1);
});
