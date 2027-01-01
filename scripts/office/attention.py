"""Notification broker (office-delphi plan item 3): raising a hand is not the same as pushing Ben's phone.

Classes
  urgent   immediate push, once per fingerprint: out of plan usage, signed out, a customer-facing incident
           (paid-but-undelivered, stripe / webhook / license words), an open health incident, or an ASK-KIND: ben
           ask whose text carries a real deadline (today, by <time>, before <date>).
  digest   an ordinary NEEDS BEN / permission / hold / squad-plan ask. No immediate push. At each notification
           window (default 09:00,13:00,17:00,21:00 local) ONE push "N things need you: ..." is sent, only when the
           set holds something the last digest did not, and never when empty.
  routine  an ask the 20-minute auto-answer will settle. Never pushed. If it is still open well after that time (the
           auto-answer is off or refused it) it is promoted to digest.
  page     outward drafts and anything else Ben approves on the page. Never pushed.

Nights (attn_quiet, default 22:00-08:00): only a customer problem or a deadline that is hours away rings. Every other
urgent event waits and joins the first digest of the morning.

Where it goes: `app` (the Office on the iPhone's home screen) first, `send` (ntfy) when the app did not take it. The app's
text stands on a lock screen, so it names the worker and the kind, never the question.

state["attn"] keeps one decision per fingerprint (normalized text + role): id, role, text, cls, reason, raised_at,
notified_at, resolved. A re-raised identical question keeps its identity and is not pushed again.

This module decides and records. Sending goes through the `send` callable the Office passes in (autopilot.push), so a
test can run it with a fake clock and a fake phone. Nothing here approves, answers or resolves anything outward: a
resolution recorded here is bookkeeping about a question that is already gone from the page.
"""
import datetime as dt
import hashlib
import json
import re
import threading
import time

import autopilot as ap

DEFAULT_WINDOWS = "09:00,13:00,17:00,21:00"
WINDOW_GRACE_S = 90 * 60        # a window the office slept through is skipped, not sent hours late
PROMOTE_GRACE_S = 10 * 60       # a routine ask still open this long after its auto-answer time goes to the digest
KEEP_RESOLVED_S = 7 * 86400
MAX_ITEMS = 400
DEFAULT_QUIET = "22:00-08:00"
ASK_CLASSES = ("urgent", "digest", "routine", "page")

# Words that make a question a customer-facing incident, not a preference.
CUSTOMER = re.compile(r"paid[- ]but[- ]undelivered|undelivered|\bstripe\b|\bwebhooks?\b|licen[sc]e[- ]?(?:key|delivery|email|server)s?"
                      r"|\bcheckout\b.{0,30}\b(?:broken|down|failing|fails|error)|\bcustomers?\b.{0,40}\b(?:cannot|can't|unable|never got|did not get|didn't get)",
                      re.I)
_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?"
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
DEADLINE = re.compile(
    r"\b(?:today|tonight|this (?:morning|afternoon|evening)|asap|within \d+ ?(?:hours?|hrs?|minutes?|mins?)"
    rf"|by (?:\d{{1,2}}(?::\d{{2}})? ?(?:am|pm)\b|\d{{1,2}}:\d{{2}}\b|noon|midnight|eod|end of (?:the )?day|tomorrow|{_DAY}\b)"
    rf"|before (?:\d{{4}}-\d{{2}}-\d{{2}}|{_MONTH} \d{{1,2}}\b|\d{{1,2}}/\d{{1,2}}\b|noon|midnight|tomorrow|{_DAY}\b))",
    re.I)

# a deadline that cannot wait for the morning
SOON = re.compile(r"\b(?:today|tonight|this morning|asap|within \d+ ?(?:hours?|hrs?|minutes?|mins?)"
                  r"|(?:by|before) (?:\d{1,2}(?::\d{2})? ?(?:am|pm)\b|\d{1,2}:\d{2}\b|noon|midnight))", re.I)


def normalize(text):
    s = re.sub(r"^\s*needs ben:\s*", "", str(text or "").strip(), flags=re.I)
    s = re.sub(r"[^a-z0-9 ]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()[:400]


def fingerprint(role, text):
    return hashlib.sha1(f"{role}|{normalize(text)}".encode()).hexdigest()[:16]


def has_deadline(text):
    return bool(DEADLINE.search(str(text or "")))


def classify(source, text, ask_kind=None, recommend=None, ctx=""):
    """-> (class, reason). source: ask | perm | hold | plan | draft | incident | system."""
    if source == "draft":
        return "page", "outward drafts wait on the page"
    blob = f"{text or ''} {ctx or ''}"
    if source in ("incident", "system"):
        return "urgent", source
    if source == "ask":
        ok, _ = ap.can_autoresolve(ask_kind, text, recommend)
        if ok:
            return "routine", "the auto-answer settles it"
    if CUSTOMER.search(blob):
        return "urgent", "customer"
    if source == "ask" and ask_kind == "ben" and has_deadline(blob):
        return "urgent", "deadline"
    return "digest", "ordinary"


def parse_windows(spec):
    """"09:00,13:00" (or a list) -> sorted [(h, m)]; bad entries are dropped; none left -> the default four."""
    parts = spec if isinstance(spec, (list, tuple)) else str(spec or "").split(",")
    out = set()
    for p in parts:
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(p))
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            out.add((int(m.group(1)), int(m.group(2))))
    return sorted(out) or parse_windows(DEFAULT_WINDOWS)


def is_quiet(spec, t):
    """"22:00-08:00" -> is t inside it, local time. Empty or "off": never; anything unreadable: the default."""
    if str(spec).strip().lower() in ("", "off", "none", "false"):
        return False
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*", str(spec))
    if not m:
        return is_quiet(DEFAULT_QUIET, t)
    a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
    cur = dt.datetime.fromtimestamp(t)
    at = cur.hour * 60 + cur.minute
    return a <= at < b if a <= b else at >= a or at < b


def names(rows):
    """The workers behind these rows, once each: "Juno, Theo and Ash"."""
    who = list(dict.fromkeys(it.get("name") or it["role"] for it in rows))
    if len(who) > 4:
        return f"{', '.join(who[:3])} and {len(who) - 3} others"
    return " and ".join(x for x in (", ".join(who[:-1]), who[-1]) if x)


SYSTEM_TITLE = {"signed-out": "The office is signed out", "out-of-usage": "The plan is used up",
                "incident": "Work has stopped for some workers", "idle": "Nothing is running"}


def app_title(it):
    """What a lock screen may show about one item: who and what kind, never the words of it."""
    name, src = it.get("name") or it["role"], it.get("src")
    if src == "system":
        return SYSTEM_TITLE.get(it.get("reason"), "The office needs a look")
    return {"perm": f"{name} needs a permission", "hold": f"{name} is on hold",
            "plan": f"{name} has a plan ready"}.get(src, f"{name} has a question")


def app_frag(it):
    """Where a tap on that alert lands."""
    src = it.get("src")
    if src == "system":
        return "overview"
    if src == "plan":
        return "swarm=" + str(it.get("token") or "").partition(":")[2]
    return f"dog={it['role']}" if src == "hold" else f"card={it['role']}"


def latest_window(spec, t):
    """-> (key, epoch) of the newest window at or before t, local time."""
    wins = parse_windows(spec)
    cur = dt.datetime.fromtimestamp(t)
    for back in (0, 1):
        day = (cur - dt.timedelta(days=back)).replace(second=0, microsecond=0)
        for h, m in reversed(wins):
            at = day.replace(hour=h, minute=m)
            if at <= cur:
                return at.strftime("%Y-%m-%d %H:%M"), at.timestamp()
    return None, 0


def one_line(role_name, text, limit=110):
    s = re.sub(r"\s+", " ", re.sub(r"^\s*needs ben:\s*", "", str(text or ""), flags=re.I)).strip()
    return f"{role_name}: {ap.clip(s, limit)}"


class Broker:
    """state: the dict that lives at office.state["attn"] (mutated in place; call `save` to persist it).
    cfg: callable -> the autopilot config dict. send(title, body, priority, click) -> bool. log(**fields).
    link(frag) -> URL or None. save(): persist (called outside the broker's lock).
    app(title, body, frag) -> True when the phone app has it, so `send` is not needed. waiting() -> decisions open."""

    def __init__(self, state, cfg, send, log, link=lambda frag: None, save=lambda: None, clock=time.time,
                 app=lambda title, body, frag: False, waiting=lambda: 0):
        self.app, self.waiting = app, waiting
        self.state, self.cfg, self.send, self.log, self.link, self.save, self.clock = state, cfg, send, log, link, save, clock
        self.lock = threading.RLock()
        self.state.setdefault("items", {})
        self.state.setdefault("last_digest", None)     # {"fps": [...], "t": epoch, "window": key}
        self.state.setdefault("last_window", None)

    def load(self, saved):
        """Adopt a saved state["attn"] (old state files have none)."""
        with self.lock:
            self.state.clear()
            self.state.update(saved if isinstance(saved, dict) else {})
            self.state.setdefault("items", {})
            self.state.setdefault("last_digest", None)
            self.state.setdefault("last_window", None)

    def dump(self):
        with self.lock:
            return json.loads(json.dumps(self.state))

    # --- config ---
    def batching(self):
        return bool(self.cfg().get("attn_batch", True))

    def windows(self):
        return self.cfg().get("attn_windows") or DEFAULT_WINDOWS

    def quiet(self):
        spec = self.cfg().get("attn_quiet")
        return is_quiet(DEFAULT_QUIET if spec is None else spec, self.clock())

    def _waits(self, it):
        """True when this urgent item keeps until the morning digest. Said once, it stays so for the item."""
        if it.get("waits"):
            return True
        if not self.quiet() or it["reason"] == "customer" or (it["reason"] == "deadline" and SOON.search(it["text"])):
            return False
        it["waits"] = True
        self.log(ev="push-quiet", role=it["role"], id=it["id"], reason=it["reason"])
        return True

    def _to_app(self, title, body, frag):
        try:
            return bool(self.app(title, body, frag))
        except Exception as ex:          # the other way still works
            self.log(ev="push-app-error", error=type(ex).__name__)
            return False

    def _left(self):
        n = self.waiting()
        return f"{n} decision{'s are' if n != 1 else ' is'} waiting." if n else "Tap to open the office."

    # --- raising ---
    def _register(self, fp, role, name, text, cls, reason, token, src):
        t = self.clock()
        it = self.state["items"].get(fp)
        fresh = it is None
        if it is None:
            it = {"id": fp, "fp": fp, "role": role, "name": name, "text": ap.clip(str(text), 600), "cls": cls,
                  "reason": reason, "src": src, "token": token, "raised_at": round(t, 1), "notified_at": None,
                  "resolved": None, "count": 1, "last_raised": round(t, 1)}
            self.state["items"][fp] = it
        else:                                   # same question again: same identity, nothing new to say
            it["count"] = it.get("count", 1) + 1
            it["last_raised"], it["token"], it["name"] = round(t, 1), token, name
            if it.get("resolved"):
                it["resolved"], it["reopened"] = None, it.get("reopened", 0) + 1
                it.pop("waits", None)
                if src == "system":                 # a new episode (signed out again) is news again
                    it["notified_at"] = None
            if ASK_CLASSES.index(cls) < ASK_CLASSES.index(it["cls"]) and not it.get("notified_at"):
                it["cls"], it["reason"] = cls, reason          # a re-raise that turned urgent is still news
        return it, fresh

    def hand(self, role, name, text, source="ask", ask_kind=None, recommend=None, ctx="", token=None, title=None,
             click_frag=None):
        """A worker raised its hand. -> {"id", "cls", "action"} with action push | batched | duplicate | silent."""
        fp = fingerprint(role, text)
        if not self.batching():          # switch off: the old behaviour, a push for every raised hand
            with self.lock:
                it, _ = self._register(fp, role, name, text, "urgent", "attn_batch off", token or fp, source)
            return self._push(it, "legacy", title or f"Office: {name} has a question", text, click_frag, record=False)
        cls, reason = classify(source, text, ask_kind, recommend, ctx)
        with self.lock:
            it, fresh = self._register(fp, role, name, text, cls, reason, token or fp, source)
            cls, reason = it["cls"], it["reason"]
            already = bool(it.get("notified_at"))
        if cls == "urgent":
            if already:
                self.save()
                return {"id": fp, "cls": cls, "action": "duplicate"}
            return self._push(it, f"urgent:{reason}", title or f"Office: {name} needs you now", text, click_frag)
        if cls == "digest" and (fresh or it.get("reopened")):
            self.log(ev="push-batched", role=role, id=fp, reason=reason)
        self.save()
        return {"id": fp, "cls": cls, "action": ("batched" if cls == "digest" else "duplicate" if not fresh else "silent")}

    def urgent(self, reason, key, title, body, click_frag=None, role="office", name="office"):
        """A system-level urgent event (signed out, out of usage, an open incident). Once per live key."""
        fp = fingerprint(role, f"{reason} {key}")
        if not self.batching():
            ok = self.send(title, body, "high", self.link(click_frag) if click_frag else None)
            self.log(ev="push", role=role, ok=ok, why=f"urgent:{reason}")
            return {"id": fp, "cls": "urgent", "action": "push"}
        with self.lock:
            it, fresh = self._register(fp, role, name, f"{title}: {body}", "urgent", reason, f"sys:{reason}:{key}", "system")
            if it.get("notified_at"):
                it = None
        if it is None:
            self.save()
            return {"id": fp, "cls": "urgent", "action": "duplicate"}
        return self._push(it, f"urgent:{reason}", title, body, click_frag)

    def _push(self, it, why, title, body, click_frag, record=True):
        """Claim the item first (so two racing callers push once), then send."""
        with self.lock:
            if record:
                if it.get("notified_at"):
                    return {"id": it["id"], "cls": it["cls"], "action": "duplicate"}
                if self._waits(it):
                    self.save()
                    return {"id": it["id"], "cls": it["cls"], "action": "waits"}
                it["notified_at"] = round(self.clock(), 1)
            link = self.link(click_frag or ("hq" if it["role"] == "office" else f"dog={it['role']}"))
        text = ap.clip(str(body), 300)
        ok = self._to_app(app_title(it), self._left(), app_frag(it)) \
            or self.send(title, text + ("\nTap to open." if link else "\nOpen the office page."), "high", link)
        self.log(ev="push", role=it["role"], ok=ok, why=why, id=it["id"])
        self.save()
        return {"id": it["id"], "cls": it["cls"], "action": "push"}

    # --- resolving (bookkeeping only) ---
    def resolve(self, role, text, how):
        fp = fingerprint(role, text)
        with self.lock:
            it = self.state["items"].get(fp)
            if not it or it.get("resolved"):
                return False
            it["resolved"] = {"t": round(self.clock(), 1), "how": how}
        self.save()
        return True

    def reconcile(self, live_tokens):
        """Items whose question is no longer open on the page are resolved; routine asks left open past the
        auto-answer time are promoted to the digest. Old resolved items are pruned."""
        t, changed = self.clock(), False
        mins = self.cfg().get("ask_autoresolve_min", 20)
        with self.lock:
            for it in self.state["items"].values():
                if not it.get("resolved") and it.get("token") not in live_tokens:
                    it["resolved"] = {"t": round(t, 1), "how": "gone"}
                    changed = True
                elif it["cls"] == "routine" and not it.get("resolved") and \
                        (mins is None or mins < 0 or t - it["raised_at"] >= (mins * 60 + PROMOTE_GRACE_S)):
                    it["cls"], it["reason"] = "digest", "still open after the auto-answer time"
                    changed = True
            for fp in [fp for fp, it in self.state["items"].items()
                       if it.get("resolved") and t - it["resolved"]["t"] > KEEP_RESOLVED_S]:
                del self.state["items"][fp]
                changed = True
            if len(self.state["items"]) > MAX_ITEMS:
                for fp in sorted(self.state["items"], key=lambda f: self.state["items"][f]["raised_at"])[:len(self.state["items"]) - MAX_ITEMS]:
                    if self.state["items"][fp].get("resolved"):
                        del self.state["items"][fp]
                changed = True
        if changed:
            self.save()

    def sync_incidents(self, incidents):
        """Health's open incidents (state["incidents"]: a dict or list of dicts) are urgent, once each."""
        rows = list((incidents or {}).values()) if isinstance(incidents, dict) else list(incidents or [])
        live = set()
        for r in rows:
            if not isinstance(r, dict) or r.get("closed") or r.get("closed_at") or r.get("status") in ("closed", "resolved"):
                continue
            key = str(r.get("id") or r.get("key") or r.get("title") or r.get("why") or "")[:80]
            if not key:
                continue
            live.add(f"sys:incident:{key}")
            self.urgent("incident", key, f"Office incident: {ap.clip(str(r.get('title') or key), 80)}",
                        str(r.get("text") or r.get("why") or r.get("title") or key), click_frag="hq")
        return live

    # --- the digest ---
    def pending(self):
        with self.lock:
            rows = [it for it in self.state["items"].values() if not it.get("resolved")
                    and (it["cls"] == "digest" or (it.get("waits") and not it.get("notified_at")))]
        rows.sort(key=lambda it: (0 if it.get("src") == "ask" else 1, it["raised_at"]))
        return rows

    def tick(self, live_tokens=None, incidents=None):
        """Called about once a minute. -> the digest dict that was pushed, or None."""
        if live_tokens is not None:
            live = set(live_tokens)
            if self.batching():
                live |= self.sync_incidents(incidents)
            self.reconcile(live)
        if not self.batching():
            return None
        t = self.clock()
        key, at = latest_window(self.windows(), t)
        if not key or key == self.state.get("last_window"):
            return None
        with self.lock:
            self.state["last_window"] = key
            if t - at > WINDOW_GRACE_S:        # slept through it: wait for the next one
                rows = []
            else:
                rows = self.pending()
            last = set((self.state.get("last_digest") or {}).get("fps") or [])
            send = bool(rows) and any(it["fp"] not in last for it in rows)
        if not send:
            self.save()
            return None
        n = len(rows)
        lines = [one_line(it.get("name") or it["role"], it["text"]) for it in rows[:3]]
        more = f"\nand {n - 3} more" if n > 3 else ""
        link = self.link("inbox")
        body = f"{n} thing{'s' if n != 1 else ''} need{'s' if n == 1 else ''} you: " + "; ".join(lines) + more
        title = f"Office: {n} thing{'s' if n != 1 else ''} need{'s' if n == 1 else ''} you"
        mine = [it for it in rows if it.get("src") != "system"]
        sys1 = [it for it in rows if it.get("src") == "system"]
        if n == 1:
            app = (app_title(rows[0]), self._left(), app_frag(rows[0]))
        elif mine:
            app = (f"{len(mine)} question{'s' if len(mine) != 1 else ''} for you",
                   " ".join([f"From {names(mine)}."] + [app_title(it) + "." for it in sys1[:1]] + [self._left()]), "inbox")
        else:
            app = (app_title(sys1[0]), " ".join(app_title(it) + "." for it in sys1[1:3]) or self._left(), "overview")
        ok = self._to_app(*app) \
            or self.send(title, body + ("\nTap to open the inbox." if link else "\nOpen the office page."), "default", link)
        with self.lock:
            if ok:
                for it in rows:
                    it["notified_at"] = it.get("notified_at") or round(t, 1)
                self.state["last_digest"] = {"fps": [it["fp"] for it in rows], "t": round(t, 1), "window": key}
        self.log(ev="push", role="office", ok=ok, why="digest", n=n)
        self.log(ev="push-digest", n=n, ok=ok, window=key, ids=[it["id"] for it in rows][:20])
        self.save()
        return {"n": n, "ok": ok, "window": key, "body": body}

    def summary(self):
        """The additive /api/state key: what is waiting, what was pushed, when the next window opens."""
        with self.lock:
            items = [it for it in self.state["items"].values() if not it.get("resolved")]
            last = self.state.get("last_digest") or {}
            by = {c: sum(1 for it in items if it["cls"] == c) for c in ASK_CLASSES}
            oldest = min((it["raised_at"] for it in items if it["cls"] in ("digest", "urgent")), default=None)
            return {"batch": self.batching(), "windows": ",".join(f"{h:02d}:{m:02d}" for h, m in parse_windows(self.windows())),
                    "open": by, "oldest_ben_age_s": round(self.clock() - oldest) if oldest else None,
                    "last_digest_t": last.get("t"), "last_window": self.state.get("last_window")}
