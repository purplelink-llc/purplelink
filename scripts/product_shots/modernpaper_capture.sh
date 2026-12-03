#!/bin/bash
# Real ModernPaper captures for /modernpaper/, taken in the background with scripts/howto_mp_capture.sh
# (throwaway copy, id llc.purplelink.modernpaper.howtocap.handtest, never the release gate's .handtest id).
#
#   MP_CAP_DIR=/private/tmp/mp-product-shots bash scripts/howto_mp_capture.sh prepare <ModernPaper.app>
#   bash scripts/product_shots/modernpaper_capture.sh <fixtures dir> <out dir>
#   MP_CAP_DIR=/private/tmp/mp-product-shots bash scripts/howto_mp_capture.sh clean
#
# Fixtures come from modernpaper_fixtures.py (invented documents only). Every state is reached with the app's own
# launch options, so nothing is typed or clicked. Stops at the first failure.
# Read mode (--read) opens a second window and the shot helper takes the first one, so there is no Read mode still.
# --window-snapshot is not used: it draws the window without the PDF layer.
set -euo pipefail
FIX="${1:?fixtures dir}"; OUT="${2:?out dir}"
export MP_CAP_DIR="${MP_CAP_DIR:-/private/tmp/mp-product-shots}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
CAP="$HERE/scripts/howto_mp_capture.sh"
ID="llc.purplelink.modernpaper.howtocap.handtest"
mkdir -p "$OUT"

frame() {   # a fixed window size for every shot, so the page can show them in one frame
  defaults write "$ID" "NSWindow Frame RectoDocument" "40 0 1360 860 0 0 1470 893 "
}
shot() {    # shot <name> <file> [app args...]
  local name="$1" file="$2"; shift 2
  frame
  bash "$CAP" shot "$file" "$OUT/$name.png" 8 -- "$@"
}

shot hero      "$FIX/paper-marked.pdf" --sidebar outline --theme normal --app-appearance dark
shot pages     "$FIX/paper-marked.pdf" --sidebar pages --theme normal --app-appearance dark --layout twoPage
shot midnight  "$FIX/paper.pdf" --theme midnight --app-appearance dark --layout twoPage
shot before    "$FIX/interview.pdf" --theme normal --app-appearance dark
bash "$CAP" redact "$FIX/interview.pdf" "$FIX/interview-redacted" \
  "Delphine Arkwright,d.arkwright@example.edu,(555) 014-2297,Henrik,Salgado"
shot after     "$FIX/interview-redacted.pdf" --theme normal --app-appearance dark
shot docx      "$FIX/draft.docx" --theme normal --app-appearance dark
echo "done: $OUT"
