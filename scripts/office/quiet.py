"""Quiet backlog (2026-12-14): the overnight log showed 201 of 310 runs ending in under 15 s, about a third of the
night's plan usage. A worker took a conditional item ("Draft X once the tester's handoff is recorded"), saw the
condition unmet, ended in seconds with a NEXT line re-adding a near-copy, and came back minutes later.

Pure helpers the office uses: spotting a waiting item and its condition, the file
paths a condition names, near-duplicate task text, and a result that says the worker is blocked or waiting.
"""
import re

COOLDOWN_S = 2 * 3600       # a role whose run ended at once, or blocked, takes no backlog or self-start for 2 h
SHORT_S = 30                # a run shorter than this (start to result) did nothing useful
DEDUPE_S = 24 * 3600        # NEXT and backlog adds are compared with what the role added or ran in this window
RECHECK_S = 24 * 3600       # a waiting item is re-checked at most once a day without a trigger
DUP_OVERLAP = 0.8

_COND_WORDS = r"(?:as soon as|on or after|once|when|after|until)"
# "once more", "once again", "at once", "once a day": not a condition
_NOT_COND = re.compile(r"\bonce\s+(?:more|again|a\s+(?:day|week|month|night)|per|daily|weekly)\b|\bat\s+once\b", re.I)
_LEAD = re.compile(r"^\W*" + _COND_WORDS + r"\b\s*(.+?)(?:,\s+|;\s+|:\s+|\s+then\s+|$)", re.I)
_INNER = re.compile(r"(?:,\s*|\s)(?:once|as soon as)\s+(?!more\b|again\b|a\s+(?:day|week)\b)(.+?)(?:,?\s+then\s+|[;.]\s|$)", re.I)

_STOP = set("""a an the and or of to in on at for with by from into onto as is are be been was were it its this that these
those then than so if not no do does did done your you my me i we our us their them they he she his her once when after
until soon same one two""".split())

BLOCKED = re.compile(
    r"\b(?:i'?m |i am |still |is |are |remains? |stays? )?blocked\b"
    r"|\bstill (?:waiting|can'?t|cannot|isn'?t|aren'?t|hasn'?t|haven'?t|not)\b"
    r"|\bwaiting (?:for|on) \w"
    r"|\bcondition (?:isn'?t|is not|hasn'?t been|has not been) met\b"
    r"|\bnothing (?:has )?changed\b"
    r"|\bsame (?:answer|result) as (?:before|last time)\b"
    r"|\bhasn'?t (?:run|landed|happened|been (?:recorded|deployed|merged))(?: yet)?\b"
    r"|\bi (?:haven'?t|have not) (?:done|drafted|run|started|written) (?:this|it|that|anything)\b", re.I)


def condition(text):
    """The condition a task waits on ('the tester hands off a built box'), or None for a task to do now."""
    s = " ".join(str(text or "").split())
    if not s or _NOT_COND.sub("", s) != s and not re.search(_COND_WORDS, _NOT_COND.sub("", s), re.I):
        return None
    t = _NOT_COND.sub(" ", s)
    m = _LEAD.match(t)
    if m and (len(m.group(1).split()) >= 2 or re.search(r"\d", m.group(1))):
        return m.group(1).strip(" .")[:300]
    m = _INNER.search(t)
    if m and len(m.group(1).split()) >= 2:
        return m.group(1).strip(" .")[:300]
    m = _TRAIL_TIME.search(t)               # "Check the export run after 04:33 on 2026-12-15, then summarise"
    if m:
        return m.group(1).strip(" .")[:300]
    return None


_TRAIL_TIME = re.compile(r"\b((?:on or after|not before|after|until)\s+(?:\d{1,2}:\d\d\s*(?:am|pm)?\s*(?:on\s+)?)?"
                         r"20\d\d-\d\d-\d\d(?:[T ]\d\d:\d\d)?)", re.I)

PATH = re.compile(r"`([^`\s]+/[^`\s]*|[^`\s]+\.[A-Za-z0-9]{1,6})`|(?<![\w/.~-])((?:~/|\./)?[\w.-]+/[\w./-]+)")


def paths(cond):
    """Files or folders a condition names (backticked or slash paths): their appearing or changing wakes the item."""
    out = []
    for a, b in PATH.findall(cond or ""):
        p = (a or b).rstrip(".,;:)")
        if p and "://" not in p and p not in out and not re.fullmatch(r"\d+/\d+", p):
            out.append(p)
    return out[:6]


def tokens(text):
    words = re.findall(r"[a-z0-9][a-z0-9'_./-]*", str(text or "").lower())
    words = [w.strip("'.") for w in words]
    return {w for w in words if w and w not in _STOP and (len(w) > 2 or w.isdigit())}


def near_dup(a, b, overlap=DUP_OVERLAP):
    """Two task texts say the same thing: their content words overlap by `overlap` of the shorter one, and they name
    the same numbers (so 'at Heat 3' and 'at Heat 9' stay two tasks)."""
    ta, tb = (x if isinstance(x, set) else tokens(x) for x in (a, b))
    if not ta or not tb:
        return False
    num = lambda t: {w for w in t if any(c.isdigit() for c in w)}      # 3, 02-22, rf07, v1.2: all must match
    if num(ta) != num(tb):
        return False
    both = len(ta & tb)
    return both / min(len(ta), len(tb)) >= overlap and both / max(len(ta), len(tb)) >= 0.6   # not a short subset


def blocked(text):
    """A result that says the worker could not go on (blocked, still waiting, nothing changed)."""
    head = "\n".join(str(text or "").splitlines()[:6])     # the opening lines say it; later lines quote history
    return bool(BLOCKED.search(head))


DATE = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")


def date_of(cond):
    """'on or after 2027-01-22' -> that day's local midnight (epoch), so the item sleeps until then."""
    import datetime as dt
    m = DATE.search(cond or "")
    if not m or not re.match(r"^\W*(?:on or after|after|from|on)?\s*\d", cond.strip()):
        return None
    try:
        return dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).timestamp()
    except ValueError:
        return None


# ---------- structured waits (2026-12-16) ----------
# A wait used to be a text condition re-checked daily and woken by any role finishing anything: 105 of every 1,000
# starts were a check that found nothing (Remy's "04:33 on 2026-12-15" 40 times, Mabel's CSV, Iris's allowlist).
# parse_wait() reads a condition into {kind, at, ben, roles, paths, words}; ready() and wakes() decide, from that
# alone and with no model call, when the item may run again. Legacy string waits are parsed on the fly.
import datetime as _dt
import hashlib

LADDER_S = (6 * 3600, 24 * 3600, 72 * 3600)   # unknown waits: re-check after 6 h, 24 h, 72 h, then park
FILE_GAP_S = 15 * 60                          # a named file that keeps changing re-wakes an item at most this often
FILE_TRIES = 5                                # after this many checks that found nothing, a changed file wakes it once a day
FILE_SLOW_S = 24 * 3600
_OWN_FILES = {"backlog.md", "notes.md", "codex-system.md", "backlog-archive.jsonl"}    # the office and its workers rewrite these at every run


def own_file(name):
    """A file in a worker's folder that is bookkeeping, not news: a wait on that folder ignores it."""
    return name.startswith(".") or name in _OWN_FILES or name.endswith((".tmp", ".bak", ".backlog.md"))
KINDS = ("time", "ben", "handoff", "file", "unknown")

_BEN = re.compile(
    r"\bben(?:'s|’s)?\b|\bconfirm(?:s|ed|ation)?\b|\bapprov\w*|\ballow-?list\w*|\bsign(?:s|ed)?[ -]?in\b"
    r"|\bhis (?:answer|reply|decision|ok|yes|go-ahead)\b|\bCSV\b|\b(?:payout|bank|statement)s? (?:export|list|file)\b",
    re.I)
_GENERIC = set("""handoff handoffs hands hand answers answer answered replies reply result results recorded records record
confirm confirms confirmed message messages says sent sends send delivers delivered finishes finished done ready lands
about""".split())
_TIME_WORD = re.compile(r"(?:on or after|not before|after|from|until|starting|on)\s*(?:\d{1,2}:\d\d\s*(?:am|pm)?\s*(?:on\s+)?)?$", re.I)
_STAMP = re.compile(r"(?:\b(\d{1,2}):(\d\d)\s*(am|pm)?\s*(?:on\s+)?)?\b(20\d\d)-(\d\d)-(\d\d)"
                    r"(?:[T ](\d\d):(\d\d)(?::\d\d)?(Z|[+-]\d\d:?\d\d)?)?", re.I)


def time_of(cond, tz=None):
    """The moment a condition sleeps until, as an epoch: 'on or after 2027-01-22' (local midnight), '04:33 on
    2026-12-15', '2026-12-20T09:00'. A date that is only mentioned ('ended 2026-12-14') does not count."""
    s = " ".join(str(cond or "").split())
    for m in _STAMP.finditer(s):
        lead = s[:m.start()].rstrip()
        if lead and not _TIME_WORD.search(lead + " "):
            continue                                  # a date merely mentioned, not a moment to wait for
        try:
            y, mo, d = int(m.group(4)), int(m.group(5)), int(m.group(6))
            hh, mm = 0, 0
            if m.group(1):
                hh, mm = int(m.group(1)), int(m.group(2))
                if (m.group(3) or "").lower() == "pm" and hh < 12:
                    hh += 12
                if (m.group(3) or "").lower() == "am" and hh == 12:
                    hh = 0
            elif m.group(7):
                hh, mm = int(m.group(7)), int(m.group(8))
            zone = m.group(9)
            if zone:
                off = _dt.timezone.utc if zone.upper() == "Z" else _dt.timezone(
                    _dt.timedelta(hours=int(zone[:3]), minutes=int(zone[-2:]) * (-1 if zone[0] == "-" else 1)))
                return _dt.datetime(y, mo, d, hh, mm, tzinfo=off).timestamp()
            return _dt.datetime(y, mo, d, hh, mm, tzinfo=tz).timestamp()
        except ValueError:
            continue
    return None


def _word_re(word):
    return re.compile(r"(?<![\w])" + re.escape(word) + r"(?:'s|’s)?(?![\w])", re.I)


def parse_wait(cond, roles=None, self_id=None):
    """A wait as a dict: kind (time|ben|handoff|file|unknown), at (epoch or None), ben (Ben may be what it waits on),
    roles (ids of roles it names), paths, words (key words a named role's result must mention)."""
    if isinstance(cond, dict):
        spec = dict(cond)
        spec.setdefault("kind", "unknown")
        for k, v in (("at", None), ("ben", False), ("roles", []), ("paths", []), ("words", [])):
            spec.setdefault(k, v)
        return spec
    s = " ".join(str(cond or "").split())
    named = []
    for rid, name in (roles or {}).items():
        if rid == self_id or rid == "ben" or str(name).lower() == "ben":
            continue
        if any(_word_re(x).search(s) for x in {rid, str(name)} if x):
            named.append(rid)
    at = time_of(s)
    ben = bool(_BEN.search(s))
    paths = paths_of(s)
    if at is not None:
        kind = "time"
    elif named:
        kind = "handoff"
    elif ben:
        kind = "ben"
    elif paths:
        kind = "file"
    else:
        kind = "unknown"
    skip = {w for x in named for w in tokens((roles or {}).get(x, "")) | tokens(x)} | _GENERIC | {"ben"}
    words = sorted({w[:-2] if w.endswith("'s") else w for w in tokens(s)} - skip)
    words = [w for w in words if not w[0].isdigit() and "/" not in w][:8]
    return {"kind": kind, "at": at, "ben": ben, "roles": named, "paths": paths, "words": words}


def paths_of(cond):
    return paths(cond)


def sig(text):
    """Short token of a task's text: a parked item stays parked until its text is edited."""
    return hashlib.sha1(" ".join(str(text or "").split()).encode()).hexdigest()[:8]


def parked(it):
    return bool(it.get("wpark")) and it.get("wpark") == sig(it.get("text"))


def ready(spec, it, now_ts, fp_changed=False):
    """May a waiting item run now? Only a wake, its time, a changed file, or its backoff slot says yes."""
    checked = float(it.get("wait") or it.get("t") or 0)
    at = spec.get("at")
    if at is not None and now_ts < at:
        return False                                  # a dated item sleeps until its moment, whatever else happens
    if parked(it):
        return bool(it.get("woke"))                   # parked: only Ben's message or edit wakes it
    if it.get("woke"):
        return True
    if at is not None and checked < at:
        return True                                   # its time came: the first check
    wn = int(it.get("wn") or 0)
    gap = 0 if wn == 0 else FILE_GAP_S if wn < FILE_TRIES else FILE_SLOW_S
    if spec.get("paths") and fp_changed and now_ts - checked >= gap:
        return True
    if spec.get("kind") in ("ben", "handoff", "file"):
        return False                                  # known dependency: nothing but its own event
    return now_ts - checked >= LADDER_S[min(wn, len(LADDER_S) - 1)]


def unchanged(spec, it):
    """A check came back WAITING: the item's new counters {wn, park}. A time item's first check after its moment is
    free (the thing it waited for may land minutes later); the 6 h slot follows."""
    wn = int(it.get("wn") or 0)
    checked = float(it.get("wait") or it.get("t") or 0)
    at = spec.get("at")
    if not (at is not None and checked < at):
        wn += 1
    polled = spec.get("kind") in ("unknown", "time")
    return {"wn": wn, "park": polled and wn >= len(LADDER_S)}


def wakes(spec, source, frm=None, text="", now_ts=0.0):
    """Does news of this `source` wake a waiting item? ben: Ben's message or answer; handoff: a co-worker's
    handoff/ask/reply (frm); result: a finished run of `frm` whose text names the item's key words; trigger."""
    at = spec.get("at")
    if at is not None and now_ts < at:
        return False
    kind = spec.get("kind")
    if source == "ben":
        return bool(spec.get("ben")) or kind in ("unknown", "time")
    if source == "handoff":
        return kind == "unknown" or (kind == "handoff" and frm in (spec.get("roles") or []))
    if source == "trigger":
        return kind == "unknown"
    if source == "result":
        if kind != "handoff" or frm not in (spec.get("roles") or []):
            return False
        words = spec.get("words") or []
        if not words:
            return True
        got = tokens(text)
        hit = sum(1 for w in words if w in got or (len(w) >= 5 and any(g.startswith(w[:5]) for g in got)))
        return hit >= min(2, len(words))
    return False
