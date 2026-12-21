# Vitae: many downloads, almost no revenue (diagnosis, 2026-12-19)

Short answer: no counting or checkout bug explains it, but "zero is expected" is too comfortable. Vitae is a free
app with an optional Vitae Plus subscription ($2.99 a month or $23.99 a year, 7-day trial with a card). The free
tier already does the job most academics came for, the paid extras are occasional-use, the upsell appears only when
someone opens a locked feature, and most downloads skip the product page. That is a weak paid proposition and
low-intent traffic, which we cannot yet separate because no in-app funnel data exists. At 196 downloads and a 2
percent conversion rate, the chance of zero subscribers would be about 2 percent, so zero is evidence of a weak
model or weak traffic, not just small numbers (downloads overstate real users, which blunts this).

Numbers below are the 30 days to 2026-12-19 unless stated. No per-person data is used.

## Verdict per cause

| # | Cause | Verdict | Evidence |
|---|-------|---------|----------|
| 1a | Bots counted as downloads | Ruled out for crawlers, unknown for a small slice | `vitae-download` skips user agents matching `BOT_UA` (bot, crawl, curl, wget, python-requests, headless, preview). Of 205 stored download events in the window, 44 were classed crawler and not counted. 45 counted as browser, 11 as "other" (a non-Mozilla user agent, e.g. a script or in-app fetcher). The user agent is not stored, so the 11 cannot be split further. |
| 1b | Repeat clicks | Ruled out | 56 counted events came from 55 distinct (day, visitor) pairs; one repeat. |
| 1c | App Store free installs inflating the count | Ruled out | Apple's sales reports (59 days) hold no Vitae rows at all: no first-time downloads, no updates, no in-app purchases. The Mac App Store edition (1.12.0) is READY_FOR_SALE but has sold and served nothing in that window. The Vitae figure is entirely our own site counter. |
| 1d | Download count vs. page views | Confirmed, explains low intent | 57 counted downloads against 16 views of `/vitae/` in the same window. Most downloads never pass through the product page. The site's Vitae promo card (298 views) links to the product page, not the file, so the direct hits come from other places: direct download links on the tenure-case guide, the Plus page and the Suite success page, plus off-site links (directories, repos). Which one cannot be told, because the counter stores no referrer. 0 views of `/vitae/plus/` made the top paths. |
| 1e | Region or education pricing | Unknown | The site stats keep no per-page country or referrer, and Apple has no Vitae rows. Cannot be tested with current data. |
| 2a | Price and plan | Confirmed, by design | Free app, all core record-keeping free. Plus adds reports, Word export, CV variants, shareables, collaboration map, ORCID sync, iCloud sync, themes. Subscription only; there is no one-time price. |
| 2b | Checkout reachable | Ruled out as a cause | `/vitae/plus/` returns 200 with both plan buttons (`vitae-plus-monthly`, `vitae-plus-annual`). Both exist in `PRODUCT_CATALOG` and were price-checked in the 2026-11-16 buy-button audit (299 and 2399 cents). The app opens `purplelink.llc/vitae/plus/?ref=vitae-app`. |
| 2c | License delivery | Not tested live | `vitae-license.mjs` and the success page exist and have tests. No Vitae Plus order has ever been placed, so there is nothing to deliver and no live evidence either way. Recommend one test-mode purchase on a staging key before relying on it. |
| 2d | Revenue under-reported | Ruled out | Stripe-backed ledger: 0 Vitae Plus orders, 0 trials started, 0 active or trialing subscriptions, ever. The dashboard ledger counts trials and trial conversions (`sales.mjs`). Binnacle has no Vitae income lines. The App Store sales collector returned 200 for 24 of 35 days and 404 (quiet day) for the rest; I saw no 401 today. |
| 3a | Free tier gives everything away | Partly confirmed | Record-keeping, CV (full length, one style), submissions, grants, ideas and tenure view are free. That is the product's core job, so a typical user has no need to pay. Plus is aimed at extras (reports, Word export, CV variants, sync). |
| 3b | Upsell shown | Confirmed in code | 14 `PlusFeature` cases; 101 gating call sites; locked screens show an upsell with the feature's own description. The upsell appears only when the user opens a locked feature. There is no in-app trial, so the 7-day trial needs a card at Stripe. |
| 3c | Paywall broken | Ruled out in code, not run | `PlusStore.isActive` requires a valid license (direct) or a StoreKit entitlement (App Store). No bypass outside the test hook `forceActive`. I did not run the app (see "Not done"). |
| 4 | Audience fit | Unknown | See 1e. |

## What this means

- 196 downloads since 2026-09-22 and zero Plus trials. Even at 3 percent conversion that is about six trials and
  under $150 a year if every one chose the annual plan. Revenue potential from this funnel is small even when it
  works; the open question is whether the paid model is weak or the traffic is.
- The signal that matters is missing, not bad: no count of how many people open a locked feature, press "buy", or
  keep using the app after day 7. The anonymous trial counts (Vitae PR 127: first launch, buy click) were merged
  but are in no shipped build.
- 12 of 57 downloads are not clearly human. Treat the headline as "roughly 45 browser downloads".

## Fixes made

None. No counting or checkout bug was found. I did not change code, prices, or the paywall.

## Recommendations (Ben decides)

1. Ship PR 127 in the next ordinary release, with two more anonymous events (first record created, upsell shown
   by feature), then read two weeks of data before judging the funnel. The only step that separates weak traffic
   from a weak paid model.
2. Find where the direct downloads come from (add a referrer class to the counter's event) before changing any
   links. The promo card already goes through the product page; correcting an earlier draft of this report.
3. Decide whether Vitae is a revenue product or a lead and credibility product (CV tool for the academic list,
   Suite upsell). If it is the second, report it that way and stop comparing downloads to revenue.
4. Packaging options if revenue is wanted: a one-time Plus price, a card-free in-app trial, or Plus included in the
   Suite messaging. All are pricing decisions and are not made here.

## Not done

- No live checkout, license or in-app paywall test. Reason: no Plus order exists to trace, and a live Stripe test
  needs a test-mode key. The in-app paywall was read, not run; run it through `scripts/ui-test/ad.sh` on a
  throwaway copy if needed.
- Per-referrer and per-country splits for `/vitae/` do not exist in current stats.
- Second opinions from ChatGPT and Gemini: see the section below if filled in.

## Second opinions (ChatGPT and Gemini, same brief, 2026-12-19)

Gemini could not read the attached file, so it got the same brief as pasted text. Both answers were critical of the
first draft of this report.

Agreed by both:
- "Zero is expected" was too reassuring; zero checkout clicks across 196 downloads points to a weak value
  proposition, weak activation or traffic that never meets the upsell, not only small numbers.
- Telemetry is too thin. First-launch plus buy-click leaves the middle dark. Add activation (first record, first CV
  made) and upsell impressions by locked feature.
- The free tier is too generous for what Plus adds, and Plus features are occasional (Word export at tenure time),
  which fits a one-time price or a pass better than a monthly subscription.
- A card-required trial for an unknown niche app suppresses intent.

Correction: both bots were told, wrongly, that the promo card links straight to the file. It does not (it links to
`/vitae/`). Their advice to re-route the promo card is therefore moot; the underlying point, that downloads skip the
product page, still stands because of the other direct links.

Raised by one:
- Gemini: zero Mac App Store downloads since 2026-11-20 suggests the listing is not being found or linked (checked:
  Apple shows no Vitae rows; this is a real finding, not a collector fault). Direct-download trust friction.
- ChatGPT: do not change the promo card yet, so the baseline stays clean.

Disagreed: the first step. ChatGPT says instrumentation first and hold the acquisition change; Gemini says fix the
promo card routing first. Both changes are cheap, so the cleaner order is: add the extra events, ship, then change the
routing a week later and compare. Needs Ben's call.

## Plan, not built: Vitae as trial then one-time (Ben chose "plan it", 2026-12-19)

Nothing below is implemented. No price, build or App Store change happens without Ben's separate go-ahead.

Proposed model, matching ModernTex: free 7-day trial of the whole app, then a one-time $19.99. Today's free tier and
the $2.99 / $23.99 Plus subscription would be replaced.

Decisions Ben still has to make:
1. Free tier after the trial: none (ModernTex style), or keep core record-keeping free and make the $19.99 an
   unlock for the Plus features. The first gives the hard trial wall; the second keeps the lead-product role.
2. Existing Plus subscribers and keys: there are none today (0 subscribers ever), so no migration cost. Best moment
   to change.
3. Suite: Vitae Plus is already in the $99.99 Suite; its key would become the one-time license.

Work, in order:
- Site: new `vitae` entry in `PRODUCT_CATALOG` (one-time, env-priced like ModernTex), `/vitae/` and `/vitae/plus/`
  copy, promo card text, Suite and guide copy. Retire the two subscription products only after the new one is live.
- Licensing: `vitae-license.mjs` signs a long-lived key from a one-time order instead of a subscription; the app's
  key check, trial clock (install date plus 7 days, enforced locally like ModernTex) and expiry screen.
- App Store edition: an auto-renewing subscription cannot simply become one-time. It needs a new non-consumable
  in-app purchase (or a paid up-front app) and review; App Store trial rules differ from the direct edition.
- Counts: ship the anonymous trial events (PR 127) with it; Vitae then has `app_trial_end` and `app_locked` too.
- Release: a normal numbered release (version-bump skill), not a beta, after the funnel counts have a baseline.

Risk: a hard trial wall on a niche, unknown app removes the free-use audience that gives Vitae its credibility and
referrals. Measure two weeks of the new counts first if time allows; otherwise ship the trial model and compare.
