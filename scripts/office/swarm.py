"""Swarm mode (2026-12-13, items 5-8 of "Agent office UIs and swarms"): one task run by several workers at once.

Shapes are picked per task, never globally:
  solo    one worker (the default; a plain assign)
  fanout  one worker whose run fans out to Sonnet subagents over many independent read-only items (10 or more)
  best    the same coding task tried 2-3 ways in separate worktrees; a clean-context judge picks one winner
  squad   a lead plans a task list; after Ben approves the plan, the lead and 1-3 teammates claim tasks from it
          (file-locked, disjoint file sets), each in its own worktree

This module holds the pure parts (limits, the estimate, parsing, the task board, prompts); office.py runs them.
"""
import fcntl
import json
import math
import re
import time
from pathlib import Path

SHAPES = ("solo", "fanout", "best", "squad")
LABEL = {"solo": "Solo", "fanout": "Fan-out", "best": "Best of N", "squad": "Squad"}
FANOUT_MIN = 10           # Manus: fan-out pays off from about 10 independent items
FANOUT_MAX = 200
FANOUT_PER_AGENT = 5      # items per subagent; also the usage estimate (items / 5)
FANOUT_AGENTS_MAX = 8     # hard ceiling on parallel subagents in one run
BEST_SIZES = (2, 3)
SQUAD_SIZES = (1, 2, 3)   # teammates besides the lead
LEAD_SHARE = 0.5          # a fan-out's lead reads, splits and merges: about half a task on top of its subagents
CALIB_MIN = 3             # measured swarms of a shape needed before they adjust its estimate
CALIB_KEEP = 10           # the rolling window of measured/formula ratios kept per shape
RUN_MAX_S = 60 * 60       # a squad or best-of-N is stopped after 60 minutes
WAIT_MAX_S = 2 * 3600     # a swarm still waiting for desks after 2 hours gives them back
JUDGE_SHARE = 0.5         # a judge run reads diffs only: about half a normal task
ACTIVE = ("waiting", "planning", "plan_ready", "running", "judging")


def agents_for(items):
    return max(1, min(FANOUT_AGENTS_MAX, math.ceil(items / FANOUT_PER_AGENT)))


def check(shape, size):
    """Raises ValueError for a shape or size the office does not run. Returns the size as an int."""
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {', '.join(SHAPES)}")
    try:
        size = int(size or 0)
    except (TypeError, ValueError):
        raise ValueError("size must be a number") from None
    if shape == "solo":
        return 1
    if shape == "fanout":
        if size < FANOUT_MIN:
            raise ValueError(f"fan-out pays off from {FANOUT_MIN} independent items; give this one to a worker solo")
        if size > FANOUT_MAX:
            raise ValueError(f"fan-out takes at most {FANOUT_MAX} items")
        return size
    if shape == "best" and size not in BEST_SIZES:
        raise ValueError("best-of-N tries 2 or 3 ways")
    if shape == "squad" and size not in SQUAD_SIZES:
        raise ValueError("a squad has 1 to 3 teammates besides the lead")
    return size


def desks(shape, size):
    """Desks the shape borrows from the cap. A fan-out is one worker's run: its subagents take no desk."""
    return {"solo": 1, "fanout": 1, "best": size, "squad": size + 1}[shape]


def factor(ratios):
    """The calibration factor for a shape: the median of its last measured/formula ratios, once there are enough."""
    r = sorted(float(x) for x in (ratios or [])[-CALIB_KEEP:] if x)
    if len(r) < CALIB_MIN:
        return None
    m = len(r) // 2
    return round(r[m] if len(r) % 2 else (r[m - 1] + r[m]) / 2, 3)


def estimate(shape, size, calib=None):
    """Plan usage as a multiple of one normal task, in plain words. The formula (the report's multipliers; a fan-out
    costs per subagent, not per item) is scaled by calib = {shape: factor}, the median of measured swarms."""
    size = check(shape, size)
    if shape == "solo":
        x, how = 1.0, "one worker"
    elif shape == "fanout":
        a = agents_for(size)
        x, how = a + LEAD_SHARE, f"{size} items over up to {a} Sonnet subagents"
    elif shape == "best":
        x, how = size + JUDGE_SHARE, f"{size} tries plus a judge"
    else:
        x, how = size + 1.0, f"a lead and {size} teammate{'s' if size > 1 else ''}"
    base, f = x, (calib or {}).get(shape) if shape != "solo" else None
    if f:
        x, how = round(base * f, 1), how + "; adjusted to measured swarms"
    n = desks(shape, size)
    xs = f"{x:.1f}".rstrip("0").rstrip(".")
    return {"x": x, "base": base, "desks": n,
            "text": f"About {xs}× a normal task's plan usage ({how}); uses {n} desk{'s' if n > 1 else ''}."}


# --- parsing worker output ---
TASK_RE = re.compile(r"^[ \t]*TASK:[ \t]*([^\n]+?)[ \t]*::[ \t]*FILES:[ \t]*([^\n]*?)[ \t]*$", re.M)


def parse_plan(text, limit=12):
    """The lead's plan: lines 'TASK: <what> :: FILES: a/b.py, c.md'. Tasks without files are dropped: the claim
    lock needs each task's file set to keep teammates' writes apart."""
    out = []
    for m in TASK_RE.finditer(text or ""):
        files = sorted({f.strip().strip("`'\"") for f in m.group(2).split(",") if f.strip().strip("`'\"")})
        files = [f for f in files if not f.startswith(("/", "..")) and ".." not in f.split("/")]
        if files and m.group(1).strip():
            out.append({"id": f"t{len(out) + 1}", "text": m.group(1).strip()[:600], "files": files[:20],
                        "state": "open", "by": None, "why": ""})
        if len(out) >= limit:
            break
    return out


def parse_judge(text, n):
    """'WINNER: <k>' (1-based) and 'WHY: <one paragraph>'. Returns {winner: int|None, why: str}."""
    m = re.search(r"^\s*WINNER:\s*(\d+)\s*$", text or "", re.M)
    w = re.search(r"^\s*WHY:\s*(.+)", text or "", re.M | re.S)
    k = int(m.group(1)) if m else None
    return {"winner": k if k and 1 <= k <= n else None, "why": (w.group(1).strip() if w else "")[:1200]}


def outcome(text):
    """A member's reply: BLOCKED: <why> ends its task as blocked; anything else counts as done."""
    m = re.search(r"^\s*BLOCKED:\s*(.+)$", text or "", re.M)
    return ("blocked", m.group(1).strip()[:300]) if m else ("done", "")


def suggestion(raw):
    """The router's optional shape hint: {"shape": {"name": ..., "why": ...}}. Never starts anything."""
    s = raw or ""
    a, b = s.find("{"), s.rfind("}")
    try:
        sh = (json.loads(s[a:b + 1]) if a >= 0 and b > a else {}).get("shape")
    except ValueError:
        return None
    if not isinstance(sh, dict) or sh.get("name") not in SHAPES or sh.get("name") == "solo":
        return None
    try:
        size = check(sh["name"], sh.get("size") or {"fanout": FANOUT_MIN, "best": 2, "squad": 1}[sh["name"]])
    except ValueError:
        return None
    return {"name": sh["name"], "size": size, "why": str(sh.get("why") or "")[:200]}


# --- the shared task list: claims under an exclusive file lock ---
class Board:
    """tasks.json beside a .lock file. A claim takes the first open task whose files no other member has claimed
    or finished: each file belongs to the first member that claims it, so two worktrees never change one file."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = self.path.with_suffix(".lock")

    def _locked(self, fn):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock, "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                tasks = json.loads(self.path.read_text()) if self.path.exists() else []
                out = fn(tasks)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(tasks, indent=1))
                tmp.replace(self.path)
                return out
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)

    def write(self, tasks):
        return self._locked(lambda t: t.extend(tasks) or len(t))

    def read(self):
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []

    def owned(self, tasks, member):
        """Files held by members other than this one."""
        return {f for t in tasks if t["by"] not in (None, member) and t["state"] in ("claimed", "done", "blocked")
                for f in t["files"]}

    def claim(self, member):
        def go(tasks):
            mine = next((t for t in tasks if t["by"] == member and t["state"] == "claimed"), None)
            if mine:
                return dict(mine)          # one task at a time
            taken = self.owned(tasks, member)
            for t in tasks:
                if t["state"] == "open" and not taken & set(t["files"]):
                    t.update(state="claimed", by=member, t=round(time.time(), 1))
                    return dict(t)
            return None
        return self._locked(go)

    def finish(self, tid, member, state, why=""):
        def go(tasks):
            for t in tasks:
                if t["id"] == tid and t["by"] == member:
                    t.update(state=state, why=why[:300], t_end=round(time.time(), 1))
                    return True
            return False
        return self._locked(go)

    def files_of(self, member):
        return {f for t in self.read() if t["by"] == member for f in t["files"]}

    def open_left(self):
        return sum(1 for t in self.read() if t["state"] in ("open", "claimed"))


# --- prompts ---
FANOUT_PROMPT = """Fan-out task from Ben ({items} independent items, read-only).

{task}

How to run it:
- Split the items into batches of about {per} and run each batch in a subagent: the Task tool (called Agent in newer
  versions), subagent_type general-purpose, model "sonnet". Start at most {agents} subagents in all, several in
  parallel in one message. Never more. Run them in the foreground (never run_in_background) and wait for all of
  them: answer once, at the end, with the merged report. Do not report a batch on its own.
- Read only. No edits, no commits, no network beyond what the task names. Subagents follow the same rules.
- Merge the subagents' findings into one report: a short summary first, then one line per finding with the item it
  is about. Say how many items were checked and how many had problems."""

PLAN_PROMPT = """Squad lead, planning only. You lead a squad of {members} workers (you and {mates}) on this task:

{task}

Read what you need, change nothing, and split the work into 2 to {limit} tasks that can run at the same time in
separate git worktrees of {repo}. Each task must name every file it will change, as paths from the repo root; two
tasks that change the same file are not parallel, so merge them into one. Keep tasks small enough for one sitting.

Reply with one line per task, nothing else after them:
TASK: <what to do and what done looks like> :: FILES: <path>, <path>"""

MEMBER_PROMPT = """Squad task {tid} of swarm {sid}, from the plan Ben approved. The squad's whole task: {whole}

Your task: {text}
Files you may change (and only these): {files}

Work only in your worktree, {wt} (your current folder), on branch {branch}. Do not touch any other folder or file.
Commit your change there with a clear message; never push. If you cannot do it within those files, stop and reply
BLOCKED: <why>. Otherwise end with one line saying what you changed."""

BEST_PROMPT = """Best-of-{n} try {k} of swarm {sid}. {n} workers try this same task in separate worktrees; a judge
picks one result and the others are thrown away, so take your own best approach:

{task}

Work only in your worktree, {wt} (your current folder), on branch {branch}. Commit there; never push. If you cannot
do it, reply BLOCKED: <why>. Otherwise end with two lines: what you changed, and why this approach."""

JUDGE_PROMPT = """You are the judge of a best-of-{n} try. {n} workers each tried the task below in its own git
worktree. Pick exactly one winner: the change that does the task correctly with the least risk and the smallest
diff. A try that is empty, off-task or breaks something cannot win. You see only the diffs and their notes.

Task:
{task}

{tries}

Reply with exactly two lines:
WINNER: <the try's number>
WHY: <one paragraph>"""
