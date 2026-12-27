#!/bin/bash
# One RubbleFront daily short: capture -> edit -> post (or dry run).
#   video/rf-daily/run_day.sh [--dry-run] [--date YYYY-MM-DD]
# Seed is the game's daily seed (days since 2026-10-11 plus 20737 at the epoch). pick_design.py
# chooses the battle (generated or staged), format and bed; the weekday staged scene is the fallback.
# RF_DAILY_STATE overrides the state folder (test batches); RF_NO_POST stops after the edit.
# Captures with --odds need the RubbleFront checkout at RF_WORKTREE (trailer_runner.gd with --odds).
set -euo pipefail
# 2026-12-23 stopped before its first line with nothing in the log; name the step next time.
trap 'echo "run_day failed at line $LINENO (exit $?)"' ERR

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
STATE="${RF_DAILY_STATE:-$HOME/.purplelink/rubblefront-daily}"
OUT="$STATE/$DAY"
[ -f "$STATE/PAUSE" ] && { echo "paused: $STATE/PAUSE"; exit 0; }

# Dev log days (Tuesday, Saturday): post the next finished episode from the shelf (shelf.py) in the same slot.
# No episode, or not a dev log day: carry on with the battle clip.
if python3 "$HERE/shelf.py" take --day "$DAY" --out "$OUT"; then
  [ -n "${RF_NO_POST:-}" ] && { echo "RF_NO_POST set: post step skipped"; exit 0; }
  python3 "$HERE/post_daily.py" "$OUT" $DRY
  exit 0
fi

# Own detached worktree at origin/main: the main checkout has no Godot import cache, so its
# class_name scripts do not resolve. Refresh and re-import (seconds when cached) before each capture.
export RF_WORKTREE="${RF_WORKTREE:-/Volumes/Extreme SSD/_worktrees/RubbleFront/daily-capture}"
[ -d "$RF_WORKTREE/game" ] || { echo "no capture worktree at $RF_WORKTREE"; exit 66; }
# Godot's --import rewrites the compiled game/locale/*.translation files (same size, new bytes), and the next
# day's checkout then refuses to overwrite them (failed 12-01 and 12-02). They are generated, so drop them first.
git -C "$RF_WORKTREE" checkout -q -- 'game/locale/*.translation'
git -C "$RF_WORKTREE" fetch -q origin && git -C "$RF_WORKTREE" checkout -q --detach origin/main
/Applications/Godot.app/Contents/MacOS/Godot --headless --path "$RF_WORKTREE/game" --import >/dev/null 2>&1 || true
export WDOG=200 RES=1024x1790
DAYS=$(( ( $(date -j -f %F "$DAY" +%s) - $(date -j -f %F 2026-10-11 +%s) ) / 86400 ))
SEED=$(( 20737 + DAYS ))
V7="/Volumes/Extreme SSD/RubbleFront/build/trailer/v7"
mkdir -p "$OUT"

# Today's design (pick_design.py): a generated battle three days in four, a staged scene on the
# fourth; format, hook pick, accent and bed rotate. The probe resolves the dice first, so a
# generated pick needs one capture.
python3 "$HERE/pick_design.py" --day "$DAY" --days "$DAYS" --seed "$SEED" --out "$OUT/design.json" \
  --state "$STATE" >/dev/null || true
dfield() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")' "$OUT/design.json" "$1" 2>/dev/null || true; }
FORMAT="$(dfield format)"; FORMAT="${FORMAT:-strip}"
PICK="$(dfield pick)"; PICK="${PICK:-0}"
ACCENT="$(dfield accent)"; ACCENT="${ACCENT:-ruins}"
BED="$(dfield bed)"
DESIGN="$(python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))))' "$OUT/design.json" 2>/dev/null || echo '{}')"
GEN_SCENE=""; GEN_OFF=0
if [ "$(dfield mode)" = "gen" ]; then
  GEN_SCENE="$(dfield scene)"
  GEN_OFF=$(( $(dfield seed) - SEED ))   # the picker may choose a later dice seed for the battle
fi

# Fallback: the weekday rotation over the staged scenes (Mon..Sun), up to three seeds.
SCENES=(a c d f g1 g3 d)   # aimed-shot scenes only (b overwatch, e strike never pass the gate)
STAGED_SCENE="$(dfield scene)"
[ -n "$GEN_SCENE" ] || [ -n "$STAGED_SCENE" ] || STAGED_SCENE="${SCENES[$(( $(date -j -f %F "$DAY" +%u) - 1 ))]}"
FALLBACK="${SCENES[$(( $(date -j -f %F "$DAY" +%u) - 1 ))]}"
BEDS=(battle_high_drive battle_mid_drive battle_desert_high_drive battle_desert_mid_drive)
[ -n "$BED" ] && [ -f "$BED" ] || BED="/Volumes/Extreme SSD/RubbleFront/game/audio/music/${BEDS[$(( DAYS % ${#BEDS[@]} ))]}.ogg"

# Attempts as "scene:seed-offset". A miss is a real roll, but the format needs a landed shot
# (make_clip exits 3), so staged scenes get three seeds.
ATTEMPTS=()
[ -n "$GEN_SCENE" ] && ATTEMPTS+=("$GEN_SCENE:$GEN_OFF")
[ -n "$STAGED_SCENE" ] && [ -z "$GEN_SCENE" ] && ATTEMPTS+=("$STAGED_SCENE:0" "$STAGED_SCENE:1000" "$STAGED_SCENE:2000")
ATTEMPTS+=("$FALLBACK:0" "$FALLBACK:1000" "$FALLBACK:2000")
rc=3
TRY=0
for A in "${ATTEMPTS[@]}"; do
  SCENE="${A%%:*}"; S=$(( SEED + ${A##*:} ))
  NAME="rfd_${DAY//-/}_${SCENE}_${TRY}"
  echo "day $DAY seed $S scene $SCENE format $FORMAT (try $TRY)"
  TRY=$(( TRY + 1 ))
  if [ "$SCENE" != "$GEN_SCENE" ] && [ -n "$GEN_SCENE" ]; then
    DESIGN='{"mode":"fallback"}'; ACCENT=ruins
  fi
  bash "$VIDEO/cap-v7.sh" "$NAME" v --hud4 --ui=1.4 --win=1024x1790 --botpad=480 --odds \
    "--scene=$SCENE" "--seed=$S" || { rc=3; continue; }
  rc=0
  python3 "$HERE/make_clip.py" --clip "$V7/clips/$NAME.mp4" --log "$V7/raw/$NAME.log" --out "$OUT" \
    --bed "$BED" --format "$FORMAT" --accent "$ACCENT" --pick "$PICK" --design "$DESIGN" || rc=$?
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
[ -n "${RF_NO_POST:-}" ] && { echo "RF_NO_POST set: clip made, post step skipped"; exit 0; }
python3 "$HERE/post_daily.py" "$OUT" $DRY
