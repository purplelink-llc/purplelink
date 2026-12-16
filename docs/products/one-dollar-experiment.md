# The One Dollar Experiment

Page: https://purplelink.llc/labs/one-dollar/ (noindex, not linked). Code: `netlify/functions/one-dollar.mjs`,
`site/labs/one-dollar/`. Plan and review came from a ChatGPT thread ("Mass Dollar Crowdfunding", 2026-12-15); this file
holds what was agreed.

## Status

Test mode only. Real payments stay off until all three gates below are cleared. No email lists, no unsolicited email,
ever: distribution is opt-in posts, each approved by Ben.

## Gates before real money (all three)

1. **Stripe written approval.** Stripe's rules on tips, donations and fundraising may not cover unconditional gifts to a
   for-profit LLC, and a separate account does not change that. Send the request below through Stripe Support and ask
   for an underwriting or compliance answer. Do not relabel the gift as a purchase, donation or tip to pass review.
2. **CPA.** Confirm how the gifts are classified and reported for Purplelink LLC.
3. **Fraud setup.** A $1 checkout attracts stolen-card testing. In the new account: Radar on, block `:risk_level: =
   'elevated'` or higher, a recognizable statement descriptor (for example PURPLELINK ONE DOLLAR), and dispute email
   alerts. The function already limits each IP to 5 checkouts a day.

## Setup (Ben)

1. Create the separate Stripe account (not the store's).
2. Webhook endpoint `https://purplelink.llc/.netlify/functions/one-dollar`, events `checkout.session.completed`,
   `checkout.session.async_payment_succeeded`, `charge.refunded`.
3. Netlify env vars (they apply at the next build):
   - `ONE_DOLLAR_STRIPE_SECRET_KEY`: `sk_test_…` now, `sk_live_…` only after the gates
   - `ONE_DOLLAR_STRIPE_WEBHOOK_SECRET`: the endpoint's `whsec_…`
   - `ONE_DOLLAR_LIVE=on`: required before a live key is accepted
   - `ONE_DOLLAR_SPEND_CENTS`: distribution spend so far, shown against the $100 budget

## Emergency stop (no deploy needed)

    netlify blobs:set one-dollar paused 1
    netlify blobs:delete one-dollar paused

Refunds: issue them in the Stripe dashboard. The `charge.refunded` webhook takes the dollar out of the totals and keeps
the contributor numbers and Stripe's fee as they were.

## Request to Stripe (draft from the ChatGPT review)

> Hello Stripe Support,
>
> Purplelink LLC, a US single-member for-profit LLC, is building a project called The One Dollar Experiment:
> https://purplelink.llc/labs/one-dollar/
>
> Visitors can give the company a one-time $1 payment. Nothing is provided in return: no goods, services, equity,
> rewards or financial return. Contributions are not charitable and not tax deductible.
>
> We publish aggregate contribution statistics and refund in full on request within 30 days. Distribution is voluntary,
> with no unsolicited email.
>
> The project uses a separate Stripe account and Stripe Checkout. Live payments are off.
>
> Given Stripe's restrictions on fundraising, tips and donations, could your underwriting or compliance team confirm in
> writing whether this business model is permitted? We will not enable live payments without your approval.
>
> Thank you,
> Ben Ampel, Purplelink LLC

## If Stripe declines

ChatGPT found no processor whose published terms clearly allow this exact arrangement. Ask these in parallel with the
same description:

- **Square:** first fallback. It supports fundraising payment links, but its terms do not settle gifts to a for-profit
  LLC, so ask first.
- **PayPal:** donation checkout exists apart from charity pricing. Confirm the LLC use case and micropayment pricing.
- **Authorize.net:** only with a merchant account whose bank underwrites this activity.
- GoFundMe ($5 minimum) and Givebutter (eligibility unclear) do not fit the $1 premise.

## Launch plan (targets, not forecasts)

Three stages: 100 browsers (checkout, comprehension, counts), 1,000 (which channels bring gifts and shares), 10,000
(scale what works, publish the result including a null one).

| Channel | Target browsers |
|---|---|
| Purplelink's own social accounts | 500 |
| Communities that allow self-promotion | 1,500 |
| Short videos documenting the experiment | 3,000 |
| Opt-in newsletters and creator partnerships | 3,000 |
| Contributor referrals | 2,000 |

Tag every link with `utm_source` (and `utm_content` from `hub.py utm`) so the channel table on the dashboard works.

## Economics

Stripe keeps about 33 cents of each dollar. At a 0.01% conversion rate, 10,000 browsers bring about one gift ($0.67
kept). Breaking even on the full $100 budget needs about a 1.49% conversion rate, so the $100 is a research budget.

## Not built yet

- Ledger reconciliation against Stripe's API (independent of webhook delivery). Needed before live volume.
- A shareable receipt image for the thanks page.
- Abandonment measured on matured checkout cohorts (today it counts all opens; the page says recent ones run high).
