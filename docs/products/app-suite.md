# Purplelink Mac Suite

$59.99 once: ModernTex + Outbound Veil + Legroom + Keyfeel + Tapefolio + Vitae Plus for life. Added 2026-10-04 at $39
(three apps); Legroom joined and the price went to $49 on the Legroom launch branch (2026-10-05); Keyfeel joined and the
price went to $54 on the `keyfeel-store` branch (2026-10-07, see `keyfeel.md`); on 2026-10-07 the owner decided every app
price ends in .99, so the Suite became $59.99 (Outbound Veil $29.99, Legroom $9.99); Tapefolio joined on 2026-10-09 with
the price left at $59.99 by the owner's decision (see "Tapefolio joined" below and `tapefolio.md`).

## Lenses joins (2026-11-06), price unchanged
Lenses ($4.99, `lenses.md`) is the ninth Mac app, so the Suite is nine apps and Vitae Plus: ten parts in custom bundles, and
it stays $59.99 (Ben decided yes in chat on 2026-11-06). The custom bundles became percent tiers the same day (see "Custom bundles" below). The parts come to
$163.90 the first year (the Née list plus Lenses $4.99); the Suite and products pages round that to $164 and "Save 63%".
Past Suite buyers get Lenses at no charge: their `app-suite` session unlocks `lenses-download`; a bundle that names Lenses
is entitled through `bundleHasPart`. Lenses has no license key, trial or updater, so nothing key-shaped was added: the
Suite email says "ten things" and names the Lenses download, `/suite/success/` has a Lenses box that just offers the DMG,
and the `app-suite` REFUND_TEXT and its Terms sentence are unchanged. `bundle.js` carries `"lenses":499`.

## Née joins (2026-11-02, with the Née launch PR), price unchanged
Née ($14.99, `nee.md`) is the eighth Mac app, so the Suite is eight apps and Vitae Plus: nine parts in custom bundles, and
it stays $59.99 (Ben decided yes on 2026-11-02; the bundle prices were fixed then, and are percent tiers since 2026-11-06). The parts
come to $158.91 the first year (ModernTex $19.99, Outbound Veil $29.99, Legroom $9.99, Keyfeel $9.99, Tapefolio $29.99,
Panely $9.99, Summonly $9.99, Née $14.99, Vitae Plus $23.99); the Suite and products pages round that to $159.
`legroom-site.test.mjs` checks the rows against the shown total. Past Suite buyers get Née at no charge: their
`app-suite` session unlocks `nee-download` and an `NEE1` key (derived from the session id, so the success page, receipt
and `/recover/` agree). `inSuite` was removed from the `nee` entry in `netlify/lib/license.mjs` (the switch itself still
works for the next hidden app). A custom bundle that names Née is entitled through `bundleHasPart` in `nee-download.mjs`.

## Panely and Summonly joined (2026-10-12, prepared, not live), price unchanged
Panely ($9.99, `panely.md`) and Summonly ($9.99, `summonly.md`) are the sixth and seventh apps, so the Suite is seven apps and Vitae Plus, eight
parts in custom bundles, and stays $59.99 by Ben's decision (2026-10-11). The parts come to $143.92 the first year (the page rounds to $144; the
test `legroom-site.test.mjs` checks the rows against the shown total). Prepared on branch `new-apps/launch-day`, which must not merge before both
releases are published: it changes the Suite's entitlement, checkout line name, emails, success page and every page footer. Per-app terms sections
for Panely and Summonly are drafts for Ben to read. To do by hand: re-render `site/assets/og/mac-suite.png` from `_gen.html` (`?t=mac-suite`;
the kicker now says Eight Mac apps) and decide how the home dock shows ten products.

## Tapefolio joined (2026-10-09), price unchanged
Tapefolio ($29.99 once, `tapefolio.md`) is the sixth part and the Suite stays $59.99; `amount: 5999` in `checkout.mjs`
was not touched. The first-year parts now come to $123.95 (ModernTex $19.99, Outbound Veil $29.99, Legroom $9.99,
Keyfeel $9.99, Tapefolio $29.99, Vitae Plus counted at a round $24, as every earlier version of this note did). At the
$23.99 the Suite page lists beside Vitae Plus the exact sum is $123.94; both round to $124, which is what the page shows
(`netlify/tests/legroom-site.test.mjs` checks the rows against the shown total). The earlier $93.96 / $94 figures in the
history below were the five-app totals. Nobody who already bought the Suite at $39, $49, $54 or $59.99 pays more:
their `app-suite` session unlocks `tapefolio-download` and gets a Tapefolio key (the key comes from the buyer's address,
so a Suite buyer and a Tapefolio-only buyer with the same address get the same key). The Terms say so without naming a
price, and a refund is still "the full amount you paid". Everything that names the contents changed in the same branch:
`checkout.mjs` (line name), `stripe-webhook.mjs` and `purchases-recover.mjs` (the page "has six things", plus the
Tapefolio key and first-run note), `site/suite/*` (rows, card, FAQ, JSON-LD, success page and script), Terms, `llms.txt`,
the "Also in the Mac Suite" lines on the five app pages, the Vitae Plus page, the home and products Suite sentences
(now $124), `site/site.js` (promo text) and `site/assets/og/_gen.html`. Tapefolio is the only app that needs macOS 26 and
Apple silicon, so the Suite FAQ says so. **To do by hand:** re-render `site/assets/og/mac-suite.png` from `_gen.html`
(`?t=mac-suite`, 1200x630); it still says five apps. The Suite page also shows no Tapefolio icon (none exists yet).

## Why $59.99
(Written before Tapefolio joined: the parts then came to $93.96.) The 2026-10-07 .99 pricing decision moved Outbound Veil from $29 to $29.99, Legroom from $9 to $9.99 and the Suite from
$54 to $59.99. The parts now come to $93.96 for the first year (ModernTex $19.99, Outbound Veil $29.99, Legroom $9.99,
Keyfeel $9.99, Vitae Plus $24; the page rounds to $94). The contents did not change, so $54 buyers keep everything and
the Terms say only that the price changed. The history below is why it was $54, $49 and $39.

### Why $54 (history)
Keyfeel ($9.99 once) joined the Suite and the price rose by $5, so the parts came to $91.98 for the first year
(ModernTex $19.99, Outbound Veil $29, Legroom $9, Keyfeel $9.99, Vitae Plus $24; the page rounded to $92). Existing $39
and $49 buyers keep everything and get Keyfeel too: their `app-suite` sessions unlock `keyfeel-download`, and a refund
is "the full amount you paid", so the pages do not name a price there. Why it was $49 with four apps:

### Why $49 (history)
Legroom ($9 once) joined the Suite and the price rose by $10, so the parts now come to $81.99 for the first year
(ModernTex $19.99, Outbound Veil $29, Legroom $9, Vitae Plus $24; the page rounds to $82). Existing $39 buyers keep
everything and get Legroom too: their `app-suite` sessions unlock `legroom-download`, and a refund is "the full amount
you paid", so the pages do not name a price there. The history below is why it was $39.

### Why $39 (history)
At launch ModernTex was $10, so $10 + Outbound Veil $29 = $39 and the pitch was "the two paid apps, Vitae Plus for life included". ModernTex went to $19.99 on 2026-10-04: the parts now come to $48.99 plus Vitae Plus ($24 a year), $73 in the first year, so the Suite at $39 is a stronger deal than at launch. Raise it if it converts too easily.
Vitae Plus alone is $24 a year ($3 a month). At launch Vitae Plus had 0 subscribers, so including it costs no
existing revenue. Net per sale after Stripe fees: $37.57 (Outbound Veil alone nets $27.86, ModernTex $9.41).
No fake "regular price" and no countdown on the page: the separate prices shown are the real ones. The next price change touches: `amount` in checkout.mjs and its test, `#price`, the button texts, the deal and sum rows and
the JSON-LD offer in site/suite/index.html, the Terms section, llms.txt, site/products/index.html, the guide
/guides/best-academic-record-tracking-software/, site/assets/og/mac-suite.png (render from _gen.html), and this file.

## How it works
- Checkout: `app-suite` in `netlify/functions/checkout.mjs`, priced inline (`amount: 5999`), so there is no Stripe
  Price to create and no env var. Success path `/suite/success/`. Promotion codes are allowed like every product.
- Delivery: the session id is the bearer token, as for every Blobs-delivered product.
  - `moderntex-download.mjs`, `outbound-veil-download.mjs`, `legroom-download.mjs`, `keyfeel-download.mjs` and `tapefolio-download.mjs` accept `metadata.product` of their own key or `app-suite`.
  - `vitae-license.mjs ?session_id=` signs a Vitae Plus key for an `app-suite` session: the same v2 format, plan
    `lifetime`, exp 100 years out, id = sha256(session id)[0:16]. The shipped Vitae app verifies any plan string and
    refreshes only inside the last 10 days of a key, so it never calls refresh for these. No app change was needed.
    `manage` and `refresh` return 404 for these keys (no subscription behind them).
- Email: `stripe-webhook.mjs` lists `app-suite` in BLOB_DELIVERED_PRODUCTS, so the buyer gets the suite page link and
  a fresh ModernTex license key (MTX1-...); the email says the page has six things (five downloads and the Vitae key), carries the Keyfeel and Tapefolio keys and the Keyfeel Input Monitoring note and the Tapefolio first-run note. Duplicate Stripe deliveries are deduped as for the other products.
- Recovery: `/recover/` (purchases-recover.mjs) re-sends the suite page link and a new ModernTex key;
  `/vitae/plus/recover/` (vitae-license.mjs recover) also includes lifetime keys found by the email on the session.
- Dashboard: origin/main already maps `app-suite` to its own "Mac Suite" line (sales.mjs, traffic_dashboard.py); nothing to add here.
- Pages: `/suite/` (product), `/suite/success/` (noindex; the ModernTex, Outbound Veil, Legroom, Keyfeel and Tapefolio downloads and the Vitae
  key, fetched independently so one failure never hides the others), Terms section, cross-links from Outbound Veil,
  Vitae Plus, Legroom and /products/. Legroom's Terms say "updates to the version you bought" (no major-version promise),
  and the Suite page repeats that for Legroom while keeping "forever" for ModernTex and Outbound Veil and "all updates" for Keyfeel and Tapefolio.

## Known gap
Vitae's Settings tab labels any non-annual plan "$3 a month" (changing to $2.99 with the next Vitae release) (PlusSettingsTab.swift line 27), so a Suite key shows a
price next to the plan until Vitae ships a small update that handles `plan == "lifetime"`. The success page says to
ignore it. The key works regardless.

## Tests
`node --experimental-test-module-mocks --test netlify/tests/{checkout,vitae-license,purchases-recover,suite-entitlement,suite-webhook,legroom-download,legroom-site,keyfeel-download,keyfeel-site,tapefolio-download,tapefolio-license,tapefolio-site}.test.mjs`.
One test in purchases-recover.test.mjs ("answers the same whether or not anything matched") fails on Node 26 before and
after this change: the test signs ModernTex keys with a random private key paired to the real public key, and Node 26
rejects that JWK. It passes on Node 22.

## Go-live checklist (owner)
1. Push to main (a push deploys). The Suite itself needs no env var or Stripe object; Legroom's are in `legroom.md` and
   Keyfeel's in `keyfeel.md`, Tapefolio's in `tapefolio.md`. Do not deploy the Tapefolio branch before Tapefolio is ready
   to release: it changes the Suite copy and its success page at once.
2. One real purchase on the live site, then a refund: check the success page shows the five downloads and the keys, the
   email arrives with a working ModernTex key, and the Vitae key activates in Vitae.
3. Optional: a Vitae update labeling the lifetime plan.


## Custom bundles (added 2026-10-11)

**Percent tiers (Ben, 2026-11-06), replacing the fixed $34.99 and $44.99 of 2026-10-11.** Any 2 parts are 25% off their combined
own prices, any 3 are 40% off, whichever parts. Price in cents is `Math.round(sumOfPartCents * (100 - percent) / 100)` from
`PART_CENTS` and `bundleCents()` in `netlify/lib/bundles.mjs` (ModernTex + Outbound Veil: $49.98 becomes $37.49; Lenses +
Legroom: $14.98 becomes $11.24). The ten parts are the nine apps and a lifetime Vitae Plus key (counted at its first-year
$23.99); all ten stays the Suite at $59.99, and there is no pick 4 or 5. The picker on `/suite/` shows the separate total
struck through, the dollar saving and, at two picks, what a third app would add; at four or more it offers the Suite and
says plainly when the chosen apps cost less on their own. A percent off is always cheaper than buying separately, so the
old "pick different parts" block is gone. Product keys `bundle-2` and `bundle-3` are unchanged, so delivery, licenses,
webhook and reports are unaffected. Buyer codes and the friend discount still never apply to bundles; a Stripe promotion
code applies on top of the bundle amount. A bundle recovery email states the session's own amount, else the percent off.

**Rule 2026-12-19 (Ben, "20%/30%, 4+ capped at $99.99"; PR after 1370).** Any 2 parts 20% off, any 3 30% off, any 4 to 10 30% off but never more than $99.99 (product key `bundle-4`, 4 to 10 parts); all eleven is the Suite. Price = `max(priciest part, min(sum x (1 - discount), 9999 for 4+))`. The picker shows the dollar saving, what the cheapest missing app would add, and promotes the Suite only when it is under $15 more; a selection whose price reaches $99.99 is sent to the Suite. Replaces 25%/40%/Suite for 4+.

**Price floor (Ben, 2026-12-19, narrow version; replaces the "others at half" floor of PR 1368).** `bundleCents()` returns the larger of the tier
price and the priciest part's own price, so a cheap add-on never makes a bundle cheaper than the big app alone (ModernPaper + Lenses $49.00,
was $40.49). The Suite ($99.99) is unchanged.
Older bundle sales were the fixed prices; for a causal read, split on 2026-11-06 (`scripts/log_change.py`).

- **Price analysis:** `docs/growth-briefs/custom-bundle-pricing-2026-10-11.md` (git-ignored; model in `custom-bundle-model-2026-10-11.py`).
  Rules: every bundle costs more than the dearest single app ($29.99); price against the dearest combination, not the average; the Suite
  stays the best value; cheap pairs stay cheaper apart. Read after 60 days, change a price only on 30 or more bundle checkout clicks.
- **Code:** `netlify/lib/bundles.mjs` (table, parsing, `entitledParts`), products `bundle-2` and `bundle-3` in `checkout.mjs` (client sends only
  `apps`; Stripe metadata `product` and `apps`), the five `*-download.mjs` doors and `vitae-license.mjs` accept a bundle that names their part,
  `licenseKeysForSession(product, sid, { apps })` issues only the chosen apps' keys (the same keys the Suite gets for that session),
  `purchase-license.mjs` returns `parts` so `/suite/success/` (`success.js`) hides the rest, and the purchase and recovery emails name the parts.
- **Page:** `site/suite/bundle.js` and `bundle.css`; its price table is checked against the server's in `netlify/tests/custom-bundles.test.mjs`.
- **Reading the ModernTex price checkpoint (2026-11-08):** a bundle that includes ModernTex is not a ModernTex order in `product_funnel.json`;
  count it as one when reading the checkpoint.
- **Vitae Plus lifetime** is a standing commitment with no later revenue; the Suite already carries it.

## ModernPaper joins (2026-11-27), Suite to $99.99

- ModernPaper ($49 alone, key prefix MP1) is now a Suite and bundle part: eleven parts, parts total $212.90 (shown as "$213"), Suite
  $99.99, "Save 53%" (`Math.floor(((sum - SUITE) / sum) * 100)` from `PART_CENTS`). Suite was $59.99 before; the price change applies
  to new orders only.
- Suite buyers get an MP1 key and a download button (receipt email, `/suite/success/`, `/recover/`), as Née does. The
  `modernpaper-download` door accepts `app-suite` and any bundle naming `modernpaper`.
- For a causal read, split Suite sales on 2026-11-27 (`scripts/log_change.py`).
- Details: `docs/products/modernpaper.md`.

## Upgrade from a single-app order (2027-01-01, roadmap Q6)

A Legroom buyer's success page offers the Suite for $99.99 less what that order paid ($90.00 after a $9.99 order).
`site/suite-upgrade-offer.js` asks `suite-upgrade-offer.mjs` for the price and posts `{ product: "app-suite",
upgrade_session: "cs_..." }` to checkout, which reads the order from Stripe again and sets the price itself.

- **Which apps:** `SESSION_UPGRADES` in `netlify/lib/suite-upgrade.mjs`. An app joins at 20 trial downloads (Ben's
  rule); add its slug there, and the `data-suite-upgrade` slot and script tag to its success page.
- **What is credited:** the amount paid in USD, less tax and any partial refund, never above the app's own price. Free
  orders, refunded or disputed orders and orders with a second app added at checkout get no offer.
- **Once per order:** the same reservation and used record as the ModernTex key upgrade (store `suite-upgrades`).
- **Refunds:** if a buyer upgrades and then asks for the first order's refund, the Suite stays at the lower price. Check
  the buyer's other orders before refunding a Legroom order; an upgrade session carries `metadata.upgrade_from`.
