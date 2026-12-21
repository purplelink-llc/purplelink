"""Shared outage breaker for the office (2026-12-16, Delphi build item 6).

On 2026-12-15 six workers failed at start for hours on one cause that was not theirs, and the office kept starting
them every five minutes. This module tells a shared outage from one worker's own fault.

  * fingerprint(): an instant failure (no output, under a second) reduced to exit code + error text with timestamps,
    ids and paths stripped. Worker-specific noise must not make two copies of one failure look different.
  * Two DIFFERENT workers with the same fingerprint within WINDOW_S seconds open ONE incident. Every start on the
    incident's engines pauses 10 minutes (or until a known usage reset), then ONE probe start runs. A failed probe
    backs off 10 / 20 / 40 / 60 minutes; a clean run on the engine closes the incident. A Codex incident does not
    stop Claude workers and the other way round, unless the same failure shows on both engines.
  * The same fingerprint three times in a row on one worker, with no other worker failing since the streak began,
    quarantines that worker: its backlog keeps its items and nothing but Ben starts it. A role-file change, a message
    from Ben or a clean run lifts it. Failures that belong to an incident never count toward quarantine.

No Office import and no file access except stat() of the role file the caller names: the daemon passes plain values
in and logs the events that come back. Callers hold the office lock; the class is not thread safe by itself.
"""
import hashlib
import os
import re
import time

WINDOW_S = 120                    # two workers failing alike within this make an incident
QUARANTINE_AFTER = 3              # same fingerprint in a row on one worker, nobody else failing
INSTANT_MS = 1000                 # a failure faster than this with no output is a startup failure
BACKOFF_S = (600, 1200, 2400, 3600)    # pause, then the wait after each failed probe
PROBE_STALE_S = 900               # a probe that never reported back stops blocking the next one
RECENT_KEEP_S = 3600
MAX_RESET_AHEAD_S = 8 * 86400     # a "reset" further off than this is not a usage reset
KEEP_CLOSED = 20

_STRIP = [
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:z|[+-]\d{2}:?\d{2})?", re.I), " "),
    (re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b"), " "),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), " id "),
    (re.compile(r"(?:~|\.{0,2})(?:/[^\s/'\"`,;)]+(?: [^\s/'\"`,;)]+(?=/))?)+/?"), " path "),   # a folder may hold a space
    (re.compile(r"\b[a-z]:\\[^\s'\"]+", re.I), " path "),
    (re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{8,}\b", re.I), " id "),
    (re.compile(r"\d{3,}"), " n "),
]


def normalize(text):
    s = str(text or "").lower()
    for rx, sub in _STRIP:
        s = rx.sub(sub, s)
    s = re.sub(r"\s+", " ", s)
    return re.sub(r"(?:\bpath\b ?){2,}", "path ", s).strip()[:300]


def fingerprint(engine, code, ms, out_tokens, text, ok=False):
    """-> {"key", "engine", "code", "sample"} for an instant startup failure, else None (a clean run, a slow failure
    or one that produced output is not a startup failure and is never grouped)."""
    if ok or out_tokens or (ms is not None and ms >= INSTANT_MS):
        return None
    sample = normalize(text)
    key = hashlib.sha1(f"{code}|{sample}".encode()).hexdigest()[:12]
    return {"key": key, "engine": engine or "claude", "code": code, "sample": sample}


def role_mtime(role):
    try:
        return os.stat(role.get("path") or "").st_mtime
    except OSError:
        return None


class Health:
    def __init__(self, incidents=None, quarantine=None):
        inc = incidents if isinstance(incidents, dict) else {}
        self.open = [dict(i) for i in inc.get("open") or []]
        self.closed = list(inc.get("closed") or [])[-KEEP_CLOSED:]
        self.recent = list(inc.get("recent") or [])
        self.streaks = dict(inc.get("streaks") or {})
        self.seq = int(inc.get("seq") or 0)
        self.quarantine = {k: dict(v) for k, v in (quarantine or {}).items()}
        for i in self.open:              # no run survives a restart, so no probe is still out
            i["probing"] = False

    def export(self):
        return ({"open": self.open, "closed": self.closed[-KEEP_CLOSED:], "recent": self.recent,
                 "streaks": self.streaks, "seq": self.seq}, self.quarantine)

    def snapshot(self, t=None):
        """Additive view for /api/state: incidents (open first, newest first) and the quarantine."""
        t = time.time() if t is None else t
        rows = [dict(i, state="open", paused_for=max(0, round(i["paused_until"] - t))) for i in reversed(self.open)]
        rows += [dict(i, state="closed") for i in reversed(self.closed[-5:])]
        return {"incidents": rows, "quarantine": {k: dict(v) for k, v in self.quarantine.items()}}

    # --- lookups ---
    def _incident(self, engine):
        for i in self.open:
            if engine in i["engines"]:
                return i
        return None

    def blocked(self, engine, t=None):
        """True while a start on this engine would be refused (paused, or a probe is still out). Does not claim."""
        t = time.time() if t is None else t
        i = self._incident(engine)
        if not i:
            return False
        if t < i["paused_until"]:
            return True
        return bool(i.get("probing") and t - i.get("probe_t", 0) < PROBE_STALE_S)

    def admit(self, rid, engine, mtime=None, claim=True, t=None):
        """May a non-Ben start of this worker go ahead? -> (ok, events). With claim, a start after the pause takes
        the single probe slot. Ben's own tasks never call this."""
        t = time.time() if t is None else t
        ev = []
        q = self.quarantine.get(rid)
        if q:
            if mtime is not None and q.get("mtime") is not None and mtime != q["mtime"]:
                ev += self.unquarantine(rid, "role-file-change", t)
            else:
                return False, ev
        i = self._incident(engine)
        if not i:
            return True, ev
        if self.blocked(engine, t):
            return False, ev
        if claim:
            i.update(probing=True, probe_rid=rid, probe_t=t)
            ev.append({"ev": "incident-probe", "id": i["id"], "role": rid, "engine": engine,
                       "probe": i["probe_fails"] + 1})
        return True, ev

    def release(self, engine, rid):
        """A claimed probe that found nothing to start."""
        i = self._incident(engine)
        if i and i.get("probing") and i.get("probe_rid") == rid:
            i["probing"] = False

    # --- outcomes ---
    def note_run(self, rid, engine, ok, fp=None, t=None, reset_at=None, mtime=None):
        """One finished run. fp is fingerprint() of it (None for a clean run or a failure that is not a startup
        failure). -> list of log events."""
        t = time.time() if t is None else t
        engine = engine or "claude"
        ev = []
        if ok:
            self.streaks.pop(rid, None)
            if rid in self.quarantine:
                ev += self.unquarantine(rid, "clean-run", t)
            for i in [i for i in self.open if engine in i["engines"]]:
                self.open.remove(i)
                i.update(state="closed", t_close=t)
                self.closed.append(i)
                ev.append({"ev": "incident-close", "id": i["id"], "engines": i["engines"], "roles": i["roles"],
                           "fingerprint": i["key"], "after_s": round(t - i["t_open"]), "probes": i["probe_fails"] + 1,
                           "by": rid})
            return ev
        inc = self._incident(engine)
        if inc and inc.get("probing") and inc.get("probe_rid") == rid:
            inc["probe_fails"] += 1
            delay = BACKOFF_S[min(inc["probe_fails"], len(BACKOFF_S) - 1)]
            inc.update(probing=False, paused_until=max(t + delay, self._reset(t, reset_at)))
            ev.append({"ev": "incident-backoff", "id": inc["id"], "role": rid, "engine": engine,
                       "probe_fails": inc["probe_fails"], "paused_until": round(inc["paused_until"])})
        if fp is None:
            return ev
        key = fp["key"]
        self.recent = [r for r in self.recent if t - r["t"] < RECENT_KEEP_S]
        self.recent.append({"t": t, "rid": rid, "engine": engine, "key": key})
        known = next((i for i in self.open if i["key"] == key), None)
        if known:                                 # one more victim of a known incident: no quarantine, ever
            self.streaks.pop(rid, None)
            if rid not in known["roles"]:
                known["roles"].append(rid)
            if engine not in known["engines"]:    # the same failure on the other engine: a common launcher fault
                known["engines"].append(engine)
                ev.append({"ev": "incident-update", "id": known["id"], "engines": known["engines"], "role": rid})
            return ev
        peers = [r for r in self.recent if r["key"] == key and r["rid"] != rid and t - r["t"] <= WINDOW_S]
        if peers:
            ev += self._open_incident(key, fp, rid, engine, peers, t, reset_at)
            return ev
        s = self.streaks.get(rid)
        if s and s["key"] == key:
            s["n"] += 1
        else:
            s = self.streaks[rid] = {"key": key, "n": 1, "t0": t, "engine": engine}
        s["t"] = t
        others = any(r["rid"] != rid and r["engine"] == engine and r["t"] >= s["t0"] - WINDOW_S for r in self.recent)
        if s["n"] >= QUARANTINE_AFTER and rid not in self.quarantine and not others:
            self.quarantine[rid] = {"t": t, "key": key, "engine": engine, "n": s["n"], "mtime": mtime,
                                    "code": fp.get("code"), "sample": fp.get("sample")}
            ev.append({"ev": "quarantine", "role": rid, "engine": engine, "fingerprint": key, "runs": s["n"],
                       "sample": fp.get("sample")})
        return ev

    def _reset(self, t, reset_at):
        return reset_at if reset_at and t < reset_at <= t + MAX_RESET_AHEAD_S else 0

    def _open_incident(self, key, fp, rid, engine, peers, t, reset_at):
        roles = sorted({rid, *(p["rid"] for p in peers)})
        engines = sorted({engine, *(p["engine"] for p in peers)})
        self.seq += 1
        inc = {"id": f"inc-{int(t)}-{self.seq}", "key": key, "sample": fp.get("sample"), "code": fp.get("code"),
               "engines": engines, "roles": roles, "t_open": t, "paused_until": max(t + BACKOFF_S[0],
                                                                                    self._reset(t, reset_at)),
               "probe_fails": 0, "probing": False}
        self.open.append(inc)
        ev = [{"ev": "incident-open", "id": inc["id"], "roles": roles, "engines": engines, "fingerprint": key,
               "sample": inc["sample"], "paused_until": round(inc["paused_until"])}]
        for r in roles:                      # these failures were the outage's, not their own
            self.streaks.pop(r, None)
            q = self.quarantine.get(r)
            if q and q.get("key") == key:
                ev += self.unquarantine(r, "incident", t)
        return ev

    def unquarantine(self, rid, why, t=None):
        q = self.quarantine.pop(rid, None)
        self.streaks.pop(rid, None)
        if not q:
            return []
        return [{"ev": "unquarantine", "role": rid, "why": why, "after_s": round((t or time.time()) - q["t"])}]
