#!/bin/bash
# launchd entry for com.purplelink.one-dollar-daily-short (installed copy: ~/.purplelink/one-dollar-daily/run.sh).
# Code runs from the jobs-ro worktree at origin/main, so the job does nothing new until the feature is merged.
# Every step is idempotent (frozen snapshot, reused render, per-platform history), so the launcher may retry.
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/usr/local/bin:/usr/bin:/bin"
echo "=== $(date '+%F %T') one-dollar-daily-short $*"
exec "$HOME/.purplelink/bin/repo-ro.sh" exec /bin/bash video/one-dollar-daily/run_day.sh "$@"
