#!/bin/bash
# One One Dollar daily Short: build (frozen snapshot, classify, render) then post, or a dry run that posts nothing.
#   video/one-dollar-daily/run_day.sh [--dry-run] [--date YYYY-MM-DD] [--only youtube|instagram|facebook|tiktok]
# A retry the same day reuses the frozen snapshot and the finished render and only posts the platforms still open.
# ONE_DOLLAR_DATA overrides the data folder (snapshots, history.json, outputs); a non-default folder makes the episode a
# simulation that post_daily.py refuses to post. Exit codes: build 2 (guard), 3 (disk), 4 (stats unavailable: no video);
# post 1 (a platform failed; the next run retries only it), 3 (blocked).
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/usr/local/bin:/usr/bin:/bin"

DRY=""
ONLY=""
DAY="$(TZ=America/New_York date +%F)"
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY="--dry-run" ;;
    --date) DAY="$2"; shift ;;
    --only) ONLY="$2"; shift ;;
    *) echo "unknown arg $1" >&2; exit 64 ;;
  esac
  shift
done

HERE="$(cd "$(dirname "$0")" && pwd)"
VIDEO="$(cd "$HERE/.." && pwd)"
STATE="$HOME/.purplelink/one-dollar-daily"
DATA="${ONE_DOLLAR_DATA:-/Volumes/Archive HDD/Video/purplelink-out/one-dollar}"
if [ -z "$DRY" ] && [ -f "$STATE/PAUSE" ]; then echo "paused: $STATE/PAUSE"; exit 0; fi
[ -d "$VIDEO/node_modules" ] || { echo "no node_modules in $VIDEO"; exit 66; }

cd "$VIDEO" || exit 66
BUILD=(node build-one-dollar.mjs --date "$DAY")
[ -n "${ONE_DOLLAR_DATA:-}" ] && BUILD+=(--data-dir "$DATA")
[ -n "$DRY" ] && BUILD+=(--dry-run)
"${BUILD[@]}"
rc=$?
if [ $rc -ne 0 ]; then echo "build failed ($rc): nothing posted"; exit $rc; fi

POST=(python3 "$HERE/post_daily.py" "$DATA/$DAY")
[ -n "$DRY" ] && POST+=(--dry-run)
[ -n "$ONLY" ] && POST+=(--only "$ONLY")
"${POST[@]}"
rc=$?
# the four text platforms (LinkedIn page, Bluesky, Threads, Mastodon): one queue item, standing approval, 18:30 ET; independent of the videos
if [ -z "$DRY" ] && [ -z "$ONLY" ]; then
  python3 "$VIDEO/../backend/scripts/social.py" onedollar "$DATA/$DAY"
  trc=$?
  [ $trc -ne 0 ] && echo "text post step failed ($trc); the launcher may retry" && [ $rc -eq 0 ] && rc=$trc
fi
exit $rc
