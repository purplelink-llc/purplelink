# Five-AI review: purchase flow, pricing and site navigation (2026-12-19)

Question put to each reviewer, with the same visitor-walk brief attached as a file: "Rank the top 10 changes to this solo
developer's purchase flow, pricing and site navigation that would most raise paid conversions and revenue. For each: what,
why, expected impact, effort (S/M/L), and risk. Flag anything confusing or untrustworthy."

The brief held the walk-through (home, products, app pages, pricing, Suite, one click into Stripe, phone width) and only a
qualitative funnel summary: downloads and trials down sharply, one app with no recent download clicks, and no measurable
link from video or social views to visits. No customer data, no revenue and no exact funnel numbers are in this repo.

## Who answered, and how good it was

| Reviewer | Mode | Quality | Notes |
|---|---|---|---|
| Claude | walk of the live site | High on site facts | Wrote the brief, so its findings seeded the others. |
| ChatGPT | Astra, Medium | High | Added items the others missed (measure the funnel by stage, in-app trial-to-paid, a bad KPI denominator). Misread the "4+ = Suite" rule as a forced price; it is not (see the verdicts). |
| Gemini | Helium, thinking High (best free) | High, with caveats | Found real extra problems (bundle arithmetic, a stale home price, a stale Vitae line). Two claims came from stale search snippets and did not hold (see below). |
| Grok | Fast, private chat (Expert and Auto are paid) | Medium | Sound but mostly restated the brief; the least new information. |
| Meta AI | Thinking | Medium to high | Specific, with a sensible shipping order and the "charge the lower of bundle and Suite" idea. Misread Keyfeel's button order. |

Because the brief listed the visitor-walk findings, agreement on those items is partly echo. The weighting below counts an
item as independent evidence only when I could verify it on the site or in the code.

## Consensus

Bots = Claude / ChatGPT / Gemini / Grok / Meta. Y = recommended it, n = did not. Verdict: Done (shipped in this PR),
Follow-up (safe, not yet built), Ben (needs his decision), Skip.

| # | Recommendation | C | G | Ge | Gr | M | Count | Effort | Risk | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | List every paid Mac app, ModernPaper first, on the home page and /products/ | Y | Y | Y | Y | Y | 5 | S | Low | Done. ModernPaper and Lenscrib added to the home "All apps" list; ModernPaper and Legroom added to the /products/ Mac department. ModernPaper was absent from both. |
| 2 | Same button order on every app page: trial first, Buy second | Y | Y | Y | Y | Y | 5 | S | Low | Done. ModernPaper was the only page with Buy first. |
| 3 | Make app counts and Suite contents agree everywhere | Y | Y | Y | Y | Y | 5 | S | Low | Done in part: the home "Twelve apps" heading no longer states a count, and the Vitae page said "eight more Mac apps" (it is ten). Follow-up: one catalog source for all counts. |
| 4 | Show the 14-day refund and "no account" next to every price | Y | Y | Y | Y | Y | 5 | S | Low | Done on /pricing/ (all Mac app lines), the ModernPaper buy box and the home hero. Follow-up: the same line under each app page's buttons. |
| 5 | Refresh pricing.md and keep it from drifting | Y | Y | Y | Y | Y | 5 | S | Low | Done: ModernPaper row added, date updated, test now requires the row. Follow-up: generate it from the catalog. |
| 6 | Name apps and prices above the fold on the home page | Y | Y | Y | Y | Y | 5 | M | Low | Done in part: one plain line under the hero names the price range, trial, refund and "no account". Follow-up: the larger hero rework (named flagship cards). |
| 7 | Fix the phone header: "About" was cut off | Y | Y | Y | Y | Y | 5 | S | Low | Done: the links wrap to a second row instead of scrolling sideways. A menu button is a follow-up. |
| 8 | /pricing/ should reach the Mac apps and the bundle rule quickly | Y | Y | Y | Y | Y | 5 | S | Low | Done in part: a line under the title links to the Mac apps and states the trial, 25%/40% rule, Suite and refund. Follow-up: split Mac and web into two views. |
| 9 | Stripe page: explain "Tax $0.00", the local-currency promise and the promotion-code field | Y | Y | Y | Y | Y | 5 | S | Med | Ben. These are Stripe and tax settings. ChatGPT and Gemini both said to verify tax configuration before changing any copy. |
| 10 | Make the bundle discount more visible, or add a builder | Y | Y | Y | Y | Y | 5 | M | Med | Follow-up. /products/ already has "Add to bundle"; the grey line on app pages is the weak spot. |
| 11 | Bundle arithmetic: a pair or triple can cost less than the dearest app alone, and a fourth app jumps to the Suite price | n | Y (math) | Y | n | Y | 3 | M | Med | Ben. Verified in `netlify/lib/bundles.mjs`: ModernPaper plus Lenses is 75% of $53.98, below ModernPaper alone. ChatGPT's "forced $99.99 for four cheap apps" is wrong: four apps are simply bought one by one or as the Suite. |
| 12 | Measure the funnel by stage and per app; add an in-app prompt near trial expiry | n | Y | Y | n | Y | 3 | M | Med | Follow-up, outside site copy. Needs care to keep the no-tracking promise. |
| 13 | Home price line said Response to Reviewers was $6; it is $12 | n | n | Y | n | n | 1, verified | S | Low | Done. One bot, but I checked the page and `checkout.mjs`. |
| 14 | Hide the promotion-code field on Stripe | n | Y (low) | Y | n | Y | 3 | S | Low | Ben (Stripe setting). |

Claims that did not hold and were not acted on: Gemini said a Black Friday banner might still be live (the code only
exists in `theme.js` with an end date; no page carries it) and that Lenses has no trial (every page and the checkout
copy say it has a 7-day trial). Both came from stale search snippets.

## Decisions for Ben (not done, whatever the bots said)

1. Bundle rule (3 bots plus my own check): change how the 2-app and 3-app discounts and the jump to the Suite work, for
   example "never charge more than the dearest app" or "charge the lower of the bundle and the Suite". Price and bundle
   change, so it is yours.
2. Stripe Checkout (all 5): add a line that prices include tax and explain "Tax $0.00", settle the local-currency promise
   (Adaptive Pricing on or the sentence removed), hide the promotion-code field. Tax and Stripe settings.
3. Any change to prices themselves: no bot argued for one; ChatGPT and Meta argued against changing them yet.
4. In-app trial-to-paid prompts and per-stage funnel counts (3 bots): new tracking, so not started.

## Follow-ups that are safe but not built

One catalog source for counts and pricing.md; the larger home hero rework; a phone menu button; the refund and "no
account" line under each app page's buttons; a Mac and web split on /pricing/.
