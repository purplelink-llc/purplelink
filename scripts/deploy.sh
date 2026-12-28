#!/usr/bin/env bash
# Production deploy wrapper for purplelink.llc.
#
# Default behavior:
#   1. Regenerates site/sitemap.xml from the pages actually on disk.
#   2. Deploys site/ to Netlify --prod with the latest commit subject as the message.
#   3. Pushes any local-only commits to origin, so this deploy survives.
#   4. Pings IndexNow about any URLs whose sitemap lastmod is today.
#
# Usage:
#   bash scripts/deploy.sh                  # frontend + IndexNow
#   bash scripts/deploy.sh --backend         # Modal only: app.py + both MCP apps; never Netlify (see below)
#   bash scripts/deploy.sh --message "..."   # custom Netlify deploy message
#   bash scripts/deploy.sh --skip-ping       # frontend only, no IndexNow
#   bash scripts/deploy.sh --ping-all        # ping every URL in the sitemap
#   bash scripts/deploy.sh --dry-run         # print the planned actions, don't execute
#
# --backend is Modal only. It deploys backend/app.py (purplelink-latextools), citation_mcp_app.py and
# compile_mcp_app.py, never touches Netlify, the sitemap or IndexNow, and refuses to run unless HEAD contains
# origin/main and the tree is clean (no tracked changes, no untracked files under backend/). It prints the apps and
# the commit it deployed. Combine with --dry-run to see the checks and the commands without running them.
# Frontend publishes follow the batched builds (06:00 and 17:00 ET); a plain run of this script is for emergencies.
#
# Exits non-zero on first failure. IndexNow is best-effort — its failure is
# reported but does not fail the deploy (your site is already live).
set -euo pipefail

MESSAGE=""
DO_BACKEND=0
SKIP_PING=0
PING_ALL=0
DRY_RUN=0
DONE_APPS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --backend)    DO_BACKEND=1; shift ;;
    --skip-ping)  SKIP_PING=1; shift ;;
    --ping-all)   PING_ALL=1; shift ;;
    --message)    MESSAGE="$2"; shift 2 ;;
    --dry-run)    DRY_RUN=1; shift ;;
    -h|--help)
      grep '^#' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      echo "unknown arg: $1" >&2
      exit 1 ;;
  esac
done

# Run from repo root regardless of invocation path
cd "$(dirname "$0")/.."
# --- Backend only: Modal, no Netlify ---------------------------------------------
# Runs before the frontend guards below because none of them apply here. Lessons it encodes: on 2026-12-09 a stale
# worktree shipped old code as a Modal version, and on 2026-12-11 this flag turned out to publish the whole site and
# to skip the two MCP apps.
if [[ $DO_BACKEND -eq 1 ]]; then
  MODAL_CMD="${MODAL_CMD:-modal}"
  BACKEND_APPS=(
    "purplelink-latextools|app.py"
    "purplelink-citation-mcp|citation_mcp_app.py"
    "purplelink-latex-mcp|compile_mcp_app.py"
  )
  if ! git fetch -q origin main 2>/dev/null; then
    echo "REFUSING TO DEPLOY: could not fetch origin/main, so cannot tell whether HEAD is current." >&2
    exit 2
  fi
  if ! git merge-base --is-ancestor origin/main HEAD; then
    echo "REFUSING TO DEPLOY: HEAD ($(git rev-parse --short HEAD)) does not contain origin/main ($(git rev-parse --short origin/main))." >&2
    echo "Fix: git checkout --detach origin/main   (or rebase), then re-run." >&2
    exit 2
  fi
  DIRTY="$(git status --porcelain --untracked-files=no)"
  UNTRACKED="$(git ls-files --others --exclude-standard -- backend)"
  if [[ -n "$DIRTY" || -n "$UNTRACKED" ]]; then
    echo "REFUSING TO DEPLOY: the tree is not clean. Modal uploads backend/ as it is on disk." >&2
    { [[ -z "$DIRTY" ]] || printf '%s\n' "$DIRTY"; [[ -z "$UNTRACKED" ]] || printf '?? %s\n' $UNTRACKED; } | head -8 >&2
    echo "Fix: deploy from a clean worktree, e.g. git worktree add --detach <path> origin/main" >&2
    exit 2
  fi
  SHA="$(git rev-parse --short HEAD)"
  SUBJECT="$(git log -1 --pretty=%s)"
  printf "\n=== backend deploy of %s: %s ===\n" "$SHA" "$SUBJECT"
  for entry in "${BACKEND_APPS[@]}"; do
    app="${entry%%|*}"; file="${entry##*|}"
    if [[ $DRY_RUN -eq 1 ]]; then
      echo "  · (cd backend && $MODAL_CMD deploy $file)   # $app"
    else
      printf "\n=== %s deploy %s (%s) ===\n" "$MODAL_CMD" "$file" "$app"
      (cd backend && $MODAL_CMD deploy "$file")
      DONE_APPS+=("$app")
    fi
  done
  if [[ $DRY_RUN -eq 1 ]]; then
    echo "dry run: checks passed (HEAD contains origin/main, tree clean); nothing was deployed. Netlify is never touched."
  else
    echo
    echo "Deployed ${DONE_APPS[*]} from commit $SHA ($SUBJECT)."
    echo "Next: stop warm containers older than this deploy (modal container list --json; modal container stop -y <id>), then live-test one merged fix."
  fi
  exit 0
fi

# A page still carrying a placeholder (for example a YouTube id waiting on an upload) must not go live.
if grep -rIl "PENDING_UPLOAD" site --include=*.html >/dev/null 2>&1; then
  echo "ERROR: placeholder PENDING_UPLOAD still on: $(grep -rIl 'PENDING_UPLOAD' site --include=*.html | tr '\n' ' ')" >&2
  exit 1
fi

# --- Sync guard: never publish a working copy that is BEHIND origin ----------
# The content cron (Modal) commits digests to GitHub; this script publishes the
# LOCAL site/ tree. If local is behind origin, deploying would revert the live
# site to stale content (this exact bug shipped once). Fetch and refuse to
# deploy when origin has commits we don't hold. Override with FORCE_DEPLOY=1
# only when you deliberately mean to publish local-only state.
BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
if git fetch -q origin "$BRANCH" 2>/dev/null; then
  BEHIND="$(git rev-list --count "HEAD..origin/$BRANCH" 2>/dev/null || echo 0)"
  AHEAD="$(git rev-list --count "origin/$BRANCH..HEAD" 2>/dev/null || echo 0)"
  if [[ "${BEHIND:-0}" -gt 0 && "${FORCE_DEPLOY:-0}" != "1" ]]; then
    echo "REFUSING TO DEPLOY: local is $BEHIND commit(s) behind origin/$BRANCH." >&2
    echo "Deploying now would publish stale content and revert the live site." >&2
    echo "Fix: git pull --rebase origin $BRANCH   (then re-run), or FORCE_DEPLOY=1 to override." >&2
    exit 2
  fi
  [[ "${AHEAD:-0}" -gt 0 ]] && echo "note: local is $AHEAD commit(s) ahead of origin/$BRANCH (unpushed)."
else
  echo "warning: could not fetch origin/$BRANCH — deploying without a sync check."
fi

# Default message: latest commit subject
if [[ -z "$MESSAGE" ]]; then
  MESSAGE="$(git log -1 --pretty=%s)"
fi

# Warn (don't block) on uncommitted changes — the user might be deploying
# intentionally-dirty state for preview, but they should at least see it.
if [[ -n "$(git status --porcelain 2>/dev/null || true)" ]]; then
  echo "warning: uncommitted changes detected"
  git status --short | head -5
  echo
fi

step() { printf "\n=== %s ===\n" "$*"; }

if [[ $DRY_RUN -eq 1 ]]; then
  step "DRY RUN — planned actions"
  echo "  · python3 scripts/gen_sitemap.py"
  echo "  · python3 scripts/check_og_images.py"
  python3 scripts/check_og_images.py 2>&1 | sed 's/^/      /' || true
  python3 scripts/gen_sitemap.py --check 2>&1 | sed 's/^/      /' || true
  echo "  · netlify deploy --prod --dir site --message \"$MESSAGE\""
  if [[ "${AHEAD:-0}" -gt 0 ]]; then
    echo "  · git push origin $BRANCH   ($AHEAD commit(s) unpushed)"
  fi
  if [[ $SKIP_PING -eq 0 ]]; then
    if [[ $PING_ALL -eq 1 ]]; then
      echo "  · python3 scripts/indexnow_ping.py --all"
    else
      echo "  · python3 scripts/indexnow_ping.py    (today's lastmod URLs)"
    fi
  fi
  exit 0
fi

# 2. Sitemap
# Regenerated from disk on every deploy. It used to be hand-maintained and had
# drifted to 84 URLs against 105 indexable pages; Search Console showed the
# effect for /guides/word-to-latex/ as "No referring sitemaps detected" and no
# crawl ever. Generating it here means a new page cannot ship undiscoverable.
# Existing <priority>/<changefreq> tuning is preserved, and lastmod comes from
# each file's last commit, so the IndexNow step below still pings only what
# genuinely changed.
step "regenerate sitemap"
python3 scripts/gen_sitemap.py

# 2a. Shared layout
# The header nav and footer are defined once in scripts/apply_layout.py and
# stamped onto every page (except the cron-owned digest). Runs before the
# fingerprint step so both see the final HTML.
step "apply shared layout"
python3 scripts/apply_layout.py

# 2b. Asset fingerprints
# Every local CSS/JS reference carries ?v=<hash of the file>, so a changed asset
# is a new URL and the assets themselves can be cached hard (see netlify.toml).
# This MUST run before every deploy: the immutable headers mean an asset that
# ships without a fresh stamp stays cached for a year. The committed pages are
# bare (docs/designs/generated-files-at-build.md), so stamp here and strip the
# stamps again on exit, success or not; --strip removes only the stamps, so
# other edits in site/ (the sitemap above, uncommitted work) stay as they are.
step "fingerprint assets"
trap 'python3 scripts/fingerprint_assets.py --strip >/dev/null' EXIT
python3 scripts/fingerprint_assets.py --force-in-place
python3 scripts/fingerprint_assets.py --check

# 2b2. llms-full.txt
# The readable text of the main pages for language models, regenerated from
# the HTML so it always matches what the pages say.
step "regenerate llms-full.txt"
python3 scripts/gen_llms_full.py

# 2b3. Atom feeds
# Atom feeds for the blog, guides, tools and changelog, rebuilt from each page's own data.
step "regenerate Atom feeds"
python3 scripts/gen_blog_feed.py

# 2b4. Site search index
# Titles, descriptions and headings of the indexable pages, for /search/.
step "regenerate Abstract Checker venues"
python3 scripts/gen_venue_json.py

step "regenerate search index"
python3 scripts/gen_search_index.py

# 2c. Share images
# A page whose og:image file doesn't exist shares with no picture; stop here
# rather than ship it.
step "check share images"
python3 scripts/check_og_images.py

# 2c. Content checks: placeholders, inline styles, pages missing from their
# index, and Amazon links without the tag or disclosure. Strict here, since a
# manual deploy has someone watching.
step "check content"
python3 scripts/check_content.py --strict

# 3. Frontend
step "netlify deploy --prod"
netlify deploy --prod --dir site --message "$MESSAGE"

# 3b. Push guard — a CLI deploy is not durable on its own. This site is also
# connected to GitHub, and Netlify auto-deploys on every push to $BRANCH
# (Modal's digest cron pushes there daily). If local commits stay unpushed,
# the next cron push rebuilds from origin's stale tree and silently reverts
# whatever this deploy just shipped — that's exactly how the AdSense-on-
# noindex-pages fix (2026-09-06) got undone by the next day's digest run.
# Push here so origin matches what just went live.
step "sync to origin"
if [[ "${AHEAD:-0}" -gt 0 ]]; then
  if git push -q origin "$BRANCH"; then
    echo "pushed $AHEAD commit(s) to origin/$BRANCH — this deploy is now durable"
  else
    echo "WARNING: push to origin/$BRANCH failed. This deploy WILL be reverted" >&2
    echo "by the next git-triggered Netlify build (e.g. tomorrow's digest cron)." >&2
    echo "Resolve manually: git pull --rebase origin $BRANCH && git push origin $BRANCH" >&2
  fi
else
  echo "already in sync with origin/$BRANCH"
fi

# 4. IndexNow (best-effort)
if [[ $SKIP_PING -eq 0 ]]; then
  step "IndexNow ping"
  if [[ $PING_ALL -eq 1 ]]; then
    python3 scripts/indexnow_ping.py --all || echo "(IndexNow ping failed — non-fatal)"
  else
    python3 scripts/indexnow_ping.py || echo "(IndexNow ping failed — non-fatal)"
  fi
fi

step "done"
echo "https://purplelink.llc"
