#!/bin/bash
# Nightly backup of ~/.claude and ~/.claude.json to the Archive HDD (the SSD until 2026-12-28: 34 GB on a drive 96% full). Keeps 3 dated snapshots (hardlinked; 14 until 2026-10-31, about 76 GB).
# Test copy: CLAUDE_BACKUP_DEST=/tmp/x/dest HOME=/tmp/x/home bash claude-backup.sh  (the HDD must still be mounted)
DEST="${CLAUDE_BACKUP_DEST:-/Volumes/Archive HDD/Backups/claude-dot-claude.noindex}"
# launchd gives jobs a 256-file limit; rsync with --link-dest over the skills folder ran out on 2026-10-25
# ("Too many open files"). Raise the soft limit for this run only.
ulimit -n 8192 2>/dev/null || ulimit -n 4096
# The mount list, not [ -d ]: an unplugged drive can leave an empty folder in /Volumes. A missing drive is a failure.
mount | grep -qF " on /Volumes/Archive HDD (" || { echo "$(date): Archive HDD not mounted, NO BACKUP"; exit 1; }
mkdir -p "$DEST" || exit 1
TODAY="$DEST/$(date +%Y-%m-%d)"
PREV=$(ls -1d "$DEST"/20* 2>/dev/null | grep -v "$TODAY" | tail -1)
mkdir -p "$TODAY"
# --link-dest must name the folder that matches the destination: files go to $TODAY/dot-claude/, so the previous copy is
# $PREV/dot-claude. Pointing at $PREV itself (before 2026-10-24) matched nothing, so every snapshot was a full copy.
LINK=(); [ -n "$PREV" ] && [ -d "$PREV/dot-claude" ] && LINK=(--link-dest="$PREV/dot-claude")
# Claude Code writes short-lived backups/.claude.json.backup.<ms> files and deletes them seconds later; skip them.
# Exit 24 means some source files vanished during the copy (live session files): the snapshot is still good.
# 2026-12-13: with the office running sessions around the clock, this rsync reports a file that disappears between the
# file list and the open as "error: <path>: open (2) in /: No such file or directory" and exits 23, not 24, so the 02:30
# and 20:38 runs on 12-13 were logged as failures although only live session files (sessions/*.json, *.key,
# projects/*/precompact.json) had gone. Exit 23 is now treated like 24 when EVERY error line is "No such file or
# directory"; any other error (permissions, disk full, I/O) still fails the run.
ERRF=$(mktemp)
rsync -a "${LINK[@]}" --exclude 'shell-snapshots' --exclude 'session-env' --exclude 'cache' \
  --exclude '.claude.json.backup.*' "$HOME/.claude/" "$TODAY/dot-claude/" 2>"$ERRF"
rc=$?
cat "$ERRF" >&2
if [ "$rc" -eq 23 ]; then
  # lines that report a problem, minus the closing summary line
  OTHER=$(grep -E 'error|rsync:' "$ERRF" | grep -v 'some files/attrs were not transferred' | grep -vc 'No such file or directory')
  if [ "${OTHER:-1}" -eq 0 ] && grep -q 'No such file or directory' "$ERRF"; then
    echo "$(date): files vanished during the copy (rsync exit 23, treated as 24)"
    rc=24
  fi
fi
rm -f "$ERRF"
if [ "$rc" -ne 0 ] && [ "$rc" -ne 24 ]; then echo "$(date): rsync failed (exit $rc)"; exit 1; fi
cp -p "$HOME/.claude.json" "$TODAY/claude.json" 2>/dev/null
ls -1d "$DEST"/20* | sort -r | tail -n +4 | while read -r old; do [ -d "$old" ] && rm -rf "${old:?}"; done
echo "$(date): backup ok -> $TODAY"
