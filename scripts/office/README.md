# The Office

Standing worker agents on Ben's Claude plan, run from chat through MCP and shown live on a local page.

- **Workers** are roles in `roles/*.md`: Wren (website), Sol (support), Vale (security), Ash (appdev). Each has a
  brief, allowed tools, the scheduled tasks it owns ("shifts") and the queue jobs it owns. A worker exists as a
  process only while it has work: a headless `claude -p` run with stream-json in and out, resumed from its own
  session. Notes live in `~/.purplelink/office/<role>/notes.md`.
- **Floors**: the building has six floors (`ROOMS` in `office.py`): HQ, Marketing floor, Video studio, Game studio,
  Research lab and Back office, four desks each. The repo roles all sit in HQ. Department roles are private and live
  outside the repo in `~/.purplelink/office/roles/*.md` (same format, plus `room: <floor id>`); a private role with a
  repo role's id replaces it. Two roles claiming the same shift or queue job are logged as `conflict` at start-up.
  The page switches floors with the elevator bar (`#video` etc. in the URL); a floor's button glows when a worker
  there waits on Ben, and a floor with nobody working dims its lights.
- **Shifts** are matched by scheduled task title. A task with no title is not seen as anyone's shift.
- **Cap**: 2 workers at once (`OFFICE_CAP`). Extra work waits in the role's inbox and survives a restart.
- **Billing**: before any run, `claude auth status` must say `claude.ai`; every run's `init` event must say
  `apiKeySource: none`, or it is killed. `ANTHROPIC_*` variables are stripped from the worker environment.
- **Steering**: a message to a running worker is delivered mid-task; to an idle one it becomes its next task.
  A worker that ends with `NEEDS BEN: ...` raises its hand and waits.
- **Approvals**: only on the page, by Ben (Approve/Reject call `scripts/queue/approval_queue.py`). The MCP server
  has no approve tool, and workers cannot run `approval_queue.py approve`.
- **Kill switch**: `touch ~/.purplelink/office/PAUSE` stops new work starting. Run log: `~/.purplelink/office/log.jsonl`.

## Use

From a Claude Code session in this repo (project `.mcp.json` registers `office`): `office_open`, then open
`http://127.0.0.1:8765/` in the browser pane. Tools: `office_status`, `office_assign`, `office_message`,
`office_events`, `office_hold`, `office_stop`. By hand: `python3 scripts/office/office.py serve`, `... status`.

The daemon binds to 127.0.0.1, checks Host and Origin, and needs the per-launch token in
`~/.purplelink/office/token` (mode 600) for every API call. Approve and reject only accept requests from the page.

Tests: `python3 -m unittest scripts/office/test_office.py` (a fake CLI, no model calls).

## Art

The office and the dogs are painted (ChatGPT image generation, Dec 2026). The full-size sources are outside the repo in
`~/.purplelink/office/art-src`: `office-room.png` (HQ), `office-room-<floor>.png` for the other floors, a lineup,
and one transparent pose sheet per dog (sit, paw up,
sleep, walk; Ben: read, sip, wave). `python3 scripts/office/build_art.py` cuts them into `web/art/*.webp` and
`manifest.json` (needs Pillow, numpy, scipy). Desk, chair and bed positions in `web/office.js` are measured on
`office-room.png`; the five department floors share one plan (`STUDIO`), measured on `office-room-video.png`. A
new room painting needs them measured again. A sheet that comes back on white is keyed to transparent, and two poses
that touch are split at their thinnest column. Furniture in front of a dog is the same painting
drawn a second time under a clip path. A role whose breed has no pose sheet is drawn as a Golden Retriever.
