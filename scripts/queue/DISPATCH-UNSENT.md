# Listing approved `needs_ben` emails that were never sent (updated 2026-12-29)

Problem: `queue-auto-approve-dispatch` (`~/.claude/scheduled-tasks/queue-auto-approve-dispatch/SKILL.md`) sends approved
emails itself, but its step 1 listing drops every `needs_ben: true` item. One that Ben approves from the office page
stays in `~/.purplelink/queue/approved/`, and no later reply mentions it.

Detector: `python3 scripts/queue/unsent_approved.py --needs-ben`. Read-only on the queue. It lists the approved
`needs_ben` emails with no `done` entry in the queue log and whose recipient address is not in
`hub/outreach/send-log.csv`, including ones Ben edited after approving. It marks dry runs, send holds and expired items.
Put ids Ben dropped in `~/.purplelink/queue/unsent-skip.txt` (one per line).

## Text to add to the dispatch task (Ben applies it; the task file is outside the repo)

Insert after step 1 and before step 2:

> 1b. Run `python3 scripts/queue/unsent_approved.py --needs-ben` (read-only) and keep its output for the final reply.
> It is a list for Ben: do not send, approve, route or edit any of these, do not message a session about them, and do
> not add their ids to dispatch-routed.txt.

Add at the end of the FINAL REPLY paragraph:

> Then, outside the 150-word limit, paste the step 1b output in full, warnings included (nothing when it is empty).

## Limits
- An item counts as sent when its recipient address appears anywhere in the send log, so an unsent follow-up to an
  address already written to is not listed.
- It reads files with `email` in the name, and lists every matching item daily until it is done or in unsent-skip.txt.
- A warning comes from the item's own text and `expires` date. No warning does not mean the facts in it are still right.
- Items without `needs_ben` are not covered here. The task's own steps route them, except that step 1 drops expired ones.
