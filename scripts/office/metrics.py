#!/usr/bin/env python3
"""Office accounting: an offline report from log.jsonl, and the one rule that labels a finished run.

  python3 scripts/office/metrics.py --hours 72 [--log PATH] [--roles DIR ...] [--json]

Per role (every role file, zero-activity roles included): top-level starts, swarm-member starts and results counted
separately, ok/failed, instant failures (under 1 s, no output tokens), waiting and unchanged results, NEEDS BEN,
pushes, median run seconds, median run_in. Swarm-member runs never add to the lead's own ok/failed/done counts.
A duplicate terminal event (same event, role, time and id) counts once. A field a line does not carry stays unknown
(shown as "-"), never zero.

classify() is also used by office.py: the done and result log lines carry `kind` (one of KINDS) and `top`.
Read-only: it never writes under the office home. Stdlib only.
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import quiet as qt  # noqa: E402

HOME = Path.home() / ".purplelink" / "office"
KINDS = ("delivered", "waiting", "blocked", "needs_ben", "failed", "nothing", "status")

_WAITING = re.compile(r"^\W*WAITING:|\bstill waiting\b", re.I | re.M)
_NEEDS = re.compile(r"NEEDS BEN\s*:", re.I)
_NOTHING = re.compile(r"NOTHING TO DO", re.I)
_STATUS = re.compile(r"\bis running\b|\bI'?ll report\b|\bI will report\b", re.I)
_BRANCH = re.compile(r"^\W*BRANCH:", re.I | re.M)


def classify(text, ok=True):
    """Label one finished run from its reply: delivered|waiting|blocked|needs_ben|failed|nothing|status."""
    text = str(text or "")
    if _WAITING.search(text):
        return "waiting"
    if _NEEDS.search(text):
        return "needs_ben"
    if not ok:
        return "failed"
    if _NOTHING.search(text):
        return "nothing"
    if _STATUS.search(text) and not _BRANCH.search(text):
        return "status"
    if qt.blocked(text):
        return "blocked"
    return "delivered"


def role_ids(dirs=None):
    """Every role id from the role files (front matter `id:`, else the file name)."""
    ids = []
    for d in dirs or (HERE / "roles", HOME / "roles"):
        for p in sorted(Path(d).glob("*.md")) if Path(d).is_dir() else []:
            try:
                body = p.read_text(errors="replace")
            except OSError:
                continue
            head = body.split("---", 2)[1] if body.startswith("---") and body.count("---") >= 2 else ""
            m = re.search(r"^id:\s*(\S+)", head, re.M)
            rid = m.group(1) if m else p.stem
            if rid not in ids:
                ids.append(rid)
    return ids


def read_log(path):
    out = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("ev"):
                    out.append(e)
    except OSError:
        pass
    return out


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _blank():
    return {"starts_top": 0, "starts_swarm": 0, "fresh_starts": 0, "results_top": 0, "results_swarm": 0,
            "ok": 0, "failed": 0, "instant_fail": 0, "waiting": 0, "unchanged": 0, "needs_ben": 0, "pushes": 0,
            "kinds": {k: 0 for k in KINDS}, "run_s": [], "run_in": []}


def build(events, roles=(), hours=72.0, now=None):
    """Counts per role over the last `hours` hours of events (all of them when hours is falsy)."""
    now = time.time() if now is None else now
    lo = now - hours * 3600 if hours else 0
    seen, evs = set(), []
    for e in sorted((e for e in events if _num(e.get("t")) is not None and e["t"] >= lo), key=lambda x: x["t"]):
        key = (e.get("ev"), e.get("role"), e.get("t"), e.get("id"), e.get("session"))
        if e.get("ev") in ("result", "done", "start") and key in seen:
            continue                               # a duplicate terminal event counts once
        seen.add(key)
        evs.append(e)
    rows = {r: _blank() for r in roles}
    # A legacy start has no `top`: it was a swarm member when the next result of that role names a swarm.
    open_start, legacy_swarm_start = {}, set()
    for i, e in enumerate(evs):
        rid = e.get("role")
        if e.get("ev") == "start" and "top" not in e:
            open_start[rid] = i
        elif e.get("ev") == "result" and rid in open_start:
            if e.get("top") is False or (e.get("swarm") and "top" not in e):
                legacy_swarm_start.add(open_start[rid])
            open_start.pop(rid, None)
    swarm_result_t = {(e.get("role"), e.get("t")) for e in evs if e.get("ev") == "result"
                      and (e.get("top") is False or (e.get("swarm") and "top" not in e))}
    for i, e in enumerate(evs):
        ev, rid = e.get("ev"), e.get("role")
        if rid is None or ev not in ("start", "result", "done", "push", "wait-unchanged"):
            continue
        r = rows.setdefault(rid, _blank())         # a role with log lines but no role file (retired) still shows
        if ev == "start":
            top = e["top"] if "top" in e else i not in legacy_swarm_start
            r["starts_top" if top else "starts_swarm"] += 1
            r["fresh_starts"] += 1 if e.get("fresh") else 0
        elif ev == "result":
            top = e["top"] if "top" in e else not e.get("swarm")
            if not top:
                r["results_swarm"] += 1
                continue
            r["results_top"] += 1
            r["ok" if e.get("ok") else "failed"] += 1
            ms, out = _num(e.get("ms")), e.get("run_out", e.get("out_tokens"))
            if ms is not None:
                r["run_s"].append(ms / 1000)
                if ms < 1000 and not e.get("ok") and not out:
                    r["instant_fail"] += 1
            if _num(e.get("run_in")) is not None:
                r["run_in"].append(e["run_in"])
        elif ev == "done":
            top = e["top"] if "top" in e else (rid, e.get("t")) not in swarm_result_t
            if not top:
                continue
            kind = e.get("kind")
            if kind not in KINDS:                  # a legacy line: label it from what it kept
                kind = "needs_ben" if e.get("needs_ben") else classify(e.get("line"), e.get("ok", True))
            r["kinds"][kind] += 1
            r["waiting"] += kind == "waiting"
            r["needs_ben"] += kind == "needs_ben"
        elif ev == "wait-unchanged":
            r["unchanged"] += 1
        elif ev == "push":
            r["pushes"] += 1
    out = {}
    for rid, r in rows.items():
        r = dict(r)
        r["median_run_s"] = round(statistics.median(r.pop("run_s")), 1) if r["run_s"] else None
        r["median_run_in"] = int(statistics.median(r.pop("run_in"))) if r["run_in"] else None
        out[rid] = r
    return out


COLS = (("role", None), ("top", "starts_top"), ("swm", "starts_swarm"), ("fresh", "fresh_starts"), ("swm res", "results_swarm"),
        ("ok", "ok"), ("fail", "failed"), ("inst", "instant_fail"), ("wait", "waiting"), ("unch", "unchanged"),
        ("ben", "needs_ben"), ("push", "pushes"), ("med s", "median_run_s"), ("med in", "median_run_in"))


def render(rows, hours):
    table = [[c for c, _ in COLS]]
    for rid in sorted(rows):
        table.append([rid] + [("-" if rows[rid][k] is None else str(rows[rid][k])) for _, k in COLS[1:]])
    w = [max(len(r[i]) for r in table) for i in range(len(COLS))]
    lines = [f"Office accounting, last {hours:g} h ({len(rows)} roles)"]
    lines += ["  ".join(c.ljust(w[i]) if i == 0 else c.rjust(w[i]) for i, c in enumerate(r)) for r in table]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--hours", type=float, default=72)
    ap.add_argument("--log", default=str(HOME / "log.jsonl"))
    ap.add_argument("--roles", action="append", help="a role folder (repeatable); default: repo roles + home roles")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = build(read_log(a.log), role_ids(a.roles), a.hours)
    print(json.dumps(rows, indent=1, sort_keys=True) if a.json else render(rows, a.hours))
    return 0


if __name__ == "__main__":
    sys.exit(main())
