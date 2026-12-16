# One Dollar daily Short

One 1080x1920 Short a day for The One Dollar Experiment (purplelink.llc/labs/one-dollar), posted on the Purplelink YouTube channel,
Instagram @purplelink.llc, the Purplelink LLC Facebook Page and, once an account exists, TikTok. Owner decisions (Ben, 2026-12-16):
format approved, no on-screen "AI-generated voice" label, more varied, post every day. The platform-level synthetic-content flags
stay on (YouTube `containsSyntheticMedia`).

## Pieces

- `video/build-one-dollar.mjs`: freezes the day's snapshot, classifies the day, builds the episode and renders it.
- `video/src/onedollar/episode.js`: the classifier, the narration library with its anti-repetition rules, the number guards, the
  motif choice. Pure functions; tests in `site-tests/test_one_dollar_episode.py` and `site-tests/test_one_dollar_short.py`.
- `video/src/onedollar/Motifs.jsx`: counter, ledger, timeline, jar, dot field. They draw only values that exist in snapshots.
- `video/one-dollar-daily/post_daily.py`: one independent step per platform; `run_day.sh`: build then post; `run.sh` and
  `com.purplelink.one-dollar-daily-short.plist`: the launchd job.

## Data (never in git)

`/Volumes/Archive HDD/Video/purplelink-out/one-dollar/`: `snapshots/<date>.json` (integer cents, one per day, written once),
`history.json` (episodes, anti-repetition record, per-platform post status, stored tracking links), `<date>/` (MP4,
`episode.json`, narration, run log).

## Events (first match wins)

first stranger gift, refund, visitor milestone crossed today, gift milestone crossed today, visitor spike (above 1.5 times the
mean of the last 7 days, at least 5), new gift, no change. Day 1 is a baseline (first recorded gift), not zeros. Gift number 1 is the
owner's own test gift: a gift is called a stranger's only when `live.contributors` is above 1 and the new gift is not number 1. If
yesterday's snapshot is missing the day is a plain status episode that claims nothing about "today". Data unavailable or
inconsistent: exit 4, no video.

## Posting

Standing approval 2026-12-16. `post_daily.py` reuses the existing paths: `yt_guard.guarded_upload` (registered kind
`experiment-short` on the `purplelink` channel, public, synthetic flag on), `social.py instagram reel-add` (the queue then posts the
Instagram Reel and the Facebook Page Reel under the 2026-10-23 standing approval; `--reconcile` copies the ids back), and the
TikTokPipeline uploader with a dedicated `~/.tiktok_pipeline/chrome-profile-purplelink` profile. A platform without credentials is
skipped and reported. A retry never re-renders and never re-posts a platform that is posted or queued.

Pause: `touch ~/.purplelink/one-dollar-daily/PAUSE`. Dry run (renders, prints per-platform payloads, posts nothing):
`bash video/one-dollar-daily/run_day.sh --dry-run`.

## Install (Ben, after the PR is merged: the job runs from the jobs-ro worktree at origin/main)

    mkdir -p ~/.purplelink/one-dollar-daily && cp video/one-dollar-daily/run.sh ~/.purplelink/one-dollar-daily/run.sh \
      && cp video/one-dollar-daily/com.purplelink.one-dollar-daily-short.plist ~/Library/LaunchAgents/ \
      && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.purplelink.one-dollar-daily-short.plist
