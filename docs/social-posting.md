# Social posting: scheduled posts to the company accounts

`backend/scripts/social.py` is one front for posting to Purplelink's own accounts: the LinkedIn company page,
Bluesky @purplelink.llc, Threads, Mastodon, X and Instagram @purplelink.llc. Ben writes and approves a post; a launchd job sends approved posts at
their scheduled time. Decided by Ben on 2026-10-18. The code is public; the queue, the config and every secret are not.

## One posting path

`backend/scripts/social.py` (this document) is the only thing that posts. PR 219's `scripts/social/poster.py` no
longer posts: its detection code (`events.py`, `core.py`) is kept as a library, `socialpost.daily` reuses it, and
`poster.py` itself only has a read-only `scan` (`docs/social-poster.md`). No launchd job or scheduled task runs it.

## Rules (hard)

- Company accounts only. Every adapter reads the identity of the account it is signed in as (handle, user id or page)
  and compares it with the `expected` block of `~/.config/purplelink/social.json`. A mismatch, or an empty expected
  value, means the post is refused: nothing is created, exit code 4, a macOS notification, and no retry. LinkedIn is
  company page 120183926 only (`backend/scripts/linkedin_post.py` keeps its own checks, unchanged).
- Nothing goes out without approval. The scheduler posts an item only if its front matter has `status: approved`,
  `approved_by: ben` (or the standing approval string, see "Daily ranked posts"), an `approved_at`, and an `approved_hash` that matches the item's current content. Only
  `social.py approve <id>` writes that hash, so typing the fields into a draft does nothing, and editing a post
  after approval voids it (the item goes back to draft). A Claude session runs `approve` only when Ben says so in chat.
- Kill switch: if `~/.purplelink/social/PAUSE` exists, nothing posts (`social.py pause` / `resume`).
- Secrets live in the macOS login keychain, service `purplelink-social-<platform>`, one account per field. They are
  never printed, logged, committed or put in a URL. There is no Bluesky API credential at all.
- Reddit, Hacker News and Product Hunt are not channels here. Reddit stays manual.
- Playwright runs headless and never types into Ben's session.

## Daily ranked posts (standing approval)

On 2026-10-18 Ben gave standing approval for guides, videos, releases and other company news: "You do not need to run
the posts by me, just vet them and post them." Later that day he added Mastodon, "written as me", with the same
pre-approval. Code: `backend/socialpost/daily/`. Run by hand with `social.py daily run --dry-run`.

**What it does each day** (`social.py daily run`, launchd `com.purplelink.social-daily`, every 15 minutes):

1. **Candidates** from the last 7 days, all read from the LIVE site (a page waiting for the next build is not live, so
   it is not a candidate): app releases (live product page version plus a dated changelog entry), new guides, blog
   posts and tools (first added to `origin/main` within 7 days, present in the live sitemap), Purplelink YouTube videos
   (`video/howto/ledger.json`, title confirmed by YouTube's public oEmbed). An evergreen backlog fills the list: the
   most visited guides, tools and blog posts over 90 days (stats function `?days=90` `topPaths`, owner token sent as the
   header `x-stats-token`, never in a URL), or the sitemap when the stats are down. **App pages** (since 2026-12-17)
   join that backlog as `evergreen:app:<slug>`: every paid Mac app in the live `llms.txt` (a `### Name (macOS)` section
   whose Pricing line gives a one-time dollar price, with a root-level page; free apps, the Suite and planned products
   are skipped) that is also in the live sitemap. They sit outside the traffic top-N and take a fixed weight
   (`evergreen_app_weight`, default 0.85 on the 0.5 to 1.0 evergreen scale), so they beat any page under 70% of the
   top page's visits and lose only to the very top ones; with the 21-day repeat rule each app comes round about every
   2 to 3 weeks. Template `From the studio: {title}`; the facts are the page's description plus one price line from
   `llms.txt` ("It has a free 7-day trial, then $9.99 once." or "It costs $9.99 once."), which goes out alone when the
   description does not fit (Bluesky).
2. **Score** = importance by kind (release 1.0, guide 0.8, video 0.65, blog 0.6, tool 0.5, evergreen 0.3) x freshness
   (halves every 3 days) x learned kind and format multipliers (start at 1.0) minus 0.15 per same-kind post in the last
   7 days. The same item is not posted again on a platform within 21 days; the same kind is not picked more than 3 days in a row. The repeat rule sees every post the accounts made, not only the pipeline's: rows of `Outreach/OUTREACH-LOG.md` with status "posted", every posted queue result, and a small private `~/.purplelink/social/history-extra.json` for a post nobody logged (`[{"date": "2026-10-18", "platforms": ["linkedin"], "text": "vitae 1.4.0 launch"}]`). A release matches by product and version, a page by its URL path, a video by its id. A platform an item is blocked on is served by the next-best candidate, so each network still gets one post a day (at most 2 items a day).
   Weights are in `~/.config/purplelink/social-daily.json` (written with defaults on the first live run).
3. **Text** from fixed templates plus verified facts from the page itself (no model, no paid API): its description or, for a release, the newest changelog entry (first sentences, dropping lines like "Earlier versions install ..."), plus a line from its section headings and a step count only if the page states one. Every post carries at least one such fact; LinkedIn stays under about 600 characters, Bluesky under 300, Threads and Mastodon under 500.
   **One weekly series** (since 2026-11-28), so each weekday reads like a regular column on every network:
   Monday `this_week` ("This week: ...", something published in the last 7 days), Tuesday `shipped` ("Shipped: ...",
   a release), Wednesday `how_it_works` ("How it works: ...", a page with steps or real section headings, those facts
   first), Thursday `numbers` ("By the numbers: ...", a page whose own facts carry a number other than the version,
   that fact first), Friday `lesson` ("Lesson: ...", a blog post). Saturday and Sunday post the `plain` headline
   ("<App> 1.2 is out.", "New guide: ..."). The map is `weekday_formats` in the config. When the picked page does not
   fit the day's format, its natural fit is used (`shipped` for a release, `lesson` for a blog post, `this_week` for
   anything fresh), then `plain`; when one platform cannot fit the label within its limit, that platform alone falls
   back to `plain`. Every image post still carries the page image and alt text. The resolved format is recorded on
   the item (`daily.format`) and in `~/.purplelink/social/daily/history.json`. Mastodon uses the same first line,
   held to Ben's voice rules (below).
4. **Vetting gate.** Every rule must pass or the next candidate is tried and the reason is logged:
   voice (no em or en dash, emoji, exclamation mark, double hyphen, or banned hype word); facts (every number and
   every name in the text is in the page's own facts or in the template wording); the link answers 200 and ends on
   the same page; UTM `utm_source=<platform>&utm_medium=social&utm_campaign=daily-<kind>` on every link; alt text on
   every image; platform limits (the queue validator); no duplicate item or text within 21 days. If nothing passes,
   nothing posts and one notification says so.
5. **Queue.** The item is written to the queue with `source: social-daily` and approved with
   `approved_by: "ben (standing, 2026-10-18)"` plus the usual content hash. `social.py run-due` (every 10 minutes)
   posts it through the same adapters, identity checks, PAUSE switch, results write-back and logging as any item.
   Platforms: LinkedIn, Bluesky, Threads and Mastodon, one post per platform per day (a platform that already has an
   approved or posted item scheduled for that day is skipped). Slot 10:30 US Eastern. The job may pick from 09:30; if
   the Mac or SSD was away it picks late the same day and the item is scheduled for now (the engine still keeps to
   its 07:00 to 21:00 window); after 20:30 the day is recorded as missed and nothing is queued.
6. **Notification:** the engine sends one notification per item with the post links. Informational only.

**Standing approval limits.** Only the daily pipeline writes it, only for items with `source: social-daily`, and only
for LinkedIn, Bluesky, Threads and Mastodon. Three other writers hold their own standing approvals, each limited to its own
source (studio notes, the Instagram and Facebook Reels, and the One Dollar daily text below). `social.py approve` is still Ben's. X is never covered. A hand edit after
approval voids it like any approval. Reddit stays manual.

**Mastodon is posted as Ben.** mastodon.social bans accounts that post only AI-generated content; the profile bio
discloses AI help, and Ben decided on 2026-10-18 to pre-approve Mastodon text written in his own voice. There is one
template per kind (release, guide, blog, tool, video, evergreen, including app pages) in first person, plain declaratives, and the gate
rejects Mastodon text that breaks the rules of his `benampel` writing skill: "Moreover", "Furthermore", "Notably" and
the other AI words in that skill, "not just/not only", copula avoidance ("serves as"), participial tails
(", highlighting ..."), rhetorical questions, semicolons and any sentence over 30 words. The remaining risk is the
server rule itself: templates and copied page sentences are machine-made, so a moderator could still read the
account as AI-only. A weekly look at the account is worth it.

**Measure** (`social.py daily metrics`, launchd `com.purplelink.social-metrics`, once per Eastern day after 12:00):
`~/.purplelink/social/metrics.json` holds, per day, clicks per source from the stats function (`topUtm` count and
first-touch pageviews per path; the function does not expose `utm_campaign`, so a post's clicks are the growth of its
path under its platform's source since before it went out), Bluesky likes, reposts and replies
(`public.api.bsky.app`), Mastodon favourites and reblogs (public status API), Threads views, likes and replies
(only with `threads_manage_insights`; without it views are recorded as unknown and the notes say so), and follower
counts (Bluesky, Mastodon; Threads needs the same permission; LinkedIn has no public count).

**Learn and prune** (the first metrics run each ISO week, so Mondays): `docs/growth-briefs/social-weekly-<date>.md`
(git-ignored) lists results by kind and format. Multipliers are a shrunk mean (8 prior posts of average performance)
divided by the overall mean, clamped to 0.5 to 1.5. A kind is dropped only with 10 or more posts AND being
the lowest group, under half of the others' mean, with its upper confidence bound below theirs. Each drop is logged
with its numbers in `~/.purplelink/social/daily/learned.json`, lasts 30 days, then re-enters and must earn 10 new posts.
`evergreen` is never dropped. Formats are never dropped (the weekly series is fixed); their multipliers are still
reported so a weak column shows up in the weekly brief and can be changed by hand in `weekday_formats`.

**Pause:** `social.py pause` (creates `~/.purplelink/social/PAUSE`; nothing queues or posts) and `social.py resume`.
`launchctl bootout gui/$(id -u)/com.purplelink.social-daily` stops the pick job.

## One Dollar daily text post (standing approval, 2026-12-16)

Ben said yes in chat on 2026-12-16 to a daily text post for the One Dollar series on the LinkedIn company page, Bluesky,
Threads and Mastodon (the videos go to YouTube Shorts, Instagram and the Facebook Page through
`video/one-dollar-daily/post_daily.py`, which is a separate path). Recorded as
`approved_by: "ben (standing, 2026-12-16, one-dollar-daily)"` plus the content hash. Only `socialpost/onedollar.py` writes it
(`items.approve_onedollar_standing`), only for `source: one-dollar-daily`, only for those four platforms;
`approval_valid` refuses it for anything else (Facebook, Instagram, X and Reddit are not covered) and a hand edit voids it.

- **One item a day, built from the frozen episode.** `social.py onedollar EPISODE_DIR` reads the episode's `episode.json`, never
  the live site. Each text leads with the fixed line ("Day N of trying to make a million dollars, one dollar at a time."),
  says what the day was, gives the snapshot's visitors, gifts and net (truncated to the cent, never rounded up), the
  current gift milestone ("1 of 100 gifts") and that this is a company, not a charity (Mastodon in first person). House
  voice rules apply to all four, Ben's voice rules to Mastodon, and every platform's length limit is checked with its
  tagged link (`utm_campaign=one-dollar-daily`, one `utm_content` per platform).
- **It refuses** a simulated episode, an episode that is not in the series history (a dry-run build), a day that is not
  today, a second item for the same day, and anything while `social.py pause` or `~/.purplelink/one-dollar-daily/PAUSE` is in
  place. Paused and already-queued runs exit 0 so the launcher does not retry them.
- **Its own slot.** It is scheduled for 18:30 ET (two minutes from now if that has passed), nine hours after the daily
  ranked pick. `daily.pipeline.platforms_used_today` skips `one-dollar-daily` items, so the pipeline's "a post is already
  scheduled today" rule does not count it and the daily post is not skipped.
- **Dry run.** `social.py onedollar EPISODE_DIR --dry-run` prints the four texts with their links and the gate's verdict.
  `run_day.sh` runs the queue step after the video posters; it is independent of them.
- **Promises.** The video and the posts promise nothing to donors: no prize, draw, charity, return or perk. The only
  target is the visible gift milestone (100, then 1,000, 10,000 and so on). "Gift", never "donation".

## Studio notes (standing approval, 2026-11-03)

Ben adopted four ideas from Adam Robinson's founder-led playbook on 2026-11-03, adapted to the rule that nothing posts on
his personal LinkedIn. One is a weekly "from the studio" story post: first person, unnamed, about one real thing from that
week (a bug, a request, a number, a decision), story first, no hard call to action in most weeks. It goes to the company
LinkedIn page, Bluesky and Mastodon (Mastodon in Ben's voice, the same gate rules as the daily Mastodon text).

The first note (2026-11-04) Ben approved by hand. Later the same day, asked what the routine should automate, he chose
"Standing approval for notes": a note that passes the studio gate posts without a per-note yes. Approval label
`ben (standing, 2026-11-03)`, written only by `socialpost.studio`, only for `source: studio-note`, only for LinkedIn
(company page), Bluesky and Mastodon (`items.approve_studio_standing`). X, Threads, Facebook, Instagram, Ben's personal
LinkedIn and any other kind of post are not covered.

- **Drafting.** `social.py studio material [--days 7] [--out FILE]` lists the week's merged PRs and logged changes. A note
  file has front matter `slug`, `asset`, `link`, `cta`, `why`, `evidence`, then `## linkedin`, `## bluesky`, `## mastodon`.
  `social.py studio queue FILE [--dry-run]` runs the gate: house voice, Ben's voice on Mastodon, unnamed on the other two, no
  hard call to action unless `cta: hard`, platform limits, hub tags on every link (`studio-note-<yymmdd>-<platform>`,
  campaign `studio-note`).
- **`--auto`.** `studio queue FILE --auto` also checks the link answers 200 and approves under the standing approval, writes
  the approval-queue item (already approved, for the record) and sends Ben a notification with the text. The post is
  scheduled for 10:30 ET the next day, so there is a window to stop it: `social.py cancel <id>`, or `social.py pause`. A
  failed check leaves a draft with `needs_ben: true`, and then Ben's yes is needed. Without `--auto` the note is always a
  draft with `needs_ben: true`, and `approval_queue.py approve` refuses it unless `--by-ben` is passed.
- **Replaces one daily post.** The daily pipeline skips a platform that already has an approved item that day, so the note
  takes that day's slot on those platforms.
- **Weekly.** The scheduled task `weekly-studio-note` (Mondays 08:00 local) writes the brief, drafts the note and queues it
  with `--auto`.
- **Measure.** Clicks per `utm_campaign=studio-note` post against the automated daily posts of the same week. The test is
  tone, not reach. Registered in `docs/growth-briefs/standing-approvals.md` (private).

## Instagram (standing approval, 2026-10-23)

Ben asked on 2026-10-23 that every video on the Purplelink YouTube channel also goes to the Purplelink Instagram as a
Reel, and that every LinkedIn company-page post also gets an Instagram post with an image. That request extends the
standing approval to the company Instagram @purplelink.llc for exactly these two kinds of post, recorded as
`approved_by: "ben (standing, 2026-10-23)"`. Only `socialpost/instagram/` writes it, only for items it built
(`source: instagram-reel` or `instagram-companion`), and only for the platform `instagram`; `approval_valid` refuses
it anywhere else, and the 2026-10-18 approval does not reach Instagram. The Purplelink adapters never post to RubbleFront's Instagram
(same Meta account): the adapter refuses any account whose username contains "rubblefront" before it checks the pinned identity.
RubbleFront's one daily clip (Instagram Reel and Facebook Page Reel included, Ben's yes 2026-11-28) posts only
through `video/rf-daily/post_daily.py` with its own Page token pinned by `meta_install.py`.
Nothing else changed: no posts as Ben, X needs Ben, Reddit stays manual.

**API.** Instagram API with Instagram Login (`graph.instagram.com`), permissions `instagram_business_basic` and
`instagram_business_content_publish`, long-lived token in the keychain (`purplelink-social-instagram`/`access_token`,
refreshed by `run-due` at 30 days). No Facebook Page is needed on this path. Facts read 2026-10-23 from
developers.facebook.com/docs/instagram-platform/content-publishing: JPEG only, `alt_text` on image posts (not Reels),
100 API posts per 24 hours, containers polled until `status_code` is FINISHED. Captions: 2,200 characters, at most 5
hashtags, no link (it would not be clickable): every caption ends "Link in bio.".

**Reels** (`social.py instagram reel-add`, then `run`):

- `scripts/howto-publish.py` hands each how-to Short (the 9:16 cut) to `reel-add` right after the upload, with its
  title, description and page, and the long cut's id as `--also` (so one Reel covers the pair). The result is
  recorded under `instagram` in `video/howto/ledger.json`. It never fails a publish.
- `scripts/yt-api-upload.py --channel purplelink` does the same for any other public Purplelink upload.
- A video uploaded another way: `social.py instagram reel-add --video F --youtube-id ID --title T
  --description-file D --link https://purplelink.llc/<page>/`. `instagram run` reads the channel's public feed once a
  day after 12:00 (`scan`) and sends one notification for each public upload of the last 7 days that has no Reel.
- The file: re-encoded to 1080x1920 H.264/AAC 30 fps. A vertical video is scaled; a 16:9 video is laid into the
  window of a 1080x1920 frame drawn from `scripts/ig-card.html` (title above, a sentence of the description below,
  purplelink.llc at the foot). Longer than 3 minutes: cut at 179.5 s with a fade, and the caption says the full
  walkthrough is on YouTube. Inbox: `~/.purplelink/social/instagram/reels/<youtube id>/`.
- Caption: the YouTube title, up to two prose sentences of the description (no links, commands, source lists or
  sentences that repeat the title), "Link in bio.", and the description's own hashtags plus the app's tag
  (at least 3, at most 5, never #shorts). The Reel's description (kept as `video.alt`; the API takes no alt text
  for Reels) is the title and one sentence.
- Hosting: Meta fetches the video from a public URL, and a Netlify function cannot answer with a file this large.
  The Reel goes to the public R2 bucket named by `media.video.env_file` in `social.json` (now
  `TikTokPipeline/BallSimPipeline/secrets/r2_media.env`, the bucket the Instagram Reels of the other pipelines use,
  under the prefix `purplelink-social/`) and is deleted right after the publish call, whatever its outcome.

**Companions** (`instagram run`): every queue item whose `linkedin` result is `posted` in the last 3 days (the daily
pipeline's or one Ben approved) gets one Instagram item: a 1080x1350 JPEG from `scripts/ig-card.html` (the kicker
and title from the post's first line, e.g. "Release / Vitae 1.4.2", and its first fact sentence), alt text naming
what the card shows, and the LinkedIn text without its link, plus "Link in bio." and up to 3 topic hashtags.

**Carousels** (2026-11-28, Ben: comparison posts should be "multiple photos of all 8 apps that someone can scroll
through, ours being first"): when the post links a `/guides/` page whose first table starts with an "App" or "Tool"
column and marks exactly one row "(mine)", the companion is a carousel instead of one card (`guide_table` in
`pipeline.py`). One 1080x1350 slide per app (at most 10), our app first with an "Our app" pill, the rest in table
order. Each slide shows the app name, the guide title as kicker, "i of N", and up to 4 cells copied verbatim from the
table (price first, then the longest-text columns, the limit column last; "Not stated", "n/a" and "-" are left off).
Each slide has its own alt text, and every alt passes the voice and facts gates against the table. The adapter makes
one child container per slide (with `alt_text`, no caption), then a `CAROUSEL` parent with the caption, then one
publish. A guide with no marked row, or any other link, keeps the single card.

**Gate** (`socialpost/instagram/pipeline.py vet`): the daily voice rules, the facts rule against the item's own
source (YouTube title and description, or the LinkedIn text), alt text, the queue validator (JPEG, 1080x1920 Reel of
3 to 180 s, hashtags, no caption link), the link answers 200, and no caption repeated within 21 days. A failure is
logged, notified once and not retried. At most 3 Instagram posts a day, 90 minutes apart (`max_per_day`,
`spacing_minutes` in the `instagram` block of `social.json`); the rest wait for the next day. The engine posts them
with the same identity check, PAUSE switch, retries, results and OUTREACH-LOG rows as every platform.

**Link in bio.** `https://purplelink.llc/instagram/` (`netlify/functions/instagram-links.mjs`) lists the latest 12
posted Instagram items, newest first, each link tagged `utm_source=instagram&utm_medium=social&utm_campaign=<campaign>`
(companions keep the LinkedIn post's campaign; Reels use `ig-reel` plus their own `utm_content` from the marketing hub,
`<slug>-reel` for a how-to Short, so the hub can tell each Reel's visits apart). `instagram run` writes the list to the
`instagram-links` Blobs store (`latest.json`) when it changes. With an empty store the page lists products, guides and
tools. The profile's link is set once, in the Instagram app (the API cannot set it):
`https://purplelink.llc/instagram/?utm_source=instagram&utm_medium=social&utm_campaign=bio`.

**Dry run.** `social.py instagram preview [--out DIR]` builds the next Reel and image post, runs the gate, copies the
files and captions to DIR and queues nothing. It works before Instagram is enabled. The first one (2026-10-23, from the
BatteryMeter video 741nCr3zq1g and the Vitae 1.4.2 LinkedIn post) passed.

**Ben's steps** (`social.py setup instagram` prints them): in the existing Instagram app BallSim's accounts use (a
token belongs to one Instagram account, so purplelink.llc needs its own), API setup with Instagram login, add @purplelink.llc (accept the tester invite in the Instagram
app if asked), generate the token, run `social.py setup instagram` and type yes on the identity, set the bio link in
the app. Then `social.py instagram preview`. When Generate token loops on the Instagram login (Safari and Chrome both
did on 2026-10-28), press Enter at the token prompt: setup prints a Business Login link (Instagram's own consent page),
takes the address it returns to (`https://purplelink.llc/instagram/?code=...`, which must be listed as an OAuth redirect
URI in the app's business login settings) and exchanges the code for a long-lived token with the Instagram app ID
and secret. The pipeline queues nothing until setup has pinned the account and
enabled the platform.

## Facebook Page and Instagram through it (2026-10-28)

Instagram's own web login loops for @purplelink.llc (its "save your login info" page crashes after the password, in
Safari, Chrome, the app's browser and on the phone), so neither the dashboard's Generate token nor Business Login could
finish. On 2026-10-28 Ben had a Facebook Page made instead: "you can have a facebook page for the company, drive it so it
can also get out posts". The Page is **Purplelink LLC** (id 61595915854939, category Software Company, website
purplelink.llc, no picture yet), and @purplelink.llc is connected to it.

- `social.py setup facebook` takes a user token from the Graph API Explorer (app Ball Bouncer Poster, which got
  `instagram_basic` and `instagram_content_publish` the same day), the App ID and App secret, makes the token
  long-lived, takes the Purplelink LLC Page's own token from `/me/accounts` (it does not expire), stores it in the
  keychain (`purplelink-social-facebook` / `page_token`), pins the Page, and switches Instagram to `api: "facebook"` with
  @purplelink.llc's account id pinned. Nothing is stored unless you type yes.
- `adapters/facebook.py` posts to the Page: text with its tagged link to `/{page}/feed` (Facebook draws the preview),
  or one image with the text as caption to `/{page}/photos`. It refuses RubbleFront, Ball Bouncer and Bald Streamer
  Pages by name before the pinned identity check.
- `adapters/instagram.py` in `facebook` mode makes the same container calls on `graph.facebook.com` with the Page
  token; there is nothing to refresh.
- The Page token does not expire, but Meta limits its data access to 90 days (until 2027-01-26 for the token made on
  2026-10-28): before then, generate and extend a new token in the Explorer and run `social.py setup facebook` again.
- The social jobs (`run_social.sh`, `run_social_daily.sh`) run their code from the read-only `jobs-ro` worktree at
  origin/main through `~/.purplelink/bin/repo-ro.sh` since 2026-10-28, like the other scheduled jobs; the shared
  checkout's main had sat 79 commits behind, so merged social code had not run.
- Facebook Reels (2026-10-28, Ben: "back fill my instagram and facebook reels with our youtube shorts"): every Reel in
  the inbox also gets a Facebook item (`<date>-fb-reel-<id>`, campaign `fb-reel`, the Instagram caption with the tagged
  link instead of "Link in bio.") under the Instagram standing approval, which now covers `facebook` for these items.
  The Page adapter posts it through `/{page}/video_reels` (start, rupload with the public bucket URL, finish as
  PUBLISHED). Facebook Reels are 3 to 90 s. Each platform has its own `max_per_day` (Facebook counts only these
  items, not the daily ranked text post). A Short whose build files are gone is added back with
  `social.py instagram reel-add --video F --youtube-id ID --title T --description-file D --link URL`; it then goes
  out on both platforms through the normal queue.
- The daily ranked pipeline now includes `facebook` (written like LinkedIn: headline, facts, link) under the
  2026-10-18 standing approval, which Ben extended to the Page with the words above.

## Tracking tags (2026-10-29)

Every post the engine builds carries its own `utm_content` from the marketing hub (`scripts/hub/hub.py make_utm`,
through `backend/socialpost/hubtags.py`), one per platform, stored on the item as `utm_contents: {platform: tag}` before
approval (so a changed tag voids the approval) and put on the link by `Item.render`. Daily posts are tagged
`<asset>-<platform>-<yymmdd>` (for example `legroom-1-9-0-linkedin-261029`), Instagram Reels `<youtube id>-reel` (or the
how-to Reel's `<slug>-reel`), Facebook Reels `<youtube id>-fb-reel`, companions `<asset>-instagram-<yymmdd>`. Both
gates reject a purplelink.llc link without a tag, so nothing goes out unmeasured; a YouTube link is not tagged. The hub
reads `utm_contents` back for its uniqueness check and records each platform's tag. Items queued before this change
keep their approval and post untagged.

LinkedIn results now record the post's public URL, `https://www.linkedin.com/feed/update/urn:li:activity:<id>/`, read
from the published page, where each post carries `data-urn`; the admin page URL is kept only when it cannot be read.

## Files

| What | Where |
|---|---|
| Queue (one Markdown file per post) | `~/.purplelink/social/queue/` |
| Config, no secrets | `~/.config/purplelink/social.json` (mode 600) |
| Log | `~/Library/Logs/purplelink-social.log` |
| Kill switch | `~/.purplelink/social/PAUSE` |
| Daily pick and metrics | launchd `com.purplelink.social-daily` (15 min) and `com.purplelink.social-metrics` (hourly, once a day); wrappers `~/.purplelink/bin/social-daily.sh`, `social-metrics.sh`; tuning `~/.config/purplelink/social-daily.json`; state `~/.purplelink/social/daily/`; metrics `~/.purplelink/social/metrics.json` |
| Scheduler | launchd `com.purplelink.social-scheduler`, every 10 minutes, runs `~/.purplelink/bin/social-run-due.sh` (a copy of `backend/scripts/run_social.sh`) |
| Bluesky session | `~/.purplelink/bluesky-profile` |
| Instagram | inbox `~/.purplelink/social/instagram/reels/`, cards `.../instagram/cards/`, state `.../instagram/state.json`, bio list `.../instagram/links.json`; run by the `com.purplelink.social-daily` wrapper (`social.py instagram run` after `daily run`) |

## A queue item

Front matter is one `key: <JSON value>` per line (valid YAML). The body holds the text, one `## <platform>` section
per platform and a `## default` for the rest. `{link}` is replaced by that platform's tagged link; without it the link
goes on its own last line.

```
---
id: "20261022-vitae-140"
created: "2026-10-18T15:05:30-04:00"
scheduled_at: "2026-10-22T09:30:00-04:00"
status: "draft"
approved_by: null
approved_at: null
platforms: ["bluesky", "threads"]
campaign: "vitae-140"
link: "https://purplelink.llc/vitae/"
images: [{"path": "/path/card.png", "alt": "What the picture shows", "platforms": ["threads"]}]
text_only: []
experiment_note: "what this post is compared with"
results: {}
---

Notes, not posted.

## default
Text for every platform. {link}

## threads
Text only for Threads. {link}
```

- `status`: draft, approved, posted, failed, cancelled, or stale (set by the scheduler).
- `scheduled_at` needs a timezone offset.
- UTM: the link in `link` must be bare. Each platform gets `utm_source=<platform>&utm_medium=social&utm_campaign=<campaign>`.
- `images[].platforms` is optional; without it the image goes to every platform that takes images.
- `text_only`: platforms that post without the images (LinkedIn cannot attach images yet; it can attach a PDF
  `document: {"path": "deck.pdf", "title": "..."}`).
- `results` is written back per platform: `status`, `url`, `id`, `posted_at`, `error`, `attempts`, `verified`.

## Commands

```
python3 backend/scripts/social.py new <slug> [--platforms a,b] [--link URL] [--campaign c] [--at ISO]
python3 backend/scripts/social.py validate [<id>|--all]
python3 backend/scripts/social.py preview <id> [--platform p]
python3 backend/scripts/social.py approve <id>
python3 backend/scripts/social.py cancel <id>
python3 backend/scripts/social.py post <id> [--platform p] [--dry-run]
python3 backend/scripts/social.py run-due
python3 backend/scripts/social.py status
python3 backend/scripts/social.py whoami [platform]
python3 backend/scripts/social.py setup threads|mastodon|x|bluesky|instagram
python3 backend/scripts/social.py refresh threads|x|instagram
python3 backend/scripts/social.py instagram reel-add|run|scan|preview
python3 backend/scripts/social.py pause | resume
```

`validate` checks, per platform: text length (Bluesky counts graphemes; X and Mastodon count every link as 23),
image count, format, size and magic bytes, alt text present and within its limit, an https link on an allowed host,
and the campaign name. `approve` refuses an item that fails validation or is more than 48 hours past its time.
`post --dry-run` builds everything and sends nothing (Bluesky and LinkedIn fill the composer headless and stop).

## What the scheduler does

`run-due` runs every 10 minutes. For each approved item whose `scheduled_at` has passed:

1. PAUSE present: stop. Another `run-due` running: stop (file lock).
2. Approval hash no longer matches, or the item no longer validates: back to draft, notification.
3. More than 48 hours late: status `stale`, notification, needs a new `approve`.
4. Outside the posting window (`windows` in config, in `timezone`): wait.
5. For each platform not yet final: skip if disabled in config; check the account; post; write the result to the
   file at once; verify; later passes never touch a platform that already succeeded.
6. A failure is retried at most 3 times in all (backoff 10, 40, 120 minutes), then marked failed. A failure that may
   have posted (a timeout on the final publish call) is never retried: it is marked failed with `ambiguous` and a
   person checks the account. A run that died mid-post is treated the same way.
7. When every platform is final: status posted or failed, one notification with all URLs, one row per platform
   appended to `Outreach/OUTREACH-LOG.md`, and `log_change.py add --area outreach ...` with the item's
   `experiment_note` as the comparison.

## Platforms (facts read 2026-10-18; sources in the private research brief)

| Platform | Auth | Text | Images | Alt text |
|---|---|---|---|---|
| LinkedIn | saved browser session | 3,000 | none (PDF document only) | n/a |
| Bluesky | saved browser session | 300 graphemes | 4, file chooser, thumbnails de-duplicated | per image through the ALT dialog |
| Threads | long-lived token (60 days), `threads_basic` + `threads_content_publish` | 500 | 20 in a carousel, JPEG or PNG, 8 MB, public URL | `alt_text` on each container |
| Mastodon | app token, `read:accounts write:statuses write:media` | 500 (server's limit) | 4, 16 MB | `description` on `POST /api/v2/media` |
| X | OAuth 2.0 user token, refresh token | 280 | 4, `POST /2/media/upload` | `POST /2/media/metadata` |
| Instagram | long-lived token (60 days), `instagram_business_basic` + `instagram_business_content_publish` | 2,200, 5 hashtags, no links | 1 JPEG (8 MB), a carousel of 2 to 10 JPEGs, or 1 Reel, public URL | `alt_text` on images; none for Reels |

- Threads publishes a container with `POST /{user-id}/threads`, waits for `FINISHED`, then `threads_publish`; 250
  posts a day per profile. The token is refreshed by `run-due` after 30 days (24 hours minimum age).
- Threads fetches images from a public URL. `social.py` uploads each image to the `social-media` Netlify Blobs store
  (`netlify blobs:set`, key `<40 hex of sha256>.png|jpg`) and `netlify/functions/social-media.mjs` serves it read-only
  at `https://purplelink.llc/social-media/<key>`: GET and HEAD only, no listing, strict key pattern, content sniffed.
  Until the function is deployed (next 06:00 or 17:00 Eastern build), Threads posts with images fail cleanly.
- Mastodon: recommended server mastodon.social (open registration, no advertising or bot rule). fosstodon.org and
  mas.to are invitation-only and ban promotion; techhub.social needs approval, bans direct advertising and requires
  silent-mode bots. Set the account's automated flag. Keep posts informational.
- X is pay-per-use only (docs.x.com pricing): $0.015 a post, $0.20 for a post with a link in the text, $0.005 for alt
  text. Every Purplelink post has a link, so about $0.20 each. It stays disabled until `enabled` and
  `paid_posting_ok` are both true in the config.
- Bluesky has no standing file input; the photo button creates one on click, so the poster uses Playwright's file
  chooser. The signed-in account is read from the web app's stored session (or the left-nav Profile link) and
  resolved on the public AppView to a DID. Posts are found and verified on `public.api.bsky.app` `getAuthorFeed`.
- LinkedIn shows no public permalink for a company post here, so the result URL is the company's posts page and
  success is confirmed by finding the text on that page.

## Ben's setup, per platform

Everything below is run in your own terminal. No agent creates accounts, developer apps or tokens.

- **LinkedIn**: nothing; the saved session works (`social.py whoami linkedin`). If it expires:
  `python3 backend/scripts/linkedin_login.py`.
- **Bluesky**: `python3 backend/scripts/social.py setup bluesky`. A window opens; log in as @purplelink.llc and press
  Enter. Check with `social.py whoami bluesky`.
- **Threads**: `social.py setup threads` prints the Meta app steps, then asks (hidden) for the token and optional app
  secret, shows which profile the token belongs to, and pins it only if you type `yes`.
- **Mastodon**: `social.py setup mastodon`: create the account, tick the automated flag, create an application token
  with the three scopes, paste the server URL and token.
- **Instagram**: `social.py setup instagram` (see "Instagram" above).
- **X**: `social.py setup x` (buy credits first). It runs the authorization on 127.0.0.1:8765. It leaves X disabled.

After each setup run `social.py whoami`; the first real post of each platform should be a dry run followed by a
post you watch.

## Tests

`backend/tests/test_social_*.py` (mocked HTTP, fake browser pages, no keychain) and
`netlify/tests/social-media.test.mjs`, `netlify/tests/instagram-links.test.mjs`. CI runs them with the backend and Netlify test jobs.
