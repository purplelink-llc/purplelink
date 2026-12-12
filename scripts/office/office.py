#!/usr/bin/env python3
"""The Office: standing worker agents on Ben's Claude plan, shown live on a local page.

  office.py serve [--port 8765]   run the daemon (the MCP server starts it when it is not running)
  office.py status                one line

Each role in roles/*.md is a worker. A worker is a headless `claude -p` process (stream-json in and out) that exists
only while it has work; between tasks it is a role file, a session id and notes, and costs nothing. At most CAP
workers run at once; more work waits in the role's inbox. Every run must report apiKeySource "none" (claude.ai plan),
or it is killed at once.

Read-only over the approval queue and transcripts, except two page-only actions: approve and reject, which call
scripts/queue/approval_queue.py. Binds to 127.0.0.1 only; every API call needs the per-launch token. Stdlib only.
"""
import argparse
import json
import os
import queue
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("OFFICE_HOME", Path.home() / ".purplelink" / "office"))
REPO = Path(os.environ.get("OFFICE_REPO", HERE.parent.parent))
QUEUE_DIR = Path(os.environ.get("OFFICE_QUEUE_DIR", Path.home() / ".purplelink" / "queue"))
PROJECTS = Path(os.environ.get("OFFICE_PROJECTS", Path.home() / ".claude" / "projects"))
CLAUDE = os.environ.get("OFFICE_CLAUDE", "claude")
CAP = int(os.environ.get("OFFICE_CAP", "2"))
PORT = 8765
MAX_EVENTS = 300
SHIFT_ACTIVE_S = 90
QUEUE_CMD = f'python3 "{REPO / "scripts" / "queue" / "approval_queue.py"}"'

DENY = [
    "Bash(git push origin main:*)", "Bash(git push -f:*)", "Bash(git push --force:*)",
    "Bash(netlify api:*)", "Bash(rm -rf:*)", "Bash(sudo:*)",
    "Bash(python3 scripts/queue/approval_queue.py approve:*)",
]

OFFICE_RULES = """
You are a standing worker in Purplelink's office. Ben is the CEO; an orchestrator session hands you tasks.
- Follow CLAUDE.md and the memory rules exactly. Nothing outward (posts, emails, spend, sign-ups, replies) happens
  directly: write an approval-queue item with {queue} new FILE.md instead. Never approve items.
- Code changes: commit on a branch in a worktree and report the branch and worktree path. Do not push or open PRs;
  the manager reviews your branch and opens the PR. Your shell is limited to an allowlist; if a command is refused,
  say which one and why you needed it instead of looking for another way.
- Keep each reply short: what you did, what changed (PR links, files), what is left.
- If you are blocked on something only Ben can decide, end your reply with one line: NEEDS BEN: <the question>.
- Your notes file is {notes}. Read it at the start of a task; append one dated line when you learn something that
  the next task should know.
"""


def now():
    return time.time()


# ---------- roles ----------

def parse_role(path):
    text = Path(path).read_text()
    if not text.startswith("---"):
        raise ValueError(f"{path}: no frontmatter")
    _, fm, body = text.split("---", 2)
    role = {}
    for line in fm.strip().splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        role[k.strip()] = v.strip()
    role["tools"] = split_list(role.get("tools", ""))
    for k in ("shifts", "queue_jobs"):
        role[k] = [x.strip() for x in re.split(r"[|,]" if k == "queue_jobs" else r"\|", role.get(k, "")) if x.strip()]
    role["hue"] = int(role.get("hue", 280))
    role.setdefault("model", "sonnet")
    role["brief"] = body.strip()
    for k in ("id", "name", "title", "cwd"):
        if not role.get(k):
            raise ValueError(f"{path}: missing {k}")
    return role


def split_list(v):
    """Comma list; commas inside parentheses, as in Bash(...), stay."""
    out, depth, cur = [], 0, ""
    for ch in v:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


# Floors of the building, in elevator order. A role names its floor with `room:`; no room means HQ.
ROOMS = [("hq", "HQ"), ("marketing", "Marketing floor"), ("video", "Video studio"), ("game", "Game studio"),
         ("lab", "Research lab"), ("back", "Back office")]
ROOM_IDS = {r for r, _ in ROOMS}
DESKS_PER_ROOM = 4


def load_roles(*dirs):
    """Roles from the repo (generic ones) and then ~/.purplelink/office/roles (private department roles)."""
    roles = {}
    for d in dirs or (HERE / "roles", HOME / "roles"):
        for p in sorted(Path(d).glob("*.md")) if Path(d).is_dir() else []:
            r = parse_role(p)
            r["room"] = r.get("room") or "hq"
            if r["room"] not in ROOM_IDS:
                raise ValueError(f"{p}: unknown room {r['room']}")
            roles[r["id"]] = r
    per_room = {}
    for r in roles.values():
        per_room[r["room"]] = per_room.get(r["room"], 0) + 1
    full = [k for k, n in per_room.items() if n > DESKS_PER_ROOM]
    if full:
        raise ValueError(f"more than {DESKS_PER_ROOM} workers in: {', '.join(full)}")
    return roles


def ownership_conflicts(roles):
    """Shift titles or queue jobs that more than one role claims; each must have one owner."""
    seen, out = {}, []
    for rid, r in roles.items():
        for kind in ("shifts", "queue_jobs"):
            for v in r[kind]:
                key = (kind, v)
                if key in seen and seen[key] != rid:
                    out.append(f"{kind} '{v}': {seen[key]} and {rid}")
                seen.setdefault(key, rid)
    return out


# ---------- events ----------

POSES = {
    "Edit": ("typing", "editing"), "Write": ("typing", "writing"), "NotebookEdit": ("typing", "editing"),
    "Read": ("reading", "reading"), "Grep": ("reading", "searching"), "Glob": ("reading", "looking"),
    "Bash": ("running", "running a command"), "WebFetch": ("browsing", "on the web"),
    "WebSearch": ("browsing", "searching the web"), "Agent": ("delegating", "briefing a helper"),
    "Task": ("delegating", "briefing a helper"), "TodoWrite": ("thinking", "planning"),
}


def summarize(e):
    """One stream-json event -> list of compact log entries {kind, text, tool?} plus a pose, or ([], None)."""
    typ = e.get("type")
    out, pose = [], None
    if typ == "assistant":
        for c in (e.get("message") or {}).get("content") or []:
            ct = c.get("type")
            if ct == "thinking" and c.get("thinking"):
                out.append({"kind": "thinking", "text": c["thinking"][:600]})
                pose = ("thinking", "thinking")
            elif ct == "text" and c.get("text"):
                out.append({"kind": "said", "text": c["text"][:1200]})
                pose = ("thinking", "writing a reply")
            elif ct == "tool_use":
                name = c.get("name", "?")
                inp = c.get("input") or {}
                detail = inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("url") \
                    or inp.get("query") or inp.get("description") or ""
                out.append({"kind": "tool", "tool": name, "text": str(detail)[:300]})
                pose = POSES.get(name, ("running", name.replace("mcp__", "").split("__")[-1]))
    elif typ == "user":
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                body = c.get("content")
                if isinstance(body, list):
                    body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
                out.append({"kind": "result", "text": str(body or "")[:300], "error": bool(c.get("is_error"))})
    elif typ == "result":
        out.append({"kind": "done", "text": str(e.get("result") or e.get("subtype") or "")[:2000]})
    return out, pose


def needs_ben(text):
    for line in (text or "").splitlines()[::-1]:
        s = line.strip().lstrip("*_ ").strip()
        if s.upper().startswith("NEEDS BEN:"):
            return s.split(":", 1)[1].strip().rstrip("*_ ").strip()
    return None


# ---------- workers ----------

class Worker:
    def __init__(self, role):
        self.role = role
        self.proc = None
        self.session_id = None
        self.inbox = deque()          # tasks waiting
        self.task = None              # task being worked on
        self.events = deque(maxlen=MAX_EVENTS)
        self.pose, self.label = "idle", "at the lounge"
        self.held = False
        self.waiting_ben = None
        self.last_result = None
        self.last_end = None
        self.started = None
        self.error = None
        self.runs = 0

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def status(self):
        if self.running:
            return "working"
        if self.waiting_ben:
            return "needs_ben"
        if self.inbox:
            return "held" if self.held else "waiting_slot"
        return "idle"


class Office:
    def __init__(self, roles, home=HOME):
        self.roles = roles
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.save_lock = threading.Lock()
        self._auth_ok_until = 0
        self.workers = {rid: Worker(r) for rid, r in roles.items()}
        self.order = deque()          # roles waiting for a slot, FIFO
        self.subs = []                # SSE client queues
        self.shifts = {rid: {"active": None, "last": None} for rid in roles}
        self.queue_items = []
        self.log_path = self.home / "log.jsonl"
        self._load_state()

    # --- persistence ---
    def _state_path(self):
        return self.home / "state.json"

    def _load_state(self):
        try:
            st = json.loads(self._state_path().read_text())
        except (OSError, ValueError):
            return
        for rid, s in (st.get("workers") or {}).items():
            w = self.workers.get(rid)
            if not w:
                continue
            w.session_id = s.get("session_id")
            w.inbox = deque(s.get("inbox") or [])
            w.last_result = s.get("last_result")
            w.last_end = s.get("last_end")
            w.waiting_ben = s.get("waiting_ben")
            w.held = bool(s.get("held"))
            w.runs = s.get("runs", 0)
            if w.inbox:
                self.order.append(rid)

    def save(self):
        with self.lock:
            st = {"workers": {rid: {
                "session_id": w.session_id, "inbox": list(w.inbox) + ([w.task] if w.task and w.running else []),
                "last_result": w.last_result, "last_end": w.last_end, "waiting_ben": w.waiting_ben,
                "held": w.held, "runs": w.runs} for rid, w in self.workers.items()}}
        with self.save_lock:
            tmp = self._state_path().with_suffix(".tmp")
            tmp.write_text(json.dumps(st, indent=1))
            tmp.replace(self._state_path())

    def log(self, **kw):
        kw["t"] = round(now(), 1)
        with open(self.log_path, "a") as f:
            f.write(json.dumps(kw) + "\n")

    def paused(self):
        return (self.home / "PAUSE").exists()

    def notes_path(self, rid):
        p = self.home / rid / "notes.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_text(f"# {self.roles[rid]['name']} notes\n")
        return p

    # --- orchestration ---
    def assign(self, rid, task):
        w = self._worker(rid)
        task = str(task).strip()
        if not task:
            raise ValueError("empty task")
        with self.lock:
            w.inbox.append(task)
            w.waiting_ben = None
            if rid not in self.order and not w.running:
                self.order.append(rid)
            self._push_event(rid, {"kind": "assigned", "text": task[:600]})
        self.schedule()
        self.save()
        return self.snapshot_worker(rid)

    def message(self, rid, text):
        """Steer a running worker mid-task, or answer a worker that asked Ben (resumes its session)."""
        w = self._worker(rid)
        text = str(text).strip()
        if not text:
            raise ValueError("empty message")
        with self.lock:
            if w.running and w.task:   # after a result its stdin is closed; then the message becomes the next task
                self._send(w, "Message from Ben (CEO), mid-task: " + text)
                self._push_event(rid, {"kind": "ben", "text": text[:600]})
                return {"delivered": "now"}
        self.assign(rid, "Message from Ben (CEO): " + text)
        return {"delivered": "queued as next task"}

    def hold(self, rid, on):
        w = self._worker(rid)
        with self.lock:
            w.held = bool(on)
        if not on:
            self.schedule()
        self.save()
        self.broadcast()
        return {"held": w.held}

    def stop(self, rid):
        w = self._worker(rid)
        with self.lock:
            if not w.running:
                return {"stopped": False, "why": "not running"}
            w.held = True
            self._push_event(rid, {"kind": "stopped", "text": "stopped by Ben"})
            try:
                os.killpg(w.proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
        self.save()
        return {"stopped": True, "held": True}

    def _worker(self, rid):
        if rid not in self.workers:
            raise KeyError(f"no role {rid!r}; roles: {', '.join(self.workers)}")
        return self.workers[rid]

    def running_count(self):
        return sum(1 for w in self.workers.values() if w.running)

    def schedule(self):
        with self.lock:
            if self.paused():
                return
            for rid in list(self.order):
                if self.running_count() >= CAP:
                    break
                w = self.workers[rid]
                if w.running or not w.inbox or w.held:
                    if not w.inbox:
                        self.order.remove(rid)
                    continue
                self.order.remove(rid)
                self._start(w)
        self.broadcast()

    def command(self, w):
        r = w.role
        prompt = r["brief"] + "\n" + OFFICE_RULES.format(notes=self.notes_path(r["id"]), queue=QUEUE_CMD)
        cmd = [CLAUDE, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--model", r["model"], "--permission-mode", "acceptEdits",
               "--append-system-prompt", prompt, "--settings", json.dumps({"outputStyle": "default"}),
               # no MCP servers or connectors (Gmail send, scheduled tasks, artifacts, the office itself)
               "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {}})]
        cmd += ["--allowedTools", *r["tools"], *(f"Bash({QUEUE_CMD} {sub}:*)" for sub in ("new", "list", "lint"))]
        cmd += ["--disallowedTools", *DENY]
        if w.session_id:
            cmd += ["--resume", w.session_id]
        return cmd

    def plan_auth_ok(self, env):
        """Before any worker starts: the CLI must be signed in with the claude.ai plan (no API key). Cached 10 min.
        The init event's apiKeySource is checked again per run, but it only arrives after the first message."""
        if now() < self._auth_ok_until:
            return True, ""
        try:
            r = subprocess.run([CLAUDE, "auth", "status"], capture_output=True, text=True, timeout=20, env=env)
            info = json.loads(r.stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired) as ex:
            return False, f"auth check failed: {ex}"
        if info.get("loggedIn") and info.get("authMethod") == "claude.ai":
            self._auth_ok_until = now() + 600
            return True, ""
        return False, f"not on the claude.ai plan (authMethod {info.get('authMethod')!r})"

    def _start(self, w):
        rid = w.role["id"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        ok, why = self.plan_auth_ok(env)
        if not ok:
            w.held, w.error = True, why
            self._push_event(rid, {"kind": "error", "text": "refused: " + why})
            self.log(ev="refused", role=rid, why=why)
            return
        task = w.inbox.popleft()
        env["PURPLELINK_OFFICE_ROLE"] = rid
        try:
            w.proc = subprocess.Popen(self.command(w), cwd=w.role["cwd"], env=env, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                                      start_new_session=True)
        except OSError as ex:
            w.inbox.appendleft(task)
            w.error = str(ex)
            self._push_event(rid, {"kind": "error", "text": f"could not start: {ex}"})
            return
        w.task, w.started, w.error, w.held = task, now(), None, False
        w.pose, w.label = "walking", "picking up a task"
        w.runs += 1
        self.log(ev="start", role=rid, task=task[:300], session=w.session_id)
        self._send(w, task)
        threading.Thread(target=self._read, args=(w, w.proc), daemon=True).start()
        threading.Thread(target=self._drain_err, args=(w, w.proc), daemon=True).start()

    def _send(self, w, text):
        try:
            w.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
            w.proc.stdin.flush()
        except (OSError, ValueError, AttributeError):
            pass

    def _drain_err(self, w, proc):
        for line in proc.stderr:
            line = line.strip()
            if line:
                with self.lock:
                    self._push_event(w.role["id"], {"kind": "stderr", "text": line[:300]})

    def _read(self, w, proc):
        rid = w.role["id"]
        for line in proc.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                self._handle(w, proc, e)
        proc.wait()
        with self.lock:
            if w.proc is proc:
                w.proc = None
                w.pose, w.label = ("hand", "needs you") if w.waiting_ben else ("idle", "at the lounge")
                w.last_end = now()
                if w.task:   # exited before a result: put the task back unless Ben stopped it
                    if not w.held:
                        w.inbox.appendleft(w.task)
                    self._push_event(rid, {"kind": "error", "text": f"process ended (code {proc.returncode})"})
                w.task = None
                if w.inbox and rid not in self.order:
                    self.order.append(rid)
            self.log(ev="exit", role=rid, code=proc.returncode)
        self.save()
        self.schedule()

    def _handle(self, w, proc, e):
        rid = w.role["id"]
        typ = e.get("type")
        if typ == "system" and e.get("subtype") == "init":
            w.session_id = e.get("session_id") or w.session_id
            on_plan = e.get("apiKeySource") in (None, "none")   # a label such as "none"; never a key
            self.log(ev="init", role=rid, session=w.session_id, billing="plan" if on_plan else "not-plan",
                     model=e.get("model"),
                     permissionMode=e.get("permissionMode"), mcp_servers=[m.get("name") for m in e.get("mcp_servers") or []],
                     tools=len(e.get("tools") or []))
            if not on_plan:
                w.held = True
                self._push_event(rid, {"kind": "error", "text": "refused: this run is not billed to the claude.ai plan"})
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    pass
            return
        entries, pose = summarize(e)
        for ent in entries:
            self._push_event(rid, ent)
        if pose:
            w.pose, w.label = pose
        if typ == "result":
            text = str(e.get("result") or "")
            w.last_result = {"text": text[:2000], "task": (w.task or "")[:300], "t": now(),
                             "ok": e.get("subtype") == "success" and not e.get("is_error")}
            w.waiting_ben = needs_ben(text)
            usage = e.get("usage") or {}
            self.log(ev="result", role=rid, ok=w.last_result["ok"], turns=e.get("num_turns"),
                     ms=e.get("duration_ms"), out_tokens=usage.get("output_tokens"),
                     note_cost_usd=e.get("total_cost_usd"))
            w.task = None
            if w.inbox and not w.held and not w.waiting_ben and not self.paused():
                w.task = w.inbox.popleft()
                w.pose, w.label = "walking", "picking up the next task"
                self._push_event(rid, {"kind": "assigned", "text": w.task[:600]})
                self._send(w, w.task)
            else:
                w.pose, w.label = ("hand", "needs you") if w.waiting_ben else ("walking", "heading to the lounge")
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            threading.Thread(target=self.save, daemon=True).start()

    def _push_event(self, rid, ent):
        ent = dict(ent, t=round(now(), 1))
        self.workers[rid].events.append(ent)
        self.broadcast({"type": "event", "role": rid, "event": ent})

    # --- shifts (scheduled tasks seen through their transcripts) ---
    def scan_shifts(self, _cache={}):
        title_to_role = {}
        for rid, r in self.roles.items():
            for t in r["shifts"]:
                title_to_role[t] = rid
        found = {rid: {"active": None, "last": None} for rid in self.roles}
        cutoff = now() - 36 * 3600
        try:
            files = [p for p in PROJECTS.glob("*/*.jsonl") if p.stat().st_mtime > cutoff]
        except OSError:
            files = []
        for p in files:
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            key = (str(p), p.stat().st_size)
            title = _cache.get(key)
            if title is None:
                title = transcript_title(p)
                _cache[key] = title
            rid = title_to_role.get(title)
            if not rid:
                continue
            cur = found[rid]
            if mt > now() - SHIFT_ACTIVE_S:
                cur["active"] = {"title": title, "since": mt}
            if not cur["last"] or mt > cur["last"]["t"]:
                cur["last"] = {"title": title, "t": mt}
        with self.lock:
            changed = found != self.shifts
            self.shifts = found
        return changed

    # --- approval queue ---
    def scan_queue(self):
        items = []
        for p in sorted((QUEUE_DIR / "pending").glob("*.md")):
            fm = read_frontmatter(p)
            if not fm.get("id"):
                continue
            items.append({k: fm.get(k) for k in ("id", "job", "kind", "target", "expires", "risk", "needs_ben")}
                         | {"role": self.role_for_job(fm.get("job") or "")})
        with self.lock:
            changed = items != self.queue_items
            self.queue_items = items
        return changed

    def role_for_job(self, job):
        for rid, r in self.roles.items():
            if job in r["queue_jobs"]:
                return rid
        for rid, r in self.roles.items():
            if any(j and j in job for j in r["queue_jobs"]):
                return rid
        return None

    def queue_action(self, action, item_id, reason=None):
        if not item_id or not all(c.isalnum() or c in "-_" for c in item_id):
            raise ValueError("bad id")
        aq = [sys.executable, str(REPO / "scripts" / "queue" / "approval_queue.py")]
        if action == "approve":
            cmd = aq + ["approve", item_id, "--by-ben", "--note", "approved by Ben in the office"]
        elif action == "reject":
            cmd = aq + ["reject", item_id, "--reason", reason or "not-now", "--text", "rejected by Ben in the office"]
        else:
            raise ValueError("bad action")
        env = dict(os.environ, PURPLELINK_QUEUE=str(QUEUE_DIR))
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env)
        self.log(ev="queue", action=action, id=item_id, code=r.returncode)
        self.scan_queue()
        self.broadcast()
        return {"ok": r.returncode == 0, "output": (r.stdout + r.stderr).strip()[-600:]}

    # --- views ---
    def snapshot_worker(self, rid, n_events=0):
        w = self.workers[rid]
        r = w.role
        d = {"id": rid, "name": r["name"], "title": r["title"], "hue": r["hue"], "model": r["model"], "room": r["room"],
             "breed": r.get("breed"), "outfit": r.get("outfit"), "persona": r.get("persona"),
             "status": w.status(), "pose": w.pose if w.running or w.waiting_ben else "idle",
             "label": w.label if w.running or w.waiting_ben else "at the lounge",
             "task": w.task, "inbox": list(w.inbox), "held": w.held, "needs_ben": w.waiting_ben,
             "last_result": w.last_result, "session": w.session_id, "runs": w.runs, "error": w.error,
             "started": w.started if w.running else None, "shift": self.shifts.get(rid),
             "queue": [q for q in self.queue_items if q["role"] == rid]}
        if d["shift"] and d["shift"]["active"] and not w.running:
            d["pose"], d["label"] = "shift", "on a scheduled shift"
        if n_events:
            d["events"] = list(w.events)[-n_events:]
        return d

    def snapshot(self, n_events=0):
        with self.lock:
            return {"t": now(), "cap": CAP, "running": self.running_count(), "paused": self.paused(),
                    "workers": [self.snapshot_worker(rid, n_events) for rid in self.roles],
                    "rooms": [{"id": k, "name": v} for k, v in ROOMS],
                    "unassigned_queue": [q for q in self.queue_items if not q["role"]],
                    "queue_total": len(self.queue_items)}

    def broadcast(self, msg=None):
        msg = msg or {"type": "state", "state": self.snapshot()}
        data = json.dumps(msg)
        for q in list(self.subs):
            try:
                q.put_nowait(data)
            except queue.Full:
                pass


def transcript_title(p):
    """The session's latest custom title (scheduled runs are titled with the task's title). It can sit far into the
    file, after the first prompt, so search the whole file from the end."""
    import mmap
    try:
        with open(p, "rb") as f:
            if os.fstat(f.fileno()).st_size == 0:
                return ""
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                end_at = len(m)
                for _ in range(50):   # skip lines that only mention the string (a transcript quoting it)
                    i = m.rfind(b'"custom-title"', 0, end_at)
                    if i < 0:
                        return ""
                    start = m.rfind(b"\n", 0, i) + 1
                    end = m.find(b"\n", i)
                    try:
                        d = json.loads(m[start:end if end >= 0 else len(m)])
                    except ValueError:
                        d = {}
                    if isinstance(d, dict) and d.get("type") == "custom-title":
                        return d.get("customTitle") or ""
                    end_at = start
    except (OSError, ValueError):
        return ""
    return ""


def read_frontmatter(p):
    try:
        text = Path(p).read_text()
    except OSError:
        return {}
    if not text.startswith("---"):
        return {}
    fm = {}
    for line in text.split("---", 2)[1].splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"')
    return fm


# ---------- HTTP ----------

# Served files: fixed paths looked up by name, so no request text ever reaches a path.
FILES = {
    "/static/office.css": (HERE / "web" / "office.css", "text/css"),
    "/static/office.js": (HERE / "web" / "office.js", "text/javascript"),
    "/fonts/fraunces-latin.woff2": (REPO / "site" / "assets" / "fonts" / "fraunces-latin.woff2", "font/woff2"),
    "/fonts/plus-jakarta-sans-latin.woff2": (REPO / "site" / "assets" / "fonts" / "plus-jakarta-sans-latin.woff2",
                                             "font/woff2"),
}
# The painted art: every file build_art.py wrote, listed once at start-up.
FILES.update({f"/static/art/{f.name}": (f, "image/webp" if f.suffix == ".webp" else "application/json")
              for f in sorted((HERE / "web" / "art").glob("*")) if f.suffix in (".webp", ".json")})
CACHED = ("font/woff2", "image/webp")


def make_handler(office, token, port):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}

    class H(BaseHTTPRequestHandler):
        server_version = "office"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json", extra=None):
            if not isinstance(body, (bytes, str)):
                body = json.dumps(body)
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if "Cache-Control" not in (extra or {}):
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _guard(self, need_token=True, page_only=False):
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"error": "host"})
                return False
            origin = self.headers.get("Origin")
            if origin and origin not in allowed_origins:
                self._send(403, {"error": "origin"})
                return False
            if page_only and origin not in allowed_origins:
                self._send(403, {"error": "only from the office page"})
                return False
            if need_token:
                q = parse_qs(urlparse(self.path).query)
                got = self.headers.get("X-Office-Token") or (q.get("token") or [""])[0]
                if not secrets.compare_digest(got, token):
                    self._send(401, {"error": "token"})
                    return False
            return True

        def do_GET(self):
            path = urlparse(self.path).path
            q = parse_qs(urlparse(self.path).query)
            if path in ("/", "/index.html"):
                if not self._guard(need_token=False):
                    return
                html = (HERE / "web" / "index.html").read_text().replace("__OFFICE_TOKEN__", token)
                return self._send(200, html, "text/html; charset=utf-8")
            served = FILES.get(path)
            if served:
                if not self._guard(need_token=False):
                    return
                fpath, ctype = served
                return self._send(200, fpath.read_bytes(), ctype,
                                  {"Cache-Control": "max-age=86400"} if ctype in CACHED else None)
            if path == "/api/health":
                if not self._guard(need_token=False):
                    return
                return self._send(200, {"ok": True})
            if not self._guard():
                return
            if path == "/api/state":
                return self._send(200, office.snapshot(int((q.get("events") or ["0"])[0])))
            if path.startswith("/api/events/"):
                rid = path.rsplit("/", 1)[-1]
                try:
                    office._worker(rid)
                except KeyError as ex:
                    return self._send(404, {"error": str(ex)})
                n = int((q.get("n") or ["40"])[0])
                return self._send(200, office.snapshot_worker(rid, n))
            if path == "/api/stream":
                return self._stream()
            self._send(404, {"error": "not found"})

        def _stream(self):
            sub = queue.Queue(maxsize=500)
            office.subs.append(sub)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(f"data: {json.dumps({'type': 'state', 'state': office.snapshot(60)})}\n\n".encode())
                self.wfile.flush()
                while True:
                    try:
                        data = sub.get(timeout=15)
                        self.wfile.write(f"data: {data}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                if sub in office.subs:
                    office.subs.remove(sub)

        def do_POST(self):
            path = urlparse(self.path).path
            page_only = path.startswith("/api/queue/")
            if not self._guard(page_only=page_only):
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
                if path == "/api/assign":
                    out = office.assign(body.get("role"), body.get("task"))
                elif path == "/api/message":
                    out = office.message(body.get("role"), body.get("text"))
                elif path == "/api/hold":
                    out = office.hold(body.get("role"), body.get("on", True))
                elif path == "/api/stop":
                    out = office.stop(body.get("role"))
                elif path == "/api/queue/approve":
                    out = office.queue_action("approve", body.get("id"))
                elif path == "/api/queue/reject":
                    out = office.queue_action("reject", body.get("id"), body.get("reason"))
                else:
                    return self._send(404, {"error": "not found"})
            except (KeyError, ValueError) as ex:
                return self._send(400, {"error": str(ex).strip("'\"")})
            self._send(200, out)

    return H


def poll_loop(office):
    while True:
        try:
            a = office.scan_shifts()
            b = office.scan_queue()
            if a or b:
                office.broadcast()
            office.schedule()   # picks up work after PAUSE is removed
        except Exception as ex:  # keep the loop alive; the error shows in the log
            office.log(ev="poll-error", error=str(ex)[:300])
        time.sleep(10)


def serve(port):
    HOME.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(24)
    office = Office(load_roles())
    # Bind before writing the token: a second `serve` fails here and leaves the running daemon's token intact.
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(office, token, port))
    httpd.daemon_threads = True
    tok = HOME / "token"
    tmp = HOME / "token.tmp"
    tmp.write_text(json.dumps({"token": token, "port": port, "pid": os.getpid()}))
    os.chmod(tmp, 0o600)
    tmp.replace(tok)
    for c in ownership_conflicts(office.roles):
        office.log(ev="conflict", text=c)
    office.scan_queue()
    office.scan_shifts()
    threading.Thread(target=poll_loop, args=(office,), daemon=True).start()
    office.log(ev="serve", port=port, pid=os.getpid())
    print(f"office on http://127.0.0.1:{port}/", flush=True)
    office.schedule()
    httpd.serve_forever()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=PORT)
    sub.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "serve":
        serve(a.port)
    else:
        import urllib.request
        info = json.loads((HOME / "token").read_text())
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/state",
                                     headers={"X-Office-Token": info["token"]})
        st = json.loads(urllib.request.urlopen(req, timeout=5).read())
        print(f"{st['running']}/{st['cap']} working; " + "; ".join(
            f"{w['name']} {w['status']}" for w in st["workers"]) + f"; queue {st['queue_total']}")


if __name__ == "__main__":
    main()
