#!/bin/bash
# One RubbleFront daily short: capture -> edit -> post (or dry run).
#   video/rf-daily/run_day.sh [--dry-run] [--date YYYY-MM-DD]
# Seed is the game's daily seed (days since 2026-10-11 plus 20737 at the epoch); the scene rotates by weekday.
# Captures with --odds need the RubbleFront checkout at RF_WORKTREE (trailer_runner.gd with --odds).
set -euo pipefail

DRY=""
DAY="$(date +%F)"
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY="--dry-run" ;;
    --date) DAY="$2"; shift ;;
    *) echo "unknown arg $1" >&2; exit 64 ;;
  esac
  shift
done

HERE="$(cd "$(dirname "$0")" && pwd)"
VIDEO="$(cd "$HERE/.." && pwd)"
STATE="$HOME/.purplelink/rubblefront-daily"
OUT="$STATE/$DAY"
[ -f "$STATE/PAUSE" ] && { echo "paused: $STATE/PAUSE"; exit 0; }

# Own detached worktree at origin/main: the main checkout has no Godot import cache, so its
# class_name scripts do not resolve. Refresh and re-import (seconds when cached) before each capture.
export RF_WORKTREE="${RF_WORKTREE:-/Volumes/Extreme SSD/_worktrees/RubbleFront/daily-capture}"
[ -d "$RF_WORKTREE/game" ] || { echo "no capture worktree at $RF_WORKTREE"; exit 66; }
git -C "$RF_WORKTREE" fetch -q origin && git -C "$RF_WORKTREE" checkout -q --detach origin/main
/Applications/Godot.app/Contents/MacOS/Godot --headless --path "$RF_WORKTREE/game" --import >/dev/null 2>&1 || true
export WDOG=200 RES=1024x1790
DAYS=$(( ( $(date -j -f %F "$DAY" +%s) - $(date -j -f %F 2026-10-11 +%s) ) / 86400 ))
SEED=$(( 20737 + DAYS ))
# Weekday rotation over the staged scenes (Mon..Sun). Edit here when a scene earns or loses its slot.
SCENES=(a b c d e f g1)
SCENE="${SCENES[$(( $(date -j -f %F "$DAY" +%u) - 1 ))]}"
V7="/Volumes/Extreme SSD/RubbleFront/build/trailer/v7"

mkdir -p "$OUT"
BEDS=(battle_high_drive battle_mid_drive battle_desert_high_drive battle_desert_mid_drive)
BED="/Volumes/Extreme SSD/RubbleFront/game/audio/music/${BEDS[$(( DAYS % ${#BEDS[@]} ))]}.ogg"
# Up to three seeds: a miss is a real roll, but the format needs a landed shot (make_clip exits 3).
rc=3
for TRY in 0 1 2; do
  S=$(( SEED + TRY * 1000 ))
  NAME="rfd_${DAY//-/}_${SCENE}_${TRY}"
  echo "day $DAY seed $S scene $SCENE (try $TRY)"
  bash "$VIDEO/cap-v7.sh" "$NAME" v --hud4 --ui=1.4 --win=1024x1790 --botpad=480 --odds \
    "--scene=$SCENE" "--seed=$S"
  rc=0
  python3 "$HERE/make_clip.py" --clip "$V7/clips/$NAME.mp4" --log "$V7/raw/$NAME.log" --out "$OUT" --bed "$BED" || rc=$?
  # Keep only the last try's source; the raw capture in the trailer folder is large.
  for ext in mp4 wav; do
    f="$V7/clips/$NAME.$ext"
    [ -f "$f" ] && mv -f -- "$f" "$OUT/source.$ext"
  done
  [ -f "$V7/raw/$NAME.log" ] && mv -f -- "$V7/raw/$NAME.log" "$OUT/source.log"
  [ "$rc" -eq 3 ] || break
done
if [ "$rc" -ne 0 ]; then
  echo "edit gate failed ($rc): nothing posted for $DAY"; exit "$rc"
fi
python3 "$HERE/post_daily.py" "$OUT" $DRY
