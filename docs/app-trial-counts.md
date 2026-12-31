# App trial counts (every Purplelink Mac app)

Ben, 2026-12-18: "add the launch and trial events to ModernPaper and all of our applications, always." Every Mac app we
sell or give away sends these anonymous counts, and every new app ships with them from its first release.

Why: server download counts include crawlers and link checkers (ModernPaper: 49 DMGs served 12-02..12-17, 0 page
clicks), so they cannot tell real trials from bots. These counts are the denominator for any conversion or price decision.

## The contract

`POST https://purplelink.llc/.netlify/functions/track`, `Content-Type: application/json`, user agent the app's plain
name (for example `ModernPaper`), body exactly:

```json
{"t": "<event>", "m": "<slug>:<version>", "h": "app"}
```

| Event | When | How often |
|---|---|---|
| `app_first_launch` | the launch that starts the trial; for an app without a trial, its first launch | once per install |
| `app_trial_end` | the first time the app finds the trial over (no key) | once per install |
| `app_locked` | a feature that needs a key is tried, after the trial, without a key | at most once per UTC day |
| `app_buy_click` | Buy (or a link to the buy page) is pressed in the app | at most once per UTC day |
| `app_active_day` | builds with ids only: the trial copy is opened | at most once per LOCAL calendar day |
| `app_first_compile` | ModernTex only, from the first build after 3.6.0 beta 5: a document of the person's own compiles for the first time during the trial | once per install |
| `app_sample_compile` | ModernTex only, same builds: the bundled sample compiles for the first time during the trial | once per install |
| `app_trial_screen` | ModernTex only: the expired-trial screen is open | at most once per UTC day |

### Trial id and active days (schema version 2, with `tid`)

A trial build adds `tid` to every count it sends, and one new event:

```json
{"t": "app_active_day", "m": "<slug>:<version>", "h": "app", "id": "<uuid v4>", "at": 1766300000, "tid": "<uuid v4>"}
```

- `tid`: a random UUID v4 made when the trial starts (never derived from the Mac, a name, an email or a license), saved with
  the trial's start time. Sent as `tid` on every count while the trial runs. Deleted from the app 45 days after the trial
  starts, or the moment a license key is entered. A bad `tid` is a 400, like a bad `id`.
- `app_active_day`: at most once per LOCAL calendar day the trial copy is opened; persist the last date sent and record it only
  after a 204. It is the "trial active on a later day" stage in docs/funnel-definition.md.
- Buy link: open `https://purplelink.llc/<app>/buy/?tid=<uuid>` (ModernTex's page is `/moderntex/buy/`). The page
  (`site/tid-strip.js`, `site/analytics.js`) removes `tid` from the address bar at once and sends it only with the checkout
  request, which writes it to the Stripe session and payment metadata; the webhook stores it on the order record
  (`orders/order/<session id>`). Buy pages answer `Referrer-Policy: same-origin` (netlify.toml; add a block for an app's own
  buy page when it has one).
- Server retention: `tid` is removed from stored records after 180 days (`netlify/functions/id-retention.mjs`). The Stripe
  order keeps it for as long as the order is kept. The privacy paragraph `/privacy/#app-trial-counts` says all of this and
  **must be live before a build that sends `tid` is published**.
- Old builds (before schema version 2) send neither `id`, `at` nor `tid`; they are stored with `legacy: true` and cannot be
  joined to a purchase.

### Schema version 2: ids, event time, honest answers (2026-12-21)

A build that has the funnel-integrity change adds two fields to the body:

```json
{"t": "<event>", "m": "<slug>:<version>", "h": "app", "id": "<uuid v4>", "at": 1766300000}
```

- `id`: a random UUID v4, made and saved with the event BEFORE the first send, and reused on every retry of that event.
  The server keeps one record per id (`ev2/<app>/<day of at>/<id>`), so a retry after a lost answer is never counted twice.
- `at`: when the event happened, Unix seconds. Outside the last 60 days or more than a day ahead, the server uses its own
  clock and marks the record `atClamped`. Reports count an event on the day it happened; a day can still grow for 7 days.
- The server stamps `sv: 2`, the app and the version on the record.

Answers a build with an `id` must handle: **204** stored (or already stored; mark the event sent). **400** the request can
never succeed (bad id, bad event, bad version); do not retry it, drop the event. **503** with `Retry-After` storage failed;
keep the event unsent and retry on a later launch with the same `id`. The per-IP daily cap answers 204.

Builds from before ids (no `id`) are unchanged: the same body, `ev/<day>/...` storage, stored with `legacy: true`. They keep
204 for a body that can never succeed, because they would retry every launch on any non-2xx; they get 503 only for a storage
failure, which is the one case where retrying is right. `stats` reports `appEventTelemetry` (events from builds with an id
against builds without, and the share), so a reader can see how much of a count comes from instrumented builds.

Slugs (`APP_SLUGS_ALL` in `netlify/lib/app-events.mjs`, used by `netlify/functions/track.mjs`): moderntex, modernpaper, tapefolio, keyfeel, legroom,
outbound-veil, lenscrib, lenses, nee, panely, summonly, vitae, batterymeter, porchlight. A new app adds its slug there first.
Version: letters, digits, dots and hyphens, at most 24, else `unknown`.

Rules for the app side (`TrialPing`, modelled on ModernTex PR 288, `Sources/ModernTexCore/TrialPing.swift`):

- Send only from the installed direct-download build (its real bundle id). Test copies with a throwaway bundle id, the
  Setapp edition and App Store builds never send. Unit tests never hit the network.
- Nothing else in the body: no machine id, license, user, file, file name or document content. Builds with ids add the event id, the event time and the random trial id described below, and nothing else.
- Fire and forget, off the main thread, 15 s timeout. A failed `app_first_launch` stays pending and is retried on later
  launches only within the trial's days; daily events record the UTC day only after a 2xx answer.
- Once a license key is entered, send no trial event (`app_trial_end`, `app_locked`). `app_buy_click` may still be
  sent if Buy is pressed.
- Self-test after a deploy: version `0.0.0` (for example `{"t":"app_first_launch","m":"modernpaper:0.0.0","h":"app"}`)
  is stored but never counted.

## GlobePin (iOS, from 1.6.0): first-run counts

The one App Store app that sends counts, and they are not trial counts: they show where a new install stops. Slug `globepin`;
events `app_first_launch` plus `GLOBEPIN_EVENTS` in `netlify/lib/app-events.mjs`, which no other app may send. App side:
`GlobePin/Services/FunnelCounts.swift` in the globepin repo.

- Each event at most once per install, with its own `id`. No `tid` and no install id: events cannot be joined, only totalled.
- `at` is noon UTC of the day, so counts cannot be lined up by the second.
- Only installs that saw the welcome screen, which explains the counts and has the off switch; nothing is sent before it is passed.
- Only the production App Store copy (not debug, Simulator, TestFlight or App Review).
- The privacy paragraph `/privacy/#globepin-counts` must be live before the build is released.

## Where the counts show up

`stats` returns `appEvents` (`"<slug>:<event>": n` over the window) and `appEventsByDay` (the same per UTC day).
`byDay.appFirstLaunches` and `appTrialScreen` stay ModernTex-only, as before.

## Release rule

The privacy page paragraph `/privacy/#app-trial-counts` must be live on purplelink.llc before any app build carrying
the counts is published, beta or public. An app that gains the counts also needs its own privacy paragraph to keep
saying "no analytics apart from the anonymous trial counts" (each one links to `#app-trial-counts`).
