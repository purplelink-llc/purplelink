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
| `app_trial_screen` | ModernTex only: the expired-trial screen is open | at most once per UTC day |

Slugs (`APP_SLUGS` in `netlify/functions/track.mjs`): moderntex, modernpaper, tapefolio, keyfeel, legroom,
outbound-veil, lenscrib, lenses, nee, panely, summonly, vitae, batterymeter. A new app adds its slug there first.
Version: letters, digits, dots and hyphens, at most 24, else `unknown`.

Rules for the app side (`TrialPing`, modelled on ModernTex PR 288, `Sources/ModernTexCore/TrialPing.swift`):

- Send only from the installed direct-download build (its real bundle id). Test copies with a throwaway bundle id, the
  Setapp edition and App Store builds never send. Unit tests never hit the network.
- Nothing else in the body: no machine id, license, user, file, file name, document content or trial day.
- Fire and forget, off the main thread, 15 s timeout. A failed `app_first_launch` stays pending and is retried on later
  launches only within the trial's days; daily events record the UTC day only after a 2xx answer.
- Once a license key is entered, send no trial event (`app_trial_end`, `app_locked`). `app_buy_click` may still be
  sent if Buy is pressed.
- Self-test after a deploy: version `0.0.0` (for example `{"t":"app_first_launch","m":"modernpaper:0.0.0","h":"app"}`)
  is stored but never counted.

## Where the counts show up

`stats` returns `appEvents` (`"<slug>:<event>": n` over the window) and `appEventsByDay` (the same per UTC day).
`byDay.appFirstLaunches` and `appTrialScreen` stay ModernTex-only, as before.

## Release rule

The privacy page paragraph `/privacy/#app-trial-counts` must be live on purplelink.llc before any app build carrying
the counts is published, beta or public. An app that gains the counts also needs its own privacy paragraph to keep
saying "no analytics apart from the anonymous trial counts" (each one links to `#app-trial-counts`).
