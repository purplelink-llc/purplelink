#!/bin/bash
# Called by home-backup.sh after a snapshot passes its checks, before older snapshots are pruned. Puts an off-site copy
# in iCloud Drive and OneDrive (folder SSD-Backup, same as the weekly project job, so icloud-evict.sh keeps the iCloud
# copy cloud-only). 14 days can be restored from the cloud without a full copy every night (2026-10-24):
#
#   Sundays (or when no full is newer than 7 days, or the snapshot has no predecessor):
#     home-full-essentials-DATE.tar.gz  everything except Downloads and Pictures
#     home-full-bulk-DATE.tar.gz        Downloads and Pictures; skipped (logged) if the Mac's disk would drop under 6 GB
#     home-full-claude-DATE.tar.gz      ~/.claude, from claude-backup.sh's newest snapshot (home-backup.sh leaves it out)
#   Other nights:
#     home-delta-DATE.tar.gz            only the files that are new or changed since the previous snapshot: in a
#                                       hardlinked snapshot those are exactly the files with a link count of 1
#   Kept in each cloud: the two newest fulls and the deltas after the older of them, so 7 to 14 days are restorable.
#   An older bulk archive is kept while it is the newest one. The pre-2026-10-24 home-essentials-/home-bulk- files
#   count as a full of their date.
#
# Restore a date D: unpack the newest full on or before D, then every delta after it up to D, in date order, into one
# folder (later files overwrite earlier ones). Deletions are not recorded, so files removed after that full come back.
# An archive larger than HB_PART_BYTES (default 1 GiB) is stored as parts NAME.tar.gz.paaa, .paab, ... (2026-12-17,
# see the disk guard below). Join them before unpacking:   cat NAME.tar.gz.p??? | tar -xzf - -C DEST
# A part set is only ever left in a cloud folder complete: if one part cannot be sent, the parts already sent are removed.
#
# Never uploaded: .ssh, .config, Library/Keychains, browser profile folders, .claude.json, .gsu_outlook, any file named
# like *.env, *token*, *secret*, *private-key*, *.pem, *.key, *.p8 (Apple API keys), .modal.toml, .appstoreconnect, and Binnacle's plain SQLite copies. Keys and tokens go
# off-site through the encrypted copy in docs/growth-briefs/q8-backup-and-restore-runbook-DRAFT.md, not through this job.
#
# Mac disk guard (2026-12-06): every archive is copied only if the Mac keeps HB_MIN_FREE_GB (default 10, was 15 until
# 2026-12-21: with the Mac at 95-96% full and 17-18 GiB free the 15 GB floor left about 3 GiB, so even 1 GiB parts were
# skipped on 12-18 and 12-19 and only two bulk parts got through on 12-20; HB_MIN_FREE_GB=15 puts the old floor back) free after
# the copy; a skipped key archive means nothing is pruned in that destination. Into iCloud, each archive is then
# waited on until iCloud reports it uploaded (up to HB_UPLOAD_WAIT_MIN, default 120) and evicted before the next is
# copied, so the 31 GB Sunday full never sits on the Mac's disk at once. That Sunday it did: the disk ran out
# (OneDrive copies failed with ENOSPC) and iCloud left 31 GB of .part files in CloudDocs/session/i; the size of that
# folder is now logged after each run.
# Parts (2026-12-17): the guard is checked per file, so with the Mac at 95-96% full (17 GiB free) every archive over
# about 2 GiB was skipped, night after night. Archives are now cut into parts of HB_PART_BYTES (tar is piped into split,
# so the staging disk never holds an archive twice), so the guard only needs one part of headroom and iCloud evicts
# each part before the next. A failed pack is retried once and logs the staging disk's free space: "failed gzip test"
# on home-full-claude (and once home-full-bulk) hit the full-mode runs of 2026-12-01, 12-13 and 12-15 while the SSD
# that holds the staging folder was at 96%, which fits a truncated archive; not proven. The floor itself is unchanged. OneDrive's
# copies are freed the same way since 2026-12-26; the guard still protects the disk
# and a set that cannot be completed is removed again.
# Upload confirmation (2026-12-17): a copy in the iCloud or OneDrive folder only proves it reached the Mac's disk. Each
# file sent is now waited on until the cloud reports it uploaded (ubiquitousItemIsUploaded, which OneDrive's File
# Provider reports too), up to HB_UPLOAD_WAIT_MIN. Nothing is pruned in a destination, and .last-cloud-full is not
# written, unless every file of tonight's key archive is uploaded there; and prune only counts a full toward the two
# kept when every file of it is uploaded. On 2026-12-06 a full that was only local counted, and the older fulls went.
#
# Retries (2026-12-29): OneDrive now and then refuses a copy ("Operation timed out"), and one refusal used to throw away the
# whole set, so each copy gets HB_COPY_TRIES tries (default 4, waiting 30, 60, 120 s). OneDrive also reports a file
# uploaded within seconds while it still refuses to free it (NSFileProviderError -2008) until the upload is really over,
# so freeing is retried every 10 s for up to HB_EVICT_WAIT_S (default 600), at most HB_EVICT_TOTAL_S (2400) a run.
# Catch-up: HB_ONLY=OneDrive HB_MODE=full home-backup-cloud.sh SNAPSHOT sends one full to the cloud folders whose path
# contains that text and leaves the other folders and their state lines alone.
#
# Usage: home-backup-cloud.sh /path/to/snapshot-dir
# Test overrides (nothing else reads them): HB_STAGE, HB_DESTS (colon-separated folders), HB_CLAUDE_ROOT,
# HB_NO_PRUNE=1 (send, delete nothing older), HB_MODE=full|delta, HB_DISK_FREE_KB, HB_PART_BYTES, HB_SPACE_WAIT_S,
# HB_FULL_MIN_FREE_GB, HB_STAGE_FREE_MB (pretend the staging drive has this much free),
# HB_EVICT_LOG (with HB_DESTS: file that lists what would be freed), HB_EVICT_RC,
# HB_NOT_UPLOADED (with HB_DESTS: space-separated archive names whose files report not uploaded).
set -u
SNAP="${1:?usage: home-backup-cloud.sh SNAPSHOT_DIR}"
[ -d "$SNAP" ] || { echo "$(date): cloud step: no snapshot at $SNAP"; exit 2; }
DATE=$(basename "$SNAP")
ROOT=$(dirname "$SNAP")
STAGE="${HB_STAGE:-/Volumes/Archive HDD/Backups/cloud-stage.noindex}"   # on the SSD until 2026-12-27
CLAUDE_ROOT="${HB_CLAUDE_ROOT:-/Volumes/Archive HDD/Backups/claude-dot-claude.noindex}"   # on the SSD until 2026-12-28
FULL_STATE="$ROOT/.last-cloud-full"
KEEP_FULLS=2
# One line per cloud folder that holds an unbroken run of copies: "DATE<tab>folder", DATE = the last night it got (2026-12-25).
# A delta holds only what changed since the previous snapshot, so after a night a folder missed, a delta there would
# look fresh and hide a gap. No folder up to the previous snapshot means a full tonight.
CHAIN_STATE="$ROOT/.last-cloud-ok"
PART_BYTES="${HB_PART_BYTES:-1073741824}"

DESTS=()
if [ -n "${HB_DESTS:-}" ]; then
  IFS=: read -r -a DESTS <<< "$HB_DESTS"
else
  [ -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs" ] && DESTS+=("$HOME/Library/Mobile Documents/com~apple~CloudDocs/SSD-Backup")
  [ -d "$HOME/Library/CloudStorage/OneDrive-Personal" ] && DESTS+=("$HOME/Library/CloudStorage/OneDrive-Personal/SSD-Backup")
fi
if [ -n "${HB_ONLY:-}" ]; then
  PICKED=()
  for d in ${DESTS[@]+"${DESTS[@]}"}; do case "$d" in *"$HB_ONLY"*) PICKED+=("$d") ;; esac; done
  DESTS=(${PICKED[@]+"${PICKED[@]}"})
fi
[ ${#DESTS[@]} -gt 0 ] || { echo "$(date): cloud step: no cloud folder available"; exit 1; }
mkdir -p "$STAGE" || exit 1
# One run at a time: every run empties the staging folder when it starts and when it ends, so a second one would take
# the first one's archives away mid-upload (2026-12-25). A lock whose process is gone is taken over.
LOCK="${STAGE:?}.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  OTHER=$(cat "$LOCK/pid" 2>/dev/null || true)
  if [ -n "$OTHER" ] && ps -p "$OTHER" -o command= 2>/dev/null | grep -q "home-backup-cloud"; then
    echo "$(date): cloud step: another run (pid $OTHER) is still uploading; nothing sent for $DATE"; exit 6
  fi
  echo "$(date): cloud step: taking over a lock left by a run that is gone"
fi
echo $$ > "$LOCK/pid"
trap 'rm -f "${LOCK:?}/pid"; rmdir "${LOCK:?}" 2>/dev/null' EXIT
rm -f "${STAGE:?}"/*.part "${STAGE:?}"/home-*.tar.gz "${STAGE:?}"/home-*.tar.gz.p[a-z][a-z][a-z]

EXCL=(--exclude './.ssh' --exclude './.config' --exclude './Library/Keychains' --exclude './.claude.json'
  --exclude './.gsu_outlook' --exclude './.stats-chrome' --exclude './.photo-automation-chrome' --exclude './.faa-chrome'
  --exclude '*.env' --exclude '*token*' --exclude '*secret*' --exclude '*private-key*' --exclude '*.pem' --exclude '*.key'
  --exclude '*.p8' --exclude '.modal.toml' --exclude './.appstoreconnect'
  # Binnacle (company books): its plain SQLite copies stay on the SSD snapshot only; the cloud gets Binnacle's own
  # encrypted backups instead (2026-10-23).
  --exclude './.purplelink/helm/backups' --exclude './.purplelink/helm/work' --exclude '*.sqlite' --exclude '*.sqlite-wal')

stage_free_mb() { df -k "$STAGE" 2>/dev/null | awk 'NR==2{printf "%d", $4 / 1024}'; }

pack_once() {   # $1 = archive name, rest = tar args. Streams tar into split, so a big archive never sits on the
  # staging disk twice (whole file and parts); one part means a small archive and is renamed to the plain name.
  local name="$1"; shift
  rm -f "$STAGE/$name" "$STAGE/$name".p[a-z][a-z][a-z]
  # tar -cf - | gzip -c, not tar -czf -: tar pads a stream it writes to a pipe with zero blocks after the gzip trailer,
  # which gzip -t reports as "trailing garbage" (exit 2).
  tar -cf - "$@" 2>/dev/null | gzip -c | split -b "$PART_BYTES" -a 3 - "$STAGE/$name.p"
  local rc=${PIPESTATUS[0]} gz=${PIPESTATUS[1]} src=${PIPESTATUS[2]} parts
  parts=("$STAGE/$name".p[a-z][a-z][a-z])
  # rc 1 = some file changed or unreadable; the archive is still written
  if [ "$rc" -gt 1 ] || [ "$gz" -ne 0 ] || [ "$src" -ne 0 ] || [ ! -s "${parts[0]}" ]; then
    echo "$(date): cloud step: tar failed rc=$rc gzip rc=$gz split rc=$src for $name (stage has $(stage_free_mb) MB free)"
    rm -f "$STAGE/$name".p[a-z][a-z][a-z]; return 1
  fi
  if ! cat "${parts[@]}" | gzip -t 2>/dev/null; then
    echo "$(date): cloud step: $name failed gzip test (${#parts[@]} part(s), stage has $(stage_free_mb) MB free)"
    rm -f "$STAGE/$name".p[a-z][a-z][a-z]; return 1
  fi
  [ "${#parts[@]}" -eq 1 ] && mv "${parts[0]}" "$STAGE/$name"
  return 0
}

pack() {   # one retry: a failed gzip test on home-full-claude was seen on 2026-12-01, 12-13 and 12-15 (SSD at 96%)
  pack_once "$@" && return 0
  echo "$(date): cloud step: retrying $1 once"
  pack_once "$@"
}

in_chain() {   # $1 = destination: 0 when a delta tonight continues what it already holds (a forced HB_MODE is trusted)
  [ -n "${HB_MODE:-}" ] && return 0
  [ -n "$PREV" ] && grep -qxF "$(basename "$PREV")$(printf '\t')$1" "$CHAIN_STATE" 2>/dev/null
}

# --- full or delta ------------------------------------------------------------------------------------------------
PREV=$(ls -1d "$ROOT"/20[0-9][0-9]-[0-9][0-9]-[0-9][0-9] 2>/dev/null | grep -vx "$SNAP" | sort | tail -1)
LAST_FULL=$( { tr -d ' \n' < "$FULL_STATE"; } 2>/dev/null )
WEEK_AGO=$(date -v-7d +%Y-%m-%d)
MODE="${HB_MODE:-}"
if [ -z "$MODE" ]; then
  MODE=delta
  [ "$(date +%u)" = 7 ] && MODE=full
  [ -z "$PREV" ] && MODE=full                        # nothing to compare against: every file would look new
  { [ -z "$LAST_FULL" ] || [ "$LAST_FULL" \< "$WEEK_AGO" ]; } && MODE=full
  if [ "$MODE" = delta ]; then
    ANY=no; for d in "${DESTS[@]}"; do in_chain "$d" && ANY=yes; done
    [ "$ANY" = yes ] || { MODE=full; echo "$(date): cloud step: the last snapshot never reached a cloud; sending a full"; }
  fi
fi

# Space check for a full (2026-12-27, Ben's yes): the archives of a full are all built on the staging drive before the first upload,
# about 20 GB. home-backup.sh checks its drive only once, at its start and for 20 GB, so on 2026-12-27 a full took the SSD, then used, from
# 24 to under 5 GB free. Below HB_FULL_MIN_FREE_GB (default 30) nothing is built or sent, and the state files stay as
# they are, so the next night tries a full again. Free space that cannot be read counts as none.
if [ "$MODE" = full ]; then
  FULL_MIN_MB=$(( ${HB_FULL_MIN_FREE_GB:-30} * 1024 ))
  FREE_MB="${HB_STAGE_FREE_MB:-$(stage_free_mb)}"
  if [ "${FREE_MB:-0}" -lt "$FULL_MIN_MB" ]; then
    echo "$(date): cloud step: full archive skipped, the staging drive has ${FREE_MB:-0} MB free and it needs $FULL_MIN_MB MB; next night tries again"
    exit 7
  fi
fi

if [ "$MODE" = full ]; then
  KEY="home-full-essentials-$DATE.tar.gz"
  pack "$KEY" "${EXCL[@]}" --exclude './Downloads' --exclude './Pictures' -C "$SNAP" . || exit 3
  pack "home-full-bulk-$DATE.tar.gz" "${EXCL[@]}" -C "$SNAP" ./Downloads ./Pictures || echo "$(date): cloud step: no bulk archive tonight"
  CLAUDE_SNAP=$(ls -1d "$CLAUDE_ROOT"/20[0-9][0-9]-[0-9][0-9]-[0-9][0-9] 2>/dev/null | sort | tail -1)
  if [ -n "$CLAUDE_SNAP" ] && [ -d "$CLAUDE_SNAP/dot-claude" ]; then
    pack "home-full-claude-$DATE.tar.gz" "${EXCL[@]}" -s ',^\./dot-claude,./.claude,' -C "$CLAUDE_SNAP" ./dot-claude \
      || echo "$(date): cloud step: no claude archive tonight"
  else
    echo "$(date): cloud step: no claude-backup snapshot found in $CLAUDE_ROOT"
  fi
else
  KEY="home-delta-$DATE.tar.gz"
  LIST="$STAGE/delta-list"
  (cd "$SNAP" && find . -type f -links 1 -print0) > "$LIST"
  N=$(tr -cd '\0' < "$LIST" | wc -c | tr -d ' ')
  if [ "$N" -eq 0 ]; then
    echo "$(date): cloud step: no changed files since $(basename "$PREV"); nothing to send"
    CHAIN=""; for d in "${DESTS[@]}"; do in_chain "$d" && CHAIN="$CHAIN$DATE$(printf '\t')$d
"; done
    printf '%s' "$CHAIN" > "$CHAIN_STATE"
    rm -f "$LIST"; exit 0
  fi
  pack "$KEY" "${EXCL[@]}" --null -T "$LIST" -C "$SNAP" || { rm -f "$LIST"; exit 3; }
  rm -f "$LIST"
  echo "$(date): cloud step: delta has $N changed file(s) since $(basename "$PREV")"
fi

# --- send, then prune each destination -----------------------------------------------------------------------------
free_kb() { if [ -n "${HB_DISK_FREE_KB:-}" ]; then echo "$HB_DISK_FREE_KB"; else df -k /System/Volumes/Data | awk 'NR==2{print $4}'; fi; }
set_of() { local n; n=$(basename "$1"); echo "${n%.p[a-z][a-z][a-z]}"; }   # NAME.tar.gz.paaa -> NAME.tar.gz
archive_date() { local n; n=$(set_of "$1"); basename "$n" .tar.gz | grep -oE '20[0-9]{2}-[0-9]{2}-[0-9]{2}$'; }
MIN_FREE_KB=$(( ${HB_MIN_FREE_GB:-10} * 1048576 ))
UPLOAD_WAIT_S=$(( ${HB_UPLOAD_WAIT_MIN:-120} * 60 ))
ICLOUD_ROOT="$HOME/Library/Mobile Documents/com~apple~CloudDocs"
uploaded() {   # $1 = file in iCloud Drive or OneDrive: 0 when the cloud reports it uploaded
  if [ -n "${HB_DESTS:-}" ]; then
    case " ${HB_NOT_UPLOADED:-} " in *" $(set_of "$1") "*) return 1 ;; *) return 0 ;; esac
  fi
  [ "$(/usr/bin/swift -e 'import Foundation
let v = try? URL(fileURLWithPath: CommandLine.arguments[1]).resourceValues(forKeys: [.ubiquitousItemIsUploadedKey])
print(v?.ubiquitousItemIsUploaded == true ? "yes" : "no")' "$1" 2>/dev/null)" = yes ]
}
[ -n "${HB_DESTS:-}" ] && UPLOAD_WAIT_S=0   # tests: the stub answers at once
WAITED=0
wait_uploaded() {   # $1 = file: wait until the cloud reports it uploaded; 1 after UPLOAD_WAIT_S. Sets WAITED (s).
  local f="$1"; WAITED=0
  until uploaded "$f"; do
    if [ "$WAITED" -ge "$UPLOAD_WAIT_S" ]; then
      echo "$(date): cloud step: $(basename "$f") not uploaded after $((WAITED / 60)) min; it does not count tonight"
      return 1
    fi
    sleep 30; WAITED=$((WAITED + 30))
  done
}
evict_local() {   # $1 = file the cloud has confirmed: drop the Mac's copy, keep the cloud one
  if [ -n "${HB_DESTS:-}" ]; then [ -z "${HB_EVICT_LOG:-}" ] || echo "$1" >> "$HB_EVICT_LOG"; return "${HB_EVICT_RC:-0}"; fi
  case "$1" in "$ICLOUD_ROOT"/*) brctl evict "$1" >/dev/null 2>&1; return ;; esac
  # brctl knows only iCloud; this call also reaches OneDrive's File Provider (2026-12-26: a full left 19 GB on the Mac)
  /usr/bin/swift -e 'import Foundation
do { try FileManager.default.evictUbiquitousItem(at: URL(fileURLWithPath: CommandLine.arguments[1])) } catch { exit(1) }' "$1" 2>/dev/null
}
EVICT_WAIT_S="${HB_EVICT_WAIT_S:-600}"
[ -n "${HB_DESTS:-}" ] && EVICT_WAIT_S="${HB_EVICT_WAIT_S:-0}"   # tests
EVICT_LEFT_S="${HB_EVICT_TOTAL_S:-2400}"   # for the whole run, so a night when nothing can be freed still ends
evict_retry() {   # $1 = file: keep trying to free it; 1 when it still refuses after EVICT_WAIT_S
  local t=0
  until evict_local "$1"; do
    [ "$t" -lt "$EVICT_WAIT_S" ] && [ "$EVICT_LEFT_S" -gt 0 ] || return 1
    sleep 10; t=$((t + 10)); EVICT_LEFT_S=$((EVICT_LEFT_S - 10))
  done
}
COPY_TRIES="${HB_COPY_TRIES:-4}"
COPY_WAIT_S="${HB_COPY_WAIT_S:-30}"
copy_in() {   # $1 = staged file, $2 = destination folder, $3 = bytes: 0 once the whole file is there under its own name
  local b try=1 wait_s="$COPY_WAIT_S"
  b=$(basename "$1")
  while :; do
    cp "$1" "$2/$b.part" && mv -f "$2/$b.part" "$2/$b"
    [ "$(stat -f %z "$2/$b" 2>/dev/null)" = "$3" ] && return 0
    rm -f "${2:?}/${b:?}.part" "${2:?}/${b:?}"
    [ "$try" -lt "$COPY_TRIES" ] || return 1
    echo "$(date): cloud step: copy of $b failed (try $try of $COPY_TRIES); trying again in $wait_s s"
    sleep "$wait_s"; try=$((try + 1)); wait_s=$((wait_s * 2))
    fits "$3" || { echo "$(date): cloud step: no room left to retry $b"; return 1; }
  done
}
release_copy() {   # $1 = file in a cloud folder: wait for the upload, then free the local copy. 1 = never confirmed.
  local f="$1" waited
  wait_uploaded "$f" || return 1
  waited=$WAITED
  if evict_retry "$f"; then
    echo "$(date): cloud step: $(basename "$f") uploaded after $((waited / 60)) min and evicted"
  else
    echo "$(date): cloud step: $(basename "$f") uploaded but evict failed; its local copy stays on the Mac"   # still a good backup
  fi
  return 0
}

cloud_files() {   # $1 = folder: every archive file in it, whole or part, never a half-copied .part
  local f
  for f in "$1"/home-*.tar.gz "$1"/home-*.tar.gz.p[a-z][a-z][a-z]; do [ -e "$f" ] && echo "$f"; done
}

prune() {   # $1 = destination: keep the KEEP_FULLS newest fulls, the deltas after the oldest kept one, the newest bulk
  local d="$1" fulls oldest newest_bulk f fd notup=" "
  [ -z "${HB_NO_PRUNE:-}" ] || { echo "$(date): cloud step: HB_NO_PRUNE set; nothing pruned in $d"; return 0; }
  # a full counts toward the kept ones only when every file of it is uploaded
  for f in "$d"/home-full-essentials-*.tar.gz "$d"/home-full-essentials-*.tar.gz.p[a-z][a-z][a-z] \
           "$d"/home-essentials-*.tar.gz "$d"/home-essentials-*.tar.gz.p[a-z][a-z][a-z]; do
    [ -e "$f" ] && ! uploaded "$f" && notup="$notup$(archive_date "$f") "
  done
  fulls=$(for f in "$d"/home-full-essentials-*.tar.gz "$d"/home-full-essentials-*.tar.gz.p[a-z][a-z][a-z] \
               "$d"/home-essentials-*.tar.gz "$d"/home-essentials-*.tar.gz.p[a-z][a-z][a-z]; do
            [ -e "$f" ] || continue; fd=$(archive_date "$f")
            [ "${notup#* "$fd" }" = "$notup" ] && echo "$fd"   # not in the not-uploaded list
          done | sort -u | tail -n "$KEEP_FULLS")
  oldest=$(echo "$fulls" | head -1)
  [ -n "$oldest" ] || return 0
  newest_bulk=$(for f in "$d"/home-full-bulk-*.tar.gz "$d"/home-full-bulk-*.tar.gz.p[a-z][a-z][a-z] \
                        "$d"/home-bulk-*.tar.gz "$d"/home-bulk-*.tar.gz.p[a-z][a-z][a-z]; do [ -e "$f" ] && echo "$(archive_date "$f") $(set_of "$f")"; done | sort | tail -1 | cut -d' ' -f2-)
  while IFS= read -r f; do
    fd=$(archive_date "$f")
    [ -n "$fd" ] || continue
    [ "$(set_of "$f")" = "$newest_bulk" ] && continue
    case "$(basename "$f")" in
      home-delta-*) [ "$fd" \> "$oldest" ] || rm -f "$f" ;;
      *)            [ "$fd" \< "$oldest" ] && rm -f "$f" ;;
    esac
  done < <(cloud_files "$d")
}

drop_set() {   # $1 = destination, $2 = archive name: remove whatever was already sent of that set
  rm -f "${1:?}/${2:?}" "${1:?}/${2:?}".p[a-z][a-z][a-z]
}

staged() {   # the staged archives in sending order: the key one first and Downloads/Pictures last, so a disk that
  # runs short costs the least important archive (2026-12-25: bulk went first and the essentials never did)
  local f
  for f in "$STAGE/$KEY" "$STAGE/$KEY".p[a-z][a-z][a-z] "$STAGE"/home-full-claude-*.tar.gz* "$STAGE"/home-full-bulk-*.tar.gz*; do
    [ -e "$f" ] && echo "$f"
  done
}

# Swap can take 40 GB of the Mac's disk and give it back minutes later (2026-12-25, 22:31 to 22:43: every archive was
# skipped in the same second). So the key archive waits for room, at most HB_SPACE_WAIT_MIN in a whole run.
SPACE_LEFT_S=$(( ${HB_SPACE_WAIT_MIN:-90} * 60 ))
[ -n "${HB_DESTS:-}" ] && SPACE_LEFT_S="${HB_SPACE_WAIT_S:-0}"   # tests
FREE_SEEN_KB=0                              # the reading behind the last fits() answer, for the skip line
fits() { FREE_SEEN_KB=$(free_kb); [ $(( FREE_SEEN_KB - $1 / 1024 )) -ge "$MIN_FREE_KB" ]; }   # $1 = bytes
wait_for_room() {   # $1 = bytes, $2 = file name: 0 once it fits above the floor
  local step=60 said=no
  [ "$SPACE_LEFT_S" -lt "$step" ] && step=1
  until fits "$1"; do
    [ "$SPACE_LEFT_S" -gt 0 ] || return 1
    [ "$said" = yes ] || { echo "$(date): cloud step: waiting for free space before $2"; said=yes; }
    sleep "$step"; SPACE_LEFT_S=$((SPACE_LEFT_S - step))
  done
}

OK_DESTS=0
CHAIN=""
for d in "${DESTS[@]}"; do
  mkdir -p "$d" || continue
  sent=()
  failed=" "
  notup=" "
  while IFS= read -r f; do
    [ -e "$f" ] || continue
    b=$(basename "$f"); name=$(set_of "$f"); sz=$(stat -f %z "$f")
    case "$failed" in *" $name "*) continue ;; esac   # an earlier part of this archive did not make it
    # Mac disk guard: the copy lands on the Mac's disk until the cloud client frees it (every file, not only bulk)
    if [ "$name" = "$KEY" ]; then room() { wait_for_room "$sz" "$b"; }; else room() { fits "$sz"; }; fi
    if ! room; then
      echo "$(date): cloud step: skipped $b for $d (disk would drop under $((MIN_FREE_KB / 1048576)) GB free; Mac had $((FREE_SEEN_KB / 1024)) MB free, file is $(((sz + 1048575) / 1048576)) MB)"
      failed="$failed$name "; drop_set "$d" "$name"
      continue
    fi
    if copy_in "$f" "$d" "$sz"; then
      sent+=("$b")
      # left in place when the upload is slow (the client may still finish it), but it does not count tonight
      release_copy "$d/$b" || notup="$notup$name "
    else
      echo "$(date): cloud step: $b could not be copied to $d after $COPY_TRIES tries"
      failed="$failed$name "; drop_set "$d" "$name"
    fi
  done < <(staged)
  # the key archive is confirmed when it was sent whole or its first part was sent (a failed set was removed above)
  case "$failed$notup" in *" $KEY "*) key_ok=no ;; *) key_ok=yes ;; esac
  confirmed=no
  if [ "$key_ok" = yes ]; then
    for s in ${sent[@]+"${sent[@]}"}; do
      case "$s" in "$KEY"|"$KEY".paaa) confirmed=yes ;; esac
    done
  fi
  if [ "$confirmed" = yes ]; then
    prune "$d"
    if [ "$MODE" = full ] || in_chain "$d"; then
      OK_DESTS=$((OK_DESTS + 1))
      CHAIN="$CHAIN$DATE$(printf '\t')$d
"
    else
      echo "$(date): cloud step: $d missed an earlier night, so tonight's delta does not make it whole; it needs the next full"
    fi
    echo "$(date): cloud step ($MODE): $d now holds $(cd "$d" && ls home-*.tar.gz home-*.tar.gz.p[a-z][a-z][a-z] 2>/dev/null | tr '\n' ' ')"
  else
    echo "$(date): cloud step ($MODE): $KEY not confirmed uploaded in $d; nothing pruned there"
  fi
done
rm -f "${STAGE:?}"/home-*.tar.gz "${STAGE:?}"/home-*.tar.gz.p[a-z][a-z][a-z]
echo "$(date): cloud step: iCloud staging (CloudDocs/session/i) holds $(du -sh "$HOME/Library/Application Support/CloudDocs/session/i" 2>/dev/null | cut -f1)"
[ "$OK_DESTS" -gt 0 ] || exit 4
if [ -n "${HB_ONLY:-}" ]; then   # the folders left out keep their own lines, and the weekly full stays due
  CHAIN="$CHAIN$(grep -vF "$HB_ONLY" "$CHAIN_STATE" 2>/dev/null)
"
elif [ "$MODE" = full ]; then
  echo "$DATE" > "$FULL_STATE"
fi
printf '%s' "$CHAIN" > "$CHAIN_STATE"
exit 0
