"""Hourly digest (Ben 2026-12-13: "a digest is written each hour that is not sent to me but is stored for me to read
through later"). Plain grouping of one hour of log.jsonl, no model call. Written to
<home>/digest/hourly/YYYY-MM-DD/HH.json (what the page and the API read) and HH.md (the same, as text). Never pushed.
An hour with nothing in it writes nothing. Kept 30 days."""
import json
import re
import shutil
import time
from pathlib import Path

KEEP_DAYS = 30
ERROR_EVS = {"refused", "signed-out", "signed-in", "out-of-usage", "usage-back", "usage-limited", "ci-poll-error",
             "work-error", "poll-error", "usage-error", "unhold-after-signin", "account-change", "manager-precheck"}
PR_STATES = {"pr_open": "opened", "merged": "merged", "closed": "closed", "blocked": "blocked", "ci_failed": "CI failed",
             "waiting_ben": "waiting for Ben"}


def clip(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def first_line(text):
    for ln in str(text or "").splitlines():
        ln = re.sub(r"[*_`#>]+", "", ln).strip()
        if ln and not re.match(r"^(NEEDS BEN|RECOMMEND|WHY|OPTION|ASK-KIND|BRANCH|WORKTREE|PROPOSE)\b", ln):
            return ln
    return ""


def hour_key(t):
    return time.strftime("%Y-%m-%dT%H", time.localtime(t))


def hour_start(key):
    return time.mktime(time.strptime(key, "%Y-%m-%dT%H"))


SWARM_LABEL = {"fanout": "Fan-out", "best": "Best-of-N", "squad": "Squad"}


def build(key, events, done=(), waiting=None):
    """One hour -> {key, date, hour, runs, sections: [{title, lines: [{role, text, url}]}]}, or None when empty.
    events: that hour's log entries. done: Done-tray items (looked up by id for older done events without a task).
    waiting: {role: open question} to tell which asks are still open."""
    waiting = waiting or {}
    by_id = {d.get("id"): d for d in done}
    runs = sum(1 for e in events if e.get("ev") == "start")
    fin, prs, asks, perms, errs, ideas, swarms, claims = [], {}, [], [], {}, [], [], {}
    for e in events:
        ev, rid = e.get("ev"), e.get("role")
        if ev == "done":
            d = by_id.get(e.get("id")) or {}
            task = e.get("task") or d.get("task") or ""
            line = e.get("line") or first_line(d.get("text"))
            ok = e.get("ok", d.get("ok", True))
            # what was done, in one line: the reply's first line; the task only when there is no reply
            text = clip(line, 110) if line else clip(re.sub(r"^(Self-start|Approved by Ben[^:]*|The office allowed[^:]*"
                                                            r"\. Carry on with the task it blocked):\s*", "", task), 90)
            text += "" if ok else " (failed)"
            pr = e.get("pr") or d.get("pr")
            pr = pr.get("url") if isinstance(pr, dict) else pr      # the Done tray keeps {url, number, state}
            fin.append({"role": rid, "text": text or "finished a task", "url": pr if isinstance(pr, str) else None})
            q = e.get("needs_ben") or d.get("needs_ben")
            if q:
                settled = ("decided for you: " + clip(d["decided"].get("reply"), 60)) if d.get("decided") else \
                    "still open" if waiting.get(rid) == q else "answered by Ben" if d.get("status") in \
                    ("approved", "rejected", "followed-up") else "answered"
                asks.append({"role": rid, "text": f"{clip(q, 120)} ({settled})"})
        elif ev in ("manager-ship", "manager-pr") and e.get("pr"):
            st = PR_STATES.get(e.get("state"), e.get("state") or "updated")
            prs[e["pr"]] = {"role": e.get("role"), "text": f"PR {e['pr'].rsplit('/', 1)[-1]} {st}"
                            + (f": {clip(e.get('why'), 80)}" if e.get("why") else ""), "url": e["pr"]}
        elif ev == "ask-auto":
            asks.append({"role": rid, "text": f"{clip(e.get('q'), 110)} (decided for you: {clip(e.get('reply'), 60)})"})
        elif ev == "auto-perm":
            word = {"always": "allowed for good", "once": "allowed once", "deny": "refused", "ask": "left for you"}
            perms.append({"role": rid, "text": f"{e.get('grant') or e.get('pattern')} {word.get(e.get('decision'), e.get('decision'))}"
                          + (f": {clip(e.get('why'), 70)}" if e.get("why") else "")})
        elif ev == "perm-grant":
            perms.append({"role": rid, "text": f"You allowed {e.get('pattern')} "
                          + ("for good" if e.get("scope") == "role" else "once")})
        elif ev == "perm-deny":
            perms.append({"role": rid, "text": "You denied " + ", ".join(e.get("patterns") or [])})
        elif ev in ERROR_EVS or ev == "usage-limited":
            what = e.get("why") or e.get("error") or e.get("text") or ""
            if ev == "account-change":
                what = f"{e.get('old')} -> {e.get('new')}"
            if ev in ("unhold-after-signin", "usage-back") and e.get("roles"):
                what = (what + " " if what else "") + "released " + ", ".join(e["roles"])
            k = (ev, rid, clip(what, 90))
            errs[k] = errs.get(k, 0) + 1
        elif ev == "swarm-claim":
            claims[e.get("id")] = claims.get(e.get("id"), 0) + 1
        elif ev in ("swarm-start", "swarm-judge", "swarm-stop", "swarm-done"):
            shape = SWARM_LABEL.get(e.get("shape"), "Swarm")
            if ev == "swarm-start":
                text = f"{shape} started ({e.get('size')}, about {e.get('est')}x a task): {clip(e.get('task'), 80)}"
            elif ev == "swarm-judge":
                text = f"Judge picked try {e.get('winner')}: {clip(e.get('why'), 90)}" if e.get("winner") \
                    else f"Judge: {clip(e.get('why'), 90)}"
            elif ev == "swarm-stop":
                text = f"{shape} stopped: {clip(e.get('why'), 90)}"
            else:
                text = f"{shape} done: {e.get('runs')} runs, {e.get('mins')} min" \
                    + (f", {e.get('jobs')} branch{'es' if e.get('jobs') != 1 else ''} to review" if e.get("jobs") else "")
            swarms.append({"role": e.get("lead") or rid, "text": f"[{e.get('id')}] {text}"})
        elif ev == "idea":
            roles = e.get("roles") or []
            ideas.append({"role": None, "text": f"Idea {e.get('state') or 'routed'}"
                          + (f" to {', '.join(roles)}" if roles else "")})
    err_lines = [{"role": rid, "text": f"{ev}: {what}" + (f" (x{n})" if n > 1 else "")}
                 for (ev, rid, what), n in errs.items()]
    sections = [s for s in (
        {"title": "Finished", "lines": fin}, {"title": "Pull requests", "lines": list(prs.values())},
        {"title": "Asks", "lines": asks}, {"title": "Permissions", "lines": perms},
        {"title": "Errors and holds", "lines": err_lines}, {"title": "Ideas", "lines": ideas},
        {"title": "Swarms", "lines": swarms + [{"role": None, "text": f"[{k}] {n} task{'s' if n != 1 else ''} claimed"}
                                                for k, n in claims.items()]}) if s["lines"]]
    if not sections and not runs:
        return None
    return {"key": key, "date": key[:10], "hour": int(key[11:13]), "runs": runs, "sections": sections}


def to_md(h, names=None):
    names = names or {}
    out = [f"# {h['date']} {h['hour']:02d}:00", "", f"{h['runs']} run{'s' if h['runs'] != 1 else ''} started."]
    for s in h["sections"]:
        out += ["", f"## {s['title']}"]
        for ln in s["lines"]:
            who = names.get(ln.get("role"), ln.get("role"))
            out.append("- " + (f"{who}: " if who else "") + ln["text"] + (f" ({ln['url']})" if ln.get("url") else ""))
    return "\n".join(out) + "\n"


def root(home):
    return Path(home) / "digest" / "hourly"


def write(home, h, names=None):
    d = root(home) / h["date"]
    d.mkdir(parents=True, exist_ok=True)
    stem = d / f"{h['hour']:02d}"
    for suffix, body in ((".json", json.dumps(h, indent=1)), (".md", to_md(h, names))):
        tmp = stem.with_suffix(suffix + ".tmp")
        tmp.write_text(body)
        tmp.replace(stem.with_suffix(suffix))


def prune(home, keep_days=KEEP_DAYS, now=None):
    """Remove day folders older than keep_days. Only names shaped YYYY-MM-DD under digest/hourly are touched."""
    r = root(home)
    if not r.is_dir():
        return []
    cut = time.strftime("%Y-%m-%d", time.localtime((now or time.time()) - (keep_days - 1) * 86400))   # today counts
    gone = []
    for d in r.iterdir():
        if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name) and d.name < cut:
            shutil.rmtree(d)
            gone.append(d.name)
    return sorted(gone)


def read(home, since=None, limit=240):
    """Stored hours, newest first. since: an hour key or date (YYYY-MM-DD[THH]); only hours after it."""
    r = root(home)
    if not r.is_dir():
        return []
    out = []
    for day in sorted((d for d in r.iterdir() if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name)), reverse=True):
        for f in sorted(day.glob("[0-2][0-9].json"), reverse=True):
            key = f"{day.name}T{f.stem}"
            if since and key <= since:
                return out
            try:
                out.append(json.loads(f.read_text()))
            except (OSError, ValueError):
                continue
            if len(out) >= limit:
                return out
    return out
