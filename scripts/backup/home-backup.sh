#!/bin/bash
# Nightly backup of important home-folder data to the external SSD.
# Dated snapshots, unchanged files hardlinked to earlier ones, so each extra night costs only the files that changed.
# The 14 newest complete snapshots are kept (2026-10-24; from 2026-10-12 only the newest was kept, because the
# --link-dest list split "Extreme SSD" at the space, so no file was ever hardlinked and every snapshot was a full copy).
# ~/.claude is left out: claude-backup.sh keeps its own 14 days of it (2026-10-24). home-backup-cloud.sh sends a
# weekly full archive and nightly archives of the changed files to iCloud and OneDrive.
# No --delete on the copy itself, so a wiped source folder cannot erase the newest snapshot until the next good run replaces it.
#
# Safeguard (added 2026-10-10): rsync exits 23 for "some files could not be copied" and this script tolerates that,
# which let a snapshot with most of its data missing pass as a success for five nights. After every run the snapshot
# is now checked before it counts:
#   1. every source folder that holds files must have at least one file in the snapshot;
#   2. the snapshot's file count must be at least 85% of the last good snapshot's (stored in $ROOT/.last-good-count;
#      if a drop is real, such as a big clean-out or more iCloud evictions, delete that file once).
# A snapshot that fails is renamed INCOMPLETE-<date>-<time>, so it is never a link-dest base and never counts toward the 14
# kept; nothing is pruned; the job exits non-zero (4 = a folder is missing, 5 = too small, 6 = hard-link failures) and a
# notification appears.
#
# Hard links vs the Claude session files (2026-12-13): from 2026-12-08 rsync logged ~3,300 "hard link ...: Cross-device
# link" errors a night, all under Library/Application Support/Claude/claude-code-sessions, and exited 23 every night.
# rsync does not fall back to copying when a --link-dest link fails, so those files were missing from the snapshot, and
# the checks above could not see it (the folder was not empty, the count stayed over 85%). That folder is small JSON, so
# it is now copied in a second pass WITHOUT --link-dest (NOLINK_DIRS below), and any "Cross-device link" error left in
# the log fails the snapshot (exit 6) instead of passing as rc=23.
#
# Check an existing snapshot without changing anything:   bash home-backup.sh --verify 2026-10-10
# Test copy: HOME_BACKUP_ROOT=/tmp/x/root HOME=/tmp/x/home bash home-backup.sh  (the SSD must still be mounted)
#
# rsync died with "Too many open files" (rc 11) on 2026-10-08 and 2026-10-09; the default limit is 256.
VERIFY=""
if [ "${1:-}" = "--verify" ]; then VERIFY="${2:?usage: home-backup.sh --verify YYYY-MM-DD}"; fi
ulimit -n 65536 2>/dev/null || ulimit -n 10240 2>/dev/null
ROOT="${HOME_BACKUP_ROOT:-/Volumes/Extreme SSD/Backups/home-benampel}"
[ -d "/Volumes/Extreme SSD" ] || { echo "$(date): SSD not mounted, skipping"; exit 0; }
FREE_KB=$(df -k "/Volumes/Extreme SSD" | awk 'NR==2{print $4}')
[ "$FREE_KB" -gt 20000000 ] || { echo "$(date): under 20 GB free on SSD, skipping"; exit 1; }
mkdir -p "$ROOT" || exit 1
TODAY="$ROOT/${VERIFY:-$(date +%Y-%m-%d)}"
if [ -n "$VERIFY" ]; then
  [ -d "$TODAY" ] || { echo "no snapshot at $TODAY"; exit 2; }
else
  mkdir -p "$TODAY"
fi
# Up to 10 earlier snapshots (rsync allows 20) to hardlink unchanged files from: after nights that stopped early the
# newest snapshots are incomplete, and linking only to them would copy everything again.
# Read line by line: the old `for prev in $(ls ...)` split "/Volumes/Extreme SSD/..." at the space, rsync ignored the two
# halves, and nothing was hardlinked (fixed 2026-10-24).
LINK=()
while IFS= read -r prev; do
  [ -d "$prev" ] && LINK+=(--link-dest="$prev")
done < <(ls -1d "$ROOT"/20* 2>/dev/null | grep -v "$TODAY" | sort | tail -10)
cd "$HOME" || exit 1
LIST=$(mktemp)
LIST_NOLINK=$(mktemp)
RSYNC_ERR=$(mktemp)
# Sources copied in a second pass without --link-dest (see the 2026-12-13 note at the top). Paths relative to $HOME.
NOLINK_DIRS=("Library/Application Support/Claude/claude-code-sessions")
# Folders iCloud may evict files from. A "dataless" placeholder cannot be read from a background job: rsync aborts the
# whole run with "mmap: Resource deadlock avoided" (rc 20), and everything listed after it is never copied (2026-10-06 on).
# Those files already live in iCloud, so they are listed out here and left behind; the rest of the folder is backed up.
CLOUD_DIRS=" Desktop Documents Downloads Pictures "
SKIPPED=0
SOURCES=()
for p in .claude.json .ssh .gitconfig .zshrc .zprofile .zsh_sessions .bash_profile .profile .purplelink .purplelink-logs \
  .tiktok_pipeline .stats-chrome .photo-automation-chrome .faa-chrome .gsu_outlook .headroom .impeccable .config bin .local \
  Desktop Documents Downloads Pictures PersonalTexts LaTeX-Build chiptune-radio \
  Library/LaunchAgents Library/Scripts Library/Keychains Library/Preferences Library/Fonts \
  "Library/Application Support/Claude/claude_desktop_config.json" "Library/Application Support/Claude/config.json" \
  "Library/Application Support/Claude/claude-code-sessions" "Library/Application Support/Claude/local-agent-mode-sessions" \
  "Library/Application Support/Claude/git-shadow" "Library/Application Support/Code/User" ; do
  [ -e "$p" ] || continue
  SOURCES+=("$p")
  nolink=0
  for n in "${NOLINK_DIRS[@]}"; do [ "$p" = "$n" ] && nolink=1; done
  if [ "$nolink" = 1 ]; then echo "$p" >> "$LIST_NOLINK"; continue; fi
  case "$CLOUD_DIRS" in
    *" $p "*)
      # Regular files only: a broken symlink in the list (a dangling node_modules link) makes this rsync stop reading
      # the list at that entry, silently dropping everything after it. node_modules is excluded anyway.
      find "$p" -name node_modules -prune -o -type f ! -flags +dataless -print
      SKIPPED=$((SKIPPED + $(find "$p" -type f -flags +dataless 2>/dev/null | wc -l)))
      ;;
    *) echo "$p" ;;
  esac
done > "$LIST"
echo "$(date): skipping $SKIPPED iCloud-only file(s)"

fail_snapshot() {   # $1 = what is wrong, $2 = exit code
  echo "$(date): SNAPSHOT INCOMPLETE: $1"
  if [ -z "$VERIFY" ]; then
    bad="$ROOT/INCOMPLETE-$(basename "$TODAY")-$(date +%H%M)"
    mv "$TODAY" "$bad" 2>/dev/null && echo "$(date): kept as $bad; older snapshots left untouched"
    osascript -e 'display notification "A nightly snapshot is incomplete. See ~/Library/Logs/home-backup.log" with title "Home backup"' >/dev/null 2>&1
  fi
  exit "$2"
}

# Same flags for both passes; only the --link-dest list differs. rsync's own messages are kept in $RSYNC_ERR as well as
# the log, so the check below can look for hard-link failures.
EXCLUDES=(--exclude "Singleton*" --exclude "*.sock"
  --exclude "DawnGraphiteCache" --exclude "DawnWebGPUCache" --exclude "GraphiteDawnCache"
  --exclude 'Cache' --exclude 'Caches' --exclude 'Code Cache' --exclude 'GPUCache' --exclude 'ShaderCache' --exclude 'Service Worker/CacheStorage'
  --exclude 'node_modules' --exclude '.DS_Store' --exclude '__pycache__'
  --exclude '.purplelink/pm-results/xarb/registry.sqlite*')
run_rsync() {   # $1 = files-from list; the rest = --link-dest args
  local list="$1"; shift
  rsync -aRr --no-specials --no-devices "${EXCLUDES[@]}" "$@" --files-from="$list" "$HOME/" "$TODAY/" 2>>"$RSYNC_ERR"
}
if [ -z "$VERIFY" ]; then
  run_rsync "$LIST" "${LINK[@]}"
  RC=$?
  if [ -s "$LIST_NOLINK" ]; then
    run_rsync "$LIST_NOLINK"
    RC2=$?
    # keep the worse of the two codes, but an rc of 0 never hides a failure from the other pass
    if [ $RC -eq 0 ] || { [ $RC2 -ne 0 ] && [ $RC2 -gt $RC ]; }; then RC=$RC2; fi
  fi
  cat "$RSYNC_ERR" >&2
else
  RC=0
fi
XDEV=$(grep -c 'Cross-device link' "$RSYNC_ERR" 2>/dev/null || true)
rm -f "$LIST" "$LIST_NOLINK" "$RSYNC_ERR"
# rsync exit 23/24 = some files vanished or unreadable; the checks below decide whether the snapshot is still usable
if [ $RC -ne 0 ] && [ $RC -ne 23 ] && [ $RC -ne 24 ]; then fail_snapshot "rsync failed rc=$RC" "$RC"; fi
# A failed hard link is a file that was not copied, and rc 23 would hide it (2026-12-08 to 12-12).
if [ "${XDEV:-0}" -gt 0 ] 2>/dev/null; then fail_snapshot "$XDEV hard-link failure(s) (Cross-device link), those files are not in the snapshot" 6; fi

# --- the safeguard -----------------------------------------------------------------------------------------------
has_backupable() {   # does this source hold at least one file the backup should have copied?
  local p="$1" skipcloud=()
  [ -f "$p" ] && return 0
  case "$CLOUD_DIRS" in *" $p "*) skipcloud=(! -flags +dataless) ;; esac
  [ -n "$(find "$p" \( -name node_modules -o -name Cache -o -name Caches -o -name 'Code Cache' -o -name GPUCache \
      -o -name ShaderCache -o -name DawnGraphiteCache -o -name DawnWebGPUCache -o -name GraphiteDawnCache \
      -o -name __pycache__ -o -path '*/Service Worker/CacheStorage' \) -prune -o \
      -type f ! -name .DS_Store ! -name 'Singleton*' ! -name '*.sock' "${skipcloud[@]}" -print -quit 2>/dev/null)" ]
}
snapshot_has() {     # is there at least one file for this source in the snapshot?
  local q="$TODAY/$1"
  [ -f "$q" ] && return 0
  [ -d "$q" ] && [ -n "$(find "$q" -type f -print -quit 2>/dev/null)" ]
}
MISSING=""
for p in "${SOURCES[@]}"; do
  has_backupable "$p" || continue
  snapshot_has "$p" || MISSING="$MISSING [$p]"
done
[ -z "$MISSING" ] || fail_snapshot "nothing was copied for:$MISSING" 4

COUNT=$(find "$TODAY" -type f | wc -l | tr -d ' ')
STATE="$ROOT/.last-good-count"
LAST=""; [ -f "$STATE" ] && LAST=$(tr -d ' \n' < "$STATE")
case "$LAST" in ''|*[!0-9]*) LAST="" ;; esac
if [ -n "$LAST" ] && [ "$COUNT" -lt $((LAST * 85 / 100)) ]; then
  fail_snapshot "$COUNT files, but the last good snapshot had $LAST (if that drop is real, delete $STATE)" 5
fi
if [ -n "$VERIFY" ]; then echo "$(date): $TODAY passes ($COUNT files, last good: ${LAST:-none})"; exit 0; fi
echo "$COUNT" > "$STATE"
# --- cloud copy, then keep the 14 newest snapshots -------------------------------------------------------------------
# Only a snapshot that passed gets here. home-backup-cloud.sh sends it to iCloud Drive and OneDrive (a weekly full, or
# tonight's changed files; it decides). The cloud step runs before pruning because it reads tonight's changes from
# hardlink counts, which need the previous snapshot. A failed cloud step does not stop the pruning: the guard above
# already proved this snapshot good, and the cloud step logs its own failure.
bash "$(dirname "$0")/home-backup-cloud.sh" "$TODAY" || { CRC=$?; echo "$(date): cloud step failed rc=$CRC (snapshot kept)"; OFFSITE=" OFF-SITE COPY FAILED, local snapshot only;"; }
KEEP=14
n=0
while IFS= read -r snap; do
  n=$((n + 1))
  [ "$n" -le "$KEEP" ] && continue
  [ "$snap" = "$TODAY" ] && continue
  case "$snap" in "${ROOT:?}"/20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]) rm -rf "$snap" ;; esac
done < <(ls -1d "${ROOT:?}"/20[0-9][0-9]-[0-9][0-9]-[0-9][0-9] 2>/dev/null | sort -r)
# INCOMPLETE snapshots are kept for 14 days to look at, then removed.
CUTOFF=$(date -v-14d +%Y-%m-%d)
while IFS= read -r bad; do
  d=$(basename "$bad" | cut -c12-21)   # INCOMPLETE-YYYY-MM-DD-HHMM
  case "$d" in 20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]) [ "$d" \< "$CUTOFF" ] && rm -rf "$bad" ;; esac
done < <(ls -1d "${ROOT:?}"/INCOMPLETE-* 2>/dev/null)
echo "$(date): backup done${OFFSITE:-} rc=$RC, $COUNT files -> $TODAY ($(du -sh "$TODAY" | cut -f1))"
