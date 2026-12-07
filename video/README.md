# Product video framework

Turns a storyboard JSON, narration text and real screen captures into a 15 to 40 second promo in two formats (16:9 1920x1080, 9:16 1080x1920) with synthesized narration and burned-in captions, plus a poster PNG and a silent hero loop for the website. Renderer: Remotion (React), run with Node from `~/.nvm/versions/node/v26.2.0/bin`. Narration: `edge-tts` (free, needs network).

```
cd video
npm install                     # first time; Remotion downloads a headless Chrome into node_modules
node render.mjs storyboards/moderntex-promo.json --format both      # or 16x9 | 9x16
# flags: --skip-narrate (reuse cached audio)  --no-hero  --frames (dump one PNG per scene to .cache/frames)
```

Output goes to `video/out/<id>/` (gitignored, never committed): `<id>-16x9.mp4`, `<id>-9x16.mp4`, `<id>-poster.png`, `<id>-hero.mp4`, `<id>-hero.webm` (1280x720, silent, under 1.5 MB each, seamless loop), and `run-log.txt`. Remotion is free for individuals and companies of up to three people; check its license if the studio grows.

## Still-driven promos and the brand bumper

Products without a screen recording (Vitae, GlobePin, haea, Scholar Utility Belt, Paper Review, the brand sizzle) are driven by real screenshots inside a device frame (`mac`, `phone`, `browser`) with eased pans, punch-ins, rings, a cursor or tap ripple and lower thirds. The plan for each lives in `src/products/<name>.js` (pure data from the narration timing; see `src/stillplan.js`), the narration in `storyboards/<id>.json`, the renderer in `src/Stills.jsx`.

```
python3 capture.py                       # browser captures: /tools/paper-review/, /products/ (serve site/ on 127.0.0.1:8765 first), extension mockups with invented names, icons
node build-stills.mjs vitae-promo        # narrate, stage, render 16:9 + 9:16 + poster + hero loop + review frames into out/vitae-promo/
node build-stills.mjs <id> --stills 3,8  # PNG stills at those seconds (both formats) into .cache/stills/<id>/
node build-v2.mjs --v3 ; node build-v2.mjs --long --v3   # ModernTex cuts with the bumper, written beside v2 as *-v3
```

An optional sound bed (Keyfeel): a plan may return `sfx` (timed events from real sample files plus narration duck windows); `build-stills.mjs` mixes it with `mixbed.py` into `audio/bed.wav` and `Stills.jsx` plays it under the narration. Stills may set `xf` for a shorter crossfade.

Every cut (ModernTex v3 included) opens and closes with the Purplelink LLC bumper (`src/Bumper.jsx`, timing in `src/bumper.js`, storyboard `bumper` field): 2.2 s open with `assets/sting-intro.wav` at frame 0, 2.5 s close with `assets/sting-outro.wav` and the product URL, fade to the background at the end. Narration is normalised to -16 LUFS at staging (`audio.mjs`); the stings peak near -1.4 dBFS and are left as delivered. Hero loops carry no bumper.

## Files

- `storyboards/<id>.json`: the content. `storyboards/<id>.md`: the written storyboard, written first.
- `brand.json`: colors (OKLCH, from `site/styles.css`), font files, logo, fps. Change colors and fonts here only.
- `narrate.py`: per-scene mp3 and word timings into `.cache/<id>/` (cached by text, voice and rate).
- `src/`: presentation. `timeline.js` (scene timing), `scenes.jsx` (title, media, callout, end card), `parts.jsx` (camera, highlight ring, word reveal), `Captions.jsx`, `theme.js` (easing and per-format safe areas).
- `render.mjs`: the CLI.

## Storyboard schema

```
{ "id", "title", "voice": "en-US-AndrewNeural", "rate": "+4%",
  "hero": { "scene": 1, "seconds": 6 },
  "scenes": [ { "type": "title|clip|still|callout|endcard",
    "src": "path from video/", "text": "on-screen headline", "narration": "spoken text, written as spoken",
    "layout": "side|bleed", "fit": "contain|cover",
    "zoom": { "from": 1, "to": 1.1, "x": 0.5, "y": 0.45 },
    "highlight": { "x": 0.5, "y": 0.1, "w": 0.4, "h": 0.8, "cue": "word" },
    "items": [ { "title", "detail", "cue" } ],        // callout rows
    "lines": [], "url": "",                           // end card
    "vertical": { "zoom": {}, "highlight": {} },      // overrides applied only in 9:16
    "seconds": 5, "tail": 0.3, "captions": true } ] }
```

Coordinates are fractions of the media (0 to 1). `cue` is a spoken word: the ring or row appears as that word starts. `seconds` is a minimum; scenes last as long as the narration plus 0.3 s lead and `tail` (default 0.3 s). `clip` accepts `.mp4/.mov/.webm` (`trim` = frames to skip); `still` is an image.

## Change copy, assets, colors, duration

- Copy: edit `text`, `narration`, `items`, `lines` in the storyboard, then re-run (narration re-synthesizes only for changed scenes).
- Assets: change `src`. Media keeps its true proportions; it is never stretched. Zoom is cropped inside the window frame.
- Colors and fonts: `brand.json`. Fonts are read from `site/assets/fonts/` (self-hosted woff2, latin subset); to use another file, copy it there and point `brand.json` at it.
- Duration: shorten narration, or raise `seconds` or `tail` for a longer hold. Keep the total between 15 and 25 seconds; go to 30 to 40 only when the story needs it. Do not add scenes to fill time.
- Voice: `voice` and `rate`. Andrew (warm, confident) is default; `en-US-AriaNeural` reads more like a news announcer.

## Add a product

1. Write `storyboards/<id>.md` first: per scene, what the viewer sees, what they should understand, on-screen copy, duration, link to next scene. Order: hook (problem or benefit), product in a window, two or three feature moments each with one benefit, closing line with logo and URL that holds long enough to read.
2. Copy `moderntex-promo.json`, replace copy and `src`. Use only facts from `site/llms.txt` and the product page. No statistics, ratings, testimonials or user counts.
3. Render, then check frames with `--frames` (text overflow, safe margins, one focal point per scene, nothing clipped) before sharing.

## Recording clips

- Record the app window only, not the desktop. No menu bar, Dock, notifications or other windows.
- Use an invented sample manuscript. No real names, unpublished work, emails, file paths with your username, or license keys on screen.
- Record at 2x (Retina), 30 or 60 fps, at least 1440 px wide; hold each action for two seconds before and after. Move slowly; the renderer adds the zoom and highlight, so do not add cursor effects.
- Stills: export the window at 2x. Anything above 1.6x zoom needs a source at least 1400 px wide; the renderer warns otherwise.

## Safe zones

16:9 keeps 120 px side and 90 px top margins, captions 70 px from the bottom. 9:16 keeps the top 210 px and bottom 410 px clear of Shorts, Reels and TikTok interface overlays; captions sit above that band. Captions are 48 px (16:9) and 58 px (9:16) semi-bold white on near-black.

## Approval rule

Nothing is uploaded or posted without the owner's explicit yes. Rendering only writes to `video/out/`. To publish, queue the file through the approval queue (`scripts/queue/approval_queue.py`); this framework never calls it.

## LaTeX error shorts

"Fix this LaTeX error" videos (20 to 25 s, 16:9 and 9:16) drawn entirely in Remotion: bumper, the log excerpt typed in a dark panel, the source line highlighted and corrected, a plain "Compiles" state, an end card, bumper. Composition `src/LatexFix.jsx`; content (log excerpt, minimal example, fix) in `src/latexfix/data.js`, copied from `site/latex-errors/<slug>/`; timing in `src/latexfix/plan.js`; narration and lower-third captions in `storyboards/latex-errors/<slug>.json`.

```
node check-latexfix.mjs                                  # every code line must appear verbatim on the page
node build-latexfix.mjs undefined-control-sequence       # narrate, render 16:9 then 9:16, poster, review frames
node build-latexfix.mjs <slug> --stills 5,9,14           # JPG stills into .cache/stills/<slug>/
node verify-latexfix.mjs [slug]                          # compile each example with the local pdflatex, compare logs
zsh render-latexfix-batch.sh <slug> <slug> ...           # several videos strictly one after another

The long tutorial for one error, "File not found" (about 2 minutes 45, 16:9 only): a title card, the five causes from
the page (`file-not-found-package`, `-name`, `-template`, `-class`, `-input` in `src/latexfix/data.js`, each cut reuses the
Short's typed log, highlighted source and fix without its end card) and a ModernTex card with the editor screenshot
from `site/assets/moderntex-screens/`. One render, one pair of bumpers.

After causes 1, 3 and 5 an "In ModernTex" clip of about 11 s shows the same fix in the real app (`assets/footage/mt-*.mp4`,
narrated by `storyboards/latex-errors-long/clip-*.json`). They are window-only recordings of ModernTex 1.7.1 on invented
sample projects, filmed 2026-10-14 with `tools/winrec --no-cursor` while the app was frontmost (in the background its
window stops redrawing). Each file holds its last frame for 8 s and the builder fails if a clip is shorter than its segment.
```
node check-latexfix.mjs && node verify-latexfix.mjs        # text matches the page and the real pdflatex log (cause 1 cannot be reproduced locally)
node build-latexfix-long.mjs --stills 7.8,24,52            # frames at those composition seconds (bumper included)
node build-latexfix-long.mjs --concurrency 3               # full render into out/latex-errors/file-not-found-long/
```
The render is CPU heavy: run it when no pipeline is posting (the daily uploaders starve when the machine is saturated).
Never publish it without Ben's approval of that specific video; `scripts/yt-upload.py` uploads unlisted by default.
```

Output: `out/latex-errors/<slug>/<slug>-16x9.mp4`, `-9x16.mp4`, `-poster.jpg`, `frames/`. Code is 36 px in both formats. In 9:16 the log's continuation line keeps its text but is indented less so it fits the panel, and long source lines soft-wrap. The build fails if narration overlaps a bumper and warns outside 20 to 25 s. Run one build at a time.

## YouTube API uploads and the channel guard

Content must never land on the wrong channel, so every channel other than Purplelink uploads through the Data API with
its own OAuth token, not through Studio (Studio needs a browser-wide channel switch).

- **Registry:** `scripts/yt-channels.json` is the only place a channel is defined: id, title, token path, the content
  kinds it may carry, a default category and `confirmed`. New channels are added to the registry only, never hard-coded
  in a script. An entry is used only while `"confirmed": true` (Ben has checked the id). Kinds today: Purplelink
  `howto, howto-short, product, tutorial, latex`; Pixel Hearth `ambient, photo-quiz`.
- **Tokens** live in `~/.config/purplelink/yt_token_<channel>.json` (chmod 600), never in this public repo; the registry
  loader refuses a token path inside the repo. The OAuth client secret is `~/.tiktok_pipeline/youtube_client_secret.json`.
- **Login:** `python3 scripts/yt-login.py --channel pixelhearth` opens the browser; choose the named channel when Google
  asks which account or channel. The token is saved (atomically) only if `channels.list(mine=True)` returns exactly that
  registry id; otherwise nothing is written and the exit code is 3.
- **Upload:** `python3 scripts/yt-api-upload.py --channel pixelhearth --kind ambient FILE --title "..." [--description-file F]
  [--tags a,b] [--category N] [--privacy public|unlisted|private] [--publish-at ISO] [--thumbnail F] [--not-synthetic]
  [--dry-run]`. Default privacy is unlisted. Ambient uploads are marked as altered or synthetic content unless
  `--not-synthetic`; photo-quiz uploads (real photographs) are not. It prints the URL and `verified channel: <id> (<title>)`.
- **The checks** (`scripts/yt_guard.py`, all raise `ChannelGuardError`, exit 3): the kind must be in the channel's list
  (before any API call); the token's channel must be exactly the registry id (before any insert); after the insert,
  `videos.list` must report the registry channel, or the video is set Private at once, a macOS notification appears, and
  the upload fails. A video with the same title uploaded to that channel in the last 24 h is returned instead of
  uploaded again. One upload runs at a time (`~/.purplelink/yt-upload.lock`). Other exit codes: 1 failed, 2 bad
  arguments, 4 YouTube quota or upload cap. Every insert is Private: the requested public or unlisted visibility is set only
  after the channel check passes, so a video is never visible anywhere before its channel is verified.
- **Playlists:** `python3 scripts/yt-playlists.py --plan plan.json [--channel pixelhearth] [--privacy private|unlisted|public] [--apply]`, with the
  plan from `tools/chiptune-radio/playlists.py --out plan.json`. Same registry, confirmed flag, kind (`ambient`), token-identity check and upload lock as
  the uploader. It is a dry run unless `--apply` is given. Playlists are matched by exact title (a second run changes nothing), created Private and read back
  before any visibility change, filled only with videos found by title among the channel's own uploads (or a `video_id` that videos.list says is on the
  channel), and videos are only added, never removed. Exit codes are the uploader's. Tests: `site-tests/test_yt_playlists.py` (fake service).
- `scripts/yt-upload.py` (Studio) now refuses any `--channel` other than the Purplelink id (exit 3).

## YouTube thumbnails

`src/Thumb.jsx` (composition `Thumb`, 1280x720) has three templates: `error` (the LaTeX error as the log prints it, plus
"How to fix it"), `long` (an error plus the number of causes the video covers) and `product` (one real screen of the app,
cropped in with `zoom` and `pos`, and a 2 to 5 word outcome). The rules come from a 2026-10-14 research pass:
show only what the video shows, 1 to 5 display words in type that reads at 168x94, no prices, and nothing in the
bottom-right corner where YouTube puts the duration.
```
node build-thumbs.mjs                     # every entry in thumbs/youtube.json -> out/thumbs/<video id>.jpg + sheet.jpg
node build-thumbs.mjs --only ID,ID        # some of them
python3 ../scripts/yt-thumbnail.py --dir out/thumbs ID [ID ...]      # set them on existing videos (automation Chrome)
python3 ../scripts/yt-upload.py FILE --title ... --thumbnail THUMB   # new uploads get one right after publishing
```
`build-latexfix.mjs` writes `<slug>-thumb.jpg` for every new error Short. The text is the storyboard's `thumb.msg`, or
otherwise the title after "Fix this LaTeX error:"; set `thumb.msg` whenever the spoken title differs from the log text.
When a new video goes up, add its entry to `thumbs/youtube.json` so the whole channel can be re-rendered in one pass.
YouTube's Test & Compare (Studio, long-form public videos only) can try up to three thumbnails and picks by watch time.

## A/B testing (every long video)

YouTube's Test & Compare (Studio, long-form public videos only; Shorts cannot be tested) shows up to three thumbnails
to equal shares of viewers and picks by share of watch time, not clicks: Winner, Preferred, or None (the first stays).
Every long faceless video ships three variants and starts a test the day it is published.

1. Write `thumbs/ab/<name>.json`: variants `A`, `B`, `C`, each a `Thumb` entry with `id` `<name>-thumb-<letter>`.
   Use at least two templates and one idea per variant (a numbered promise, the before/after, the real app),
   never three colourings of one design; every variant shows only what the video shows. A test checks this.
2. The build renders them: `build-latexfix-long.mjs` stops without the file and writes `out/.../<name>-thumb-{A,B,C}.jpg`.
3. Publish with `python3 ../scripts/yt-upload.py FILE --title ... --public --ab-thumbnails A.jpg B.jpg C.jpg`, or
   start a test on a published video with `python3 ../scripts/yt-abtest.py start VIDEO_ID A.jpg B.jpg C.jpg`.
   Each start is recorded in `thumbs/ab-tests.json` and in the change log.
4. `python3 ../scripts/yt-abtest.py status` reads the A/B Test report of every test without a result (winner, watch-time share per variant, or inconclusive) from Studio into `thumbs/ab-tests.json`; it runs headless and switches the automation profile to the Purplelink channel.
   A low-traffic video can take two weeks and still end in None; carry the lesson (which idea won) into the next spec.
   The launchd job `llc.purplelink.ytabtest` (Sundays 03:30, `scripts/yt-abtest-weekly.sh`) runs this from local copies
   in `~/.purplelink/yt-abtest/` with its own log, and posts a notification when a test reaches a result. `start`
   records each new test in both logs, so the weekly job picks it up without a manual step.

## Daily problem-and-fix videos (published automatically)

One video a day: the next app in `howto/rotation.json` (`cycle[next]`; ModernTex has 4 of 14 slots), a real problem
people search for that the app solves, the manual fix, then what the app does. A scheduled Claude task does the
research and writing; everything else is scripted. Ben chose fully automatic publishing (2026-10-15), so
`scripts/howto_gate.py` is the review and nothing ships when it fails.

1. Research: find a specific, searched problem (TeX Stack Exchange, Apple Community, the MacOSX-TeX list, forums)
   not already in `howto/ledger.json` or on the channel. Record the links in `sources`.
2. Verify: run the fix's commands safely (no sudo, no deletes; `tlmgr --dry-run`, version checks, a PATH without
   the tool for the symptom) and record each command and its output in `verify.runs`. Documentation links in
   `verify.docs`. On-screen output lines must come from those runs; the gate re-runs them.
3. Write `storyboards/howto/<slug>.json` (scene types and fields in `src/HowTo.jsx`; example:
   `latexmk-command-not-found.json`), with `thumbs` A/B/C in at least two templates. A is the `diff` design (hook of 24 characters or fewer, `before` and
   `after` copied verbatim from on-screen lines, no click counts; the gate checks this for new videos), B is `focus`,
   C is `face` only when its `face` file exists, otherwise a non-face template. Placeholder faces are never uploaded
   (`build-thumbs.mjs` needs `--allow-placeholder` and writes `.placeholder.jpg`, which the upload scripts refuse).
4. `node build-howto.mjs <slug>`: gate, narration (VibeVoice only since 2026-11-12: the stored narrator voice cloned
   with VibeVoice-1.5B, see `src/howto/voice-engine.js`; no fallback voice, a failed narration stops the build; the
   storyboard's `voice` and `rate` stay in place but are not used for how-tos), the 16:9 tutorial, the 9:16 Short
   (scenes marked `short`), thumbnails. Review the frames.
   After the full build, `python3 ../scripts/howto_gate.py storyboards/howto/<slug>.json --video out/howto/<slug>/<slug>-16x9.mp4
   --video out/howto/<slug>/<slug>-9x16.mp4` checks the renders with `TikTokPipeline/shared_media/video_qa.py`: no one-frame
   pops, no stretch over 6 s without change, text at 4.5:1 or better (boxes measured in `HowTo.jsx`, saved as `.qa.json`
   beside each mp4), and writes `<name>-contact-sheet.jpg` next to each render to look at. Visual cues start 0.08 s before
   the word they match (`CUE_LEAD`) and holds drift by 1.5% (`DRIFT`), both in `src/howto/plan.js`.
5. `python3 ../scripts/howto-publish.py <slug>`: gate again, the tutorial public with a Test & Compare A/B/C test,
   the Short public linking to it, ledger and rotation updated, change logged. Links use
   `utm_source=youtube&utm_medium=video|short&utm_campaign=howto-link-test&utm_content=<slug>`; from 2026-10-20 odd
   US Eastern days put the tracked link on the description's first line (arm B), even days keep it after the app
   paragraph (arm A); the arm is recorded in the ledger (`link_arm`). See the `howto-link-placement` experiment. `--dry-run` prints the titles and descriptions.
   An optional affiliate line goes on the long description only (never the Short or the Reel): the storyboard's
   `affiliate` key or `howto/affiliates.json` `by_app` picks one offer, and `scripts/howto_affiliate.py` adds it only when
   `~/.purplelink/howto/AFFILIATE_ON` exists and the network's YouTube-only code is set; otherwise nothing (fail closed).
   Each cut has its own `utm_content`, issued by the marketing hub (`scripts/hub/hub.py make_utm`, checked against every
   tag in use): the long video `<slug>`, the Short `<slug>-short` (`utm_medium=short`) and the Instagram Reel
   `<slug>-reel`, with `-2`, `-3` ... if a name is taken. The ledger records `link_utm_content` (long),
   `short_utm_content` and `instagram.utm_content`; `site-tests/test_howto_link_placement.py` fails if two of them match.

Kill switch: create `~/.purplelink/howto/PAUSE` and nothing publishes. Gate rules: no prices, emoji, em dashes or
hype words; no destructive commands; `sudo` only for `tlmgr` with tug.org/ctan.org docs. Tests:
`site-tests/test_howto_gate.py`. `node_modules` lives at `/Volumes/Extreme SSD/_node/purplelink-video/node_modules`
(symlink it into a fresh worktree).

### ModernPaper PDF series (a second daily video, held until Ben says yes)

Common PDF problems that ModernPaper solves, built and published with the same storyboard, gate, build and publish
steps as above. `modernpaper` is in `howto/rotation.json` `apps` but not in `cycle`, so the main job never picks it and
`howto-publish.py` never moves the main rotation for it. Its own scheduled task (`daily-modernpaper-video`) picks the
topic instead:

- **Topic bank:** `howto/modernpaper-topics.json`, ranked by estimated demand (forum evidence read on 2026-12-03, not
  measured search volume), then by whether macOS has no free fix. The task takes the first open topic whose feature the
  live page https://purplelink.llc/modernpaper/ states that day (the app scene may claim only what the page says),
  and whose slug is not in `howto/ledger.json`.
- **Real app captures:** `scripts/howto_mp_capture.sh` copies a built ModernPaper to `/private/tmp/mp-howto-capture`
  with the id `llc.purplelink.modernpaper.howtocap.handtest` (a `.handtest` id keeps trial and key in memory; it is not
  the release gate's `llc.purplelink.modernpaper.handtest`), opens invented files in it with `open -g`, and captures
  only its window (`screencapture -l`). It stops if the frontmost app changes. Menus report disabled while the window
  is not key, so menu commands cannot be driven in the background: an after state comes only from a launch option
  that runs the menu's own call (`--redact-check` for Save Redacted Copy) or from opening a file (a .docx opens as a
  PDF). Otherwise the video shows the real before state and the app scene states the page's claim.
- **Fixtures:** invented files under `howto/fixtures/modernpaper/<slug>/`, including the file the app wrote; a
  verification command reads them through `$HOWTO_REPO`, so the gate re-checks the after state too. Check every
  fixture for personal metadata (`strings f.pdf | grep -i -e author -e /T`) before committing: PDFKit stamps
  annotations with the Mac user's full name unless `userName` is set.
- Pictures go in `assets/howto/modernpaper/<slug>/`; the icon is `assets/howto/modernpaper/icon.png`.
- Thumbnail A's hook fits about 12 characters on one line; a longer hook wraps under the before/after bars. Read
  `thumb-A.jpg` after every build.

## ModernTex Reddit video ads

Square (1200x1200) and 4:5 (1200x1500) cuts at 30 fps, the sizes Reddit's Video Ad Specifications recommend for mobile
(read 2026-10-31; 5 to 30 s recommended, 1 GB and 30 fps maximum). No voice-over: the headline captions carry the story,
so it reads with the sound off; a synthwave bed (the Circled Hoops mixer) and Keyfeel key clicks timed to the typing frames.

```
~/.purplelink/nightq/heavy mt-reddit-ad -- node build-moderntex-ad.mjs storyboards/moderntex-reddit-30.json   # and -15
node build-moderntex-ad.mjs storyboards/moderntex-reddit-30.json --no-video --stills 0,9.5,13.6,20   # review frames
```

Every app screen is a frame sequence of the real app (`MT_CAPTURES`, default `PurplelinkVideos/moderntex-reddit-ads/captures`,
not in git): a throwaway-id copy of ModernTex launched in the background on an invented sample paper, text entered with
AX `AXSelectedText`, buttons pressed with `AXPress`, each step captured with `screencapture -l` and timed in
`frames.json`. A scene plays its sequence from `from` at `rate` and crops into `focus` (fractions of the window),
optionally panning to `focusTo`; `rings` draw a marker loop on a region. The first scene's caption is on screen from
frame 0. Output goes to `MT_OUT` (default `PurplelinkVideos/moderntex-reddit-ads/`). Nothing is uploaded.
