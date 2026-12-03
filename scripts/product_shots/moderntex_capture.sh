#!/bin/bash
# Real ModernTex captures for the before/after on /moderntex/, taken in the background.
#
#   bash scripts/product_shots/moderntex_capture.sh prepare <ModernTex.app>   # a public release build
#   bash scripts/product_shots/moderntex_capture.sh fix <out dir>
#   bash scripts/product_shots/moderntex_capture.sh clean
#
# The copy lives in /private/tmp/mtx-page-capture with its own bundle id, so it has its own defaults, Application
# Support, logs and Keychain (ModernTex "Storage roots"); it never touches the installed app or the ui-test copy.
# Nothing is typed or clicked: the project opens with --project, and the build and the one-word fix go through the
# app's MCP socket (/private/tmp/moderntex-<uid>/<pid>.sock), addressed by this copy's own pid. The project is an
# invented paper. Stops at the first failure, and if the frontmost app changes.
set -euo pipefail
ID="llc.purplelink.moderntex.pagecap.handtest"
CAP="/private/tmp/mtx-page-capture"
APP="$CAP/ModernTexPageCap.app"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
die() { echo "moderntex_capture: $*" >&2; exit 1; }
front() { lsappinfo info -only bundleid "$(lsappinfo front)" 2>/dev/null | sed 's/.*=//'; }

window_id() {   # largest on-screen window of a pid
  osascript -l JavaScript -e '
    ObjC.import("CoreGraphics");
    function run(a) {
      var list = ObjC.castRefToObject($.CGWindowListCopyWindowInfo($.kCGWindowListOptionAll, 0)).js;
      var best = "", area = 0;
      for (var w of list) {
        var d = w.js, b = d.kCGWindowBounds.js;
        if (d.kCGWindowOwnerPID.js == Number(a[0]) && d.kCGWindowLayer.js == 0 && b.Height.js > 300) {
          var s = b.Width.js * b.Height.js;
          if (s > area) { area = s; best = String(d.kCGWindowNumber.js); }
        }
      }
      return best;
    }' "$1"
}

mcp() {   # mcp <pid> <tool> [json arguments]; prints the reply text, exit 1 on an error reply
  python3 -I "$HERE/scripts/product_shots/moderntex_mcp.py" "$@"
}

write_project() {   # write_project <dir> <command on line 24>
  local dir="$1" cmd="$2"
  mkdir -p "$dir"
  python3 -I - "$dir/main.tex" "$cmd" <<'PY'
import sys
path, cmd = sys.argv[1], sys.argv[2]
lines = [
r"\documentclass[11pt]{article}",
r"\usepackage{amsmath}",
r"\title{Queue Lengths at Campus Coffee Carts}",
r"\author{Mara Quillfeather \and Tobin Ashgrove}",
r"\begin{document}",
r"\maketitle",
r"",
r"\section{Model}",
r"We treat arrivals at the cart as a Poisson",
r"process with rate $\lambda$ and service as",
r"exponential with rate $\mu$, so the cart is",
r"an M/M/1 queue. The expected line is",
r"\begin{equation}",
r"  L_q = \frac{" + cmd + r"^{2}}{\mu(\mu - \lambda)} .",
r"\end{equation}",
r"",
r"\section{What we measured}",
r"Over fifteen mornings the mean arrival rate",
r"was 1.6 students a minute and the mean",
r"service rate was 2.0, so the model predicts",
r"3.2 students in line. We counted 3.0.",
r"",
r"\end{document}",
]
open(path, "w").write("\n".join(lines) + "\n")
PY
}

case "${1:-}" in
  prepare)
    SRC="${2:?ModernTex.app from a release DMG}"
    [ -d "$SRC/Contents/MacOS" ] || die "not an app: $SRC"
    mkdir -p "$CAP"
    [ -d "$APP" ] && rm -rf "${APP:?}"
    ditto "$SRC" "$APP"
    P="$APP/Contents/Info.plist"
    /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $ID" "$P"
    /usr/libexec/PlistBuddy -c "Delete :SUFeedURL" "$P" 2>/dev/null || true
    /usr/libexec/PlistBuddy -c "Add :SUEnableAutomaticChecks bool false" "$P" 2>/dev/null \
      || /usr/libexec/PlistBuddy -c "Set :SUEnableAutomaticChecks false" "$P"
    codesign --force --deep -s - "$APP" 2>/dev/null || die "codesign failed"
    defaults write "$ID" NSAppSleepDisabled -bool YES
    defaults write "$ID" ApplePersistenceIgnoreState -bool true
    defaults write "$ID" moderntex.welcomeTour.seen.v1 -bool true
    defaults write "$ID" moderntex.automation.claudeCode -bool true   # the MCP socket answers only with this on
    defaults write "$ID" moderntex.sync.followSelection -bool false   # no SyncTeX highlight on the PDF
    defaults write "$ID" moderntex.editorFontSize -float 13
    echo "prepared $APP ($ID, $(defaults read "$P" CFBundleShortVersionString))"
    ;;
  fix)
    OUT="${2:?out dir}"; mkdir -p "$OUT"
    [ -d "$APP" ] || die "run prepare first"
    PROJ="$CAP/coffee-carts"
    [ -d "$PROJ" ] && rm -rf "${PROJ:?}"
    write_project "$PROJ" '\lambda'      # starts clean; the typo goes in through the app
    defaults write "$ID" "NSWindow Frame moderntex.project" "20 0 1430 893 0 0 1470 893 "
    F0=$(front)
    before=$(pgrep -f "$APP/Contents/MacOS/" | tr '\n' ' ' || true)
    open -g -n -a "$APP" --stderr "$CAP/app.log" --args --project "$PROJ" || die "open failed"
    PID=""
    for _ in $(seq 1 50); do
      for p in $(pgrep -f "$APP/Contents/MacOS/" || true); do [[ " $before " == *" $p "* ]] || PID="$p"; done
      [ -n "$PID" ] && break; sleep 0.2
    done
    [ -n "$PID" ] || die "the copy did not start"
    trap 'kill "$PID" 2>/dev/null || true' EXIT
    sleep "${MTX_OPEN_WAIT:-6}"
    kill -0 "$PID" 2>/dev/null || die "the copy quit or crashed; see $CAP/app.log (not relaunching)"
    [ "$(front)" = "$F0" ] || die "the frontmost app changed ($F0 -> $(front)); stopped"
    mcp "$PID" compile                  # a clean first build sets the PDF view
    sleep 2
    mcp "$PID" edit "$PROJ/main.tex" '\lambda^{2}' '\lamda^{2}'
    mcp "$PID" compile && die "the build with the typo succeeded"
    sleep 2
    WID=$(window_id "$PID"); [ -n "$WID" ] || die "no window for pid $PID"
    [ "$(front)" = "$F0" ] || die "the frontmost app changed during the build; stopped"
    screencapture -x -o -l "$WID" "$OUT/before.png"
    mcp "$PID" edit "$PROJ/main.tex" '\lamda^{2}' '\lambda^{2}'
    mcp "$PID" compile                  # must succeed
    sleep 2
    [ "$(front)" = "$F0" ] || die "the frontmost app changed during the build; stopped"
    screencapture -x -o -l "$WID" "$OUT/after.png"
    echo "captured $OUT/before.png and $OUT/after.png (window $WID)"
    ;;
  clean)
    pkill -f "$APP/Contents/MacOS/" 2>/dev/null || true
    [ -d "$CAP" ] && rm -rf "${CAP:?}"
    defaults delete "$ID" 2>/dev/null || true
    echo "cleaned"
    ;;
  *) die "usage: prepare <ModernTex.app> | fix <out dir> | clean" ;;
esac
