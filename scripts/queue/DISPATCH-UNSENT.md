# Closing the "approved but never sent" gap (draft, 2026-12-19)

Problem: `queue-auto-approve-dispatch` (`~/.claude/scheduled-tasks/queue-auto-approve-dispatch/SKILL.md`) only handles
PENDING items and skips `needs_ben: true`. Anything Ben approves from the office page before 07:30 stays in
`~/.purplelink/queue/approved/` with nobody told to send it (6 Dana emails sat 12-15 to 12-19; 18 `needs_ben` emails
still sit). Workers cannot send mail, and no session is titled "Business Emails" any more (last ran 2026-11-03).

Detector (this branch): `python3 scripts/queue/unsent_approved.py [--briefs] [--older-than-hours N] [--skip ID]`.
Read-only on the queue; prints the approved emails with no `done` entry and no send-log row, grouped by owner; with
`--briefs` writes one paste-ready brief per group to `~/.purplelink/queue/unsent-briefs/<group>.md`. Exit 1 when
anything is unsent, 0 when clean. Put ids Ben dropped in `~/.purplelink/queue/unsent-skip.txt` (one per line).

## Text to add to the dispatch task (Ben applies it; the task file is outside the repo)

Insert after step 1 and before step 2:

> 1b. Run `python3 scripts/queue/unsent_approved.py --older-than-hours 12 --briefs`. It lists approved email items that
> nobody has sent (approved by Ben in the office, or `needs_ben: true`, which this task never approves itself). For each
> group it writes a brief in ~/.purplelink/queue/unsent-briefs/. Do NOT send these emails yourself and do not approve
> anything. Send each group's brief with mcp__ccd_session_mgmt__send_message to the session that owns it (rubblefront ->
> session titled "RubbleFront"; library-press and gap-outreach -> "Purplelink Improvements and Dashboard"; newsletter ->
> "Monthly customer newsletter"; dana-local-business -> "Purplelink Improvements and Dashboard"), or, if no such
> session is open, list the group and the brief's path in your final reply so Ben can paste it. Items with `executor: ben`
> are Ben's own sends: list them in the reply, do not route them. Mention a group at most once a day.

And change step 3's kind-email routing from "Business Emails" to the session titles above, since that session no longer
exists.

## Not automated, and why
- Sending the mail: no worker or script may; the Mail-capable session does it under the outreach guards.
- Opening the owner session: workers cannot start sessions.
- Cross-session messages to Claude Desktop sessions can be held for approval (seen 2026-12-18); the reply text above
  therefore falls back to "list it for Ben".
