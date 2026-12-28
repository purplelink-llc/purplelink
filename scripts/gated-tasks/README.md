# Gated scheduled tasks

Four jobs that used to start a full Claude desktop session on every run, even when there was nothing to do, now run from
launchd. Each wrapper does the cheap checks in plain shell and calls `claude -p` (Sonnet or Haiku, with a turn cap and a
dollar cap) only for the step that needs a model. Added 2026-11-04 (token-efficiency brief, recommendation 8).

| launchd job | schedule (US Eastern) | replaces desktop task | model use |
|---|---|---|---|
| `com.purplelink.p1-coding-gate` | every 4 h at :17 | `p1-blind-coding` | none unless `p1_coding_prep.py` says BATCH READY; then Sonnet, same prompt |
| `com.purplelink.dashboard-live-gate` | 05:40, 11:40, 15:40, 19:40 | (watchdog for `dashboard-live-publish`) | none; notifies when a staged build missed its slot or nothing published for 30 h |
| `com.purplelink.dashboard-refresh` | 04:33 | `refresh-purplelink-dashboard` | Haiku (Gmail counts), Sonnet (2b drafts); export, build and staging are shell |
| `com.purplelink.cost-console-refresh` | 05:25 | (builds for `cost-console-refresh`) | none; parse and build are shell |

- Installed copies live in `~/.purplelink/bin/` (plists in `~/Library/LaunchAgents/`); this folder is the source.
- Logs: `~/Library/Logs/purplelink-<job>.log`. A failure shows one banner notification; success is silent.
- `GATE_DRYRUN=1 bash ~/.purplelink/bin/<script>` logs the claude command instead of running it.
- The prompts are the desktop tasks' own `~/.claude/scheduled-tasks/<id>/SKILL.md` files, so editing one still changes
  behaviour. To go back to a desktop task: re-enable it and `launchctl bootout gui/$(id -u) <plist>`.
- `claude -p` never uses Opus. Publishes never use force.

## Artifact publishes stay in the desktop app (2026-11-07)

Headless `claude -p` has no Artifact tool, so the launchd publish steps never published: the dashboard and the cost
console went stale while the jobs logged "done". Publishing is back in two desktop scheduled tasks:

- `dashboard-live-publish` (05:00, 11:00, 15:00, 19:00) publishes whatever `dashboard_stage.py stage` left in
  `~/.purplelink/traffic/live-build`. The nightly refresh and the hourly `forecast_watch.py` both stage through it:
  build into `.live-build.new`, check every dataset file parses, swap it in under `.export.lock`, then write
  `publish-pending.json` with a hash of the whole tree. The task runs `dashboard_stage.py prep <scratchpad>/dash`
  (copy under the lock, hash checked), publishes, then `dashboard_stage.py record` (bookkeeping, status file, and
  clears the pending flag only if no newer build arrived meanwhile).
- Since 2026-12-14 the publish tool sends only files the publishing session has read in full, and the 2.8 MB
  `data/all.json` changed every night. `stage` now runs `dashboard_shard.py` after the build: the four owner-approved
  trims (`analysis_causal`, `pt_series`, `sg_videos`, `social_posts`), one short-lined file per dataset under
  `data/s/` (long dated series one file per month), listed in `data/index.json`; `all.json` is gone. `prep` prints a
  plan against `published-files.json` (what was last published): data batches of at most 200 KB, each read in full
  and published by one Sonnet reader, then page code under the same cap, then a final batch with `index.html`,
  which switches the page over.
- Since 2026-12-27 a changed js/css file is published under its spare name (`js/05.js` and `js/05.b.js` take turns,
  `dashboard_shard.slot_code`, called by `prep`). The live page keeps loading its own old files until `index.html` goes
  out last, so a publish that stops half way changes nothing for a visitor. `stage` and the watchdog name any single
  file over 400 KB: a file cannot be shared between readers, so it must be split before it outgrows one.
- `cost-console-refresh` (04:55, disabled, last published 2026-11-17) published `~/.purplelink/cost-console/index.html` built at 05:25 and wrote
  `published-at`; the 05:25 job notifies when that is more than 30 hours old.
  It ran at 04:42 until 2026-12-26, while the 04:40 transcript archive was still moving files out from under it.
- `dashboard-live-gate.sh` is now a watchdog (`dashboard_stage.py watchdog`), one notification per problem per day.
- `run_claude` refuses an empty prompt: under launchd stdin is `/dev/null`, so a call without `< prompt-file` used to
  run with nothing (the 2b drafts step until 2026-11-07).
