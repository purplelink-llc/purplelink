"""Pure helpers for scripts/yt-abtest.py (no browser, no network), so they can be tested with fixture text.

parse_report() reads the text of Studio's "A/B Test report" dialog (the dialog behind "View test report" in
the thumbnail's Options menu). Shape seen on finished tests:

    A/B Test report
    <headline>                        e.g. "Not enough impressions to declare a winner"
    <duration> <title> <channel> [<badge>] <share or —> "Watch time share" ["Set this option"]   (one per thumbnail)
    Test finished. Ran from October 14, 2026 at 3:08 PM to October 28, 2026 at 3:42 PM.

The thumbnails come in custom_1..3 order (slot 1 = A, 2 = B, 3 = C), the same slot order start() uses.
"""
import datetime as dt, os, re

SHARE_LINE = "Watch time share"
NOT_A_WINNER = re.compile(r"not enough|no winner|declare a winner|inconclusive|ineligib|stopped", re.I)
WINNER_WORD = re.compile(r"\b(winner|preferred|won)\b", re.I)
_DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"


def _date(s):
    try:
        return dt.datetime.strptime(s, "%B %d, %Y").date().isoformat()
    except ValueError:
        return None


def _pct(line):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%\s*", line)
    return float(m.group(1)) if m else None


def parse_report(text, slots=None):
    """Return {state, result, headline, winner, shares, options, ran_from, ran_to}.

    state: finished | running | stopped | unknown.  result: winner | inconclusive | stopped | None (not decided).
    slots: the custom_N numbers of the dialog's thumbnails in order (from the <img> srcs); default 1, 2, 3.
    A missing share ("—") is None. The winner is a letter A/B/C, or None."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    out = {"state": "unknown", "result": None, "headline": "", "winner": None, "shares": {}, "options": [],
           "ran_from": None, "ran_to": None}
    if "A/B Test report" not in lines:
        return out
    i = lines.index("A/B Test report")
    out["headline"] = lines[i + 1] if i + 1 < len(lines) else ""
    blocks, cur = [], []
    for l in lines[i + 2:]:
        if l == SHARE_LINE:
            blocks.append(cur)
            cur = []
        elif l in ("Set this option", "New test", "Done", "Thumbnail only") or l.startswith("Test finished") or l.startswith("Test running"):
            if l.startswith("Test finished") or l.startswith("Test running"):
                m = re.search(r"Ran from " + _DATE + r".*? to " + _DATE, l)
                if m:
                    out["ran_from"], out["ran_to"] = _date(m.group(1)), _date(m.group(2))
                out["state"] = "finished" if l.startswith("Test finished") else "running"
        else:
            cur.append(l)
    for n, b in enumerate(blocks):
        slot = slots[n] if slots and n < len(slots) else n + 1
        letter = "ABC"[slot - 1] if 1 <= slot <= 3 else "?"
        share = _pct(b[-1]) if b else None
        badge = [x for x in b[:-1] if re.fullmatch(r"(Now visible to all viewers|Winner|Preferred|Best performing)[^|]*", x, re.I)]
        out["options"].append({"slot": slot, "letter": letter, "share": share, "badge": badge[0] if badge else ""})
        out["shares"][letter] = share
    head = out["headline"]
    if re.match(r"Test running", head, re.I):
        out["state"] = "running"
        m = re.search(r"Estimated time remaining: ([^\n…]+)", text)
        out["remaining"] = m.group(1).strip() if m else None
    elif re.search(r"ineligib|stopped", head, re.I):
        out["state"], out["result"] = "stopped", "stopped"
    elif NOT_A_WINNER.search(head):
        out["result"] = "inconclusive"
    elif WINNER_WORD.search(head) or any(re.search(r"winner|preferred", o["badge"], re.I) for o in out["options"]):
        out["result"] = "winner"
        tagged = [o for o in out["options"] if re.search(r"winner|preferred", o["badge"], re.I)]
        if tagged:
            out["winner"] = tagged[0]["letter"]
        else:
            shared = [o for o in out["options"] if o["share"] is not None]
            if shared:
                out["winner"] = max(shared, key=lambda o: o["share"])["letter"]
    return out


TEST_DAYS = 14  # Studio's test length; finished reports read e.g. "Ran from December 7 ... to December 21"


def started_from_remaining(report, now):
    """Start date (ISO) of a running test, from its "Estimated time remaining: 11 days 3 hours" line, or None."""
    m = re.search(r"Estimated time remaining: ([^\n]+)", report or "")
    parts = re.findall(r"(\d+) (day|hour|minute)", m.group(1)) if m else []
    if not parts:
        return None
    left = dt.timedelta(**{unit + "s": int(n) for n, unit in parts})
    return (now + left - dt.timedelta(days=TEST_DAYS)).date().isoformat()


def parse_panel(text):
    """State from the thumbnail panel text beside the editor: running | results | none."""
    t = text or ""
    if re.search(r"\bRunning\b", t):
        return "running"
    if "Results ready" in t or "Ineligible" in t:
        return "results"
    return "none"


def match_entry(entries, report):
    """Pick the log entry (same video, already filtered) a report belongs to: the one whose `started` is the
    report's start date (or a day either side). None when there is no clear match."""
    if len(entries) == 1 and not report.get("ran_from"):
        return entries[0]
    if not report.get("ran_from"):
        return None
    d0 = dt.date.fromisoformat(report["ran_from"])
    best = [(abs((dt.date.fromisoformat(e["started"]) - d0).days), e) for e in entries]
    best = [b for b in best if b[0] <= 1]
    return min(best, key=lambda b: b[0])[1] if best else None


def clear_stale_profile_lock(profile_dir, in_use):
    """Remove Chrome's Singleton* links in profile_dir when in_use() (is any Chrome running with it) is False.
    Chrome refuses a profile whose lock names another host or a dead pid; a changed hostname does this.
    Returns True when something was removed. Only ever call it with the automation profile."""
    if in_use():
        return False
    removed = False
    for n in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        f = os.path.join(profile_dir, n)
        if os.path.islink(f):
            os.unlink(f)
            removed = True
    return removed
