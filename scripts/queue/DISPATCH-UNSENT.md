# Listing approved items the dispatch would otherwise never act on (updated 2027-01-02)

`queue-auto-approve-dispatch` (`~/.claude/scheduled-tasks/queue-auto-approve-dispatch/SKILL.md`, outside the repo; Ben
installs changes to it) uses two read-only listers:

| Step | Script | Lists |
|---|---|---|
| 1 | `unrouted_approved.py` | every approved, unexpired, not-done, not-routed item, as SEND, ROUTE, BEN or SUPERSEDED. Before routing a ROUTE item the task checks that it is not already on the default branch or live. |
| 1b | `unsent_approved.py --needs-ben` | approved `needs_ben` emails that were never sent, for Ben. |

Before 2027-01-02 step 1 re-listed approved emails only, so a `pr` item approved from the office page was sent to nobody
(q-20261229-104).

## Rules built into the listers
- `needs_ben: true` is never routed, whatever the kind.
- Jobs that post or send their own approved items are skipped (`OWN_JOBS` in `unrouted_approved.py`). Add a new such job
  there, or its items could be carried out twice.
- An item that another approved or done item names in `replaces:` is not built.
- Put ids Ben dropped from the 1b list in `~/.purplelink/queue/unsent-skip.txt` (one per line).

## Limits
- `unsent_approved.py` counts an item as sent when its recipient address appears anywhere in the send log, and reads
  only files with `email` in the name.
- Neither script knows whether the facts in an item are still right.
- Expired approved items are not listed.
