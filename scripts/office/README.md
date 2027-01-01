# The Office

Standing worker agents on Ben's Claude plan, run from chat through MCP and shown live on a local page.

- **Workers** are roles in `roles/*.md`: Wren (website), Sol (support), Vale (security), Ash (appdev). Each has a
  brief, allowed tools, the scheduled tasks it owns ("shifts") and the queue jobs it owns. A worker exists as a
  process only while it has work: a headless `claude -p` run with stream-json in and out, resumed from its own
  session. Notes live in `~/.purplelink/office/<role>/notes.md`.
- **Floors**: the building has seven floors (`ROOMS` in `office.py`): HQ, Marketing floor, Video studio, Game studio,
  Research lab, Back office and R&D lab (`rnd`), four desks each. The repo roles all sit in HQ. Department roles are private and live
  outside the repo in `~/.purplelink/office/roles/*.md` (same format, plus `room: <floor id>`); a private role with a
  repo role's id replaces it. Two roles claiming the same shift or queue job are logged as `conflict` at start-up.
  The page switches floors with the elevator bar (`#video` etc. in the URL); a floor's button glows when a worker
  there waits on Ben, and a floor with nobody working dims its lights.
- **R&D lab** (`rnd`, 2026-12-12): the 3D-printing crew, four private draft-only Sonnet roles working in
  `/Volumes/Extreme SSD/PrintLab` (page-rest, riser-chain, pulse-pad): maker (designs STLs, runs the `patent-scout`
  skill on each design), tester (print checks and slicing through the machine queue; asks Ben to start any print),
  seller (Etsy and STL-marketplace listing drafts and pricing, only for designs with a patent-scout report) and poster
  (social drafts for listings). Their briefs carry Ben's hard limits: no listing or marketplace account action without
  his click (listing fees are spend), no sign-ups, the P2S printer stays monitor-only, designs are original, and the
  print-timelapse auto-post approval covers timelapses only. The print-timelapse pipeline is a launchd job, not a
  scheduled task, so it is nobody's shift. Their queue jobs are `printlab-design`, `printlab-test`, `printlab-listing`
  and `printlab-social`.
- **Shifts** are matched by scheduled task title. A task with no title is not seen as anyone's shift.
- **Cap**: 2 workers at once (`OFFICE_CAP`). Extra work waits in the role's inbox and survives a restart.
- **Billing**: before any run, `claude auth status` must say `claude.ai`; every run's `init` event must say
  `apiKeySource: none`, or it is killed. `ANTHROPIC_*` variables are stripped from the worker environment.
- **Steering**: a message to a running worker is delivered mid-task; to an idle one it becomes its next task.
  A worker that ends with `NEEDS BEN: ...` raises its hand and waits.
- **Approvals**: only on the page, by Ben (Approve/Reject call `scripts/queue/approval_queue.py`). The MCP server
  has no approve tool, and workers cannot run `approval_queue.py approve`.
- **Kill switch**: `touch ~/.purplelink/office/PAUSE` stops new work starting (Ben's, backlog, events, self-start and
  the manager's reviews). Run log: `~/.purplelink/office/log.jsonl`.

## Auto-approve (Ben 2026-12-13: "I get asked to approve hundreds of items every hour")

**Done tray**
- A finished item is accepted by the office (status `auto`), because approving it changed nothing.
- These stay with Ben:
  - a failed run;
  - a question (`NEEDS BEN`);
  - a PR waiting on him (no CI, or the manager said no). Such an item comes back to the tray when its PR stalls.
- A question is settled (`answered`) once the worker has run again. A live question shows once, as the worker's ask, not again as a Done item.
- A run stopped by the plan limit is accepted, since the out-of-usage banner covers it.
- At start, routine items still marked new are accepted.
- Accepted items are listed under "Recent, accepted by the office", where Reject (it closes an open PR) and the follow-up box still work.

**Proposals**
- A worker's proposed task goes straight into its own backlog (log `proposal-auto`) when it is for that worker and passes the ask screen: nothing outward, no money, accounts, deletion, pricing, legal or trademark.
- Anything else waits for Ben. Turn this off with `"proposal_auto": false` in `autopilot.json`.

**Needs you**
- The top bar shows one "N need you" count: asks, permission cards, proposals left for Ben, PRs and runs waiting on him, and approval-queue items. It opens the inbox.
- The inbox starts with "Allow N one by one" when more than one permission waits.

## Hourly log (Ben 2026-12-13: "a digest is written each hour that is not sent to me but is stored for me to read through later")

**Writing**
- A minute after each hour ends, `hourly.py` groups that hour of `log.jsonl` with no model call. It writes `~/.purplelink/office/digest/hourly/YYYY-MM-DD/HH.json`, which the page and the API read, and `HH.md`, the same as text.
- An hour with nothing in it writes nothing.
- Missed hours are caught up, at most a day back.
- Day folders older than 30 days are pruned.
- Nothing is ever pushed.

**Each hour lists:**
- the runs started;
- what finished, as one line from each reply, with its PR;
- PRs opened, merged or blocked;
- asks, and how each was settled (still open, answered by Ben, or decided for him);
- permission decisions (the office's and Ben's);
- errors and holds, with repeats counted;
- ideas routed.

**The page**
- The clock in the top bar opens the Log: hours newest first, today open and older days folded.
- Worker names open that worker's card, and PR links open the PR.
- A "Since you last looked" marker shows where Ben stopped. The last hour he opened is kept in `localStorage`, and the clock's badge counts the hours since then.

**API and MCP**
- `GET /api/digest/hours?since=YYYY-MM-DD[THH]&limit=N` returns hours newest first.
- `office_digest` with `hourly: true` (plus `since` and `limit`) returns the same as text.

The 08:00 morning digest is unchanged.

## Ideas: delegate harder, or hire (Ben 2026-12-13: "No worker fits" is "not super helpful, it should create a photography worker or delegate accordingly")

**Routing**
- The router never answers with a bare "none". It picks the closest workers and writes each one a part they can do.
- When nobody reasonably covers the idea, it also proposes a new worker: name, title, a floor with a free desk (or a new floor when every fitting one is full), breed, outfit, persona, brief, preset, and seeds whose first item is the idea.
- The office checks the hire with `create_worker`'s own rules before showing it. It also refuses reserved names and never-list tools, appends the standard hard limits to the brief, and makes the idea the first seed.
- A hire that fails the checks is dropped, with the reason, and the delegation stays.

**The page**
- The hire shows as a card: the dog, an editable name, title and floor, two lines of the brief, and the reason.
- "Hire and send" checks everything again, creates the worker (and the new floor if one was proposed), queues the idea as the worker's first task as Ben's, and puts the other seeds in its backlog. It logs `idea-hire`.
- When a delegation and a hire both make sense, both show and Ben picks one.

## Updates drain and restart on their own (2026-12-13)

On 2026-12-13 the office ran old code for hours: "restart when 0 are busy" never came, because all four desks stayed full.

- Every 2 minutes the office compares the checkout it runs from (live: the jobs-ro worktree) with the commit it started from. When files under `scripts/office/` changed, it enters draining. Commits that touch nothing of the office are adopted without a restart.
- While draining, nothing new starts. Ben's messages stay queued, and the page shows an "Updating" chip.
- When no worker is running, the office exits and launchd (KeepAlive) starts it on the new code.
- After 45 minutes it restarts anyway. Running workers are stopped, Ben's own task goes back to the front of the queue, and a cut-short backlog item goes back on top of its backlog.
- Log events: `drain` and `drain-restart`. Merging an office PR is enough; nobody has to kickstart the office.

## Pacing (2026-12-14)

The weekly plan is spread over the days left until the reset.

- **Daily budget:** what was left at local midnight, divided by the days from midnight to the reset. It never drops below `pace_floor_pct` (default 1.0%).
- **Today's use** is the weekly % now minus the first reading of the day, which is kept in state.
- **Over budget:** backlogs (triggers included), self-starts and new swarms wait until midnight. The gate says `pacing: 2.5% left for today, used 3.4%`. Ben's own messages always run.
- **On the page:** the top-bar chip reads "90% of week · resets Thu · today's budget 2.5%", shortened on a phone.
- **Switching it off:** set `pace_enabled: false`.
- **Account switch:** a new account restarts today's count at its first reading.

## Quiet backlog (2026-12-14)

The overnight log of 2026-12-13/14 had 200 of 308 results ending in under 15 s. Workers took a conditional item ("Draft X once the tester's handoff is recorded"), found the condition unmet, re-added a near-copy with a NEXT line, and came back minutes later. A 5-hour session limit was also retried every 5 minutes. The helpers are in `quiet.py`.

- **Waiting items.** A backlog item whose text says *once / when / after / as soon as / on or after <condition>* waits; the page shows "Waiting for: …". It does not start until one of these happens:
  - another worker sends that role a handoff, ask or reply;
  - a trigger fires;
  - Ben messages that role;
  - a role named in the condition finishes a task;
  - a file the condition names appears or changes;
  - its date comes, for "on or after 2027-01-22";
  - a day passes, for the at-most-daily re-check.

  A woken item first checks only its condition. If the condition is still not met, the worker answers `WAITING: …` and the item goes back to waiting: no Done item, and no new run until the next wake.
- **Near-duplicates.** A worker's own NEXT or proposal add is dropped when it repeats something already queued, or something it added or ran in the last 24 hours. "Repeats" means about 80% of the content words of the shorter text, with the same numbers, so "Heat 3" and "Heat 9" stay two tasks. A waiting near-copy goes back as waiting instead. Ben's own adds are never dropped.
- **Cooldown.** A backlog or self-started run that ends within 30 s, or whose result says it is blocked, waiting or unchanged, puts the role in a 2-hour cooldown with no backlog items and no self-starts (`ev: cooldown`). Ben's messages, co-workers' items and triggers still run. The cooldown time is shown on the worker's backlog.
- **Session limit.** "You've hit your session limit · resets 11pm (America/New_York)" now stops all new starts until that clock time. Before, the 5-minute weekly-usage poll saw 66% and released the office into the limit again.

## The office pulls its own code (2026-12-13)

Every 5 minutes, before it compares HEADs (`update_tick`), the office runs `~/.purplelink/bin/repo-ro.sh update`, which moves the jobs-ro worktree to origin/main. It is lock-safe and never fails the run.

A merge under `scripts/office/` now drains and restarts the office within about 10 minutes, with nothing else needed. Failures are logged as `pull-error`, and the check goes ahead anyway. An empty `OFFICE_REPO_RO` turns this off; the tests do that.

## Swarm mode (2026-12-13, items 5-8 of the agent-office research)

**Shapes.** Ben picks a shape per task, never globally, with the Swarm toggle on a worker's message box or on a routed idea:
- Solo: the default.
- Fan-out: 10 or more independent read-only items.
- Best of N: the same coding task tried 2 or 3 ways.
- Squad: a lead plus 1 to 3 teammates.

**Router.** The idea router may suggest a shape with a one-line reason. It never starts one.

**Estimate.** Shown before launch, from `swarm.estimate`, with the same rules in `web/swarm.js`:

| Shape | Plan usage, in normal tasks | Desks |
|---|---|---|
| Solo | 1× | 1 |
| Fan-out | items / 5 | 1 |
| Best of N | N + 0.5 (the judge) | N |
| Squad | teammates + 1 | teammates + 1 |

**Refusals.** A swarm is refused at or over `swarm_usage_limit_pct` (default 80) of the weekly plan, and also when usage cannot be read.

**Desks.**
- Best of N and squads borrow desks from the cap. Until they are free, the swarm waits and holds them: no backlog, self-start or manager review takes a held desk. Ben's own tasks still go first.
- Desks come back when the swarm ends: done, Stop, the 60-minute cap (for a squad, counted from Ben's OK on its plan), a member held, out of usage, signed out, or a restart. A restart ends any active swarm.
- Members are existing workers. Each run uses a fresh session, and the role's own session comes back afterwards. Members count against the daily cap.

**Fan-out.**
- One run of the lead with the subagent tool (`Task`, called `Agent` in newer CLIs), Sonnet subagents, at most items / 5 of them (ceiling 8).
- Edit, Write and NotebookEdit are refused for the run.
- On the floor it is one dog with a "fanning out to N" pill. The report goes to the Done tray as usual.

**Squad.**
- The lead plans read-only, with one `TASK: ... :: FILES: ...` line per task.
- Ben approves the plan on the squad sheet; the office's own answers cannot approve it.
- Every member gets `_worktrees/<repo>/office-swarm-<id>-<n>` on `office/<role>/swarm-<id>-<n>`.
- Members claim tasks from `swarms/<id>/tasks.json` under an exclusive file lock. A file belongs to the first member that claims it, so two worktrees never change the same file.
- A member that changes a file outside its claims is blocked. Its branch is kept for Ben and not reviewed.
- Each clean branch goes to the manager as now.

**Best of N.**
- After the tries, a clean-context Sonnet judge sees only the diffs and names one winner with a paragraph of reasoning.
- Only the winner becomes a manager job. The other worktrees and branches are removed, so at most one result can ever be merged.

**Stop.** The squad sheet shows the members, the task list (open, claimed, done, blocked), a run counter and minutes. Its Stop kills every member's process group and the judge at once.

**Logs.** Events `swarm-start`, `swarm-plan`, `swarm-claim`, `swarm-judge`, `swarm-stop`, `swarm-done`. The hourly digest has a Swarms section. Result lines now carry `session`, `swarm` and per-model usage.

## Inbox order, escalation, batch approval, help desk (2026-12-13, from the agent-office research)

**Inbox**
- Sections, in this order:
  - Ready for review: a PR or branch waiting on Ben, one row each, with an Open PR button.
  - Needs you.
  - Working.
  - Done: accepted by the office.
- Every row has a one-line "waiting for" summary.
- A PR badge shows CI waiting, CI passed, CI failed, Merged, No CI or Draft. The office records each PR's check state as it polls.
- A merged or closed PR is accepted and leaves the review list.
- The tab title carries the Needs-you count, for example "(3) Office · Purplelink".
- The rules live in `web/inbox.js`, which the tests run with node.

**Escalation**
- After 3 runs in a row that hit a denial or a block, the worker is held (`held_why` "denials") and Ben gets one push. Log `denial-hold`.
- What counts:
  - a refused or missing tool, including the office's own grants;
  - Ben's deny;
  - a manager block from a review. A block that comes only from the plain checks does not count.
- A clean run resets the count, and so does Ben releasing the hold.

**Recently auto-approved**
- The inbox lists the office's own permission grants, auto-answered questions and auto-started proposals from the last 48 h.
- "Take back" (`/api/auto/undo`, page only) undoes one, logged as `auto-undo`:
  - a permission is removed, and the office asks Ben for that pattern from then on (`ask_only` in grants.json);
  - an auto-answered question goes back to the worker as Ben's correction;
  - a proposal that has not started leaves the backlog.

**Batch approval**
- Permission cards whose allowed form is the same command with different paths or arguments form one family, for example `git -C <repo> worktree add` for three repos.
- The first card of a family offers "Allow all N", with one undo.

**Help desk**
- A worker whose last run failed sits at the help desk, in the aisle so it shows on a phone, until Ben opens it. "Seen" is kept in `localStorage`.

## Out of plan usage (2026-12-13)

When the signed-in plan account runs out, Ben switches the worker CLI to another plan account with `claude auth login`, and switches back after the weekly reset.

**How the office notices**
- A run whose result is the CLI's limit message (a failed or one-turn result whose start matches `autopilot.USAGE_LIMIT`: "usage limit reached", "hit your limit", a 429 or `rate_limit_error`).
- Or a usage check that reads 100% or more.

**What it does**
- It enters `out_of_usage`, which is separate from the sign-out state.
- The page shows a red banner: "<email> is out of plan usage until <reset>. Switch: run claude auth login as another plan account".
- It sends one push per episode, linking to the page.
- Nothing new starts: Ben's tasks wait in their inboxes and backlogs keep their items.
- The refused run's task goes back, and its worker is held with `held_why: "usage"`.
- Instant failures during the episode don't trip the sign-in guard.

**The account**
- Every minute `claude auth status` gives the signed-in email (never a token). It appears as "Workers run as …" on the page and as `account` in `/api/state`.
- A change is logged as `ev: "account-change"`.

**Recovery is automatic:**
- when the account changes;
- when usage reads under 100%;
- or when the reset time passes.

The banner clears, only the `usage` holds are released, and `ev: "usage-back"` is logged with the roles.

## One card at a time on a phone (2026-12-31)

- Below 1024 px, everything that says something needs Ben opens one full-screen card: "Decide one at a time" on the
  Overview, a row there, the inbox button, a push about a question. "See all" shows the list; its rows open their card.
  From 1024 px up the list opens, with the tapped row open and in view.
- A card is swiped: right approves, left rejects (a question's left is "Later"). While it is dragged, the stamp says in
  words what letting go does. The buttons under the card do the same.
- A question or a permission has its choices on the card. Tapping one only selects it; the swipe or the button confirms.
  Nothing is selected beforehand, and right stays locked until something is. A written reply counts as a choice.
- Approving takes 42% of the card's width and rejecting 35%, however fast the finger is; only "Later" can be flicked. A
  slanted drag scrolls, a start within 28 px of the screen's edge is left to the phone, and a second finger, pulling
  back, or a card that changed meanwhile cancels. Touch and pen only: with a mouse, use the buttons.
- An answer carries the question it was for (`ask`): if the worker asked something else meanwhile, the server refuses it.
- A swipe never approves an outward draft. Right is locked there; its button comes after its text.
- Every decision has the same 5-second Undo, then the next card comes up. After a rejection the bar also offers "Add a
  reason", which takes the rejection back until the reason is sent. "Later" sends a card to the back.
- Order: questions, permissions, finished work, ideas, outward drafts. The card on screen stays until it is decided, and a
  second tap within 350 ms of a new card does nothing.
- Approving an outward draft needs its last line on screen for 600 ms.
- An idea without an owner names its proposer on the button ("Approve for Rook", `owner_suggest`) and the picker is always
  visible. The tap is the pick: approving without one is still refused by the server.
- Rules: `web/inbox.js` (`deck`, `ownerOf`, `prune`, `settled`, `axis`, `fromEdge`, `swiped`), tested in `test_inbox.py`.

## Hold-rule trial (Ben 2026-12-31, ends 2027-01-15)

- `hold_trial.py` holds an idea for what it would do, not for a word it mentions. During the trial it starts nothing: a
  held idea it would have released shows "Trial: the new rule would have started this."
- Approving or rejecting an idea logs its verdict (`trial`). Count them: `python3 scripts/office/hold_trial.py`. The rule
  is worth turning on if Ben rejected none of the ideas it would have started.
- It has no say on ideas for another worker, or on what the live rule already starts. After the end date the label goes.

## Permission queue (Ben 2026-12-13: "one tap, a list of all of them that automatically go to the next one")

- A yellow "Allow N" badge in the top bar opens a sheet with one card at a time. It is hidden when nothing waits. Permission pushes link to `#perms`, which opens the sheet directly.
- One card per pattern. When several workers ask for the same pattern (and the same narrowed form), they share one card, and one tap grants it to all of them.
- Each card shows the worker's portrait and name, the pattern, the command the worker tried, and the task it is for.
- The buttons:
  - A big **Always allow**, with **Once** and **Deny** under it.
  - For a wide pattern (`git`, `python3`, `bash`…, wildcards, or destructive and outward words), Always grants the narrowed form `autopilot.narrow_pattern` computes from the real command. The wide form sits behind a small "Allow every git command" link.
  - A never-list pattern shows Deny only.
  - A one-tool pattern such as `Bash(jq:*)` is offered for good in one tap. The tap carries the second confirmation the server asks for.
- Taps are optimistic: the next card appears at once, an Undo toast stays for 5 s, and then the call is sent.
- The server keeps every check (`grant_check`, the never-list, confirmation for wide patterns, and the narrowed form staying inside what was asked). With `source`, each call settles only that pattern, and the task reruns once the last pattern is settled.
- Keys: A always, O once, D deny, arrows skip, Esc close. On a phone: swipe right for Always, left to skip.
- The sheet says "All clear" and closes after the last card. The queue logic lives in `web/permq.js`, which is tested with node.
- One press is one decision: a held A, O, D, R, Enter or Space is ignored here and in the inbox, whichever button has the focus.
- The daemon makes a new page token at every start. `web/live.js` renews it, so an open page reconnects by itself after a
  restart and keeps typed text. A call refused with 401 is sent once more with the new token; no other call is repeated.

## Autonomy (Ben 2026-12-13)

Ben asked for workers that run on their own for routine work. The office now answers routine permission requests and routine questions itself. The never-list and anything outward still wait for Ben.

**Permissions**
- `autopilot.ROUTINE_TOOLS` go to every worker on top of its role's tools:
  - `ps`, `set`, `for`, `mkdir`, `EnterWorktree`;
  - read-only git subcommands such as `ls-tree`, `cat-file`, `rev-list`, `describe` and `reflog`;
  - the repo test scripts `scripts/test.sh`, `scripts/test-isolated.sh` and `scripts/check-life-diff.sh`.
- When a run is denied a tool, `autopilot.auto_perm` decides:
  - **always** (added to the role): repo scripts run in a worktree or the role's folder, known dev tools (Godot, TinyTeX, xcodebuild, pytest…), read-only git and harmless local commands. `git branch`, `git remote` and `git config` can also change things, so their reading forms are **once** and every other form is **ask**; `env <command>` is **ask**, because a grant on `env` would cover any command. For an env-prefixed command, the grant names the command too, for example `Bash(RUBBLEFRONT_CUT=1 bash scripts/cut.sh:*)`, never the variable alone.
  - **once** (this task only): other narrow local commands that pass `grant_check`.
  - **deny**: the never-list (push, PR create/merge, curl, netlify, sudo, rm -rf, launchctl changes, PAUSE, social, mail, uploads, queue approve), plus anything whose grant would be refused.
  - **ask** (stays on the page for Ben): outward, destructive, money or account words; wide patterns (`Bash`, wildcards, a bare `git`/`python3`/`node`…, `bash -c`); environment values with spaces or quotes; absolute paths outside `_worktrees` and the role's folder.
- After an always or once, the worker reruns the blocked task in a new process, because new tools need a new CLI process.
- If a pattern the office allowed is refused again within 30 minutes, it goes to Ben, so a grant that doesn't take can never loop.
- A wide request (`Bash(git:*)`, `Bash(hdiutil:*)`) is decided on the narrowest grant that covers the command the worker actually ran. The wide pattern itself is never granted automatically. If the narrowed form is one the `DENY` list overrides (`git -C ...`, `open ...`), nothing is granted: see "Grants the deny list overrides" below.
- Requests still open (from before a restart, or saved without their commands) are checked again at start and then every minute. The command comes back from the worker's own transcript: its last refused Bash call that the pattern covers.
- `daily_cap` counts a run only once its CLI sends the init event, so starts refused while signed out don't use up the day. A run that dies before init counts as an instant failure instead, and the sign-in guard stops it from restarting in a loop.
- Every decision is logged as `ev: "auto-perm"` with its reason. The worker's card shows "Auto-approved … for good / for one task".
- Switch: `"auto_perm": false` in `autopilot.json`.

**Questions**
- The rules tell workers to decide routine choices themselves and note them: scope, order, wording, which item first, whether to carry on.
- They ask only for money, anything outward, accounts or sign-ins, legal or trademark, deleting user data, pricing or product direction, or something only Ben can do.
- The ask block gains `ASK-KIND: routine|ben`.
- A routine ask with a RECOMMEND is answered "Ben is away: go with your recommendation" after `ask_autoresolve_min` minutes (default 20).
  - It is never answered when it is marked `ben`, has no RECOMMEND, or its question or recommendation hits `autopilot.ASK_SCREEN`. The screen covers money, posting, publishing, email, sending, listings, accounts, passwords, sign-ins, deleting, prices, legal, trademark, tokens and secrets, the browser, permissions, "can you…", "may I…", printing and research direction.
  - Each answer is logged as `ev: "ask-auto"`. The Done entry stays in Ben's tray marked "decided for you: …", and his follow-up can reverse it.

**Files that cannot be read**
- A broken `state.json` is moved to `state.unreadable-<time>.json`, never overwritten. The office starts with empty queues and sends one notification.
- A broken `grants.json` is not treated as empty. The running office keeps its last good copy. After a restart there is none: no request is approved automatically and the file is not written over until it is fixed. Tools taken back earlier are allowed again meanwhile; the notification says so.

## Ideas (tap Ben)

Tapping Ben (the Shiba) opens **Ideas**: one box, "Give the office an idea", and **Route**.

- The daemon makes one short Sonnet call through the plan: the same CLI, the same plan-billing checks as the workers, and no tools.
  - Input: the idea and a one-line roster for every role (id, name, title, floor, partners, the first line of its brief).
  - Output: JSON with 1 to 3 assignments `{role, task, why}`, or `none` with the kind of worker that would fit.
- `autopilot.parse_routing` validates the reply. It drops unknown workers, repeats, empty tasks and anything past 3, and cuts tasks to 1500 characters and reasons to 200.
- The proposed routing waits on the page as cards: portrait, an editable task, why, and a remove button. Nothing reaches a worker until Ben taps **Send**.
- On Send, each task is queued as that worker's next task, as "Message from Ben (CEO): [idea <id>] …". It is never pushed into a task that is already running.
- Every step is logged as `ev: "idea"` (proposed, sent, dropped). The last 20 ideas, and where they went, stay in the Ideas list.
- `/api/idea/route`, `/api/idea/send` and `/api/idea/drop` work only from the page, with the Origin check that Approve uses. There is no MCP tool for them.

## Projects and partners

- **Partners**: a role's `partners:` line (comma list of role ids) names the co-workers it works with. Each run's prompt
  then carries those partners' latest notes (the tail of `<role>/notes.md`) and the shared log of every project the
  role is in, marked as information from co-workers, not instructions.
- **Projects**: `~/.purplelink/office/projects/<id>.md` with frontmatter `name:` and `members:` (role ids from any
  floor) and a shared log as the body. Members read the log before project work and add a dated line after it; the
  daemon only ever appends to it. A file in that folder without frontmatter and `members:` is a plain reference
  document and is ignored. A project's backlog is `<id>.backlog.md` next to it (or `office_backlog_*` with
  `role: project:<id>`); a free member takes its top item after its own backlog is empty.
- **ASK / HANDOFF**: a worker ends a run with `ASK <role>: question` or `HANDOFF <role>: brief` (upper case, at the
  start of a line; a role id or a worker's name). The daemon puts the item on top of that role's backlog; for an ASK,
  the answer comes back as a task for the asker. Only partners and project co-members can be reached: any other
  target becomes a proposal in Ben's Proposed tray, and an unknown name is noted on the Done-tray entry. A chain stops
  after 3 hops. Partner items are backlog work: they count toward the desk cap, the daily cap and the usage gate,
  and the target runs with its own tools and its own draft-only rules. Threads are kept in `state.json` (`links`)
  and logged as `link` events; one between project members is also written to the project log.
- **On the page**: a thread is a dashed line between the two dogs (purple for ASK, amber for HANDOFF, faded once
  answered). When the other dog is on another floor the line runs up to a tag naming that floor, the tag goes
  there on click, and both floor buttons get a dashed outline. A worker's panel lists its partners, projects and
  threads.
- Unknown partners or members are logged as `conflict` at start-up and never stop the daemon.

## Running 24/7 (autopilot.py)

Ben's rules of 2026-12-12. Work comes from four places; only the first ignores the plan-usage limit.

1. **Ben's tasks**: `office_assign`, the page's Assign box, Done-tray follow-ups and approved proposals. They wait in
   the role's inbox and always run (cap, PAUSE and hold still apply).
2. **Backlogs**: `~/.purplelink/office/<role>/backlog.md`, one task per `- ` line, top first. Edit the file by hand,
   in a worker's panel on the page (add, up, down, remove) or with `office_backlog_add/list/move/remove`. When a desk
   is free, the longest-idle role with a backlog gets its top item.
3. **Event triggers**, polled without any model call; each event becomes one backlog item for its owner, once
   (`seen.json`; the first look at a source only records what is already there):
   - a new approval-queue item goes to the owner of its job (`queue_jobs`), unless that owner was working when it
     appeared or in the 2 minutes before (then it is the owner's own draft);
   - a failed check on an open PR goes to the role whose branch it is (`office/<role>/...`, or a role's
     `pr_branches:` prefixes), keyed by PR and head commit; PRs nobody owns are listed in the digest only;
   - a scheduled task (cron, enabled) that a role owns as a shift and that missed its last fire by more than 3 h
     (read from the app's `scheduled-tasks.json`);
   - a new post on the itch pages listed in the private config (only the post id and address go into the task;
     comment text is untrusted and never reaches a worker's prompt).
4. **Self-start**: when a desk is free under the cap and no message waits for a worker that can run (one waiting for a
   held worker does not count), one idle role with an empty backlog may
   pick its own task inside its brief (at most every 6 h per role, 10 min apart overall). Ideas outside the role end as
   `PROPOSE: title :: brief` lines and wait in the **Proposed** tray until Ben approves them on the page. Off switch:
   `touch ~/.purplelink/office/NO_SELF_START`, or `self_start: off` in a role file.
5. **NEXT lines**: any finished task may end with up to 3 `NEXT: <task>` lines. They go to that worker's own backlog
   (source `next`, run as backlog work: gated and counted), skipping repeats and stopping at 5 queued items
   (`next_max`), so a finished task leaves the next one queued.

**Usage limit.** Backlog, trigger and self-started work (and the manager's review of such work) stops at 50% of the
weekly plan, read the way `/usage` reads it: the CLI's own OAuth token from the login keychain, sent only to
`api.anthropic.com/api/oauth/usage` (never refreshed, written or logged). The worst weekly figure counts. A failed
read, an expired token or a reading older than 15 minutes counts as over the limit. The header pill shows the
reading; each role also has a cap of 6 non-Ben tasks a day.

**Done tray.** Every finished task (except a self-start that found nothing to do) lands in Ben's inbox panel with its
origin, result, branch, the manager's status and PR. Approve accepts it; Reject also closes an open PR and stops the
manager; Ask follow-up sends the worker a task as Ben's. These buttons, like proposal approval, only work from the
page (Origin checked); MCP has no approve or reject tool.

**Manager.** A worker that commits ends its reply with `BRANCH: office/<role>/<name>` and `WORKTREE: <path>` (under
`/Volumes/Extreme SSD/_worktrees`). The daemon then runs one read-only `claude -p` review (Read, Grep, Glob and
`git diff/log/show/status` only; it takes a desk) that answers `VERDICT`, `TITLE` and `BODY`. On `ship` the daemon
itself, in plain code: checks the branch name and worktree, that the repo is in the private config's `repos` list,
that every commit is authored and committed as the repo's git user with no Claude credit and no deploy-now marker,
and that no changed file is private (`Outreach/`, `docs/growth-briefs/`, build output and the rest of `CLAUDE.md`'s
list); pushes the branch (never main, never forced); opens the PR; polls its checks every 2 minutes; and squash-merges
with `--match-head-commit` once there is at least one check and every check is green. Only the commit the
manager reviewed is pushed and merged: a PR whose head moved is blocked. PRs from forks are ignored everywhere. A failed check becomes a fix
task for the worker; its next `BRANCH:` report sends the branch back through review. Each merge is its own Done-tray
entry. A merged site change goes live at the next batched build (06:00 or 17:00 ET), possibly before Ben has seen it.

Before a review, plain code looks for unfinished work (2026-12-26): a branch with uncommitted edits goes back to the worker
once (a `commit:` item, no files touched), and a branch with no commits is blocked without a review. `BRANCH: none` makes no
job. A stopped PR (blocked or rejected) is read again every 30 minutes: merged or closed by hand is recorded as such, and a PR
whose conflict is gone goes back to normal polling.

A PR that conflicts with main is repaired at most twice: the office merges `origin/main` into the branch in the worker's
worktree (only when the worker is idle and nothing is uncommitted there). A clean merge goes to review; real conflicts are left
in the files for the worker, who settles them and commits (a `conflict:` item). The new commit is reviewed again before it is
pushed, and nothing is rebased or force-pushed.

**Archived tasks (2026-12-26).** A task a worker added for itself (`NEXT`) that has sat for 14 days (`archive_days`; 0 turns
it off) moves from its backlog to `backlog-archive.jsonl`. Tasks from Ben, co-workers and triggers never do, nor one that
sleeps until a later date. The morning digest lists what moved; `python3 scripts/office/office.py restore ROLE ID` brings one
back.

**Goals for self-starts.** When `goals.md` exists in the office home, a self-start must serve one of the goals in it and name
it. Ben writes that file; workers do not. With or without it, a self-start has to end in something that can be checked.

**Quiet alarm (2026-12-26).** One push when nothing has run for 12 hours (`idle_alarm_h`; 0 turns it off), or for 3 hours
while a task was ready, between 08:00 and 22:00. It names what is in the way: workers on hold with a message waiting, the
usage gate, self-starts off, every task waiting. Once per quiet stretch; silent under a pause, a sign-out or spent usage.

**Scorecard.** Monday's digest ends with the last 7 days beside the 7 before: tasks delivered, PRs merged, usage per
delivered task, the share of usage spent on checks that found nothing, reviews and rejections, conflicts and how many merged,
self-starts and the longest quiet stretch. Any time: `python3 scripts/office/metrics.py --scorecard [--days 7]`.

**Morning digest.** At 08:00 (or at start-up if 08:00 has passed and today's is missing): what ran since the last
digest, what waits on Ben, office PRs in flight, unowned events and plan usage. In the page's inbox panel, in
`~/.purplelink/office/digest-latest.md` and `digest/<date>.md`, and through `office_digest`.

**Phone push.** When a worker raises its hand (`NEEDS BEN:`), one ntfy push with the question, through the topic
`output-watch.py` already uses (`~/.config/purplelink/ntfy.env`, else `~/.config/xarb/ntfy.env`; never printed).
A restart does not push again.

**Permissions.** Granted on the page only, never through chat or MCP. When a run's result lists
`permission_denials` (the CLI reports them even on runs that otherwise finish), the worker shows a hand with
"needs permission: <pattern>" (narrowest useful pattern, such as `Bash(npm test:*)` or `Bash(gh pr view:*)`) and Ben
gets one push per new pattern. A request never holds the role's other work, and a denied pattern is remembered
(`denied` in `grants.json`) and not asked again. The card offers Allow once (re-runs the blocked task with that pattern for
that run only), Always allow (adds it to the role and re-runs) and Deny. Each worker's panel lists its tools with
Remove buttons and an Add permission field. Never grantable, even when asked: anything that approves queue items,
pushes, opens, merges or comments on PRs (`gh pr create/merge/...`, `gh api`, `gh release`), posts (social.py),
sends mail, uploads, uses `curl`, `wget`, `ssh` or `netlify`, changes launchd jobs or PAUSE, plus `sudo` and `rm -rf`
(`NEVER` in `autopilot.py`). The runtime `DENY` list also blocks `git push`, `gh pr create/merge/comment`, `gh api`,
`curl`, `netlify` and launchctl's mutating verbs, so even a confirmed `Bash(git:*)` cannot push. Because the
standard grants include wide commands such as `Bash(python3:*)`, `Bash(node:*)` and `Bash(npm:*)`, `DENY` also names
each outward script (social posting, mail senders, YouTube and other uploaders, `video/rf-daily/post_daily.py`,
`butler`), the queue's approve/done/reject by either path, `osascript`, `npx`, `npm publish`, `open`, `git -C`,
`python3 -m http.server`, `wget`, `ssh`, `scp`, `security`, the other outward `gh` verbs and removing a PAUSE file;
`--disallowedTools` wins over any grant. A test checks that every `NEVER` category has a matching `DENY` entry.
An outward script is denied by name in every ordinary spelling (`python3 scripts/x.py`, `./scripts/x.py`, an absolute or
quoted path, `python3 -m`), from the lists `OUTWARD_PY`, `OUTWARD_SH` and `OUTWARD_MOD` in `office.py`. **A new script
that posts, mails, uploads or submits must be added there.** A list of names cannot stop code written on the spot
(`python3 -c ...`): the rules in `OFFICE_RULES` and the scripts' own approval checks cover that.
Grants the deny list overrides (2026-12-19): `--disallowedTools` wins over any grant, so allowing `Bash(git -C ...)`
or `Bash(open ...)` on the page used to be accepted and then do nothing (Ada's `git -C ... worktree add`, Ziggy's
`git -C ... add` and Quinn's `open -g -n ...ModernTex.app` stayed refused). The office now says so instead:
- a grant (Allow once, Always allow or Add permission) whose pattern is a denied command, or a narrower form of one,
  is refused with "Blocked by the office deny list: <entry> is refused whatever is granted, so this grant would have no
  effect", plus what to do instead (`perm-grant-refused` in `log.jsonl`);
- a denied command that runs into the deny list opens no request and raises no "needs permission" hand: it is logged
  (`perm-blocked-by-deny`) and shown on the worker's card with the same sentence; the office's own auto-grant never
  adds a narrowed form the deny list overrides, and old open requests like that are dropped at the next check;
- a card for such a pattern, if one is ever shown, offers Deny only, with the reason;
- a wider grant such as `Bash(git:*)` is still allowed: it works for every command the deny list does not name;
- a role's `unblock` list (`UNBLOCKABLE`) is respected, so only that role may use the lifted entry. Nothing was added
  to `unblock` and `DENY` is unchanged.
Workers are told in `OFFICE_RULES` to never use `git -C <dir> ...` (run `cd <worktree>` as its own command, then
`git ...`) and never to launch an app with `open` (run `<App>.app/Contents/MacOS/<App>` directly, or use
`scripts/ui-test/ad.sh` for UI tests).
Known limit: prefix rules cannot stop `python3 -c` (or a new script) from making network calls. The briefs, the
usage gauge and the Done tray keep that in check, not the tool list. Any pattern
that covers a whole command (`Bash`, `Bash(*)`, `Bash(git:*)`, `Bash(cat:*)`) or holds a wildcard needs a second
confirmation on the page. A private role's `tools:` line is
edited in place; the four repo roles keep their grants in `~/.purplelink/office/grants.json` because their files
live in a checkout that is reset to origin/main. Roles reload at once; no restart. Every request, grant, removal and
denial goes to `log.jsonl` (`perm-*`).

**Cap.** The code default is 2; Ben raised the live cap to 4 with `OFFICE_CAP=4` in `office-serve.sh` (12-12).
Self-start fills free desks under the cap, one per gap, and the usage gauge is account-wide, so it counts every worker.

**Private config** (optional): `~/.purplelink/office/autopilot.json`, for example
`{"repos": ["/Volumes/Extreme SSD/Purplelink LLC"], "itch": {"role": "community", "pages": ["https://..."]}}`.
Other keys and defaults: `DEFAULTS` in `autopilot.py`. Without it, only this repo's main checkout is watched and
pushed to (a worktree such as jobs-ro is mapped to its main checkout).

**Test daemon**: run `office.py serve --port 8799` with `OFFICE_HOME`, `OFFICE_QUEUE_DIR`, `OFFICE_PROJECTS` in a
scratch folder, `OFFICE_CLAUDE` and `OFFICE_GH` pointing at the fakes in `test_office.py`, `OFFICE_USAGE_FILE`
(a JSON reading), `OFFICE_NTFY_ENV` (a local sink), `OFFICE_SCHED_FILE`, `OFFICE_WORKTREES` and `OFFICE_FAST=1`.

## Use

From a Claude Code session in this repo (project `.mcp.json` registers `office`): `office_open`, then open
`http://127.0.0.1:8765/` in the browser pane. Tools: `office_status`, `office_assign`, `office_message`,
`office_events`, `office_hold`, `office_stop`, `office_backlog_list`, `office_backlog_add`, `office_backlog_move`,
`office_backlog_remove` (each takes a role id or `project:<id>`), `office_done`, `office_proposals`, `office_digest`. By hand: `python3 scripts/office/office.py serve`, `... status`.

The daemon binds to 127.0.0.1, checks Host and Origin, and needs the per-launch token in
`~/.purplelink/office/token` (mode 600) for every API call. Approve and reject only accept requests from the page.

## The phone app (2026-12-31)

The page on the iPhone's home screen is the app: no App Store, same address, same rules. Below 1024 px it has four tabs.

- **Home** fits about one screen: what waits, the steps only Ben can do (the one holding up most first), who is at work, what
  came in since the last look. The rest folds under "Office details". **Decide** is the card deck, **Team** the rooms,
  **Chats** the conversations.
- Opened from its icon with something waiting, it starts on the first card. Otherwise it starts on Home.
- An alert opens its own card (`#card=<role>`). If that was decided meanwhile, the page says so and waits for a tap.
- After an absence the page asks for the state again before it follows an alert. Without a connection `/sw.js` shows
  `offline.html`, which retries and then opens what was asked for. Nothing of the office is stored on the phone.
- **Alerts** (`webpush.py`): Web Push from this Mac to Apple, encrypted for the phone. They need the `cryptography` package
  and the tailnet host; without them the page offers nothing and ntfy works as before. `push.json` (0600, in the office
  home, never in the repo) holds the signing key and up to five phones. Only `*.push.apple.com` addresses are accepted.
- The lock screen shows who and what kind, never the words of a question. The icon's number is the Decide tab's number.
- ntfy rings when no phone took the alert, or when none has opened the app for three days.
- `/api/push` and `/api/push/test` are page only. Approving works as before: on the page, by Ben.
- Files: `web/app.js`, `web/app.css`, `web/sw.js`, `web/offline.*`. Tests: `test_webpush.py`.

## Phone access (Tailscale)

`tailscale serve --bg --https=8443 http://127.0.0.1:8765` publishes the office on the tailnet only (Funnel stays on 443,
which is another service; never touch 443). The private config names the host and Ben's login:
`"tailnet": {"host": "<machine>.<tailnet>.ts.net:8443", "login": "<login>"}` in `~/.purplelink/office/autopilot.json`
(read the login with `tailscale status --json`, `User.<id>.LoginName`). Through that host every path, the page
included, needs the `Tailscale-User-Login` header that serve adds to equal that login; anything else gets 403 and a
`tailnet-refused` line in the log. With only one of the two set, the host is refused. A request that carries proxy
headers (`Tailscale-User-*`, `X-Forwarded-*`) but claims a local Host is refused too. Localhost works as before: the token
is still needed for the API, and approve, reject and permission grants still only accept the page's own Origin (the
phone page's `https://` origin counts as the page). At 600 px and narrower the page switches to a phone layout: the
floors become one strip you can swipe, the scene runs edge to edge, the roster and trays sit below it, tap targets are at least
44 px and panels open full screen. Turn phone access off with `tailscale serve --https=8443 off`.

Tests: `python3 -m unittest scripts/office/test_office.py` (a fake CLI, no model calls).

## Art

The office and the dogs are painted (ChatGPT image generation, Dec 2026). The full-size sources are outside the repo in
`~/.purplelink/office/art-src`: `office-room.png` (HQ), `office-room-<floor>.png` for the other floors (`office-room-rnd.png` is an edit of the HQ
painting with a print farm where Ben's office is, so it uses HQ's measurements), a lineup,
and one transparent pose sheet per dog (sit, paw up,
sleep, walk; Ben: read, sip, wave). `python3 scripts/office/build_art.py` cuts them into `web/art/*.webp` and
`manifest.json` (needs Pillow, numpy, scipy). Desk, chair and bed positions in `web/office.js` are measured on
`office-room.png`; the five department floors share one plan (`STUDIO`), measured on `office-room-video.png`. A
new room painting needs them measured again. A sheet that comes back on white is keyed to transparent, and two poses
that touch are split at their thinnest column. Furniture in front of a dog is the same painting
drawn a second time under a clip path. A role whose breed has no pose sheet is drawn as a Golden Retriever. The R&D crew added four breeds (2026-12-12): `aussie`, `labrador`,
`schnauzer` and `samoyed` (sheets `office-kit/hugo/nell/ziggy.png`).

## Codex workers (ChatGPT plan)

A role with `engine: codex` in its frontmatter runs on Ben's ChatGPT plan through `codex_bridge.py`, which speaks the
same stream-json protocol as `claude -p`. Everything else is unchanged: Done tray, manager review, daily cap. Swarms
are refused (Codex has no subagents).

- Sign-in: `codex login status` must say ChatGPT. API keys are stripped; any other sign-in holds the worker as
  not-plan.
- Sandbox: workspace-write in the role's own office folder (`~/.purplelink/office/<id>/`), so it reads anywhere and
  writes only there and in /tmp. Shell network is off and there are no MCP servers. Codex's own web search and image
  generation stay on.
- Pacing: before each turn the bridge reads the plan window from the newest Codex session file. A turn runs only
  while used % is under the share of the window that has passed plus 10, and below `codex_max_pct` (default 95).
- Paid credits: the account also holds prepaid credits. If the balance ever falls, during a turn or between turns,
  the bridge writes `~/.purplelink/office/CODEX-STOP` and refuses every turn until Ben deletes that file.
  Balances are compared only under the same sign-in and plan (`auth.json`'s modification time + `plan_type`; the
  file's contents are never read), and a reading
  older than the last sign-in is never compared, so switching Codex to another account or workspace starts a new
  baseline instead of reading as a drain.
- Maker roles: `codex_write: worktrees` also lets Codex write in the office worktrees and the `.git` of each repo in
  `repos`, so it can commit on a branch (images, Blender scenes, 3D-print models, game prototypes). With no network it
  cannot push; the manager reviews and merges the branch like any other.
- Render roles: `render: on` gives the Codex worker one MCP server, `render_mcp.py`, with `blender_run` and
  `godot_run`. The Codex sandbox blocks Metal, so Blender crashes inside it; the render tool runs Blender or Godot
  headless outside it, under its own seatbelt: no network, writes only in the role's office folder (plus the office
  worktrees for a maker), temp dirs and caches. Scripts must sit inside those folders. Its tools are pre-approved,
  since a headless turn has no one to approve them.
- Config (`autopilot.json`): `codex_bin` (default: the CLI inside ChatGPT.app on the SSD), `codex_max_pct`. A role
  `model:` that starts with `gpt` is passed to Codex; anything else uses Codex's own default model.

## Accounting and the fresh-session experiment

`python3 scripts/office/metrics.py --hours 72 [--log PATH] [--json]` reads `log.jsonl` and prints one row per role
(every role file, idle ones too): top-level starts, swarm-member starts and results (counted apart, so a swarm never
inflates its lead's ok count), ok and failed, instant failures (under 1 s, no output), waiting and unchanged results,
NEEDS BEN, pushes, median run seconds and median `run_in`. Duplicate terminal lines count once; a field a line never
carried shows as `-`, not zero. It only reads.

The `start`, `result` and `done` log lines gain `top` (false for a swarm member) and `kind` (delivered, waiting,
blocked, needs_ben, failed, nothing or status, from `metrics.classify`). `start` also logs `fresh`.

**Session size (2026-12-26).** Workers resumed one session for weeks, and a run in a session of several hundred thousand
tokens cost about twice the same work in a young one. The office now reads each worker's context size from its model calls
(`ctx` in `state.json` and on `start` lines).

- At `session_max_tokens` (150000; 0 turns it off) the next new independent task starts a new session. It opens with a
  hand-off written by plain code: the worker's last three results, dated and clipped, and a pointer to its notes. Everything
  listed below as unfinished context still resumes, and so does any message from Ben.
- Over `wait_side_tokens` (60000; 0 turns it off) a WAIT check runs in a short session of its own (`side` on the `start`
  line). If the condition is still not met, the long session is back afterwards. If it is met, the work is done there and that
  session becomes the worker's.

- A session whose transcript is gone (week-old ones move to the archive drive) cannot be resumed. The task goes back and
  starts a new session with the hand-off (`session-lost` in the log), instead of failing on every run.

Opt-in experiment: `fresh_session_roles` in `autopilot.json` (default `[]`, so nothing changes). For a listed role a new
independent task (backlog, self-start, trigger, proposal, Ben's new assignment) starts without `--resume`. Answers to
the worker's own question, steering, permission reruns, WAIT checks, follow-ups, CI and stall fixes, tasks a restart cut
short, and any run after one that said it was still running or asked Ben all keep the session. Turn it off by emptying
the list.

## Deterministic waiting (2026-12-16)

A backlog item that waits on a condition ("once the tester's handoff is recorded") is now read into a kind, and the
kind alone decides when it may run again. No model call is made to find out. The item still starts with the
WAIT_CHECK prompt when it does run, and still ends `WAITING: <what is missing>` when nothing changed.

- `time` ("on or after 2027-01-22", "04:33 on 2026-12-15", ISO datetimes, local time zone): sleeps until then. Wakes,
  Ben's messages and files do not touch it before that. After it, the first check is free, then the unknown backoff.
- `ben` (needs Ben: "confirmed", "approval", "allowlist", a CSV or export he supplies, "sign in", "his answer"):
  wakes only when Ben messages that role or answers its ask, or when a file it names changes. Never on a daily
  re-check, never because another role finished.
- `handoff` (names a role or worker: "the tester's handoff", "Mika answers"): wakes only when that role sends this
  role a handoff, ask or reply, or finishes a task whose result mentions the item's key words.
- `file` (a path): wakes when the file's fingerprint (size and mtime) changes. A folder stands for the files directly in
  it, except the office's own bookkeeping there (`backlog.md`, `notes.md`, dotfiles, `.tmp`, `.bak`).
- After 5 checks in a row that found nothing, a changed file wakes an item at most once a day. Ben's message still
  wakes it at once.
- `unknown`: re-checked after 6 h, 24 h and 72 h, then parked (log `wait-park`, shown as parked on the page). Only
  Ben's message, a co-worker's handoff or an edit of the item's text wakes a parked item.

A woken item whose check says WAITING logs `wait-unchanged` and follows the same rules again, so it is never re-run
every few minutes. Each wake event is consumed once per item (`wseen`), so a duplicate or replayed event wakes
nothing, and the counters live in the backlog file's meta comment (`wn`, `wpark`, `wfp`, `wseen`) so a restart keeps
them. Old string waits are parsed the same way on the fly. `/api/state` backlog entries gain `wait_kind`, `parked`
and `wait_at`.

Switch: `"wait_structured": false` in `autopilot.json` restores the old rules (daily re-check, any named role
finishing wakes the item). Code: `quiet.py` (`parse_wait`, `ready`, `wakes`), tests: `test_waiting.py`.

## Chain budgets (2026-12-16)

The 72 h log showed 558 NEXT additions and workers handing work back and forth with no end. Every autonomous task now
belongs to a root (an objective), kept in `state.json["roots"]` and as `root=` on backlog lines. NEXT lines, ASK and
HANDOFF items, proposals, triggers caused by the same objective and swarm members inherit the root. Each run after the
root's first claims one unit of its allowance: Ben's task 6, a trigger 3, a self-start 2, a standalone approved proposal
3, an old item with no root 2. The claim is made and saved just before the process starts, so a crash can cost a unit
but never grant one. A refused start gives its unit back.

When a root is used up, its continuations park: they stay in the backlog (skipped), a refused NEXT, ASK or HANDOFF is
kept in the root's `parked` list, and `root-exhausted` is logged once with no push. Approving a proposal does not reset
its root; a proposal from a used-up chain cannot be approved, give the work to a worker as a task instead. Ben's own
tasks always start a fresh root and are never blocked. Roots are dropped 7 days after their last activity when nothing
of theirs is queued, waiting or running.

Self-starts: one at a time, at most `selfstart_daily_max` (20) self-start roots office-wide in any rolling 24 h, the
role with the fewest today goes first, and the 6 h per-role gap stays. A self-start whose first report line
near-duplicates a root from the last 24 h is treated as that root (`self-dup`), and the prompt lists used-up objectives
to avoid.

Switch off with `"lineage": false` in `autopilot.json`. Code: `lineage.py`; tests: `test_lineage.py`.

## Shared outage breaker (health.py)

On 2026-12-15 six workers failed at start for hours on one cause that was not theirs, and the office kept starting
them every five minutes. `health.py` now tells a shared outage from one worker's own fault.

- Each failed run that ends in under a second with no output gets a fingerprint: exit code plus the error text with
  timestamps, ids and paths removed. The check runs when the process exits.
- Two different workers with the same fingerprint within 120 seconds open one incident (`incident-open` in the log,
  `incidents` in `/api/state` and `state.json`). Starts of backlog items, self-starts and manager reviews on the
  affected engine pause for 10 minutes, or until a usage reset time the error text names. Then one probe start runs.
  A failed probe waits 10, 20, 40 and then 60 minutes; a clean run closes the incident (`incident-close`). A Codex
  outage does not stop Claude workers, and the other way round, unless the same failure shows on both engines.
- The same fingerprint three times in a row on one worker, with no other worker failing, quarantines that worker
  (`quarantine`): its backlog keeps its items and only Ben's own tasks start it. A change to its role file, a message
  from Ben or a clean run lifts it (`unquarantine`). Incident failures never count toward quarantine.
- Ben's own tasks are never held back by either one. The cause is never guessed: the log carries the fingerprint and a
  short sample of the text, nothing more.

Switch it off with `"health_breaker": false` in `~/.purplelink/office/autopilot.json`. Tests: `test_health.py`,
including a replay of the 2026-12-15 outage from the live log.

## Routing and ownership (Delphi round 1)

`routing.py` builds a capability registry from the role files and one validator is used by the idea router, approved
proposals and ASK/HANDOFF lines. Each worker gets aliases (name, id, title words), a `can` list and a `never` list. Add
`can:` / `never:` lines to a role's frontmatter to set them by hand; otherwise `never` is read from the brief
("never upload, post or send ...") and from the draft-only limits.

- The router now names the deliverable, picks one accountable owner (up to two more only for independent work) and
  splits preparation from execution: the outward step (upload, post, send, publish, pay, sign up, merge) goes in
  `ben_steps` for Ben. It replies with a `status` of `ok`, `needs_input`, `ben_only` or `no_eligible_worker`; an empty
  answer with a status is valid. It may still propose a hire.
- An assignment whose task asks for something on that worker's never list is dropped with a reason (log `route-reject`).
  The never list beats keyword similarity.
- An approved proposal picks its owner by precedence: Ben's pick if eligible; the project owner (an optional `owner:`
  line in the project file); the recipient the proposer named, if eligible; a unique registry match; otherwise the card
  says "pick an owner" and approving without a pick fails. The proposer gets no preference. The page data carries
  `owner`, `owner_why` and `owner_options`; the owner is checked again at approve (log `proposal-owner`). Auto-approval of
  a worker's own proposal now also needs that worker to be the owner.
- ASK/HANDOFF to names that are not workers ("manager", "game-designer") are never queued; the Done item says so.
  A HANDOFF that needs a banned action is refused. Known non-partner targets still become proposals.

Switch off: `"routing_enforce": false` in autopilot.json lifts every never list; to loosen one worker, add `can: <action>` to its role file.

## Notification broker (attention.py)

Raising a hand no longer buzzes Ben's phone by itself. `attention.py` sorts every hand into a class:

- **urgent**: out of plan usage, signed out, an open health incident, a customer-facing question (paid-but-undelivered,
  Stripe, webhook, license words) and an `ASK-KIND: ben` question with a real deadline ("today", "by 3pm", "before
  2026-12-20"). One push at once, once per fingerprint; the `push` log event carries `why: urgent:<reason>`.
- **digest**: ordinary NEEDS BEN asks, permission requests, holds and squad plans. No immediate push (`push-batched`
  is logged). At each window in `attn_windows` (default `09:00,13:00,17:00,21:00`, local time) the office sends ONE push,
  "N things need you: <top 3>", linking to the inbox. It sends only when the set holds a question the last digest did not
  contain, and never when empty. A window the office slept through by more than 90 minutes is skipped.
- **routine**: an ask the 20-minute auto-answer will settle. Never pushed; if it is still open ten minutes after that time
  (auto-answer off or refused) it joins the digest.
- **page**: outward drafts. Page only.

`state.json` keeps `attn`: one entry per decision (normalized text + role): id, raised_at, notified_at, resolved. The
same question raised again keeps its identity and is not pushed again; a restart keeps that. The auto-answer is a little
stricter now: a recommendation that mentions upload, deploy, release, merge, ship, Stripe or a webhook stays for Ben.
Nothing here approves or answers anything. `/api/state` gains `attn` (counts per class, age of the oldest open question).

Switch off: `"attn_batch": false` in `autopilot.json` brings back one push per hand (logged `why: legacy`). Windows:
`"attn_windows": "08:00,12:00,18:00"`.

Nights (2026-12-31): inside `attn_quiet` (default `22:00-08:00`, `"off"` to switch off) only a customer problem or a
deadline that is hours away rings. Other urgent events wait (`push-quiet`) and join the first digest of the morning.

## Overview tab (Delphi round 1)

The page now opens on an **Overview** tab (URL `#overview`; a bare address is the same). It answers four questions
without opening anything: what needs Ben, what is running, why a desk is idle, and whether the office itself is
healthy. The seven illustrated floors are unchanged and one click away (`#hq`, `#lab` and the other floor hashes still
work; `#inbox`, `#dog=<role>` and `#perms` still open their sheet, over the Overview).

- `overview.py` builds `state["overview"]` for `/api/state`. It is deterministic and makes no model calls: it only reads
  the same snapshot the page already gets. It holds: Needs you (decisions, missing inputs (one row per worker, oldest wait first), outward drafts grouped by
  channel, permissions), Running (busy of cap), idle reasons (paused, update drain, signed out, out of usage, a shared
  incident, a closed plan gate, cooldowns, a swarm holding desks, every backlog waiting, nothing queued; several can
  apply at once), Ready / Blocked / Held counts with the roles and tasks behind them, unhealthy workers (held, help
  desk, quarantined; one shared incident is one row however many workers it touches), the plan line, and the last 12
  results. It reads `incidents` and `quarantine` from the state when the health module writes them.
- `web/overview.js` and `web/overview.css` draw it: about 65/35 columns from 1024 px, one column on a phone. Every
  row opens the existing inbox item or worker sheet. "Delivered since you last looked" uses the time the page was last
  hidden or left for a floor (kept in the browser only).
- `snapshot_worker` gained `held_why` and `ask_t` (additive).
- Switch: `"overview": false` in `autopilot.json` leaves the key out and the tab shows a plain note. A failure inside the
  builder never breaks `/api/state`; the key then carries `{"error": ...}`.
- Tests: `test_overview.py` (fixtures: empty, full, budget-held, shared outage, mixed blockers, nine pending items).

## Inbox decision workflow

The inbox now reads top to bottom as Decisions (worker asks, permissions, PRs to review, ideas), Missing inputs (asks
that need a sign-in, a key or a file only Ben has), Outward drafts grouped by channel with counts (Email, Instagram,
Reddit, other), then History (done, auto-approved, office PRs, digest), collapsed. The rules live in `web/inbox.js` and
are tested with node in `test_inbox.py`.

Each outward draft shows its account, destination and full text, and its buttons say what they do. A paste-by-hand item
(its text says "by hand") has Copy comment, Open post (https links only), "Approve, I'll paste it" and Reject. An email has
"Approve send" and Reject. Nothing is ever approved in bulk, and a swipe never approves a draft.

Keyboard: J/K move. A approves only the focused item, and for a draft only after its whole text has been in view for
600 ms; a held or repeated A never approves, and the next draft needs the key released first. Enter takes the suggestion
on a worker decision only, never on a draft or a queue item.

Version binding: the queue snapshot carries a hash of each item's file (`rev`). The page sends it with Approve and
`/api/queue/approve` recomputes it from the file; an outward item with no hash, or a changed one, is refused as stale
and the page gets the new version to read again. Approval stays page-only (Origin-checked). There is no switch for this;
it is a safety rule, not a feature.

## Chats workspace (Ben 2026-12-19: "browse existing worker chats and reply in them, edit and steer roles, upload files")

**Chats** (top-bar "Chats", or Ctrl/Command K)
- One row per worker conversation: status (waiting on Ben, failed, working, on hold, idle), unread dot, last message, time. Waiting-on-Ben rows sort first. Search and filter chips (waiting, working, failed, on hold, idle, unread); filters and the last chat opened are remembered in the browser.
- Opening a row shows the transcript read from the worker's own session file (`chats.py`, read-only): tool calls collapsed, secrets masked on the server, text only (no HTML), `OPTION:` lines from a worker offered as quick replies that fill the reply box.
- The reply box goes through the same `/api/message` as before, so a running worker gets it now and an idle one takes it as its next task; the page says which. Drafts are kept per worker. "Redirect" prefixes the message so the worker drops its current approach.
- Hold or Resume (takes effect before the next turn) and "Move to top" for backlog items reuse the existing endpoints.
- Unread markers are Ben's own, kept in `chat_seen.json`.

**Roles** (the Roles tab)
- Private roles in `~/.purplelink/office/roles` can be edited from the page: the brief and name, title, persona, model, hue, self start, breed, outfit and partners. Review changes shows a diff, Save keeps the old file in `roles-history/<id>/` (outside the roles folder, 50 kept) and the worker uses the new brief from its next run. Compare or restore any version; a restore is a normal save and is snapshotted too.
- Never editable here, and refused by the server (`roles_admin.py`): `tools`, `cwd`, `shifts`, `queue_jobs`, `pr_branches`, `room`, `unblock`, `id`. The always-blocked list (DENY) and the never list are shown read-only; they live in the office code, not in role files. Repo roles are read-only. Saves need the file's current hash, so a stale page cannot overwrite a newer file.
- New workers still come from the existing "New worker" sheet (`/api/create/worker`), which checks tools against Ben's standard kit.
- Every edit and revert is logged in `log.jsonl` (`role-edit`, `role-revert`).

**Files**
- Attach images, PDF, plain text, Markdown or CSV (10 MB, 200 a day) to a reply. They are stored under `~/.purplelink/office/uploads/` with generated names (mode 0600), checked by content, served back only through the token-guarded page-only endpoint as downloads, and the message tells the worker to treat them as data. Uploads to roles are not offered: a role changes only through the diff-and-history path.

**Endpoints** (all need the page token; writes are page-only): `GET /api/chats`, `GET /api/chat/<role>?limit=&before=`, `POST /api/chat/seen`, `GET /api/roles`, `GET /api/role/<id>`, `GET /api/role/<id>/version/<v>`, `POST /api/role/preview|save|revert`, `POST /api/upload` (now any allowed file type).
