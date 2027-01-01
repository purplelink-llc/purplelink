/**
 * A fixed Stripe product for each single Mac app whose price is set inline in checkout (Black Friday 2026).
 *
 * Inline prices (`price_data[product_data]`) make a new Stripe product on every session, so a coupon cannot be limited
 * to "the Mac apps": there is no product id to list in `applies_to`. scripts/black_friday_promo_code.mjs makes one
 * product per app (tax code txcd_10202000 on the product, for Managed Payments) and one Price on it with lookup_key
 * `app_<slug>` at the app's own price. Checkout finds those Prices by lookup key (short in-memory cache, as
 * addons.mjs does) and sends `price_data[product]` instead of `price_data[product_data]`. The amount still comes from
 * the catalog in checkout.mjs; the Price only names the product, and it must match that amount to be used.
 *
 * ModernPaper and the Mac Suite joined on 2026-12-07 (student discount); scripts/student_discount_coupon.mjs makes theirs.
 * Apps with an env Price (Legroom, Lenses) already have a fixed product and are not listed here. Penpause's amount is in
 * the catalog since 2027-01-01, and productOfPrice() below reads its product from its env Price.
 * Any lookup failure, a missing Price or an amount mismatch gives null, and the checkout is exactly what it was.
 */
export const APP_PRODUCT_SLUGS = Object.freeze(["moderntex", "keyfeel", "tapefolio", "lenscrib", "nee", "panely", "summonly", "modernpaper"]);
// The Mac Suite has a fixed product too (student Suite coupon, 2026-12-07), kept out of APP_PRODUCT_SLUGS so the
// single-app coupons (BLACKFRIDAY26, STUDENT_30) never list it.
export const SUITE_PRODUCT_SLUG = "app-suite";
export const FIXED_PRODUCT_SLUGS = Object.freeze([...APP_PRODUCT_SLUGS, SUITE_PRODUCT_SLUG]);
const LOOKUP_RE = /^app_([a-z0-9-]+)$/;
const CACHE_MS = 5 * 60 * 1000;

export const appLookupKey = (slug) => `app_${slug}`;

let cache = { at: 0, key: "", map: null };
const priceProducts = new Map(); // `${key}:${priceId}` -> { at, product }
export function resetAppProductCache() { cache = { at: 0, key: "", map: null }; priceProducts.clear(); }

/**
 * The fixed Stripe product id for a single Mac app sold at `cents`, or null. Never throws. `fetchFn` is injectable
 * for tests. The cache is per secret key, so a switch between Stripe accounts never reuses the other account's ids.
 */
export async function appProductId(secretKey, slug, cents, { fetchFn = fetch, now = Date.now() } = {}) {
  try {
    if (!secretKey || !FIXED_PRODUCT_SLUGS.includes(slug) || !Number.isInteger(cents) || cents <= 0) return null;
    if (!cache.map || cache.key !== secretKey || now - cache.at > CACHE_MS) {
      const q = new URLSearchParams();
      for (const s of FIXED_PRODUCT_SLUGS) q.append("lookup_keys[]", appLookupKey(s));
      q.set("limit", "20");
      const r = await fetchFn(`https://api.stripe.com/v1/prices?${q}`, {
        headers: { Authorization: `Bearer ${secretKey}` },
        signal: AbortSignal.timeout(3000),
      });
      if (!r.ok) return null;
      const list = await r.json();
      const map = {};
      for (const price of list?.data || []) {
        const m = LOOKUP_RE.exec(price?.lookup_key || "");
        if (!m || !FIXED_PRODUCT_SLUGS.includes(m[1])) continue;
        const product = typeof price.product === "string" ? price.product : price.product?.id;
        if (price.active !== true || price.currency !== "usd" || price.type !== "one_time" || !/^prod_/.test(product || "")) continue;
        map[m[1]] = { product, cents: price.unit_amount };
      }
      cache = { at: now, key: secretKey, map };
    }
    const hit = cache.map[slug];
    return hit && hit.cents === cents ? hit.product : null;
  } catch (_) {
    return null;
  }
}

/**
 * The product a saved Price belongs to, or null. For an app whose amount is in the catalog but whose coupons are limited
 * to the product of its old Price. Never throws: null means the checkout uses an inline product at the same amount.
 */
export async function productOfPrice(secretKey, priceId, { fetchFn = fetch, now = Date.now() } = {}) {
  try {
    if (!secretKey || !/^price_\w+$/.test(priceId || "")) return null;
    const id = `${secretKey}:${priceId}`;
    const hit = priceProducts.get(id);
    if (hit && now - hit.at <= CACHE_MS) return hit.product;
    const r = await fetchFn(`https://api.stripe.com/v1/prices/${priceId}?expand[]=product`, {
      headers: { Authorization: `Bearer ${secretKey}` },
      signal: AbortSignal.timeout(3000),
    });
    if (!r.ok) return null;
    const product = (await r.json())?.product;
    if (product?.active !== true || !/^prod_/.test(product.id || "")) return null;
    priceProducts.set(id, { at: now, product: product.id });
    return product.id;
  } catch (_) {
    return null;
  }
}
