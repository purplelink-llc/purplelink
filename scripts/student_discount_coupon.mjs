#!/usr/bin/env node
// Student discount coupons (Ben, 2026-12-07). Run from a Netlify-linked checkout in live mode.
//   STUDENT_30        30% off one single Mac app, once, no end date
//   STUDENT_SUITE_50  $50 off the $99.99 Mac Suite (so $49.99, half price), once, no end date
// Each confirmed student gets their own one-purchase promotion code on each coupon from
// netlify/functions/student-discount.mjs; this script makes no promotion code. Until STUDENT_30 exists, /students/
// answers "paused" and sends no email.
//
//   node scripts/student_discount_coupon.mjs --dry-run           test mode, create nothing
//   node scripts/student_discount_coupon.mjs                     test mode (keychain stripe-test-secret)
//   node scripts/student_discount_coupon.mjs --live --dry-run    live mode, check only
//   node scripts/student_discount_coupon.mjs --live              live mode
//   ... --replace                                                also delete and remake a coupon whose product list
//                                                                is out of date, only while it has no redemptions
//                                                                and no active promotion codes
//
// Live mode follows checkout (netlify/lib/stripe-account.mjs): while STRIPE_NEW_ACCOUNT is on, the coupons are made
// on the new account, with the `_NEW` Price ids.
//
// 1. Fixed products: one per single app in APP_PRODUCT_SLUGS plus the Suite (lookup keys app_<slug>, tax code
//    txcd_10202000, as scripts/black_friday_promo_code.mjs made the first seven). Missing ones are created.
// 2. STUDENT_30 applies_to those app products plus the env-Price apps' products (Outbound Veil, Legroom, Lenses).
//    Bundles, the Suite, add-ons and every non-app product are left out, so the code is refused there.
// 3. STUDENT_SUITE_50 applies_to the Suite product only.
// A coupon's product list cannot change later: a mismatch stops the script unless --replace is given.
// The key is never printed.
import { execFileSync } from "node:child_process";
import { APP_PRODUCT_SLUGS, SUITE_PRODUCT_SLUG, appLookupKey } from "../netlify/lib/app-products.mjs";
import { COUPON_ID, PERCENT, SUITE_AMOUNT_OFF, SUITE_COUPON_ID } from "../netlify/lib/student-discount.mjs";

const argv = process.argv.slice(2);
const live = argv.includes("--live");
const dry = argv.includes("--dry-run");
const replace = argv.includes("--replace");

const PURPOSE = "student-discount";
// Catalog amounts and names (netlify/functions/checkout.mjs PRODUCT_CATALOG); checked against the catalog below.
const APPS = {
  moderntex: ["ModernTex for macOS", 1999], keyfeel: ["Keyfeel for macOS", 999], tapefolio: ["Tapefolio for macOS", 2999],
  lenscrib: ["Lenscrib for macOS", 1999], nee: ["Née for macOS", 1499], panely: ["Panely for macOS", 999], summonly: ["Summonly for macOS", 999],
  modernpaper: ["ModernPaper for macOS", 4900],
};
const TAX_CODE = "txcd_10202000";
const ENV_PRICE_APPS = ["STRIPE_PRICE_OUTBOUND_VEIL", "STRIPE_PRICE_LEGROOM", "STRIPE_PRICE_LENSES"];

function sh(cmd, args) {
  try { return execFileSync(cmd, args, { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim(); } catch { return ""; }
}
const netlifyEnv = (name) => sh("netlify", ["env:get", name, "--context", "production"]);
const keychain = (service) => sh("security", ["find-generic-password", "-a", "purplelink", "-s", service, "-w"]);
const real = (value, shape) => (shape.test(value) ? value : "");
const FLAG_ON = new Set(["on", "1", "true", "all", "yes"]);
const newAccount = live && FLAG_ON.has((process.env.STRIPE_NEW_ACCOUNT || netlifyEnv("STRIPE_NEW_ACCOUNT")).trim().toLowerCase());
const KEY_SHAPE = /^(sk|rk)_(live|test)_/;
function findKey() {
  if (!live) return keychain("stripe-test-secret");
  if (newAccount) {
    return real(process.env.STRIPE_SECRET_KEY_NEW || "", KEY_SHAPE)
      || real(keychain("stripe-live-secret-new"), KEY_SHAPE)
      || real(netlifyEnv("STRIPE_SECRET_KEY_NEW"), KEY_SHAPE);
  }
  return real(process.env.STRIPE_SECRET_KEY || "", KEY_SHAPE)
    || real(keychain("stripe-live-secret"), KEY_SHAPE)
    || real(netlifyEnv("STRIPE_SECRET_KEY"), KEY_SHAPE);
}
function priceId(base) {
  const name = newAccount ? `${base}_NEW` : base;
  return { name, id: real((process.env[name] || (live ? netlifyEnv(name) : "")).trim(), /^price_/) };
}

const key = findKey();
const mode = live ? (newAccount ? "live, new account" : "live, old account") : "test";
if (!(live ? /^(sk|rk)_live_/ : /^(sk|rk)_test_/).test(key)) {
  console.error(`No ${live ? "live" : "test"} Stripe key found for ${mode}. Nothing was sent.`);
  process.exit(2);
}

async function api(method, path, form) {
  const r = await fetch(`https://api.stripe.com/v1${path}`, {
    method,
    headers: { Authorization: `Bearer ${key}`, ...(form ? { "content-type": "application/x-www-form-urlencoded" } : {}) },
    body: form ? new URLSearchParams(form).toString() : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(`Stripe ${r.status} ${j?.error?.message || ""}`.trim());
    err.status = r.status;
    err.param = j?.error?.param || "";
    throw err;
  }
  return j;
}
const productOf = (price) => (typeof price.product === "string" ? price.product : price.product?.id);

// The fixed product for one slug: the existing lookup Price's product, or a new product and Price (dry run: null).
async function fixedProduct(slug, name, cents, existing) {
  const have = existing[appLookupKey(slug)];
  if (have) {
    if (!have.active || have.unit_amount !== cents || have.currency !== "usd" || have.type !== "one_time") {
      throw new Error(`Price ${have.id} (${appLookupKey(slug)}) does not match ${cents} USD one-time. Fix it in Stripe first.`);
    }
    console.log(`${slug}: product ${productOf(have)} (exists)`);
    return productOf(have);
  }
  if (dry) { console.log(`${slug}: would create product "${name}" (${TAX_CODE}) and Price ${appLookupKey(slug)} at ${cents}`); return null; }
  const product = await api("POST", "/products", {
    name, tax_code: TAX_CODE, "metadata[app_slug]": slug, "metadata[purpose]": "fixed-app-product",
  });
  const price = await api("POST", "/prices", {
    product: product.id, currency: "usd", unit_amount: String(cents), lookup_key: appLookupKey(slug), "metadata[app_slug]": slug,
  });
  console.log(`${slug}: created product ${product.id}, price ${price.id}`);
  return product.id;
}

// Make the coupon `id` from `form` limited to `wanted`, or check the one that exists. --replace remakes an out-of-date
// one only while nobody holds or has used a code on it (deleting a coupon voids its promotion codes).
async function ensureCoupon(id, form, wanted, matches) {
  let coupon = null;
  try { coupon = await api("GET", `/coupons/${id}?expand[]=applies_to`); } catch (e) { if (e.status !== 404) throw e; }
  if (coupon) {
    const have = [...(coupon.applies_to?.products || [])].sort();
    const same = have.length === wanted.length && have.every((p, i) => p === wanted[i]);
    if (coupon.valid && matches(coupon) && same) { console.log(`coupon ${id}: exists and matches`); return; }
    const why = `valid ${coupon.valid}, products ${have.join(",") || "none"}, want ${wanted.join(",")}`;
    if (!replace) throw new Error(`Coupon ${id} exists but does not match (${why}). Run again with --replace.`);
    const promos = (await api("GET", `/promotion_codes?coupon=${encodeURIComponent(id)}&active=true&limit=10`)).data || [];
    if ((coupon.times_redeemed || 0) > 0 || promos.length) {
      throw new Error(`Coupon ${id} has ${coupon.times_redeemed || 0} redemptions and ${promos.length} active codes; not replacing it.`);
    }
    if (dry) { console.log(`would delete coupon ${id} (${why}) and make it again`); }
    else { await api("DELETE", `/coupons/${id}`); console.log(`deleted out-of-date coupon ${id} (no redemptions, no active codes)`); }
  }
  if (dry) { console.log(`would create coupon ${id}: ${JSON.stringify(form)}, ${wanted.length} products`); return; }
  const body = { id, duration: "once", "metadata[purpose]": PURPOSE, ...form };
  wanted.forEach((p, i) => { body[`applies_to[products][${i}]`] = p; });
  await api("POST", "/coupons", body);
  console.log(`created coupon ${id}`);
}

async function main() {
  console.log(`mode: ${mode}${dry ? " (dry run)" : ""}${replace ? " (replace)" : ""}`);

  // The names and amounts here must match the checkout catalog, or checkout would refuse the fixed products.
  globalThis.Netlify ??= { env: { get: () => "" } };
  const { PRODUCT_CATALOG } = await import("../netlify/functions/checkout.mjs");
  for (const slug of APP_PRODUCT_SLUGS) {
    const e = PRODUCT_CATALOG[slug];
    if (!APPS[slug] || !e || e.amount !== APPS[slug][1] || e.name !== APPS[slug][0]) {
      throw new Error(`${slug}: script says ${JSON.stringify(APPS[slug])}, catalog says ${e?.name} ${e?.amount}. Fix the script.`);
    }
  }
  const suite = PRODUCT_CATALOG[SUITE_PRODUCT_SLUG];
  // $50 off is half price only at $99.99; a new Suite price needs a new coupon amount.
  if (!suite || suite.amount !== 9999) throw new Error(`The Suite is ${suite?.amount} cents, not 9999. Fix SUITE_AMOUNT_OFF first.`);

  // 1. Fixed products and their lookup Prices.
  const q = new URLSearchParams();
  for (const slug of [...APP_PRODUCT_SLUGS, SUITE_PRODUCT_SLUG]) q.append("lookup_keys[]", appLookupKey(slug));
  q.set("limit", "20");
  const existing = {};
  for (const p of (await api("GET", `/prices?${q}`)).data || []) existing[p.lookup_key] = p;
  const products = [];
  for (const slug of APP_PRODUCT_SLUGS) {
    const id = await fixedProduct(slug, APPS[slug][0], APPS[slug][1], existing);
    if (id) products.push(id);
  }
  const suiteProduct = await fixedProduct(SUITE_PRODUCT_SLUG, suite.name, suite.amount, existing);

  // Apps that already sell through an env Price keep that Price's product.
  for (const base of ENV_PRICE_APPS) {
    const { name, id } = priceId(base);
    if (!id) {
      if (!live) { console.log(`${name}: not set in test mode, left out of the test coupon`); continue; }
      throw new Error(`${name} is not set in Netlify production.`);
    }
    const price = await api("GET", `/prices/${encodeURIComponent(id)}`);
    if (!price.active || !productOf(price)) throw new Error(`${name} (${id}) is inactive or has no product.`);
    products.push(productOf(price));
    console.log(`${name}: product ${productOf(price)}`);
  }
  const wanted = [...new Set(products)].sort();
  // A coupon with no product list applies to everything (bundles, Paper Review), so never make one.
  const expected = APP_PRODUCT_SLUGS.length + (live ? ENV_PRICE_APPS.length : 0);
  if (!dry && wanted.length !== expected) throw new Error(`Found ${wanted.length} app products, expected ${expected}. Nothing more was made.`);
  if (!dry && (wanted.length === 0 || !suiteProduct)) throw new Error("Missing products: a coupon with no product list would apply to everything.");
  if (suiteProduct && wanted.includes(suiteProduct)) throw new Error("The Suite product is in the app list. Nothing more was made.");

  // 2. STUDENT_30, 3. STUDENT_SUITE_50.
  await ensureCoupon(COUPON_ID, { name: "Student, 30% off", percent_off: String(PERCENT) }, wanted,
    (c) => c.percent_off === PERCENT);
  await ensureCoupon(SUITE_COUPON_ID, { name: "Student, Mac Suite half off", amount_off: String(SUITE_AMOUNT_OFF), currency: "usd" },
    suiteProduct ? [suiteProduct] : [], (c) => c.amount_off === SUITE_AMOUNT_OFF && c.currency === "usd");
}

main().catch((e) => { console.error(e.message); process.exit(1); });
