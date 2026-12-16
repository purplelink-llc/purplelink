#!/bin/bash
# launchd entry for com.purplelink.one-dollar-daily-short (installed copy: ~/.purplelink/one-dollar-daily/run.sh).
# Code runs from the jobs-ro worktree at origin/main, so the job does nothing new until the feature is merged.
# Install (after the PR is merged), once:
#   mkdir -p ~/.purplelink/one-dollar-daily && cp video/one-dollar-daily/run.sh ~/.purplelink/one-dollar-daily/run.sh \
#     && cp video/one-dollar-daily/com.purplelink.one-dollar-daily-short.plist ~/Library/LaunchAgents/ \
#     && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.purplelink.one-dollar-daily-short.plist
# Pause: touch ~/.purplelink/one-dollar-daily/PAUSE. Dry run: bash video/one-dollar-daily/run_day.sh --dry-run
# Every step is idempotent (frozen snapshot, reused render, per-platform history), so the launcher may retry.
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/usr/local/bin:/usr/bin:/bin"
echo "=== $(date '+%F %T') one-dollar-daily-short $*"
exec "$HOME/.purplelink/bin/repo-ro.sh" exec /bin/bash video/one-dollar-daily/run_day.sh "$@"
