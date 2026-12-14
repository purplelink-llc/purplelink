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
    return None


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
