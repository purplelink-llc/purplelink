# How-to video affiliate line: 4-week test

The daily how-to tutorial (16:9) can carry one affiliate link in its description. The Short and the Instagram Reel
never do: Shorts description links can't be clicked, and the Reel reuses the Short's text. Code:
`scripts/howto_affiliate.py`, called from `scripts/howto-publish.py`. Map and tracking codes:
`video/howto/affiliates.json`. Tests: `site-tests/test_howto_affiliate.py`.

## How a video gets a link

1. The storyboard names an offer key: `"affiliate": "windows-on-mac"`. `scripts/howto_gate.py` rejects any key that
   is not in `affiliates.json`. Without a key, `by_app` decides (empty today). Otherwise there is no link.
2. The offer's program must be `approved` and live in `backend/digest/affiliates.py`.
3. The YouTube tracking code for that program's network must be set. If it is empty, there is no link. The site's
   Amazon tag is never used.
4. `~/.purplelink/howto/AFFILIATE_ON` must exist. Without it nothing changes (the default).

When all four hold, the line goes right after the app's own link, labeled "(paid link)". A disclosure becomes the
description's first line. For Amazon it includes "As an Amazon Associate I earn from qualifying purchases".

| Offer key | Program | Destination |
|---|---|---|
| `windows-on-mac` | Parallels (CJ deep link, `sid`) | parallels.com/products/desktop/ |
| `external-ssd` | Amazon (YouTube tag) | Amazon search: external SSD for Mac |
| `usb-c-hub` | Amazon (YouTube tag) | Amazon search: USB-C hub for Mac |
| `mechanical-keyboard` | Amazon (YouTube tag) | Amazon search: mechanical keyboard for Mac |
| `istat-menus` | Setapp (Impact, `subId1`) | iStat Menus per-app link; never on BatteryMeter videos |

Not used: NordVPN (no how-to topic fits yet; it would get the CJ `sid` if added), Wordvice (no YouTube sub-ID; Paper
Review is our own), any rejected, applied or candidate program, and competitors of our own apps (CleanMyMac,
Swish, Mosaic and the like).

## Before switching it on

1. Add the YouTube channel as a property or website in Amazon Associates, CJ and Impact.
2. Create a separate Amazon tracking ID for YouTube, and pick the Impact `subId1` and CJ `sid` values. Put them in
   `tracking` in `video/howto/affiliates.json` through a PR.
3. Add one line to the daily-howto-video task: when a topic truly needs a tool we don't make and one of the offer
   keys fits, set `"affiliate"` in the storyboard. Otherwise leave it out. Without this, no new video gets a link.
4. `touch ~/.purplelink/howto/AFFILIATE_ON`, and log it with `log_change.py` (area content, metric below).

To turn it off, delete the switch file. Published descriptions are not edited either way.

## The test

- **Length:** 4 weeks from the first video that carries a link.
- **Metric:** affiliate clicks per 1,000 long-video views. Clicks come from the Amazon report filtered to the
  YouTube tracking ID, Impact by `subId1`, and CJ by `sid`. Views come from YouTube Studio for the ledger entries
  whose `affiliate` field is set.
- **Guardrail:** app-page clicks (`utm_campaign=howto-link-test` sessions) per 1,000 views on videos with a link,
  against videos without one. If those drop, the affiliate line is taking clicks from our own apps.
- **Stop rule:** under about 1 affiliate click per 1,000 long-video views after 4 weeks, or a clear drop in app-page
  clicks. Then delete the switch file.
