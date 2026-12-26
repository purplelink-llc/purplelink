#!/bin/bash
# Build the rainy-forest loop: Blender renders the still layers and every pose, rainpack.py animates and packs them.
#   bash blender/build_rain.sh
# HEAVY=/path/to/wrapper runs both steps through a machine-wide lock: wrapper LABEL -- command...
set -u
set -e
set -o pipefail
TOOL="$(cd "$(dirname "$0")/.." && pwd)"
LOOPS="${AMBIENT_LOOPS:-/Volumes/Extreme SSD/PurplelinkVideos/ambient/_loops}"
LAYERS="$LOOPS/rain-musician-v1/_layers"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
PY="${PYTHON:-python3.12}"
HEAVY="${HEAVY:-}"
export PYTHONDONTWRITEBYTECODE=1

if pgrep -f 'Blender.app/Contents/MacOS/Blender' >/dev/null; then
  echo "Blender is already running; not starting a second render" >&2
  exit 1
fi
mkdir -p "$LAYERS"
${HEAVY:+"$HEAVY" "rain-poses" --} "$BLENDER" -b --factory-startup --python-exit-code 1 --python "$TOOL/blender/rain_musician.py" -- --out "$LAYERS" --samples 32 "$@" \
  | grep -E '^DONE|Error|Traceback|line [0-9]|heavy|\[rain'
if [ $# -eq 0 ]; then
  (cd "$TOOL" && ${HEAVY:+"$HEAVY" "rain-pack" --} env AMBIENT_LOOPS="$LOOPS" "$PY" rainpack.py --layers "$LAYERS")
fi
