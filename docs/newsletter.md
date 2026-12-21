# The Purplelink newsletter

About one issue a month to customers and signups: what shipped, updates, offers. Nothing goes out without Ben's own
yes on that issue.

## Who is on the list

`netlify/lib/newsletter.mjs`. Buyers outside the EU, EEA, UK and Switzerland are added after a paid order when the
checkout showed the newsletter notice (`metadata.nl_notice`); site signups join by double opt-in. Unsubscribes are
kept in `newsletter-unsub` so a later purchase never adds the address back.

Managed Payments strips the checkout notice, so while `STRIPE_MANAGED_PAYMENTS` covers a product, its buyers are
not added. In production the flag is `all`, which covers the 15 Mac-app products in `MP_TAX_CODES`; the other
products (Paper Review, kits, Vitae Plus, sheets, photo licences) still show the notice.

Buyers a purchase did not add (no notice under Managed Payments, or opt-out not allowed where they live) get one
line in the purchase email with a signed opt-in link (`newsletterOptinOffer`, Blobs-delivered products: the Mac apps,
kits, sheets, calendars). Opening it shows a Join button (`newsletter-optin.mjs`); only pressing it adds the address,
as `confirmed`, source `purchase-email-optin`. Paper Review emails come from Modal and carry no such line.

## Each month

1. **Draft (scheduled task `newsletter-monthly-draft`, the 1st of each month at 09:15 ET).** It runs
   `scripts/newsletter/newsletter.py facts` for last month, writes the issue in Ben's voice (benampel skill), tags
   every purplelink.llc link with `scripts/hub/hub.py utm`, and queues it with `newsletter.py item ... |
   approval_queue.py new -`. The item has `needs_ben: true`, so the 07:30 auto-approve leaves it alone. If an item
   for that month is already queued, the task updates it with `approval_queue.py edit` and does not add a second one.
2. **Ben reads it and says yes in chat** (or asks for changes).
3. **Send.** The session Ben told runs:

   ```
   python3 scripts/queue/approval_queue.py approve <ID> --by-ben --note "Ben's yes in chat <date>"
   python3 scripts/newsletter/newsletter.py send --item <ID>                       # dry run: count only
   python3 scripts/newsletter/newsletter.py send --item <ID> --send --count <N>
   ```

   `send` refuses any item that is not in `approved/` with `by_ben: true` and job `newsletter-monthly`. A rerun of the
   same command resumes: the server records every address hash that got the issue (`newsletter-sent`,
   `<issue id>:<hash>`), keeps the batch in flight with its exact body (`newsletter-pending`) and sends it with a
   Resend Idempotency-Key, so nobody gets two copies. The first send freezes the subject and body
   (`newsletter-issues`); a changed text for the same issue is refused. When the list is done, the item is marked done.

   A test copy (`--test-to ADDRESS`) only to Ben's own address, and only when he asks for one.

## What every copy carries

From "Ben from Purplelink LLC <ben@purplelink.llc>", replies to ben@purplelink.llc. A signed unsubscribe link for this
list only (a follow-up or RubbleFront token does not work here), `List-Unsubscribe` and
`List-Unsubscribe-Post: List-Unsubscribe=One-Click`, a line saying why the reader gets it, and the postal address
Purplelink LLC, 8735 Dunwoody Place #12398, Atlanta, GA 30350.

## Setup

- Netlify env: `NEWSLETTER_BROADCAST_SECRET` (bearer for `newsletter-broadcast`), plus the existing `RESEND_API_KEY`
  and `SUBSCRIBE_SECRET`.
- This Mac: the same secret in `~/.purplelink/newsletter/broadcast.env` (`NEWSLETTER_BROADCAST_SECRET=...`, mode 600),
  or in the environment.
- Tests: `netlify/tests/newsletter-broadcast.test.mjs`, `site-tests/test_newsletter_scripts.py`.
