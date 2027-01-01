"""Overview page data (Delphi round 1, plan item 5).

build(snap) turns the office's own state snapshot into the `overview` object that /api/state carries and the page's
Overview tab draws: what needs Ben, what is running, why desks are idle, what is ready / blocked / held, whether the
office itself is healthy, the plan line, and what was delivered lately.

Pure and deterministic: no model calls, no clock reads (time comes from snap["t"]), no file or network access, and
nothing in it can write state. Every key is read with a default, so an older or a newer snapshot never raises. The
caller (Office.snapshot) wraps it so a bug here can never take /api/state down.

Switch: autopilot.json "overview": false leaves the key out (the page then shows its plain "unavailable" note).
"""
import re
from datetime import datetime

CAP_LIST = 30          # rows per list; the rest is a count ("+4 more")
DELIVERED = 12         # last N finished tasks
ITEM_LINKS = 12        # ready / blocked / held: underlying tasks listed per group
SHARED_HOLDS = ("signed-out", "usage", "not-plan")   # holds that one shared cause explains
_BEN_WAIT = re.compile(r"\bben\b", re.I)


def clip(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def first_line(text, n=160):
    """The first real line of a result: skips blank lines, headings' marks and bookkeeping lines (NEXT:, BRANCH:)."""
    for ln in str(text or "").splitlines():
        ln = re.sub(r"\*\*|__|`", "", ln).strip().lstrip("#>- ").strip()
        if ln and not re.match(r"(NEXT|BRANCH|WORKTREE|WAITING|NEEDS BEN|RECOMMEND|WHY|OPTION)\b", ln, re.I):
            return clip(ln, n)
    return ""


def task_title(task):
    t = str(task or "")
    if re.match(r"Self-start\b", t):
        return "Picked its own task"
    return clip(t.split("\n")[0], 140)


def duration(sec):
    """3 d 4 h, 2 h 10 min, 12 min, under 1 min."""
    sec = max(0, int(sec))
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    if d:
        return f"{d} d {h} h" if h else f"{d} d"
    if h:
        return f"{h} h {m} min" if m else f"{h} h"
    return f"{m} min" if m else "under 1 min"


def _epoch(v):
    """Epoch seconds from a number or an ISO string (the usage reply's resets_at); None otherwise."""
    if v in (None, "", False):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _name(workers, rid):
    return (workers.get(rid) or {}).get("name") or str(rid)


def _wait_kind(it):
    """How a backlog item waits: the structured kind when the item carries one (time, ben, handoff, file, event,
    unknown), else 'ben' when the legacy condition text names Ben, else 'condition'. None for an item that does not wait."""
    w = it.get("wait")
    if isinstance(w, dict):
        k = str(w.get("kind") or "unknown")
        return "ben" if k in ("ben", "ben_input") else k
    cond = it.get("waits")
    if not cond:
        return None
    return "ben" if _BEN_WAIT.search(str(cond)) else "condition"


def _open(kind, key=None, rid=None):
    return {"kind": "inbox", "key": key} if kind == "inbox" else {"kind": "dog", "id": rid}


# ---------- needs Ben ----------

def _needs_ben(snap, workers):
    decisions, inputs, perms = [], [], []
    asking = {}
    for w in snap.get("workers") or []:
        rid = w.get("id")
        pr = w.get("perm_request")
        if pr:
            pats = list(pr.get("patterns") or [])
            perms.append({"key": f"perm-{rid}-{pr.get('id')}", "role": rid, "name": w.get("name"), "t": pr.get("t"),
                          "line": clip("Wants " + ", ".join(pats), 160), "open": _open("dog", rid=rid)})
        elif w.get("needs_ben"):
            asking[rid] = w.get("needs_ben")
            decisions.append({"key": f"ask-{rid}", "type": "ask", "role": rid, "name": w.get("name"),
                              "line": clip(w.get("needs_ben"), 200), "rec": clip(w.get("recommend"), 120) or None,
                              "t": w.get("ask_t") or None, "open": _open("dog", rid=rid)})
    for d in snap.get("done") or []:
        if d.get("status") != "new" or (d.get("needs_ben") and asking.get(d.get("role")) == d.get("needs_ben")):
            continue
        pr = d.get("pr") or {}
        what = ("the run failed" if d.get("ok") is False else "answer needed" if d.get("needs_ben")
                else f"review PR #{pr.get('number')}" if pr.get("url") else "review the branch" if d.get("branch")
                else "finished")
        decisions.append({"key": f"d-{d.get('id')}", "type": "done", "role": d.get("role"),
                          "name": _name(workers, d.get("role")), "line": task_title(d.get("task")), "note": what,
                          "rec": clip((d.get("suggest") or {}).get("action"), 40) or None, "t": d.get("t"),
                          "open": _open("inbox", key=f"d-{d.get('id')}")})
    for p in snap.get("proposals") or []:
        decisions.append({"key": f"p-{p.get('id')}", "type": "idea", "role": p.get("from_role"),
                          "name": _name(workers, p.get("from_role")), "line": clip(p.get("title") or "Idea", 160),
                          "note": "idea waiting for your OK" + (
                              f"; owner {_name(workers, p.get('owner'))}" if p.get("owner") and p.get("owner") in workers
                              else f"; suggested: {_name(workers, p.get('owner_suggest'))}" if p.get("owner_suggest") in workers
                              else "; pick an owner" if p.get("owner_options") or "owner" in p else ""), "rec": clip((p.get("suggest") or {}).get("action"), 40) or None,
                          "t": p.get("t"), "open": _open("inbox", key=f"p-{p.get('id')}")})
    # a task waiting for something only Ben can give: the missing item and the roles it holds up
    for w in snap.get("workers") or []:
        for it in w.get("backlog") or []:
            if _wait_kind(it) == "ben":
                wt = it.get("wait") if isinstance(it.get("wait"), dict) else {}
                what = clip(wt.get("what") or it.get("waits") or it.get("text"), 160)
                same = next((x for x in inputs if x["role"] == w.get("id")), None)
                if same:                    # one row per worker, oldest wait first: its sheet lists the tasks
                    same["n"] += 1
                    if _norm(what) not in [_norm(x) for x in same["lines"]]:
                        same["lines"].append(what)
                    if (it.get("t") or 1e12) < (same["t"] or 1e12):
                        same.update(t=it.get("t"), line=what, task=clip(it.get("text"), 120))
                    more = len(same["lines"]) - 1
                    same["note"] = f"{same['n']} tasks wait" + (f", {more} other thing{'s' if more != 1 else ''}" if more else "")
                    continue
                inputs.append({"key": f"in-{w.get('id')}-{it.get('id')}", "role": w.get("id"), "name": w.get("name"),
                               "line": what, "lines": [what], "n": 1, "task": clip(it.get("text"), 120), "t": it.get("t"),
                               "open": _open("dog", rid=w.get("id"))})
    drafts, seen = {}, set()
    queue = [q for w in snap.get("workers") or [] for q in w.get("queue") or []] + list(snap.get("unassigned_queue") or [])
    for q in queue:
        if q.get("id") in seen:
            continue
        seen.add(q.get("id"))
        ch = str(q.get("kind") or "other")
        g = drafts.setdefault(ch, {"count": 0, "items": []})
        g["count"] += 1
        if len(g["items"]) < CAP_LIST:
            g["items"].append({"key": f"q-{q.get('id')}", "role": q.get("role"), "name": (_name(workers, q.get("role")) if q.get("role") else None) or _channel_name(ch),
                               "line": clip(q.get("ask") or q.get("target") or q.get("id"), 160),
                               "target": clip(q.get("target"), 80) or None,
                               "risk": q.get("risk") if q.get("risk") not in (None, "", "low") else None,
                               "rec": clip((q.get("suggest") or {}).get("action"), 40) or None,
                               "open": _open("inbox", key=f"q-{q.get('id')}")})
    drafts = dict(sorted(drafts.items(), key=lambda kv: (-kv[1]["count"], kv[0])))
    by_age = lambda r: (r.get("t") is None, r.get("t") or 0)       # oldest first; undated last
    decisions.sort(key=by_age)
    perms.sort(key=by_age)
    inputs.sort(key=by_age)
    # the same count as the top bar's "N need you" pill: inputs Ben owes are listed, but they are backlog items
    # already counted under Blocked, so they do not add to it (one meaning for one number)
    total = len(decisions) + len(perms) + sum(g["count"] for g in drafts.values())
    out = {"total": total, "decisions": decisions[:CAP_LIST], "decisions_n": len(decisions),
           "inputs": inputs[:CAP_LIST], "inputs_n": len(inputs), "perms": perms[:CAP_LIST], "perms_n": len(perms),
           "drafts_by_channel": drafts, "drafts_n": sum(g["count"] for g in drafts.values())}
    return out


# ---------- backlogs: ready / blocked / held ----------

def _backlogs(snap, now):
    ready, blocked, held = [], [], []
    for w in snap.get("workers") or []:
        rid, name = w.get("id"), w.get("name")
        cooled = bool(w.get("cooldown_until")) and w["cooldown_until"] > now
        hold = "held" if w.get("held") else "cooling down" if cooled else None
        # Ben's own queued tasks wait behind a hold; the other desks' backlog items wait behind a hold or a cooldown
        for _ in w.get("inbox") or []:
            if w.get("held"):
                held.append({"role": rid, "name": name, "id": None, "line": "a task from you", "why": "held"})
        for it in w.get("backlog") or []:
            row = {"role": rid, "name": name, "id": it.get("id"), "line": clip(it.get("text"), 120)}
            kind = _wait_kind(it)
            parked = bool(it.get("parked")) or (isinstance(it.get("wait"), dict) and bool(it["wait"].get("parked")))
            ben_struct = isinstance(it.get("wait"), dict) and kind == "ben"      # a structured wait on Ben never runs
            spent = bool(it.get("root")) and it.get("root") in ((snap.get("lineage") or {}).get("exhausted") or {})
            if spent:       # its chain used its allowance of follow-up runs: it stays queued but is skipped
                blocked.append(row | {"why": "chain budget used", "kind": "chain"})
            elif (kind and not it.get("ready")) or ben_struct or parked:
                blocked.append(row | {"why": "parked" if parked else kind, "kind": kind})
            elif hold:
                held.append(row | {"why": hold})
            else:
                ready.append(row)
    def group(rows):
        roles = {}
        for r in rows:
            e = roles.setdefault(r["role"], {"role": r["role"], "name": r["name"], "n": 0})
            e["n"] += 1
        return {"n": len(rows), "roles": sorted(roles.values(), key=lambda e: (-e["n"], str(e["name"]))),
                "items": rows[:ITEM_LINKS]}
    return {"ready": group(ready), "blocked": group(blocked), "held": group(held)}, ready, blocked, held


# ---------- idle reasons ----------

def _incidents(snap):
    """Open shared incidents from state['incidents'] (a list or an id -> record map; the health module's shape is read
    loosely). One row per incident however many workers it touches."""
    raw = snap.get("incidents") or []
    recs = list(raw.values()) if isinstance(raw, dict) else list(raw)
    out = []
    for r in recs:
        if not isinstance(r, dict) or r.get("closed") or r.get("t_close") or str(r.get("state") or r.get("status") or "open") in ("closed", "resolved"):
            continue
        out.append({"id": r.get("id"), "text": clip(r.get("text") or r.get("why") or r.get("summary") or r.get("sample") or r.get("label")
                                                    or r.get("scope") or "A shared failure", 200),
                    "since": r.get("since") or r.get("t_open") or r.get("t"),
                    "until": r.get("until") or r.get("resume_at") or r.get("next_probe") or r.get("paused_until"),
                    "roles": [str(x) for x in (r.get("workers") or r.get("roles") or [])]})
    return out


def _quarantined(snap):
    raw = snap.get("quarantine") or {}
    if isinstance(raw, dict):
        return {str(k): (v if isinstance(v, dict) else {"why": str(v) if v not in (True, None) else ""}) for k, v in raw.items()}
    out = {}
    for x in raw:
        if isinstance(x, dict) and x.get("role"):
            out[str(x["role"])] = x
        elif isinstance(x, str):
            out[x] = {}
    return out


def _idle(snap, now, counts, incidents, workers):
    busy, cap = int(snap.get("running") or 0), int(snap.get("cap") or 0)
    if busy >= cap:
        return []
    why = []

    def add(code, text, **kw):
        why.append({"code": code, "text": text} | kw)

    if snap.get("paused"):
        add("paused", "PAUSE is set: nothing new starts, not even your own tasks.")
    if snap.get("draining"):
        add("draining", "New office code is waiting: nothing new starts, and the office restarts when the running tasks finish.")
    so, oo = snap.get("signed_out"), snap.get("out_of_usage")
    if so:
        add("signed_out", clip(so.get("text") or "The Claude sign-in expired: nothing can run until it is renewed.", 220))
    if oo:
        add("out_of_usage", clip(oo.get("text") or "The plan has no usage left: nothing can run until it resets.", 220))
    for inc in incidents:
        who = len(inc["roles"])
        add("incident", inc["text"] + (f" ({who} worker{'s' if who != 1 else ''} affected, one incident)" if who else ""),
            incident=inc["id"])
    g = snap.get("gate") or {}
    if g and not g.get("open", True):
        add("gate", clip(g.get("why") or "The plan usage gate is closed", 200).rstrip(" .") + ". Your own tasks still run.")
    cool = sorted((w for w in snap.get("workers") or [] if (w.get("cooldown_until") or 0) > now),
                  key=lambda w: w["cooldown_until"])
    if cool:
        add("cooldown", "Cooling down after a run that ended at once or was blocked: "
            + ", ".join(f"{w['name']} ({duration(w['cooldown_until'] - now)} left)" for w in cool[:6]) + ".")
    swarm = [s for s in snap.get("swarms") or [] if s.get("state") == "waiting"]
    if swarm:
        n = sum(int(s.get("desks") or 0) for s in swarm)
        add("swarm", f"A swarm is holding {n} desk{'s' if n != 1 else ''} until its workers are free"
            + (": " + clip(swarm[0].get("why"), 100) if swarm[0].get("why") else "") + ".")
    nready, nblocked, nheld = counts["ready"]["n"], counts["blocked"]["n"], counts["held"]["n"]
    if nblocked and not nready and not why:
        ben = sum(1 for r in counts["blocked"]["items"] if r.get("kind") == "ben")
        add("backlogs_waiting", f"Every queued task is waiting on a condition ({nblocked}); none is ready"
            + (f", {ben} for your input." if ben else "."))
    if nheld and not nready:
        add("held", f"{nheld} queued task{'s' if nheld != 1 else ''} sit with held or cooling roles.")
    has_inbox = any(w.get("inbox") for w in snap.get("workers") or [])
    if not why and not nready and not nblocked and not nheld and not has_inbox and not snap.get("queue_total"):
        add("nothing_queued", "Nothing is queued: no backlog items, no tasks from you.")
    if not why and (nready or has_inbox):
        add("starting", "Work is ready; the next scheduler pass starts it.")
    return why


# ---------- health ----------

def _failed(w):
    return w.get("status") != "working" and (((w.get("last_result") or {}).get("ok") is False) or bool(w.get("error")))


def _health(snap, incidents, quar):
    folded = {r for inc in incidents for r in inc["roles"]}
    shared = bool(snap.get("signed_out") or snap.get("out_of_usage") or incidents)
    unhealthy = []
    for w in snap.get("workers") or []:
        rid = w.get("id")
        if rid in folded:
            continue                                    # one incident row speaks for every worker it touches
        why = w.get("held_why")
        if rid in quar:
            unhealthy.append({"role": rid, "name": w.get("name"), "kind": "quarantined",
                              "line": clip((quar[rid] or {}).get("why") or "Quarantined after repeated failures", 140)})
        elif w.get("held"):
            if shared and why in SHARED_HOLDS:
                continue                                # held because of the shared cause shown above
            unhealthy.append({"role": rid, "name": w.get("name"), "kind": "held",
                              "line": clip(w.get("error") or {"ben": "Held by you", "denials": "Held after repeated denials",
                                                              "not-plan": "Held: not on the plan account"}.get(why) or "Held", 140)})
        elif _failed(w) and not (shared and w.get("error") and not w.get("last_result")):
            lr = w.get("last_result") or {}
            unhealthy.append({"role": rid, "name": w.get("name"), "kind": "help desk",
                              "line": clip(w.get("error") or first_line(lr.get("text")) or "The last run failed", 140),
                              "t": lr.get("t")})
    # a shared cause (incident or sign-in or usage) explains failed last results too: drop help-desk rows then
    if shared:
        unhealthy = [u for u in unhealthy if u["kind"] != "help desk"]
    for u in unhealthy:
        u["open"] = _open("dog", rid=u["role"])
    rows = [{"id": i["id"], "text": i["text"], "since": i["since"], "until": i["until"],
             "workers": i["roles"]} for i in incidents]
    return {"ok": not (rows or unhealthy or snap.get("signed_out") or snap.get("out_of_usage")),
            "incidents": rows, "unhealthy": unhealthy,
            "signed_out": bool(snap.get("signed_out")), "out_of_usage": bool(snap.get("out_of_usage"))}


def _channel_name(kind):
    """A queue item with no owning worker: name the channel instead of showing nothing."""
    return {"email": "Email", "post": "Post", "comment": "Comment", "reddit": "Reddit"}.get(str(kind).lower(),
                                                                                        str(kind or "Draft").capitalize())


def _norm(text):
    """Lower case, words only: 'Ben starts the coupon plate.' and 'Ben starts the coupon plate' are one input."""
    return " ".join(re.findall(r"[a-z0-9]+", str(text or "").lower()))


# ---------- plan ----------

def _plan(snap, now):
    u, g = snap.get("usage") or {}, snap.get("gate") or {}
    pct, lim = u.get("pct"), u.get("limit")
    reset = _epoch(u.get("resets_at"))
    pace = u.get("pace") or None
    if pct is None:
        line = "Plan usage not read yet" + (f" ({clip(u.get('error'), 80)})" if u.get("error") else "")
    else:
        line = f"Weekly plan {pct:.0f}% used" + (f" of {lim}% allowed" if lim and lim < 100 else "")
        if reset:
            line += f", resets in {duration(reset - now)}" if reset > now else ", reset due"
        if pace:
            left = max(0.0, pace["budget"] - pace["used"])
            line += f". Today: {pace['used']:.1f}% of {pace['budget']:.1f}% used" + ("" if left else ", pacing gate closed")
    return {"line": line, "pct": pct, "limit": lim, "reset_at": reset, "pace": pace,
            "gate_open": bool(g.get("open", True)), "gate_why": g.get("why") or "", "error": u.get("error")}


# ---------- delivered ----------

def _delivered(snap, workers):
    out = []
    for d in (snap.get("done") or [])[:DELIVERED]:      # snapshot's done list is newest first
        pr = d.get("pr") or {}
        out.append({"id": d.get("id"), "role": d.get("role"), "name": _name(workers, d.get("role")), "t": d.get("t"),
                    "ok": d.get("ok") is not False,
                    "line": first_line(d.get("text")) or task_title(d.get("task")) or "Finished",
                    "task": task_title(d.get("task")), "pr": pr.get("number") or None,
                    "open": _open("dog", rid=d.get("role")) if d.get("role") else None})
    return out


# ---------- entry ----------

def build(snap, now=None):
    snap = snap or {}
    now = float(now if now is not None else snap.get("t") or 0)
    workers = {w.get("id"): w for w in snap.get("workers") or []}
    counts, _, _, _ = _backlogs(snap, now)
    incidents = _incidents(snap)
    quar = _quarantined(snap)
    busy = [{"id": w["id"], "name": w.get("name"), "task": task_title(w.get("task") or w.get("label")),
             "t": w.get("started"), "open": _open("dog", rid=w["id"])}
            for w in snap.get("workers") or [] if w.get("status") == "working"]
    if snap.get("manager_busy"):
        busy.append({"id": None, "name": "Manager", "task": "Reviewing a finished branch", "t": None, "open": None})
    return {
        "t": now,
        "needs_ben": _needs_ben(snap, workers),
        "running": {"busy": int(snap.get("running") or 0), "cap": int(snap.get("cap") or 0), "workers": busy},
        "idle_reasons": _idle(snap, now, counts, incidents, workers),
        "ready": counts["ready"], "blocked": counts["blocked"], "held": counts["held"],
        "health": _health(snap, incidents, quar),
        "plan": _plan(snap, now),
        "delivered_since": _delivered(snap, workers),
    }
