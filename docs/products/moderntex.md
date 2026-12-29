# ModernTex — paid macOS app, live status

ModernTex is sold on purplelink.llc/moderntex for **$19.99 one-time**, all updates included forever (it was $10 until 2026-10-04).

## Stripe (live mode)

| Item | Value |
|---|---|
| Product | `prod_VCVCqJD98UKu3t` (ModernTex) |
| Price | $19.99 USD, one-time, set inline in `checkout.mjs` (`amount: 1999`); no Stripe Price object or env var. Until 2026-10-04 it was $10.00 (`price_1UC6BrJkzNxf3fKqjQwyoJqe`, `STRIPE_PRICE_MODERNTEX`, both now unused) |
| Updates | All updates included forever, including future major versions (Ben, 2026-10-04) |
| Product key | `moderntex` in `netlify/functions/checkout.mjs` |
| Success page | `/moderntex/success/?session_id=cs_…` (`site/moderntex/success.js`) |

## Delivery

`netlify/functions/moderntex-download.mjs` streams from the private `moderntex-files`
Netlify Blobs store. Two doors:

- **Buyers:** `?session_id=cs_…` (list) and `&file=ModernTex-x.y.z.dmg`. The function
  checks the session on our Stripe account is paid and carries `metadata.product=moderntex`.
  The list always offers the newest DMG in the store.
- **Free trial (public, since 1.0.2):** `?trial=1` streams the newest
  `ModernTex-Trial-x.y.z.dmg`, no session, 20 downloads per IP per day. The trial
  edition is the same source built with `MODERNTEX_EDITION=trial`: seven days from
  first launch (Keychain + Application Support, earliest wins), then `TrialExpiredView`
  replaces the window. It ships with NO Sparkle feed, so it cannot update into the
  paid app, and its filename matches neither the buyer list nor the appcast.
  Cut it with `MODERNTEX_VERSION=x.y.z MODERNTEX_EDITION=trial scripts/build-release.sh`
  after the paid release of the same version. The site fires `trial_download`
  on the link click; `stats.mjs` counts it.
- **In-app updates (Sparkle):** `?feed=1` and `?update=ModernTex-x.y.z.dmg`, requiring
  the header `X-ModernTex-Channel: <MODERNTEX_UPDATE_TOKEN>` (Netlify env, production).
  ModernTex's `build.sh` compiles that token into the app (`MTUpdateChannelToken` in
  Info.plist) and `UpdaterService` sends it on every Sparkle request. It keeps the update
  channel off the open web; it is not a licence check.

Nothing under `site/moderntex/` is a binary. `/moderntex/download/*` and
`/moderntex/appcast.xml` 301 to the product page (they were public for a few hours on
2026-09-04 before the paywall).

## Buyer email

`stripe-webhook.mjs` emails every ModernTex (and kit) buyer the success-page link from
`orders@purplelink.llc` via Resend (`RESEND_API_KEY`, the sending-only "purplelink-netlify" key in the Resend dashboard), reply-to ben@purplelink.llc, because
Stripe's receipt carries no download link. A send failure alerts the operator
(`ALERT_EMAIL_TO` = ben@purplelink.llc) with the link to forward by
hand; it never changes the webhook's 200 to Stripe.

## Follow-up emails

After delivery, `stripe-webhook.mjs` posts `{session_id, email, product: "moderntex"}`
to the backend's `/lifecycle/register` (same `x-webhook-secret` as register-token).
That seeds `customer_lifecycle_dict` with `product: "moderntex"`, and the daily
`lifecycle_email_sweep` sends two emails from `backend/latextools/delivery.py`:
`html_lifecycle_mtx_tips` on day 3 and `html_lifecycle_mtx_before_submit` on day 21
(links carry `utm_campaign=mtx-d3` / `mtx-d21`). There is no win-back. The shared
lifecycle unsubscribe applies, and the privacy page describes the sequence.
A failed register is logged in the function log, not alerted: the buyer
already has the key. Needs both deploys (`deploy.sh` and `deploy.sh --backend`).

Trial sign-ups: after a trial-download click, `/moderntex/` reveals an optional
email form (`[data-trial-signup]` in `site.js`) that posts to the public
`/lifecycle/trial` (rate-limited per IP, honeypot `website`). It stores
`customer_lifecycle_dict["trial:<email>"]` with `product: "moderntex-trial"`,
sends `html_lifecycle_trial_setup` at once, and the sweep sends
`trial_features` (day 4) and `trial_ending` (day 6). A ModernTex purchase from
the same address marks the trial entry finished (`converted_at`), which also
gives a trial-to-paid count. Campaign tags: `mtx-trial-1`, `-4`, `-6`.

## Releasing a version

From the ModernTex repo, on a clean commit:

```
MODERNTEX_VERSION=1.0.2 scripts/build-release.sh          # stages, does not publish
MODERNTEX_VERSION=1.0.2 MODERNTEX_EDITION=trial scripts/build-release.sh   # then the trial
scripts/publish-release.sh 1.0.2                            # then, after testing the staged DMG
```

It builds universal, signs (notarizes when the `moderntex` notarytool profile exists),
signs the appcast with the keychain EdDSA key, and uploads the DMG plus `appcast.xml`
to the Blobs store via `netlify blobs:set`. Update the version text on
`site/moderntex/index.html` and the changelog, then `bash scripts/deploy.sh`.

## Trial counts (from 3.6.0 beta 2; public 3.5.x sends none)

A trial copy sends two anonymous counts to `/.netlify/functions/track` (Ben's yes, 2026-12-08): `app_first_launch`
once, in the launch that starts the trial, and `app_trial_screen` at most once a UTC day while the expired-trial
screen is open. Body `{t, m: "moderntex:<version>", h: "app"}`, plain `ModernTex` user agent; the Setapp edition and
any bundle id other than `com.moderntex.app` never send (`TrialPing`, `TrialPingSender` in the ModernTex repo).
`stats.mjs` counts them per day as `appFirstLaunches` and `appTrialScreen`, apart from every site series.
`appFirstLaunches` counts new installs that start a trial, buyers who download before entering a key included.

- **Release rule:** the privacy page's "ModernTex trial counts" paragraph (`/privacy/#moderntex-trial-counts`) must be
  live on purplelink.llc before any build carrying the counts is published, beta or public.
- **Check after a deploy:** post `{"t":"app_first_launch","m":"moderntex:0.0.0","h":"app"}` once; version 0.0.0 is
  stored but never counted.

## Rotating the update token

```
netlify env:set MODERNTEX_UPDATE_TOKEN <new> --context production --force
```

then redeploy the site AND cut a new app release (older installs keep the old token and
stop seeing updates, so rotate only when you must).

## Lost keys

`/recover/` posts an email address to `netlify/functions/purchases-recover.mjs`,
which lists paid Checkout Sessions for that address in Stripe
(`customer_details[email]`, as typed and lower-cased), keeps ModernTex and kit
purchases, and emails that address a newly minted key
(`issueModernTexLicense`, exported from `stripe-webhook.mjs`) plus the latest
ModernTex download page and each kit's download page. Same answer for every
address; 3 requests per address and 20 per IP per UTC day (Blobs
`rate-limits`). Tests: `node --experimental-test-module-mocks --test netlify/tests/*.test.mjs`
(run `npm install` first).

## Seats for labs and departments (2026-10-11)

Product key `moderntex-seats` in `netlify/functions/checkout.mjs`; pricing in `netlify/lib/seats.mjs` (5 seats $13.99 each, 10 $12.49,
15 $11.49, 20 $10.49, 25 to 500 at $9.99; counts of 1 to 4 and anything else are refused, the client never sends a price). The order is one Stripe
line item with `quantity = seats` and `metadata[seats]`; promotion codes work as for a single copy. Keys: `issueModernTexLicense(sessionId, index)`
derives seat *i*'s nonce from `nonce|moderntex|<session>|<i>`, so the success page, the email and the recovery email always show the same
keys and a single copy's key is unchanged. Nothing is stored. The success page is the ordinary `/moderntex/success/`, which lists every key
with Copy all and a CSV download. No activation count exists, as for a single copy (keys verify offline). The picker is on `/moderntex/#departments`
(`site/moderntex/seats.js` carries the same table; `netlify/tests/moderntex-seats.test.mjs` fails if the two differ).
To test live: create a 100%-off promotion code in Stripe, buy 5 seats with it, and check the email, the success page and `/recover/`.

- Opt-in beta channel (`--beta`): see `docs/products/sparkle-beta-channel.md`. First release after 3.2.0 carries the setting.
