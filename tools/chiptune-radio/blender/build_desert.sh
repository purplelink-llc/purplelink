#!/bin/bash
# The desert-camp stills: Blender renders each composition's still layers, desertpack.py draws the picture.
#   bash blender/build_desert.sh [a b]
set -u
set -e
set -o pipefail
TOOL="$(cd "$(dirname "$0")/.." && pwd)"
AMBIENT="${AMBIENT_DIR:-/Volumes/Extreme SSD/PurplelinkVideos/ambient}"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
PY="${PYTHON:-python3.12}"
export PYTHONDONTWRITEBYTECODE=1
[ $# -gt 0 ] || set -- a b
for comp in "$@"; do
  if pgrep -x Blender >/dev/null; then
    echo "Blender is already running; not starting a second render" >&2
    exit 1
  fi
  layers="$AMBIENT/_loops/desert-camp-v1/$comp/_layers"
  mkdir -p "$layers"
  "$BLENDER" -b --factory-startup --python-exit-code 1 --python "$TOOL/blender/desert_camp.py" -- --comp "$comp" --out "$layers" --samples "${SAMPLES:-32}" \
    | { grep -E '^DONE|Error|Traceback|line [0-9]' || true; }
  (cd "$TOOL" && "$PY" desertpack.py --layers "$layers" --comp "$comp" --out "$AMBIENT/desert-camp/desert-camp-$comp.png")
done
