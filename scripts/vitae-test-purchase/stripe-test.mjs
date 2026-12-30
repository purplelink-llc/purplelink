// The two parts of the test-purchase server that must not be wrong, apart from it so they can be tested without a key.
// Tested in netlify/tests/vitae-test-purchase.test.mjs.

/** The only way out to Stripe: this run's test key, api.stripe.com, and no redirect to anywhere else. */
export function stripeOnly(key, realFetch) {
  if (!/^(sk|rk)_test_/.test(key)) throw new Error("not a Stripe test key");
  return async (url, opts = {}) => {
    if (new URL(url).origin !== "https://api.stripe.com") throw new Error("refused: not api.stripe.com");
    if (new Headers(opts.headers).get("authorization") !== `Bearer ${key}`) throw new Error("refused: not this run's Stripe test key");
    return realFetch(url, { ...opts, redirect: "error" });
  };
}

/** The first event whose object matches, over every page of a Stripe event list; null when there is none. */
export async function findEvent(stripe, query, match) {
  for (let after = ""; ;) {
    const { data, has_more } = await stripe(`events?limit=100&${query}${after && `&starting_after=${after}`}`);
    const event = data.find((e) => match(e.data.object));
    if (event) return event;
    if (!has_more || !data.length) return null;
    after = data.at(-1).id;
  }
}
