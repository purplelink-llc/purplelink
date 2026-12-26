#!/bin/bash
# The desert camp: Blender renders the still layers and one picture per pose, desertpack.py builds the loop bgloop plays.
#   bash blender/build_desert.sh            the loop of composition a (the chosen one)
#   bash blender/build_desert.sh stills     only the pictures of compositions a and b
set -u
set -e
set -o pipefail
TOOL="$(cd "$(dirname "$0")/.." && pwd)"
AMBIENT="${AMBIENT_DIR:-/Volumes/Extreme SSD/PurplelinkVideos/ambient}"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
PY="${PYTHON:-python3.12}"
export PYTHONDONTWRITEBYTECODE=1
render() {   # composition, extra Blender script arguments
  if pgrep -x Blender >/dev/null; then
    echo "Blender is already running; not starting a second render" >&2
    exit 1
  fi
  layers="$AMBIENT/_loops/desert-camp-v1/$1/_layers"
  mkdir -p "$layers"
  "$BLENDER" -b --factory-startup --python-exit-code 1 --python "$TOOL/blender/desert_camp.py" -- --comp "$1" --out "$layers" --samples "${SAMPLES:-32}" "${@:2}" \
    | { grep -E '^DONE|Error|Traceback|line [0-9]' || true; }
}
if [ "${1:-}" = "stills" ]; then
  for comp in a b; do
    render "$comp"
    (cd "$TOOL" && "$PY" desertpack.py --layers "$layers" --comp "$comp" --out "$AMBIENT/desert-camp/desert-camp-$comp.png")
  done
else
  render a --poses
  (cd "$TOOL" && AMBIENT_DIR="$AMBIENT" "$PY" desertpack.py --layers "$layers" --comp a --loop)
fi
