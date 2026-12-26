#!/bin/bash
# Build the beach-keeper loop: Blender renders the still layers and poses, beachpack.py animates and packs them.
#   bash blender/build_beach.sh
set -u
set -e
set -o pipefail
TOOL="$(cd "$(dirname "$0")/.." && pwd)"
LOOPS="${AMBIENT_LOOPS:-/Volumes/Extreme SSD/PurplelinkVideos/ambient/_loops}"
LAYERS="$LOOPS/beach-keeper-v1/_layers"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
PY="${PYTHON:-python3.12}"

if pgrep -f 'Blender.app/Contents/MacOS/Blender' >/dev/null; then
  echo "Blender is already running; not starting a second render" >&2
  exit 1
fi
mkdir -p "$LAYERS"
"$BLENDER" -b --factory-startup --python-exit-code 1 --python "$TOOL/blender/beach_keeper.py" -- --out "$LAYERS" --samples 32 | grep -E '^DONE|Error|Traceback'
(cd "$TOOL" && AMBIENT_LOOPS="$LOOPS" "$PY" beachpack.py --layers "$LAYERS")
