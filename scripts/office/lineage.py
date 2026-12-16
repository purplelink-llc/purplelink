"""Chain budgets (2026-12-16): the 72 h log showed 558 NEXT additions and workers handing work to each other in loops.
Every autonomous task now belongs to a "root" (an objective). A root has an allowance of autonomous continuations.
NEXT lines, ASK and HANDOFF items, proposals and swarm members inherit their root; each run after the root's first
claims one unit. When the allowance is used the continuation parks (it stays in the backlog, is skipped, and is
logged once as root-exhausted). Ben's own tasks start a fresh root and are never blocked.

One counter per root, kept in state.json["roots"]. Pure bookkeeping: the office decides what a claim means.
"""
import copy
import secrets
import threading
import time

import quiet as qt

# Autonomous descendant runs a root allows, by where the root came from. The root's first run is free.
ALLOW = {"ben": 6, "trigger": 3, "scheduled": 3, "self": 2, "proposal": 3, "legacy": 2}
DAY_S = 24 * 3600
GC_AFTER_S = 7 * DAY_S
PARKED_KEEP = 12
SRC_FOR_ITEM = {"trigger": "trigger"}       # any other backlog src without a root is "legacy"


def clip(text, n):
    return " ".join(str(text or "").split())[:n]


class Lineage:
    def __init__(self, allow=None):
        self.allow = dict(ALLOW, **(allow or {}))
        self.roots = {}
        self.lock = threading.RLock()

    # --- persistence ---
    def load(self, data):
        with self.lock:
            self.roots = {k: dict(v) for k, v in (data or {}).items() if isinstance(v, dict) and v.get("src")}

    def dump(self):
        with self.lock:
            return copy.deepcopy(self.roots)

    # --- roots ---
    def new_root(self, src, role=None, text="", key=None, root_id=None, ran=False, t=None):
        """A root with the allowance of its source. ran: its first run is already taken."""
        t = time.time() if t is None else t
        with self.lock:
            rid = root_id or secrets.token_hex(4)
            r = {"src": src, "allow": self.allow.get(src, self.allow["legacy"]), "used": 0, "t": round(t, 1),
                 "last": round(t, 1), "role": role, "ran": bool(ran), "text": clip(text, 300), "keys": [],
                 "parked": [], "logged": False}
            if key:
                r["keys"].append(str(key)[:80])
            self.roots[rid] = r
            return rid

    def get(self, rid):
        with self.lock:
            return copy.deepcopy(self.roots.get(rid)) if rid else None

    def touch(self, rid, t=None):
        with self.lock:
            r = self.roots.get(rid)
            if r:
                r["last"] = round(time.time() if t is None else t, 1)

    def set_text(self, rid, text):
        with self.lock:
            r = self.roots.get(rid)
            if r and not r.get("text"):
                r["text"] = clip(text, 300)

    @staticmethod
    def _exhausted(r):
        return bool(r["ran"]) and r["used"] >= r["allow"]

    def exhausted(self, rid):
        with self.lock:
            r = self.roots.get(rid) if rid else None
            return bool(r) and self._exhausted(r)

    def exhausted_view(self):
        """root id -> {src, role, text, parked} for every root that has used its allowance (the Overview's Blocked list)."""
        with self.lock:
            return {k: {"src": r["src"], "role": r.get("role"), "text": r.get("text"), "parked": list(r.get("parked") or [])[-5:]}
                    for k, r in self.roots.items() if self._exhausted(r)}

    def can_run(self, rid):
        """Would a claim succeed now? An unknown or missing root can run (it gets a root when it starts)."""
        with self.lock:
            r = self.roots.get(rid) if rid else None
            return r is None or not self._exhausted(r)

    def remaining(self, rid):
        with self.lock:
            r = self.roots.get(rid) if rid else None
            if r is None:
                return None
            return max(0, r["allow"] - r["used"]) + (0 if r["ran"] else 1)

    # --- claims ---
    def start(self, rid, hint, role=None, text="", key=None, t=None):
        """Dispatch of one model-consuming run. Atomic under the lock; the caller saves state before the process
        starts. rid None (or unknown) makes a root of source `hint` whose first run this is.
        Returns (root_id, kind): kind "free" (the root's first run), "paid" (one unit used) or None (exhausted)."""
        t = time.time() if t is None else t
        with self.lock:
            r = self.roots.get(rid) if rid else None
            if r is None:
                rid = self.new_root(hint, role, text, key, root_id=rid, ran=True, t=t)
                return rid, "free"
            r["last"] = round(t, 1)
            if not r["ran"]:
                r["ran"] = True
                return rid, "free"
            if r["used"] < r["allow"]:
                r["used"] += 1
                return rid, "paid"
            return rid, None

    def refund(self, rid, kind):
        """The run never started (refused, could not spawn): give the claim back."""
        with self.lock:
            r = self.roots.get(rid)
            if not r or not kind:
                return
            if kind == "paid":
                r["used"] = max(0, r["used"] - 1)
            elif kind == "free" and r["used"] == 0:
                r["ran"] = False

    def reserve(self, rid, n, t=None):
        """Swarm members launched separately: claim n runs at once or none. A Ben root always grants (his swarm is
        his own work) but still counts. Returns True when the n runs may start."""
        t = time.time() if t is None else t
        with self.lock:
            r = self.roots.get(rid) if rid else None
            if r is None:
                return True
            free = 0 if r["ran"] else 1
            paid = max(0, n - free)
            if r["src"] != "ben" and r["used"] + paid > r["allow"]:
                return False
            r["ran"] = r["ran"] or n > 0
            r["used"] += paid
            r["last"] = round(t, 1)
            return True

    def admit(self, rid, src, role=None, text="", t=None):
        """Enqueue check for a continuation (NEXT, proposal, ASK, HANDOFF): an exhausted chain takes no more
        additions. The refused text is kept in the root's parked list so the page and Ben can recover it."""
        with self.lock:
            r = self.roots.get(rid) if rid else None
            if r is None or not self._exhausted(r):
                return True
            r["parked"] = (r["parked"] + [{"t": round(time.time() if t is None else t, 1), "src": src, "role": role,
                                           "text": clip(text, 200)}])[-PARKED_KEEP:]
            return False

    def first_exhaustion(self, rid):
        """True once per root: the caller logs root-exhausted then (and pushes nothing)."""
        with self.lock:
            r = self.roots.get(rid) if rid else None
            if r is None or r.get("logged") or not self._exhausted(r):
                return False
            r["logged"] = True
            return True

    def note_key(self, rid, key):
        with self.lock:
            r = self.roots.get(rid)
            if r and key:
                r["keys"] = (r["keys"] + [str(key)[:80]])[-20:]

    # --- self-starts ---
    def self_count(self, t=None, role=None):
        t = time.time() if t is None else t
        with self.lock:
            return sum(1 for r in self.roots.values() if r["src"] == "self" and t - r["t"] < DAY_S
                       and (role is None or r.get("role") == role))

    def near_dup_root(self, text, t=None, exclude=None):
        """A root from the last 24 h whose objective says the same thing (quiet.py's near-duplicate check)."""
        t = time.time() if t is None else t
        toks = qt.tokens(text)
        if not toks:
            return None
        with self.lock:
            for rid, r in sorted(self.roots.items(), key=lambda kv: -kv[1]["last"]):
                if rid != exclude and r.get("text") and t - r["last"] < DAY_S and qt.near_dup(toks, r["text"]):
                    return rid
        return None

    def avoid(self, t=None, n=6):
        """Objectives a self-start must not redo: exhausted roots and self-started ones of the last 24 h."""
        t = time.time() if t is None else t
        with self.lock:
            rs = [r for r in self.roots.values() if r.get("text") and t - r["last"] < DAY_S
                  and (r["src"] == "self" or self._exhausted(r))]
        return [clip(r["text"], 110) for r in sorted(rs, key=lambda r: -r["last"])[:n]]

    # --- upkeep ---
    def gc(self, outstanding, t=None):
        """Drop roots 7 days after their last activity when nothing of theirs is queued, waiting or running."""
        t = time.time() if t is None else t
        with self.lock:
            gone = [k for k, r in self.roots.items() if t - r["last"] > GC_AFTER_S and k not in outstanding]
            for k in gone:
                del self.roots[k]
            return len(gone)

    def summary(self):
        with self.lock:
            return {"roots": len(self.roots), "exhausted": sum(1 for r in self.roots.values() if self._exhausted(r))}
