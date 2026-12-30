# Funnel definition (panel-checked 2026-12-21)

What each funnel stage means, where it is counted, what it leaves out, and how a number is allowed to change. Read this
before comparing two periods or building a chart. Tracking changes are dated in the change log (`log_change.py`, rows
flagged `--definition-change`), which draws a dotted rule on every dashboard chart of the series it changed.

## Stages

| # | Stage | Counted where | Leaves out |
|---|---|---|---|
| 1 | Eligible unique visitor | `stats` `byDay.uniques` (daily-hash count, all visitors not under DNT). From PR B, visitors with consent and the `pl_vid` cookie are reported separately (`cs` on the event). | bots (`BOT_RE`), the YouTube link scanner, the LinkedIn link checker, owner traffic (`pl_owner`, from PR B) |
| 2 | Download requested | the page click beacon (`*_trial_download`) | `suspect` clicks (under 1.5 s, no interaction; or a non-Mac) are counted apart |
| 3 | File delivered | the download function, per file served: `byDayV2` from `<app>-download?stats=1` (one key per download; `public`, `buyer`, `people`) | HEAD, crawlers, Sparkle updates (`downloads:`), range continuations |
| 4 | First launch (trial start) | `app_first_launch` from the app (`stats.appEvents`); from builds with ids, `tid` too (PR B) | test copies, the Setapp and App Store builds, version 0.0.0 |
| 5 | Trial active | `app_active_day` on a later local day than the first launch (PR B) | |
| 5a | First compile (ModernTex) | `app_first_compile`, joined to `app_first_launch` by `tid`; `app_sample_compile` apart | trials whose first launch was on a build without the count (an update counts the next compile, not the first) |
| 6 | Checkout started | Stripe Checkout Session created (`checkout.mjs`); the click beacon `checkout_click` is intent, not a session | |
| 7 | Purchase | the order record written by the Stripe webhook (`orders/order/<session id>`), net of refunds and disputes, excluding `test: true` and `free: true` | test mode, $0 orders |

Stage 3 to 4 is an aggregate ratio only. The DMG a visitor downloads is the same signed file for everyone, so a delivered
file cannot be joined to a first launch per person; compare the day's counts, never a visitor.

## Cohorts

A purchase belongs to the trial that started it (`tid` on the order, from PR B). Report conversion at 7, 14 and 45 days
from trial start. A cohort younger than its window is provisional and must be labelled so; do not compare it with a
finished one.

## Counting rules

- App events (`ev2/`): one record per event id, counted on the day the event happened, and a day can still grow for **7
  days** (late arrival window). A day older than that is final. `stats` reads these fresh on every request, so it is
  correct on day one and day eight.
- Builds without an id (`legacy: true`) are counted on the day they arrive, as before. `appEventTelemetry` says how much of
  a window comes from each. A series that mixes them has a break where the instrumented builds took over: it is dated.
- Download counts (`dl/`): a count is the number of keys, so two downloads in the same instant are both counted. Closed
  days (two UTC days old) are compacted to `dlsum/<store>/<day>` once and read from there. The old read-increment-write
  counters run beside them during the comparison; the per-event count should be at least the legacy one for every
  closed day (`dualWrite.<day>.ok`), because the old counter can lose a download but never invent one.
- Write failures are logged (`console.error`, Netlify function logs) and one key each is written under
  `analytics-health/wf/<day>/` (best effort). A non-zero count for a day means that day is short.
- Schema version `sv` is on every new app event (2 today). A change to what an event means gets a new `sv` and a dated entry.

## Tracking breaks (dated, in the change log)

| Date | Change | Series that move |
|---|---|---|
| 2026-12-22 | App events: ids, event time, 400 / 503 answers; counted by event day; download counts become one key per download | `stats.appFirstLaunches`, `stats.appEvents`, `downloads_daily.*` (the per-event count is at least the old count, so expect a small step up) |
| 2026-12-22 (PR B) | Visitor cookie `pl_vid` (consent first in the EEA, UK, Switzerland and unknown country; not under DNT or GPC); every page event records `cs`; trial id `tid` and `app_active_day`; order records carry `tid` and `vid`; the owner's browser is excluded | visitors by consent state (`cs`), consented visitors by `cid`; trial to purchase joins from builds that send `tid` |
| 2026-12-22 (PR 1440) | First-touch label (`ft`, `fc`, `attr_first`, `attr_last`, `pl_attr`, `pl_rdt`): none under GPC or after Decline; in the EEA, UK, Switzerland and unknown country held in memory for the page and stored only after Allow. A page reached from another page of the site with nothing stored sends no `ft` (unknown, not direct). | first-touch channel shares: compare only after this date |
| 2026-12-22 (behaviour and journeys) | New, nothing older changes meaning. Behaviour totals gain `placements` (each buy or trial button: exposed, time, rested, clicked), `sequences` (section order: pricing, faq, refund, buy, trial) and `devices`; not collected under DNT, GPC or in a European time zone, and dropped by the server for the EEA, UK and Switzerland. `stats?section=behaviour&day=` reads one day. `stats?section=journeys` orders pages by `cid` (30-minute sessions, cookie visitors only). | `measuredViews` is the denominator for the new counts, never `views`. On-page counts and journey counts cover different people: never divide one by the other. A journey "purchase" is a thank-you page after a checkout click by the same browser, not a verified payment. |
| 2026-12-24 (quiet visits) | New, nothing older changes meaning. `quietByDay`: visitors with one page view, no referrer, no link tag and no action, per UTC day and "country\|system\|section". Worked out when the report is read, for past days too. The dashboard compares each group with its own usual level and treats the excess as likely automated. | `uniques` and `pageviews` still include them. From 2026-12-22 read the dashboard's cleaned visitors and page views. It is an estimate: a crowd spread thinly over many countries is only partly found, and a visit with any source is never counted. |

## What this cannot tell you

- Who downloaded a file and later launched the app (stage 3 to 4 is an aggregate).
- Visitors who decline consent or send Do Not Track or Global Privacy Control: they are in the daily-hash count only, and
  that count cannot link one day to the next.
- A launch from a copy that never reached the network.

## Daily reconciliation (the collector job, with these Netlify pieces)

- Order ledger: `GET /.netlify/functions/order-ledger?since=YYYY-MM-DD` (owner token) lists the order records and the count of
  logged write failures for those days. The job lists Stripe's paid Checkout Sessions itself, compares by session id,
  and posts the missing ids to `POST order-ledger` `{ "sessions": [...] }`, which fetches each from Stripe and writes the
  record once (`event: "backfill"`). Any missing id or non-zero write-failure count is an alert. Ratios (checkout started to
  completed, trial to purchase) are read over rolling 7 and 28 days with a minimum count, not from a single day.
  A free-trial checkout (Vitae Plus) gets its record at checkout, marked `trial: true`, amount 0. Its first charge is a Stripe
  invoice, so `sales` reports it as a renewal with `checkout` (the session that started it), and the job checks that session.
- Synthetic probe: `POST /.netlify/functions/track` with `x-pl-synthetic: <PL_SYNTHETIC_SECRET>` and an app event body stores a record marked
  `synthetic: true` that `stats` never counts. `GET` and `DELETE /.netlify/functions/track?app=&day=&id=` with the same header read it back and
  delete it, and refuse any record that is not synthetic. With the env var unset none of this exists.
- Dead man's switch: after every good run the collector POSTs `/.netlify/functions/heartbeat` (owner token).
  `heartbeat-watch` (every 6 hours) emails the operator when the last heartbeat is 36 hours old, at most once a day, and stays
  silent until the first heartbeat has arrived.
- Retention: `id-retention` (daily) removes `cid`, `tid` and the download cookie id from raw records at 180 days, and logs the count.
- Environment variables to set on the site (none are in the repo): `PL_OWNER_TOKEN` (16+ characters; open
  `/.netlify/functions/owner-mark?t=<token>` once in the owner's browser), `PL_SYNTHETIC_SECRET` (16+ characters).
