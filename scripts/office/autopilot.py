"""Autopilot helpers for the Office: backlogs, reply markers, cron, plan usage, phone push, event triggers,
the manager's pre-push checks and the morning digest. Pure functions and small I/O helpers; office.py wires them in.
No model calls here: everything a trigger needs is read from files, `gh` or a public web page. Stdlib only.
"""
import datetime as dt
import json
import os
import re
import secrets
import shlex
import subprocess
import time
import urllib.request
from pathlib import Path

import routing

HOMEDIR = Path.home()

# ---------- config (private, outside the repo) ----------

DEFAULTS = {
    "routing_enforce": True,       # never lists (routing.py) reject routed tasks, proposals and handoffs; false = off
    "usage_limit_pct": 50,         # self-started work stops at this share of the weekly plan
    "pace_enabled": True,          # spread what is left of the week evenly over the days to the reset
    "pace_floor_pct": 1.0,         # the daily budget never drops under this, so there is always a little work
    "swarm_usage_limit_pct": 80,   # no swarm (fan-out, best-of-N, squad) starts at or over this share
    "usage_max_age_s": 900,        # an older reading counts as unreadable
    "self_start": True,
    "wait_structured": True,       # waits are read as time/ben/handoff/file/unknown and woken only by their own news
    "self_start_every_h": 6,       # per role
    "self_start_gap_min": 10,      # between any two self-starts
    "fresh_session_roles": [],     # opt-in: these roles start every NEW independent task on a fresh session
    "session_max_tokens": 150000,  # a session whose context reached this starts the next NEW task afresh; 0 = never
    "wait_side_tokens": 60000,     # over this context a WAIT check runs in a short session of its own; 0 = never
    "archive_days": 14,            # a worker's own NEXT item this old leaves the backlog (restorable); 0 = never
    "next_max": 5,                 # NEXT: lines refill a role's own backlog up to this many items
    "daily_cap": 6,                # non-Ben tasks per role per day (backlog, trigger, self)
    "stall_grace_h": 3,
    "repos": [],                   # repos the manager may push to and whose PRs are watched; default: this repo
    "itch": None,                  # {"role": "community", "pages": [url, ...]}
    "private_paths": ["Outreach/", "docs/growth-briefs/", "docs/organic-traffic/", "docs/photo-licensing/",
                      "site/search-index.json", "site/llms-full.txt", ".env", "credentials", ".claude/settings.local.json"],
    "digest_hour": 8,
    "idle_alarm_h": 12,            # one push when nothing has run for this long (3 h when work was ready); 0 = off
    "ask_autoresolve_min": 20,     # a routine ask with a RECOMMEND is answered "go with it" after this many minutes
    "auto_perm": True,             # the office answers routine permission requests itself (Ben 2026-12-13)
    "worktree_dirs": ["/Volumes/Extreme SSD/_worktrees"],   # extra working dirs for every worker run (--add-dir)
    # Phone access through `tailscale serve` (tailnet only): {"host": "<machine>.<tailnet>.ts.net:8443",
    # "login": "<Ben's Tailscale-User-Login>"}. Both or nothing: without both, that host is refused.
    "tailnet": None,
    "health_breaker": True,        # shared outage breaker + worker quarantine (health.py); false = off
}


def load_config(home, repo):
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads((Path(home) / "autopilot.json").read_text()))
    except (OSError, ValueError):
        pass
    cfg["repos"] = [main_checkout(r) for r in (cfg.get("repos") or [str(repo)])]
    return cfg


def main_checkout(path):
    """The main checkout a worktree belongs to (the live daemon runs from the jobs-ro worktree)."""
    try:
        r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=path,
                           capture_output=True, text=True, timeout=20)
        if r.returncode == 0 and r.stdout.strip():
            return str(Path(r.stdout.strip()).parent.resolve())
    except (OSError, subprocess.SubprocessError):
        pass
    return str(Path(path).resolve())


# ---------- backlog file ----------
# ~/.purplelink/office/<role>/backlog.md: one task per "- " line, top first. A trailing HTML comment carries the id,
# source and dedup key; Ben can edit the file by hand and lines without the comment still work.

META = re.compile(r"\s*<!--\s*(.*?)\s*-->\s*$")
EXTRA_META = ("depth", "thread", "frm", "wait", "woke", "wn", "wpark", "wfp", "wseen", "root")   # wait: when a waiting item was last checked; wn/wpark/wfp/wseen: unchanged checks, parked text sig, file fingerprint, last wake event


def new_id():
    return secrets.token_hex(4)


def parse_backlog(text):
    items = []
    for line in text.splitlines():
        if not line.startswith("- "):
            continue
        body = line[2:]
        if body.startswith("[ ] ") or body.startswith("[x] "):
            body = body[4:]
        meta = {}
        m = META.search(body)
        if m:
            body = body[:m.start()]
            for kv in m.group(1).split():
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    meta[k] = v
        text_ = body.strip().replace("\\n", "\n")
        if text_:
            it = {"id": meta.get("id") or new_id(), "text": text_, "src": meta.get("src", "backlog"),
                  "key": meta.get("key"), "t": float(meta.get("t") or 0)}
            for k in EXTRA_META:      # partner threads: hop count and thread id
                if meta.get(k):
                    it[k] = int(meta[k]) if k == "depth" and meta[k].isdigit() else meta[k]
            items.append(it)
    return items


def render_backlog(name, items):
    lines = [f"# {name} backlog", "",
             "Ranked: the top line runs first when a desk is free. One task per line starting with \"- \".", ""]
    for it in items:
        meta = f"id={it['id']} src={it.get('src') or 'backlog'}"
        if it.get("key"):
            meta += f" key={it['key']}"
        if it.get("t"):
            meta += f" t={int(it['t'])}"
        for k in EXTRA_META:
            if it.get(k):
                meta += f" {k}={it[k]}"
        lines.append(f"- {it['text'].replace(chr(10), ' ').strip()} <!-- {meta} -->")
    return "\n".join(lines) + "\n"


# ---------- projects ----------
# ~/.purplelink/office/projects/<id>.md with frontmatter (name, members) and a shared log as the body. A file without
# frontmatter or members (a plain reference document in the same folder) is not a project and is skipped quietly.
# The project's backlog is <id>.backlog.md next to it; any member may take its top item.

PROJECT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")


def parse_project(path):
    path = Path(path)
    try:
        text = path.read_text()
    except OSError:
        return None
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    fm = {}
    for line in parts[1].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    members = [m.strip() for m in fm.get("members", "").split(",") if m.strip()]
    pid = fm.get("id") or path.stem
    if not members or not PROJECT_ID.match(pid):
        return None
    pr = {"id": pid, "name": fm.get("name") or pid, "members": members, "path": str(path)}
    if fm.get("owner"):
        pr["owner"] = fm["owner"].strip()          # optional: the member who owns the project's deliverables
    return pr


def load_projects(folder):
    out = {}
    folder = Path(folder)
    for p in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        if p.name.endswith(".backlog.md"):
            continue
        pr = parse_project(p)
        if pr:
            out[pr["id"]] = pr
    return out


def tail(path, n):
    """The last n characters of a text file, cut at a line start; empty when missing."""
    try:
        text = Path(path).read_text()
    except OSError:
        return ""
    if len(text) <= n:
        return text.strip()
    cut = text[-n:]
    return ("[...]\n" + cut[cut.find("\n") + 1:] if "\n" in cut else cut).strip()


# ---------- reply markers ----------

NEXT = re.compile(r"^NEXT\s*:\s*(\S.*)$", re.I)
PROPOSE = re.compile(r"^PROPOSE(?:\s*\[([a-z0-9_-]+)\])?\s*:\s*(.+)$", re.I)


def _clean(line):
    return line.strip().lstrip("*_>` ").rstrip("*_` ").strip()


# ASK <role>: question / HANDOFF <role>: brief. Upper-case keyword at the start of a line only, so prose such as
# "ask Ben whether..." never matches. The target is a role id or a worker's name.
LINK = re.compile(r"^(ASK|HANDOFF)\s+([A-Za-z][A-Za-z0-9_-]{0,40})\s*:\s*(\S.*)$")


def _named(value):
    """The branch or worktree a report names; None for "none" and the like (it has nothing to review)."""
    v = value.strip().strip("`").strip()
    return None if re.match(r"(?:none|n/a|no branch|-+|)(?:$|[\s.,;(])", v, re.I) else v


def markers(text):
    """BRANCH:, WORKTREE:, NEXT:, PROPOSE[...]:, ASK/HANDOFF <role>: and NOTHING TO DO lines from a worker's reply."""
    out = {"branch": None, "worktree": None, "proposals": [], "nothing": False, "links": [], "next": []}
    for raw in (text or "").splitlines():
        s = _clean(raw)
        up = s.upper()
        lk = LINK.match(s)
        if lk:
            out["links"].append({"kind": lk.group(1).lower(), "target": lk.group(2), "text": lk.group(3).strip()})
        elif up.startswith("BRANCH:"):
            out["branch"] = _named(re.sub(r"\s+\([^()]*\)$", "", s.split(":", 1)[1].strip()))   # "x (no commits yet)" is x
        elif up.startswith("WORKTREE:"):
            out["worktree"] = _named(s.split(":", 1)[1])
        elif up.startswith("NOTHING TO DO"):
            out["nothing"] = True
        elif NEXT.match(s):
            if len(out["next"]) < 3:
                out["next"].append(NEXT.match(s).group(1).strip().lstrip("* ").strip())
        else:
            m = PROPOSE.match(s)
            if m:
                out["proposals"].append({"role": m.group(1), "text": m.group(2).strip()})
    return out


def manager_verdict(text):
    """VERDICT: ship|reject <why>, TITLE: ..., BODY: (rest)."""
    verdict, why, title, body = None, "", "", []
    in_body = False
    for raw in (text or "").splitlines():
        s = _clean(raw)
        up = s.upper()
        if in_body:
            body.append(raw.rstrip())
        elif up.startswith("VERDICT:"):
            v = s.split(":", 1)[1].strip()
            verdict = v.split()[0].lower() if v else None
            why = v[len(verdict or ""):].strip(" -:")
        elif up.startswith("TITLE:"):
            title = s.split(":", 1)[1].strip()
        elif up.startswith("BODY:"):
            in_body = True
            rest = s.split(":", 1)[1].strip()
            if rest:
                body.append(rest)
    return {"verdict": verdict if verdict in ("ship", "reject") else None, "why": why, "title": title,
            "body": "\n".join(body).strip()}


# ---------- cron (5 fields, local time) ----------

def _field(spec, lo, hi):
    vals = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = int(part)
            b = hi if step > 1 else a
        vals.update(range(a, b + 1, step))
    return vals


def parse_cron(expr):
    f = expr.split()
    if len(f) != 5:
        raise ValueError(f"cron needs 5 fields: {expr!r}")
    dow = {d % 7 for d in _field(f[4], 0, 7)}
    return {"min": _field(f[0], 0, 59), "hour": _field(f[1], 0, 23), "dom": _field(f[2], 1, 31),
            "mon": _field(f[3], 1, 12), "dow": dow, "dom_any": f[2] == "*", "dow_any": f[4] == "*"}


def _day_ok(c, d):
    dom_ok, dow_ok = d.day in c["dom"], (d.isoweekday() % 7) in c["dow"]
    if c["dom_any"] or c["dow_any"]:
        return dom_ok and dow_ok
    return dom_ok or dow_ok   # cron: both restricted means either


def cron_prev(expr, before):
    """Latest fire time <= `before` (naive local datetime), or None within 400 days."""
    c = parse_cron(expr)
    t = before.replace(second=0, microsecond=0)
    floor = t - dt.timedelta(days=400)
    while t > floor:
        if t.month not in c["mon"] or not _day_ok(c, t):
            t = t.replace(hour=0, minute=0) - dt.timedelta(minutes=1)
        elif t.hour not in c["hour"]:
            t = t.replace(minute=0) - dt.timedelta(minutes=1)
        elif t.minute not in c["min"]:
            t -= dt.timedelta(minutes=1)
        else:
            return t
    return None


def _iso(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def newest_task_registry(root=None):
    """The app's scheduled-tasks.json (all account folders are kept in sync; take the newest live one)."""
    if os.environ.get("OFFICE_SCHED_FILE"):
        return Path(os.environ["OFFICE_SCHED_FILE"])
    root = Path(root or HOMEDIR / "Library" / "Application Support" / "Claude" / "claude-code-sessions")
    best = None
    for p in root.glob("*/*/scheduled-tasks.json"):
        if "." in p.parent.name:          # backups such as <id>.pre-link-..., <id>.symlink-...
            continue
        try:
            if not best or p.stat().st_mtime > best.stat().st_mtime:
                best = p
        except OSError:
            pass
    return best


def guard_save_failing(base=None):
    """True while the task guard reports that the Claude app cannot save its task list (ENOTDIR on a symlinked account
    folder). Then scheduled-tasks.json stops getting lastRunAt / lastScheduledFor, so every task looks like it never ran.
    The guard writes ALERT.md with this sentence and removes it on the first clean check after the folder is repaired."""
    base = Path(base or os.environ.get("OFFICE_TASK_GUARD") or HOMEDIR / ".purplelink" / "task-guard")
    try:
        return "failing to save its task list" in (base / "ALERT.md").read_text(errors="replace")
    except OSError:
        return False


def stalled_tasks(registry, owner_of, now_ts, grace_h, save_failing=False):
    """Enabled cron tasks owned by a role whose last fire before (now - grace) never ran.
    owner_of(display_name, task_id) -> role id or None. Returns [{key, role, id, name, cron, due, last}].
    save_failing: the app cannot save its registry right now (guard_save_failing()); its run times are stale, so
    nothing can be said about what ran and no stall is reported (2026-12-14: five hours of false alarms)."""
    if save_failing:
        return []
    try:
        tasks = json.loads(Path(registry).read_text()).get("scheduledTasks") or []
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    cut = dt.datetime.fromtimestamp(now_ts - grace_h * 3600)
    for t in tasks:
        if not t.get("enabled") or not t.get("cronExpression"):
            continue
        rid = owner_of(t.get("displayName") or "", t.get("id") or "")
        if not rid:
            continue
        try:
            due = cron_prev(t["cronExpression"], cut)
        except (ValueError, KeyError):
            continue
        if not due:
            continue
        due_ts = due.timestamp()
        if (t.get("createdAt") or 0) / 1000 > due_ts:
            continue
        last = max([x for x in (_iso(t.get("lastRunAt")), _iso(t.get("lastScheduledFor"))) if x] or [0])
        if last >= due_ts - 60:
            continue
        out.append({"key": f"stall:{t['id']}:{int(due_ts)}", "role": rid, "id": t["id"],
                    "name": t.get("displayName") or t["id"], "cron": t["cronExpression"], "due": due_ts,
                    "last": last or None})
    return out


# ---------- plan usage ----------

def usage_from_payload(d):
    """Weekly share of the plan used, 0-100: the larger of seven_day.utilization and any weekly limit's percent."""
    vals = []
    sd = d.get("seven_day") or {}
    if isinstance(sd.get("utilization"), (int, float)):
        vals.append(float(sd["utilization"]))
    for lim in d.get("limits") or []:
        if lim.get("group") == "weekly" and isinstance(lim.get("percent_precise", lim.get("percent")), (int, float)):
            vals.append(float(lim.get("percent_precise", lim.get("percent"))))
    if not vals:
        raise ValueError("no weekly usage in the reply")
    return {"pct": max(vals), "resets_at": sd.get("resets_at")}


def read_usage():
    """Read the weekly plan usage the way /usage does: the CLI's own OAuth token from the login keychain, sent only to
    api.anthropic.com. Never refreshes or writes the token, never logs it. Raises on anything unexpected."""
    override = os.environ.get("OFFICE_USAGE_FILE")   # tests and the demo daemon only
    if override:
        return usage_from_payload(json.loads(Path(override).read_text()))
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                       capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        raise RuntimeError("keychain item not readable")
    oauth = json.loads(r.stdout).get("claudeAiOauth") or {}
    tok = oauth.get("accessToken")
    if not tok:
        raise RuntimeError("no OAuth token (CLI not signed in to the plan)")
    if oauth.get("expiresAt") and oauth["expiresAt"] / 1000 < time.time() + 60:
        raise RuntimeError("OAuth token expired; it renews the next time Claude Code runs")
    req = urllib.request.Request("https://api.anthropic.com/api/oauth/usage", headers={
        "Authorization": "Bearer " + tok, "anthropic-beta": "oauth-2025-04-20", "User-Agent": "purplelink-office"})
    try:
        body = urllib.request.urlopen(req, timeout=20).read()
    except Exception as ex:   # HTTPError carries no token; say only the status
        raise RuntimeError(f"usage endpoint: {getattr(ex, 'code', type(ex).__name__)}") from None
    return usage_from_payload(json.loads(body))


# ---------- phone push (ntfy, the route output-watch already uses) ----------

def ntfy_target():
    paths = [Path(os.environ["OFFICE_NTFY_ENV"])] if os.environ.get("OFFICE_NTFY_ENV") else \
        [HOMEDIR / ".config/purplelink/ntfy.env", HOMEDIR / ".config/xarb/ntfy.env"]
    for p in paths:
        try:
            d = dict(l.split("=", 1) for l in p.read_text().splitlines() if "=" in l and not l.startswith("#"))
        except OSError:
            continue
        if d.get("NTFY_TOPIC", "").strip():
            return d.get("NTFY_SERVER", "https://ntfy.sh").strip().rstrip("/"), d["NTFY_TOPIC"].strip()
    return None


def push(title, body, priority="high", click=None):
    """True when the push was accepted. The topic is never logged or printed.
    click: a URL the notification opens when tapped (the office page over the tailnet)."""
    tgt = ntfy_target()
    if not tgt:
        return False
    server, topic = tgt
    req = urllib.request.Request(f"{server}/{topic}", data=body.encode()[:3000], method="POST",
                                 headers={"Title": title.encode("ascii", "replace").decode()[:200],
                                          "Priority": priority, "Tags": "dog",
                                          **({"Click": click, "Actions": f"view, Open, {click}, clear=true"}
                                             if click else {})})
    try:
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception:
        return False


# ---------- triggers ----------

FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
GREEN = {"SUCCESS", "NEUTRAL", "SKIPPED"}


def check_states(rollup):
    """gh statusCheckRollup -> list of (name, state) with state in pending/green/failed."""
    out = []
    for c in rollup or []:
        name = c.get("name") or c.get("context") or "?"
        concl = (c.get("conclusion") or "").upper()
        st = (c.get("state") or "").upper()
        status = (c.get("status") or "").upper()
        if concl in FAILED or st in FAILED:
            out.append((name, "failed"))
        elif concl in GREEN or st == "SUCCESS":
            out.append((name, "green"))
        elif status == "COMPLETED" and not concl:
            out.append((name, "green"))
        else:
            out.append((name, "pending"))
    return out


def failing_prs(prs, owner_of_branch):
    """Open PRs with a failed check, mapped to a role by branch. -> [{key, role|None, number, url, branch, title, failed}]"""
    out = []
    for p in prs or []:
        failed = [n for n, s in check_states(p.get("statusCheckRollup")) if s == "failed"]
        if not failed:
            continue
        out.append({"key": f"ci:{p.get('url')}:{p.get('headRefOid')}", "role": owner_of_branch(p.get("headRefName") or ""),
                    "number": p.get("number"), "url": p.get("url"), "branch": p.get("headRefName"),
                    "title": p.get("title"), "failed": failed[:5]})
    return out


ITCH_POST = re.compile(r'id="post-(\d+)"|data-post_id="(\d+)"|data-post=\'\{"id":(\d+)')


def itch_post_ids(html):
    return sorted({int(next(g for g in m.groups() if g)) for m in ITCH_POST.finditer(html or "")})


def fetch_page(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "purplelink-office-bot/1.0 (+https://purplelink.llc)"})
    return urllib.request.urlopen(req, timeout=timeout).read(2_000_000).decode("utf-8", "replace")


# ---------- manager: deterministic checks before a push ----------

ATTRIB = re.compile(r"co-authored-by:.*(claude|anthropic)|generated with \[?claude|noreply@anthropic\.com|claude-session:",
                    re.I)
DEPLOY_NOW = re.compile(r"\[deploy now\]", re.I)


def run(cmd, cwd, timeout=120, env=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def static_problems(worktree, branch, rid, cfg, worktrees_root, git="git"):
    """The checks that need no network and no model: worktree place, branch name, HEAD, repo list. The manager runs
    these before it spends a review, so a branch that can never be pushed is blocked at once. Returns (problems, info)."""
    probs, info = [], {}
    wt = Path(worktree or "")
    try:
        wt = wt.resolve()
    except OSError:
        pass
    if not worktree or not wt.is_dir():
        return [f"worktree {worktree!r} not found"], info
    if not str(wt).startswith(str(Path(worktrees_root).resolve()) + os.sep):
        probs.append(f"worktree is outside {worktrees_root}")
    if not branch or not branch.startswith(f"office/{rid}/") or ".." in branch or branch.endswith("/"):
        probs.append(f"branch must be office/{rid}/<name>, got {branch!r}")
    code, head, _ = run([git, "rev-parse", "--abbrev-ref", "HEAD"], wt)
    if code or head != branch:
        probs.append(f"worktree is on {head!r}, not {branch!r}")
    code, common, _ = run([git, "rev-parse", "--path-format=absolute", "--git-common-dir"], wt)
    repo = str(Path(common).parent.resolve()) if not code else ""
    info["repo"] = repo
    if repo not in cfg["repos"]:
        probs.append(f"repo {repo or '?'} is not in the manager's repo list")
    code, sha, _ = run([git, "rev-parse", "HEAD"], wt)
    info["head"] = sha if not code else ""
    return probs, info


def unfinished_work(worktree, git="git"):
    """What a worker left out of its branch: {"commits": ahead of origin/main or None, "files": tracked files with
    uncommitted edits, plus new files when there is no commit at all}. No network; a git call that fails says nothing."""
    code, n, _ = run([git, "rev-list", "--count", "origin/main..HEAD"], worktree, 10)
    commits = int(n) if not code and n.isdigit() else None
    code, out, _ = run([git, "status", "--porcelain", f"--untracked-files={'no' if commits else 'normal'}"], worktree, 10)
    return {"commits": commits, "files": [] if code else [x[2:].strip() for x in out.splitlines() if x.strip()]}


def prepush_problems(worktree, branch, rid, cfg, worktrees_root, git="git"):
    """Everything that must hold before the daemon pushes a worker's branch. Returns (problems, info)."""
    probs, info = static_problems(worktree, branch, rid, cfg, worktrees_root, git)
    if probs:
        return probs, info
    wt, repo = Path(worktree).resolve(), info["repo"]
    run([git, "fetch", "-q", "origin", "main"], wt, timeout=180)
    code, me, _ = run([git, "config", "user.email"], repo)
    code, log, err = run([git, "log", "origin/main..HEAD", "--format=%H%x1f%ae%x1f%ce%x1f%B%x1e"], wt)
    commits = [c.strip("\n").split("\x1f") for c in log.split("\x1e") if c.strip()]
    info["commits"] = len(commits)
    if code:
        probs.append(f"git log failed: {err[:200]}")
    elif not commits:
        probs.append("no commits ahead of origin/main")
    for sha, ae, ce, body in commits:
        if me and (ae != me or ce != me):
            probs.append(f"commit {sha[:9]} is not authored and committed as the repo's git user")
        if ATTRIB.search(body):
            probs.append(f"commit {sha[:9]} credits Claude")
        if DEPLOY_NOW.search(body):
            probs.append(f"commit {sha[:9]} carries the deploy-now marker")
    code, files, _ = run([git, "diff", "--name-only", "origin/main...HEAD"], wt)
    info["files"] = files.splitlines()
    for f in info["files"]:
        for p in cfg["private_paths"]:
            if f == p or f.startswith(p) or (not p.endswith("/") and Path(f).name == p):
                probs.append(f"{f} is private and must not go to the public repo")
    return probs, info


# ---------- idea routing ----------

ROUTE_MAX, TASK_MAX, WHY_MAX = 3, 1500, 200


STATUSES = ("ok", "no_eligible_worker", "needs_input", "ben_only")


def parse_routing(text, roles, registry=None):
    """The router's reply, validated. roles: {id: name}. Returns {"routes": [{role, task, why}], "none": str|None,
    "dropped": [why], "hire", "status", "question", "ben_steps", "rejected"}. Unknown roles, repeats, empty tasks and
    anything past ROUTE_MAX are dropped (and said so); tasks and reasons are cut to TASK_MAX / WHY_MAX. With a
    registry (routing.build_registry), an assignment whose task needs something on that worker's never list is also
    dropped, with its reason in "rejected". status is ok | no_eligible_worker | needs_input | ben_only; an empty answer
    with one of the last three is a valid reply, not an error. Raises ValueError when no JSON object can be read."""
    s = text or ""
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("the router gave no JSON")
    try:
        data = json.loads(s[start:end + 1])
    except ValueError as ex:
        raise ValueError(f"the router gave bad JSON: {ex}") from None
    if not isinstance(data, dict):
        raise ValueError("the router gave no JSON object")
    by_name = {str(n).lower(): rid for rid, n in roles.items()}
    routes, dropped, seen = [], [], set()
    for a in data.get("assignments") or []:
        if not isinstance(a, dict):
            dropped.append("an assignment that was not an object")
            continue
        key = str(a.get("role") or "").strip()
        rid = key if key in roles else by_name.get(key.lower())
        task = " ".join(str(a.get("task") or "").split())
        why = " ".join(str(a.get("why") or "").split())
        if not rid:
            dropped.append(f"unknown worker {clip(key, 40)!r}")
        elif rid in seen:
            dropped.append(f"{rid} twice")
        elif not task:
            dropped.append(f"{rid}: no task")
        elif len(routes) >= ROUTE_MAX:
            dropped.append(f"{rid}: more than {ROUTE_MAX} workers")
        else:
            seen.add(rid)
            routes.append({"role": rid, "task": task[:TASK_MAX], "why": why[:WHY_MAX]})
    rejected = []
    if registry is not None and routes:
        routes, rej = routing.validate_routes(registry, routes)
        rejected = [{"role": r, "why": w} for r, w in rej]
        dropped += [f"{r}: {w}" for r, w in rej]
    none = data.get("none")
    none = " ".join(str(none).split())[:300] if none and not routes else None
    hire = data.get("hire") if isinstance(data.get("hire"), dict) else None
    status = str(data.get("status") or "ok").strip().lower()
    status = status if status in STATUSES else "ok"
    question = " ".join(str(data.get("question") or "").split())[:300] or None
    steps = data.get("ben_steps")
    steps = [" ".join(str(x).split())[:300] for x in steps if str(x).strip()][:6] if isinstance(steps, list) else []
    if routes and status != "ok":
        status = "ok"                              # it did assign someone: that is the answer
    if not routes and rejected and status == "ok":
        status = "ben_only" if steps else "no_eligible_worker"
    return {"routes": routes, "none": none, "dropped": dropped, "hire": hire, "status": status,
            "question": question, "ben_steps": steps, "rejected": rejected}


def text_problems(*texts):
    probs = []
    for t in texts:
        if ATTRIB.search(t or ""):
            probs.append("PR text credits Claude")
        if DEPLOY_NOW.search(t or ""):
            probs.append("PR text carries the deploy-now marker")
    return probs


# ---------- digest ----------

def fmt_t(ts):
    return time.strftime("%a %H:%M", time.localtime(ts)) if ts else "?"


def render_digest(date, since, done, proposals, asks, usage, gate, queue_waiting, unowned, prs_open):
    L = [f"# Office digest, {date}", "", f"Since {fmt_t(since)}.", ""]
    if usage.get("ok"):
        L.append(f"Plan usage this week: {usage['pct']:.0f}% (self-started work stops at {usage['limit']}%)"
                 + (f", resets {usage['resets_at'][:16].replace('T', ' ')} UTC" if usage.get("resets_at") else "") + ".")
    else:
        L.append(f"Plan usage: not readable ({usage.get('error') or 'no reading'}), so self-started work is stopped.")
    L.append(f"Self-started work: {'running' if gate['open'] else 'stopped: ' + gate['why']}.")
    L += ["", f"## Ran overnight ({len(done)})"]
    for d in done:
        tail = f" PR {d['pr']['url']} ({d['pr'].get('state', '')})" if d.get("pr") else ""
        tail += f" Branch {d['branch']}." if d.get("branch") and not d.get("pr") else ""
        L.append(f"- {fmt_t(d['t'])} {d['role']} [{d['origin']}]: {clip(d['task'], 120)} -> {clip(d['text'], 220)}{tail}")
    if not done:
        L.append("- Nothing.")
    L += ["", "## Waiting on Ben"]
    for name, q in asks:
        L.append(f"- Question from {name}: {clip(q, 240)}")
    for p in proposals:
        L.append(f"- Proposal from {p['from_role']} (for {p['role']}): {p.get('title') or ''}. {clip(p['text'], 240)}")
    if queue_waiting:
        L.append(f"- {queue_waiting} approval-queue item(s) pending.")
    new_done = [d for d in done if d.get("status") == "new"]
    if new_done:
        L.append(f"- {len(new_done)} finished task(s) to review in the Done tray.")
    if not (asks or proposals or queue_waiting or new_done):
        L.append("- Nothing.")
    if prs_open:
        L += ["", "## Office PRs in flight"] + [f"- {j['branch']}: {j['state']} {j.get('pr_url') or ''}".rstrip()
                                                for j in prs_open]
    if unowned:
        L += ["", "## Events no worker owns"] + [f"- {clip(u, 200)}" for u in unowned[-10:]]
    return "\n".join(L) + "\n"


def clip(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------- permissions: denied tools become requests Ben grants on the page ----------

# Never grantable, whatever the pattern: approving queue items, pushing, posting, mail, uploads, launchd, the kill
# switch, and the destructive or privileged commands already in office.DENY.
NEVER = re.compile(r"approval_queue|push|social\.py|mail|smtp|upload|launchctl\s*(:|\)|$|\*)|launchctl\s+(load|unload|bootstrap|bootout|kickstart|enable|disable|"
                   r"remove|submit|kill|setenv|start|stop)|PAUSE|rm\s+-rf|sudo|"
                   r"netlify|osascript|security\s+(find|add|delete)|curl|wget|\bssh\b|\bscp\b|"
                   r"gh\s+(api|release|repo|secret|workflow|gist|auth|issue\s+(create|comment|close|edit)|"
                   r"pr\s*(:|\)|$|\s+(create|merge|close|comment|edit|ready|review|reopen)))", re.I)
WIDE_CMDS = {"git", "gh", "python", "python3", "bash", "sh", "zsh", "node", "npm", "npx", "uv", "pip", "pip3", "env",
             "xargs", "find", "open", "ssh", "scp", "rsync", "make", "swift", "xcodebuild", "perl", "ruby", "hdiutil"}
GIT_SUBSUB = {"worktree", "stash", "remote", "submodule"}   # git commands whose next word changes what they do
RAW_TOKEN = re.compile(r"""(?:[^\s"']+|"[^"]*"|'[^']*')+""")
PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\([^()\n]{1,240}\))?$")


def pattern_for_denial(d):
    """A permission_denials entry from a run's result -> the narrowest useful allow pattern."""
    tool = d.get("tool_name") or ""
    inp = d.get("tool_input") or {}
    if tool == "Bash":
        words = str(inp.get("command") or "").strip().split()
        if not words:
            return None
        n = 1
        while n < (3 if words[0] == "gh" else 2) and len(words) > n \
                and not words[n].startswith(("-", "/", ".", "~", "$", "'", '"', "|", ";", "&")) \
                and words[0] in WIDE_CMDS:
            n += 1
        return f"Bash({' '.join(words[:n])}:*)"
    return tool or None


def grant_check(pattern):
    """-> (ok, wide, why). wide means Ben must confirm a second time."""
    p = (pattern or "").strip()
    if not PATTERN.match(p):
        return False, False, "not a tool pattern (for example Read, WebFetch or Bash(npm test:*))"
    if NEVER.search(p):
        return False, False, "never grantable: approving, pushing, posting, mail, uploads, launchd and PAUSE stay closed"
    m = re.match(r"^Bash\((.*)\)$", p)
    if p == "Bash" or (m and m.group(1).strip() in ("*", ":*", "")):
        return True, True, "any shell command"
    if m:
        cmd = m.group(1)
        base = cmd[:-2] if cmd.endswith(":*") else cmd
        if "*" in base:
            return True, True, "a wildcard inside the command"
        if cmd.endswith(":*") and len(base.split()) == 1:
            return True, True, f"every {base} command"
    elif "*" in p:
        return True, True, "a wildcard"
    return True, False, ""


def _bash_prefix(p):
    m = re.match(r"^Bash\((.*?)(?::\*)?\)$", (p or "").strip())
    return m.group(1).strip() if m else None


ENV_PREFIX = re.compile(r"""^(?:(?:/usr/bin/)?env\s+)?(?:[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|[^\s"'])*\s+)*""")


def _under(prefix, deny_prefix):
    """True when `prefix` is the denied command, matches its glob, or goes on from it at a word boundary ("git -C" covers
    'git -C /x worktree add', "open" covers 'open -g -n App.app' but not 'openssl')."""
    if not prefix or not deny_prefix:
        return False
    if "*" in deny_prefix:                             # a glob entry, matched on the whole command as the CLI does
        rx = ".*".join(re.escape(x) for x in deny_prefix.split("*"))
        return any(re.fullmatch(rx, x, re.S) for x in (prefix, ENV_PREFIX.sub("", prefix, count=1)))
    return prefix == deny_prefix or prefix.startswith(deny_prefix + " ")


def deny_for_pattern(pattern, deny):
    """The DENY entry that makes a grant of `pattern` pointless, or None. --disallowedTools wins over any grant, so a
    pattern that is a denied command (or a narrower form of one) can never take effect. A wider grant such as
    Bash(git:*) is not covered: it still works for every command the deny list does not name."""
    p = _bash_prefix(pattern)
    return next((d for d in deny if _under(p, _bash_prefix(d))), None)


def deny_for_command(command, deny):
    """The DENY entry a Bash command line runs into (any part of an && / ; / | chain), or None."""
    for part in re.split(r"&&|\|\||;|\||\n", command or ""):
        part = part.strip()
        hit = next((d for d in deny if _under(part, _bash_prefix(d))), None)
        if hit:
            return hit
    return None


# ---------- autonomy (Ben 2026-12-13: "they ask for approval for way too much") ----------

# Every worker gets these on top of its role's tools: local, read-only or repo test commands that kept raising hands.
ROUTINE_TOOLS = ["Bash(ps:*)", "Bash(set:*)", "Bash(for:*)", "Bash(mkdir:*)", "EnterWorktree",
                 *(f"Bash(git {s}:*)" for s in ("ls-tree", "cat-file", "rev-list", "describe", "shortlog",
                                                 "for-each-ref", "name-rev", "count-objects", "check-ignore")),
                 *(f"Bash({pre}{s}:*)" for pre in ("", "./", "bash ", "sh ")
                   for s in ("scripts/test.sh", "scripts/test-isolated.sh", "scripts/check-life-diff.sh"))]
GIT_READ = {"ls-tree", "cat-file", "rev-list", "describe", "shortlog", "for-each-ref", "name-rev",
            "count-objects", "check-ignore", "status", "log", "show", "diff", "blame", "grep", "ls-files", "rev-parse",
            "merge-base"}
# These read or write depending on their arguments (`git config alias.x '!cmd'` even runs a shell command later), so a
# standing grant for the subcommand is never the office's to give: a reading call is allowed for the run, the rest ask.
GIT_MIXED = {
    "config": lambda a: bool(a) and (a[0] in ("get", "list", "--list", "-l") or a[0].startswith("--get")),
    "branch": lambda a: all(x in ("-a", "-r", "-v", "-vv", "--all", "--remotes", "--list", "--show-current") for x in a),
    "remote": lambda a: not a or a[0] in ("-v", "--verbose", "show", "get-url"),
    "reflog": lambda a: not a or a[0] == "show" or (a[0].startswith("-") and "expire" not in a),
}
# Words that make a request outward, destructive or about money or accounts: never decided by the office.
OUTWARD = re.compile(r"\b(post|publish|send|upload|tweet|deploy|release|submit|webhook|stripe|checkout|pay|payment|"
                     r"purchase|order|sign-?up|login|log-?in|oauth|token|secret|password|keychain|delete|drop|kill|"
                     r"reset|clean|prune|remove|force|uninstall|install|detach|eject|erase|chmod|chown|defaults|crontab|ngrok|tailscale|"
                     r"open|say|mail|sms|notify|ntfy|rm|rmdir|dd|truncate|shred|mkfs|diskutil|tmutil|pkill|killall|"
                     r"scp|rsync|ssh|nc|ftp)\b|https?:|@|\|\s*(sh|bash|zsh|python3?)\b", re.I)
DEV_BINARY = re.compile(r"^(/Applications/Godot[^/]*\.app/|.*/TinyTeX/bin/|/usr/bin/xcodebuild$|/usr/bin/xcrun$|"
                        r"xcodebuild$|xcrun$|swift$|pytest$|godot\w*$|latexmk$|pdflatex$|xelatex$|lualatex$|kpsewhich$|"
                        r"tlmgr$)")
ENV = re.compile(r"^[A-Z_][A-Z0-9_]*=[^'\"\s]*$")


def _inside(path, roots):
    try:
        p = Path(os.path.expanduser(path)).resolve()
    except (OSError, RuntimeError):
        return False
    return any(str(p) == str(r) or str(p).startswith(str(r).rstrip("/") + "/") for r in roots)


def auto_perm(pattern, command, roots, kit=(), repos=()):
    """The office's own answer to a denied tool -> (decision, why, grant). decision: "always" (added to the role),
    "once" (this run only), "deny" (never grantable) or "ask" (left for Ben's click on the page). grant is the pattern
    to allow: for an env-prefixed command it names the command too, never the variable alone. roots: the folders a
    command may touch by absolute path (the _worktrees root, the role's cwd, the scratch folder). repos: checkouts a
    `git -C <repo>` may name. A wide request (Bash(git:*), Bash(hdiutil:*)) is decided on the narrowest grant that
    covers the command the worker actually ran; the wide pattern itself is never granted here."""
    p = (pattern or "").strip()
    ok, _, why = grant_check(p)
    if not ok:
        return "deny", why, p
    cmd = str(command or "")
    if OUTWARD.search(p) or OUTWARD.search(cmd):
        return "ask", "outward, destructive, money or account words: Ben decides", p
    if p in ROUTINE_TOOLS or p in kit:
        return "always", "in the office kit", p
    m = re.match(r"^Bash\((.*)\)$", p)
    if p == "Bash" or (m and m.group(1).strip() in ("*", ":*", "")) or (not m and "*" in p):
        return "ask", "any command or a wildcard: Ben decides", p
    if not m:
        return "once", "a non-shell tool outside the kit", p
    inner = m.group(1)[:-2] if m.group(1).endswith(":*") else m.group(1)
    if "*" in inner:
        return "ask", "a wildcard inside the command: Ben decides", p
    try:
        toks = shlex.split(cmd) if cmd else inner.split()
    except ValueError:
        return "ask", "a command the office cannot read", p
    env = 0
    while env < len(toks) and re.match(r"^[A-Z_][A-Z0-9_]*=", toks[env]):
        env += 1
    raw_env = cmd.split()[:env] if cmd else inner.split()[:env]
    if any(not ENV.match(w) for w in raw_env):
        return "ask", "an environment value with spaces or quotes", p
    rest = toks[env:]
    if not rest:
        return "ask", "an environment prefix with no command", p
    first = rest[0]
    ro_mount = first == "hdiutil" and len(rest) > 1 and rest[1] == "attach" and "-readonly" in rest
    for i, t in enumerate(rest):
        if not t.startswith(("/", "~")) or DEV_BINARY.match(t) or _inside(t, roots):
            continue
        if first == "git" and i > 0 and rest[i - 1] == "-C":
            continue                                   # checked against the known checkouts below
        if ro_mount and t.endswith(".dmg") and not (i > 0 and rest[i - 1] == "-mountpoint"):
            continue                                   # a read-only mount only reads the image
        return "ask", f"touches {clip(t, 60)}, outside the worktrees and the role's folder", p
    raw = RAW_TOKEN.findall(cmd) if cmd else inner.split()
    if len(raw) != len(toks):
        return "ask", "a command the office cannot read", p
    raw_rest = raw[env:]
    # how many command words the grant keeps: `git -C <repo>` is kept verbatim (only a known checkout or a folder
    # inside the roots), then the subcommand, then a second word for worktree/stash/remote/submodule and hdiutil
    k, args = 1, rest
    if first == "git":
        while k + 1 < len(rest) and rest[k] == "-C":
            if not (_inside(rest[k + 1], roots) or _inside(rest[k + 1], [Path(r) for r in repos])):
                return "ask", f"git in {clip(rest[k + 1], 60)}, not a known checkout: Ben decides", p
            k += 2
        args = [first] + rest[k:]
    if first == "env":
        return "ask", "env runs whatever it is given: Ben decides", p
    if first in WIDE_CMDS and (len(args) < 2 or args[1].startswith("-")) and first not in ("bash", "sh"):
        return "ask", f"every {first} command: Ben decides", p
    if first in ("bash", "sh") and len(rest) > 1:
        k = 2
    elif first in WIDE_CMDS and len(args) > 1:
        k += 1
        if (first == "hdiutil" or (first == "git" and args[1] in GIT_SUBSUB)) and len(args) > 2 \
                and not args[2].startswith("-"):
            k += 1
    elif first not in WIDE_CMDS:
        k = 1
    sub = args[1] if len(args) > 1 else ""
    grant = f"Bash({' '.join(raw_env + raw_rest[:k])}:*)"
    if not grant_check(grant)[0]:
        return "deny", grant_check(grant)[2], grant
    if first == "git" and sub in GIT_READ:
        return "always", f"read-only git ({sub})", grant
    if first == "git" and sub in GIT_MIXED:
        if GIT_MIXED[sub](args[2:]):
            return "once", f"git {sub}, reading only", grant
        return "ask", f"git {sub} can change the repository or its settings: Ben decides", p
    if first == "git" and sub == "worktree" and len(args) > 2 and args[2] in ("add", "list"):
        return "always", f"git worktree {args[2]} (new worktrees go under _worktrees)", grant
    if ro_mount:
        return "once", "a read-only disk image mount", grant
    script = rest[1] if first in ("bash", "sh") and len(rest) > 1 else first
    if first in ("bash", "sh") and not script.startswith(("scripts/", "./")):
        return "ask", f"{first} runs whatever it is given: Ben decides", p
    if (script.startswith(("scripts/", "./scripts/", "./")) and ".." not in script) or \
            (script.startswith("/") and _inside(script, roots) and "/scripts/" in script):
        return "always", f"a repo script ({clip(script, 60)}) run in a worktree or the role's folder", grant
    if DEV_BINARY.match(first):
        return "always", f"a known dev tool ({clip(first.rsplit('/', 1)[-1], 40)})", grant
    if first in ("ps", "mkdir", "set", "for", "ls", "cat", "pgrep", "lsof", "top", "uptime", "df", "sw_vers",
                 "uname", "whoami", "id", "printenv", "true", "false", "sleep", "seq", "printf", "tee", "xxd",
                 "hexdump", "od", "plutil", "mdls", "sips", "ffprobe", "identify", "pdfinfo", "pdftotext"):
        return "always", f"a local read-only or harmless command ({first})", grant
    return "once", "local and narrow, but not a known routine command", grant


def narrow_pattern(pattern, command):
    """The narrowest Bash grant that still covers the command a worker ran, for Ben's one-tap "Always allow":
    Bash(git:*) + `git -C "<repo>" worktree add ...` -> Bash(git -C "<repo>" worktree add:*). None when the command
    is unknown, the result is no narrower, or it is still wide or never grantable."""
    m = re.match(r"^Bash\((.*?)(?::\*)?\)$", (pattern or "").strip())
    cmd = str(command or "").strip()
    if not m or not cmd:
        return None
    try:
        toks = shlex.split(cmd)
    except ValueError:
        return None
    raw = RAW_TOKEN.findall(cmd)
    if len(raw) != len(toks):
        return None
    env = 0
    while env < len(toks) and re.match(r"^[A-Z_][A-Z0-9_]*=", toks[env]):
        env += 1
    rest, raw_rest = toks[env:], raw[env:]
    if not rest:
        return None
    first, k = rest[0], 1
    args = rest
    if first == "git":
        while k + 1 < len(rest) and rest[k] == "-C":
            k += 2
        args = [first] + rest[k:]
    if first in ("bash", "sh") and len(rest) > 1:
        k = 2
    elif first in WIDE_CMDS and len(args) > 1 and not args[1].startswith("-"):
        k += 1
        if (first == "hdiutil" or (first == "git" and args[1] in GIT_SUBSUB)) and len(args) > 2 \
                and not args[2].startswith("-"):
            k += 1
    elif first in WIDE_CMDS:
        return None
    grant = f"Bash({' '.join(raw[:env] + raw_rest[:k])}:*)"
    if not grant.startswith(f"Bash({m.group(1)}") or grant == pattern.strip():
        return None
    ok, wide, _ = grant_check(grant)
    return grant if ok and not wide else None


ASK_SCREEN = re.compile(r"\b(money|payment|pay|paid|post|posting|publish|e-?mail|send|list|listing|account|password|"
                        r"sign[- ]?in|sign[- ]?up|log[- ]?in|delete|price|pricing|legal|trademark|spend|buy|purchase|"
                        r"refund|submit|invoice|contract|token|secret|api key|credential|rotate|netlify|browser|"
                        r"osascript|permission|approve|allow|grant|install|yourself|can you|could you|would you|"
                        r"may i|please run|by hand|physical|printer|print it|journal|direction|strategy|\$\d)", re.I)


# ---------- out of plan usage (2026-12-13: Ben switches the worker CLI to another plan account when one runs out) ----
# The CLI's own wording for a spent plan, and the API's 429 shapes. Read only from the head of a failed or one-turn
# result, so a worker's normal reply that talks about rate limits never trips it.
USAGE_LIMIT = re.compile(r"usage limit|limit reached|hit your (?:\w+ )?limit|out of (?:extra )?usage|rate_limit_error|"
                         r"too many requests|\b429\b|weekly limit|limit (?:will )?resets?", re.I)


def usage_limited(text, is_error=False, turns=None):
    head = str(text or "")[:300]
    return bool(USAGE_LIMIT.search(head)) and (bool(is_error) or (turns or 0) <= 1)


# The CLI's own wording when its sign-in is gone. Anchored to the start of a failed result, so a worker's report about
# someone else's sign-in never trips it.
AUTH_FAILED = re.compile(r"\W*(?:failed to authenticate|not logged in|oauth (?:session|token)\b.{0,30}\bexpired|"
                         r"invalid api key|api error: 401\b)", re.I)


def auth_failed(text, is_error=False):
    return bool(is_error) and bool(AUTH_FAILED.match(str(text or "")[:200]))


def usage_reset(text):
    """-> (epoch or None, text or None) from "...limit reached|1765000000" or "... resets 3pm (America/New_York)"."""
    s = str(text or "")
    m = re.search(r"\|(\d{10})\b", s)
    if m:
        return int(m.group(1)), None
    m = re.search(r"resets?\s+(?:at\s+)?([^.\n]{1,60})", s, re.I)
    txt = m.group(1).strip() if m else None
    return clock_epoch(txt), txt


def clock_epoch(txt, now_=None):
    """"11pm (America/New_York)", "9:30am" -> the next time the clock shows it (the session limit's reset), as epoch
    seconds; None when the text is not a bare time of day."""
    m = re.match(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)\b\s*(?:\(([\w/+-]+)\))?", str(txt or ""), re.I)
    if not m:
        return None
    h, mi = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0), int(m.group(2) or 0)
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(m.group(4)) if m.group(4) else None
    except Exception:
        tz = None
    cur = dt.datetime.fromtimestamp(now_ if now_ is not None else time.time(), tz)
    at = cur.replace(hour=h, minute=mi, second=0, microsecond=0)
    if at <= cur:
        at += dt.timedelta(days=1)
    return at.timestamp()


def proposal_screen(title, text, from_role, role):
    """Ben 2026-12-13 ("I get asked to approve hundreds of items every hour"): a worker's proposed task goes into its
    own backlog without him when it stays inside that worker's role and touches nothing outward, no money,
    accounts, deletion, pricing, legal or trademark. -> (ok, why)."""
    if role != from_role:
        return False, "proposed for another worker"
    blob = f"{title or ''} {text or ''}"
    m = ASK_SCREEN.search(blob) or OUTWARD.search(blob)
    if m:
        return False, f"mentions {m.group(0).strip()!r}"
    return True, "inside the worker's own role, nothing outward"


def ask_kind(text):
    """ASK-KIND: routine|ben from a reply's ask block; None when absent."""
    for raw in (text or "").splitlines()[::-1]:
        s = _clean(raw)
        if s.upper().startswith("ASK-KIND:"):
            v = s.split(":", 1)[1].strip().lower().strip("*_ ")
            return "routine" if v.startswith("routine") else "ben" if v.startswith("ben") else None
    return None


# Outward verbs ASK_SCREEN does not list: a timeout answer must never carry one of these out (notification broker).
AUTO_OUTWARD = re.compile(r"\b(upload|deploy|tweet|release|webhook|stripe|checkout|force[- ]push|git push|merge|ship|announce)\b", re.I)


def can_autoresolve(kind, question, rec):
    """A routine ask with a recommendation and none of the screen words (money, posting, accounts, deleting...)."""
    if kind != "routine" or not rec:
        return False, "not marked routine" if kind != "routine" else "no recommendation"
    hit = ASK_SCREEN.search(f"{question or ''} {rec}") or AUTO_OUTWARD.search(f"{question or ''} {rec}")
    if hit:
        return False, f"mentions {hit.group(0).lower()!r}"
    return True, ""


def set_tools_line(path, tools):
    """Rewrite the frontmatter tools: line of a role file in place (atomic)."""
    text = Path(path).read_text()
    head, sep, rest = text.partition("---")
    fm, sep2, body = rest.partition("---")
    lines = fm.split("\n")
    new = "tools: " + ", ".join(tools)
    for i, l in enumerate(lines):
        if l.startswith("tools:"):
            lines[i] = new
            break
    else:
        lines.insert(len(lines) - 1 if lines and lines[-1] == "" else len(lines), new)
    tmp = Path(path).with_name(f".{Path(path).name}.tmp")
    tmp.write_text(head + sep + "\n".join(lines) + sep2 + body)
    tmp.replace(path)


# ---------- commands a worker asks Ben to run (2026-12-14) ----------
# Ben thought he had run two cp commands and had not. The page shows each command with a Copy button, and a
# "Done, check it" button starts a read-only check. The office never runs these commands itself.
_CMD_START = re.compile(r"^\s*(?:\$\s*)?(?:sudo\s+)?(?:cp|mv|ln|chmod|chown|mkdir|brew|launchctl|defaults|xattr|codesign|"
                        r"open|git|npm|pip3?|python3?|bash|sh|zsh|cat|tee|rsync|touch|install|plutil|security)\s+\S")


def ben_commands(text, limit=8, fenced_only=False):
    """Shell commands in a worker's reply for Ben to run: each fenced block is one command (its lines joined), and a
    bare line that starts with a shell command outside a fence is one more. CHECK: lines are not commands."""
    out, fence, block = [], None, []
    for line in str(text or "").splitlines():
        s = line.strip()
        if s.startswith("```"):
            if fence is None:
                fence, block = s[3:].strip().lower(), []
            else:
                cmd = "\n".join(x for x in block if x.strip() and not x.strip().startswith("#")).strip()
                if cmd and fence in ("", "bash", "sh", "zsh", "shell", "console", "command"):
                    out.append(cmd.removeprefix("$ ")[:600])
                fence = None
            continue
        if fence is not None:
            block.append(line.rstrip())
        elif not fenced_only and _CMD_START.match(s) and not s.upper().startswith("CHECK:"):
            out.append(s.strip("`").removeprefix("$ ")[:600])
    seen = []
    for c in out:
        if c not in seen:
            seen.append(c)
    return seen[:limit]


def check_line(text):
    """The read-only command a worker gives to confirm Ben ran its commands: the last 'CHECK: <command>' line."""
    for raw in str(text or "").splitlines()[::-1]:
        s = _clean(raw)
        if s.upper().startswith("CHECK:"):
            return s.split(":", 1)[1].strip().strip("`")[:400] or None
    return None
