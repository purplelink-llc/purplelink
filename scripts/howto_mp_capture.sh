#!/bin/bash
# Real app captures for the daily ModernPaper PDF videos, taken in the background (docs/mac-app-ui-testing.md).
#
#   bash scripts/howto_mp_capture.sh prepare <built ModernPaper.app>
#       Copies the app to $MP_CAP_DIR (default /private/tmp/mp-howto-capture), gives the copy the bundle id
#       llc.purplelink.modernpaper.howtocap.handtest, turns Sparkle off, signs it ad hoc and turns App Nap off for it.
#       The id ends in .handtest, so ModernPaper keeps its trial and key in memory (RectoLicense.keepsStoresInMemory)
#       and nothing is written to the Keychain. It is NOT llc.purplelink.modernpaper.handtest, which the release gate
#       uses, and the copy lives outside the Recto build folder, whose checks pkill by that path.
#   bash scripts/howto_mp_capture.sh shot <file.pdf> <out.png> [seconds] [-- app args...]
#       Opens the file in the copy without taking focus (open -g -n), waits, captures only the copy's window
#       (screencapture -l, no shadow), and quits the copy by pid.
#   bash scripts/howto_mp_capture.sh redact <file.pdf> <out-base> <words>
#       Saves a redacted copy (<out-base>.pdf) through the call Redact > Save Redacted Copy makes, using the app's own
#       --redact-check launch option, and writes its report to <out-base>.
#   bash scripts/howto_mp_capture.sh clean
#       Removes the copy, its preferences and its Application Support folder.
#
# Guards: stops if the frontmost app changes during a step, if the copy's pid dies early, and at the first crash.
# Never use it on Ben's own documents: capture invented files made for the video (video/howto/fixtures/).
set -u
ID="llc.purplelink.modernpaper.howtocap.handtest"
CAP="${MP_CAP_DIR:-/private/tmp/mp-howto-capture}"
APP="$CAP/ModernPaperHowto.app"
die() { echo "howto_mp_capture: $*" >&2; exit 1; }
front() { lsappinfo info -only bundleid "$(lsappinfo front)" 2>/dev/null | sed 's/.*=//'; }

window_id() {   # first on-screen window of a pid, from the window server list
  osascript -l JavaScript -e '
    ObjC.import("CoreGraphics");
    function run(a) {
      var list = ObjC.castRefToObject($.CGWindowListCopyWindowInfo($.kCGWindowListOptionAll, 0)).js;
      for (var w of list) {
        var d = w.js;
        if (d.kCGWindowOwnerPID.js == Number(a[0]) && d.kCGWindowLayer.js == 0 && d.kCGWindowBounds.js.Height.js > 200)
          return String(d.kCGWindowNumber.js);
      }
      return "";
    }' "$1"
}

launch() {   # launch <file> <log> [args...]; prints the pid
  local file="$1" log="$2"; shift 2
  local before; before=$(pgrep -f "$APP/Contents/MacOS/" | tr '\n' ' ')
  # The app reads PDF paths from its arguments; any other file (.docx, .md, .html, pictures) goes as a document to open.
  case "$file" in
    *.pdf|*.PDF) open -g -n -a "$APP" --stderr "$log" --args "$file" "$@" || die "open failed" ;;
    *) open -g -n -a "$APP" --stderr "$log" "$file" --args "$@" || die "open failed" ;;
  esac
  local pid=""
  for _ in $(seq 1 50); do
    pid=""
    for p in $(pgrep -f "$APP/Contents/MacOS/"); do
      [[ " $before " == *" $p "* ]] || { pid="$p"; break; }
    done
    [ -n "$pid" ] && break; sleep 0.2
  done
  [ -n "$pid" ] || die "the copy did not start"
  echo "$pid"
}

case "${1:-}" in
  prepare)
    SRC="${2:?built ModernPaper.app}"
    [ -d "$SRC/Contents/MacOS" ] || die "not an app: $SRC"
    case "$CAP" in /private/tmp/*|/private/var/folders/*) ;; *) die "MP_CAP_DIR must be under /private/tmp" ;; esac
    mkdir -p "$CAP"
    [ -d "$APP" ] && rm -rf "${APP:?}"
    ditto "$SRC" "$APP"
    P="$APP/Contents/Info.plist"
    /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $ID" "$P"
    /usr/libexec/PlistBuddy -c "Delete :SUFeedURL" "$P" 2>/dev/null
    /usr/libexec/PlistBuddy -c "Add :SUEnableAutomaticChecks bool false" "$P" 2>/dev/null \
      || /usr/libexec/PlistBuddy -c "Set :SUEnableAutomaticChecks false" "$P"
    [ -d "$APP/Contents/PlugIns" ] && rm -rf "${APP:?}/Contents/PlugIns"
    codesign --force --deep -s - "$APP" 2>/dev/null || die "codesign failed"
    defaults write "$ID" NSAppSleepDisabled -bool YES
    echo "prepared $APP ($ID)"
    ;;
  shot)
    FILE="${2:?file}"; OUT="${3:?out.png}"; WAIT="${4:-6}"; shift 4 2>/dev/null || shift $#
    [ "${1:-}" = "--" ] && shift
    [ -d "$APP" ] || die "run prepare first"
    F0=$(front)
    PID=$(launch "$FILE" "$CAP/shot.log" "$@") || exit 1
    sleep "$WAIT"
    kill -0 "$PID" 2>/dev/null || die "the copy quit or crashed; see $CAP/shot.log (not relaunching)"
    [ "$(front)" = "$F0" ] || { kill "$PID"; die "the frontmost app changed ($F0 -> $(front)); stopped"; }
    WID=$(window_id "$PID")
    [ -n "$WID" ] || { kill "$PID"; die "no window for pid $PID"; }
    screencapture -x -o -l "$WID" "$OUT" || { kill "$PID"; die "screencapture failed"; }
    kill "$PID"
    echo "captured $OUT (window $WID)"
    ;;
  redact)
    FILE="${2:?file}"; BASE="${3:?out base}"; WORDS="${4:?words}"
    [ -d "$APP" ] || die "run prepare first"
    F0=$(front)
    PID=$(launch "$FILE" "$CAP/redact.log" --redact-check "$BASE" --redact-words "$WORDS") || exit 1
    for _ in $(seq 1 170); do [ -f "$BASE" ] && break; kill -0 "$PID" 2>/dev/null || break; sleep 1; done
    sleep 1; kill "$PID" 2>/dev/null
    [ "$(front)" = "$F0" ] || die "the frontmost app changed during the redact step"
    [ -f "$BASE.pdf" ] || die "no redacted copy; report: $(cat "$BASE" 2>/dev/null)"
    echo "redacted copy $BASE.pdf"
    ;;
  clean)
    pgrep -f "$APP/Contents/MacOS/" >/dev/null && die "the copy is still running"
    [ -d "$APP" ] && { /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -u "$APP" 2>/dev/null; rm -rf "${APP:?}"; }
    defaults delete "$ID" 2>/dev/null
    rm -f "${HOME:?}/Library/Preferences/${ID:?}.plist"
    [ -d "$HOME/Library/Application Support/$ID" ] && rm -rf "${HOME:?}/Library/Application Support/${ID:?}"
    [ -d "$HOME/Library/Saved Application State/$ID.savedState" ] && rm -rf "${HOME:?}/Library/Saved Application State/${ID:?}.savedState"
    ls "$HOME/Library/Logs/DiagnosticReports" 2>/dev/null | grep -i modernpaper && echo "note: crash reports above"
    echo "cleaned"
    ;;
  *) sed -n 2,20p "$0"; exit 2 ;;
esac
