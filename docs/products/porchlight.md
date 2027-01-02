# porchlight: store runbook

"porchlight" is the slug and code name. The product name is **Porchlight Security** ("for macOS" may stand beside it, never inside it: Apple trademark rules).
**On sale** since January 1, 2027, 18:15 Eastern: pages and guides listed, checkout open.

A macOS 26+ app that helps people spot scams. Free 7 days with no payment details, then $49 for one year for every Mac in
a household. One payment; it does not renew by itself. When the year ends, plus 14 days, the warning before you send and
the hourly look stop. App source: `~/Developer/Porchlight`.

Copy rules: never say or imply that it catches all scams, that something is safe, that it is antivirus, or that it is
constantly updated. About limits, say one line only (Ben, 2026-12-30): "No system is perfect, and it can miss something. Remember to double-check." No test scores and
no other hedging on public pages; the scores stay in the app's own docs.

## Pieces

| What | Where |
|---|---|
| Name, price, one-payment sentence | `netlify/lib/porchlight-product.mjs` |
| Keys and the paid-year record | `netlify/lib/porchlight-license.mjs` (matches `Sources/ShieldCore/License.swift`) |
| Renewed key for the app | `netlify/functions/porchlight-license.mjs` |
| Download, updates, success page data | `netlify/functions/porchlight-download.mjs` |
| Checkout entry | `netlify/functions/checkout.mjs`, `porchlight` |
| Delivery email | `netlify/functions/stripe-webhook.mjs`, `emailPorchlightPurchase` |
| Pages (`/buy/` and `/success/` stay noindex) | `site/porchlight/`, `/buy/`, `/success/` |
| Every release-day page edit | `scripts/porchlight_launch.py` |

Stays out of the Mac Suite and bundles (Ben, 2026-12-30). Also not in add-ons, buyer codes, friend discount, referral links, student discount or upsells.

## Netlify environment

- `PORCHLIGHT_LICENSE_PRIVATE_KEY`: the 32-byte seed, base64, of the key in use (the app repo's `scripts/new-license-keys.sh`).
- `PORCHLIGHT_PURCHASE_SECRET`: 32 random bytes, base64, from the same script. **Never change it**: it leads from a buyer's address to their record.
- `PORCHLIGHT_UPDATE_TOKEN`: the same token the release build puts in the app (sent as `X-App-Channel`).
- `PORCHLIGHT_OPEN`: must be exactly `true` for checkout to sell.
- Already set for other products: Stripe, Resend and `ALERT_EMAIL_TO`.

## Blobs stores

- `porchlight-files`: `<Name>-x.y.z.dmg` and `appcast.xml`.
- `porchlight-licenses`: `p/<purchase number>/<checkout session id>` -> `{ day, pi }`. No email address. Days count from
  2020-01-01 UTC. The paid-through day is worked out on each read: each order adds 365 days to the end of the one before,
  or to its own day if that has passed. A refunded or disputed order adds nothing (a key already issued still runs to its day).
- `porchlight-stats`: download counts (files served).
- Clicks on the trial button: `porch_trial_download` in `site/analytics.js`, `porchTrialDownloads` in `stats.mjs`.

The purchase number comes from `PORCHLIGHT_PURCHASE_SECRET` and the buyer's email address. The signing seed is separate, so
it can be replaced after a leak: records, `/recover/` and stacked years keep working, and installed copies get a key signed
with the new seed (the app must hold the new public key). A buyer who adds a year with a different email address gets a
separate record; to join them, move the order key by hand.

## Pages and guides

- `/porchlight/`, `/porchlight/buy/`, `/porchlight/success/`. Help has a stable address: `/porchlight/#help`.
- `/guides/i-think-i-was-scammed/`, `/guides/porchlight-getting-started/`, `/guides/porchlight-allow-the-warning/`,
  `/guides/porchlight-advanced-tools/`. Nothing on them depends on a key, so they stay open after a year ends.
- Privacy and scam guides (2027-01-02): `/guides/remove-personal-information-from-internet/`, `/guides/data-removal-services-vs-diy/`,
  `/guides/best-scam-protection-apps-mac/`, `/guides/protect-parents-mac-from-scams/`. Prices of other companies were read on their own pages
  on 2027-01-01. Reread them every few months.
- Pictures come from the app's own test screens with made-up data. Retake the ones on a page when its app screen changes.
- Every phone number, address and security step in the guides links its source. Reread those sources twice a year.
- Button names were compared with the app source at commit `15e5155` (2026-12-31).

## Order of steps to open the sale

The name (Porchlight Security) is settled. The app's own gates are in its `docs/release-gates.md`.
The repo is public: pushing the store branch, or step 2, is the moment the name becomes visible. The store branch must be merged and
live (still hidden, sale closed) before the update test and the real purchase, because both use its server functions and pages.

1. In the app repo: make the keys, put the public halves in `ReleaseKeys.swift`, back them up, set the seed, the purchase secret and the token in Netlify.
2. `python3 scripts/porchlight_launch.py --legal-only "Month D, YYYY"`: the privacy paragraph, the terms section and the security page row. They must be live **before** any
   build that sends counts reaches a customer. Read both texts in the script first.
3. Pass the release gates, build, and upload the DMG and appcast to `porchlight-files`.
4. If the Stripe account uses Managed Payments for apps, add `porchlight` to `STRIPE_MANAGED_PAYMENTS`.
5. Test (below), including one real purchase and refund.
6. `python3 scripts/porchlight_launch.py "Month D, YYYY"`: takes `noindex` off the product page and the four guides, and adds the app to the home
   page, products, pricing, footer, support topics, key recovery, changelog, guide lists, `llms.txt`, site chat notes, uptime checks, sitemap and
   chat links. Buy and success stay `noindex`. It changes no price, Suite, bundle or Stripe setting. If a page has moved on, it writes nothing and says where.
7. Run both test suites, look at the pages, open the PR, merge when green. Pages go live at 06:00 or 17:00 US Eastern.
8. Set `PORCHLIGHT_OPEN=true` once those pages are live. Then add `porchTrialDownloads` to the dashboard beside `vtTrialDownloads` in
   `scripts/traffic-dashboard/traffic_dashboard.py`, with that date as its first measured day.
9. Backend: the site chat learns the app at the next `bash scripts/deploy.sh --backend`. The chat is left off the Porchlight pages and its guides on
   purpose: people may paste a doubtful message, and an AI must not judge it. `site-tests/test_porchlight_launch.py` keeps it off.

`site-tests/test_porchlight_launch.py` fails when a page edit moves one of the script's anchors; fix the anchor in the script.

## How to test

- Code: `node --experimental-test-module-mocks --test netlify/tests/porchlight-*.test.mjs`. The vector in
  `netlify/tests/fixtures/porchlight-license-vector.json` uses a throwaway seed; the app's `License.swift` accepts it.
- Live, before opening: with `PORCHLIGHT_OPEN=true` for the test only, buy with a 100%-off promotion code. Check the email,
  success page, key in the app, "open with this key" link (many mail programs do not make custom links clickable; the
  success page has it too), download, `/recover/`, and `POST /.netlify/functions/porchlight-license`. A free order has no
  payment intent, so test a refund with a real paid order.

## Not decided

- Whether it should ever renew by itself. Today it does not. Changing that means the checkout entry, the refund and terms
  text, the pages, `PORCHLIGHT_ONE_TIME_LINE`, and webhook handling for renewals.

## Privacy and terms text

The drafts are `PRIVACY` and `TERMS` in `scripts/porchlight_launch.py`. Check them against the app before publishing: the update check sends the
app's version and update token; the key question starts 30 days before the year ends and also runs when the app thinks the paid day has passed.
