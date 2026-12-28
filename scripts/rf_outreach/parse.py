"""Read the markdown research lists (creators.md, creators-mobile.md, and the do-not-pitch prose in press.md,
curators.md and communities.md). Pure functions: text in, dicts out."""
import datetime as dt
import re

ROW_RE = re.compile(r"^\|\s*\d+\s*\|")
SPLIT_RE = re.compile(r"(?<!\\)\|")
ISO_RE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
REL_RE = re.compile(r"~?\s*(\d+)\s*(day|week|month)s?\s+ago", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
URL_RE = re.compile(r"https?://[^\s;,)>\]]+")
COMPARABLE = [
    "into the breach", "xcom", "x-com", "wildfrost", "tactical breach wizards", "mechabellum", "shardpunk",
    "advance wars", "battle brothers", "menace", "wargroove", "fire emblem", "jagged alliance", "chaos gate",
    "zero company", "chimera squad", "warhounds", "showgunners", "critical shift", "ghost justice", "dog in the machine",
    "chains of freedom", "wartales", "battletech", "unicorn overlord", "hexadome", "dunebound",
]


def split_row(line: str) -> list:
    cells = [c.strip() for c in SPLIT_RE.split(line.strip().strip("|"))]
    return cells


def fix_cell_count(cells: list, want: int = 10) -> list:
    """A few rows have an unescaped pipe inside the recent-coverage cell (index 4). Fold the extras back in."""
    if len(cells) <= want:
        return cells
    extra = len(cells) - want
    return cells[:4] + [" | ".join(cells[4:5 + extra])] + cells[5 + extra:]


def to_int(num: str, suffix: str) -> int:
    n = float(num.replace(",", ""))
    return int(n * {"k": 1000, "m": 1000000}.get(suffix.lower(), 1))


def parse_size(cell: str):
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*([KkMm])?\b", cell)
    if not m:
        return None, ""
    kind = "followers" if re.search(r"follower", cell, re.I) and not re.search(r"subscriber|subs\b|youtube", cell, re.I) else "subscribers"
    return to_int(m.group(1), m.group(2) or ""), kind


def parse_platforms(cell: str) -> list:
    out = []
    for m in re.finditer(r"(YouTube|Twitch)\s+(https?://[^\s;)]+)", cell):
        plat, url = m.group(1).lower(), m.group(2).rstrip(".,")
        h = re.search(r"(?:youtube\.com/@|twitch\.tv/|youtube\.com/(?:c|user)/)([A-Za-z0-9._\-]+)", url, re.I)
        if h:
            item = (plat, h.group(1), url)
            if item[:2] not in [(p, n) for p, n, _ in out]:
                out.append(item)
    return out


def deobfuscate(text: str) -> str:
    t = re.sub(r"\s*[\[(]\s*at\s*[\])]\s*", "@", text, flags=re.I)
    t = re.sub(r"\s*[\[(]\s*dot\s*[\])]\s*", ".", t, flags=re.I)
    t = re.sub(r"\b([A-Za-z0-9._\-]+) at ([A-Za-z0-9\-]+) dot ([A-Za-z]{2,})\b", r"\1@\2.\3", t)
    return t


AGENCY_RE = re.compile(r"agency|advertis|chinese business|nothing for general|do not use|not for (?:game|general)", re.I)


def contact_from(route: str):
    """(kind, value). Email wins; a contact form or site contact page is kind form; anything else is none."""
    if AGENCY_RE.search(route):
        return "none", ""   # an agency or advertising desk is not the creator's own route for game submissions
    t = deobfuscate(route)
    emails = EMAIL_RE.findall(t)
    emails = [e for e in emails if not e.lower().endswith(("@example.com",))]
    if emails:
        return "email", emails[0].lower().rstrip(".")
    low = route.lower()
    if re.search(r"none (found|published|in|to use)|no email|^none|not found", low) and "form" not in low:
        return "none", ""
    if re.search(r"contact form|submission form|site form|form:", low):
        u = URL_RE.search(route)
        return "form", u.group(0) if u else ""
    return "none", ""


def parse_items(cell: str, as_of: dt.date) -> list:
    """Dated coverage items from the recent-coverage cell: dicts with title, date, url."""
    items = []
    for seg in re.split(r";\s+", cell):
        d = ISO_RE.search(seg)
        url = re.search(r"(?:https?://)?(?:www\.)?youtube\.com/watch\?v=[\w\-]{6,}", seg)
        tm = re.search(r'"([^"]{3,140})"', seg)
        quoted = bool(tm)
        if tm:
            title = tm.group(1)
        else:
            title = seg.split(",")[0]
            title = re.sub(r"\s*\(.*?\)", "", title)
        title = re.sub(r"(?:https?://)?(?:www\.)?youtube\.com/\S*", "", title)
        title = title.replace("\\|", "|").strip(' .~')
        date = d.group(1) if d else None
        approx = False
        if not date:
            r = REL_RE.search(seg)
            if r:
                n, unit = int(r.group(1)), r.group(2).lower()
                date = (as_of - dt.timedelta(days=n * {"day": 1, "week": 7, "month": 30}[unit])).isoformat()
                approx = True   # good enough for the activity filter, never printed as a fact
        if title and (date or url):
            u = url.group(0) if url else ""
            if u and not u.startswith("http"):
                u = "https://" + u
            items.append({"title": title, "date": date, "url": u, "quoted": quoted, "approx": approx})
    return items


def comparable_games(text: str) -> list:
    low = text.lower()
    return [g for g in COMPARABLE if g in low]


def list_as_of(text: str) -> dt.date:
    m = re.search(r"(?:Research date:|read|Last article =.*?on)\s*(20\d\d-\d\d-\d\d)", "\n".join(text.splitlines()[:60]))
    if m:
        return dt.date.fromisoformat(m.group(1))
    ds = ISO_RE.findall(text)
    return dt.date.fromisoformat(max(ds)) if ds else dt.date.today()


def parse_creator_rows(text: str, source: str) -> list:
    as_of = list_as_of(text)
    section, out = "", []
    for line in text.splitlines():
        if line.startswith("#"):
            section = line.strip("# ").strip().lower()
            continue
        if not ROW_RE.match(line):
            continue
        cells = fix_cell_count(split_row(line))
        if len(cells) != 10:
            continue
        num, name, plat, size, recent, lang, route, fit, ai, notes = cells
        plats = parse_platforms(plat)
        if not plats:
            continue
        # YouTube first when both exist; Twitch-only rows stay Twitch.
        plats.sort(key=lambda p: 0 if p[0] == "youtube" else 1)
        platform, handle, url = plats[0]
        sz, szk = parse_size(size)
        items = parse_items(recent, as_of)
        dates = [i["date"] for i in items if i["date"]]
        fm = re.match(r"\s*(\d)", fit)
        ckind, cval = contact_from(route)
        kind = "wave1" if "wave 1" in section else "wave2" if "wave 2" in section else "mobile" if "mobile" in source else "list"
        out.append({
            "source": source, "list_kind": kind, "name": name, "platform": platform, "handle": handle, "url": url,
            "size": sz, "size_kind": szk, "language": re.split(r"[ (]", lang.strip().lower())[0] if lang.strip() else "",
            "last_active": max(dates) if dates else None, "list_as_of": as_of.isoformat(),
            "contact_kind": ckind, "contact_route": cval, "list_fit": int(fm.group(1)) if fm else 0,
            "ai_note": ai, "notes": " ".join([fit, notes]), "raw_coverage": recent, "items": items,
            "games": comparable_games(recent), "raw_row": line,
        })
    return out


def parse_extra_leads(text: str, source: str) -> list:
    """Bullets under Long shots and Additional leads: name and first channel URL only. They carry no usable contact
    in the lists, so they are counted and never drafted."""
    section, out = "", []
    for line in text.splitlines():
        if line.startswith("#"):
            section = line.strip("# ").strip().lower()
            continue
        if not line.startswith("- "):
            continue
        kind = "longshot" if section.startswith("long shots") else "lead" if section.startswith("additional leads") else None
        if not kind:
            continue
        u = re.search(r"https://www\.(youtube)\.com/@([A-Za-z0-9._\-]+)", line) or re.search(r"https://www\.(twitch)\.tv/([A-Za-z0-9._\-]+)", line)
        if not u:
            continue
        name = re.split(r"[:(,]", line[2:])[0].strip()
        out.append({"source": source, "list_kind": kind, "name": name, "platform": u.group(1), "handle": u.group(2),
                    "url": u.group(0), "size": None, "size_kind": "", "language": "", "last_active": None,
                    "list_as_of": list_as_of(text).isoformat(), "contact_kind": "none", "contact_route": "",
                    "list_fit": 0, "ai_note": "", "notes": line[:300], "raw_coverage": "", "items": [], "games": [], "raw_row": line})
    return out


def parse_do_not_pitch(text: str) -> list:
    """(name, handle_or_empty) from the table under the 'Do not pitch' heading."""
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("#"):
            on = "do not pitch" in line.lower()
            continue
        if on and line.startswith("|") and not line.startswith("|---") and not re.match(r"\|\s*Name\b", line):
            cells = split_row(line)
            if len(cells) >= 2 and cells[0]:
                h = re.search(r"(?:youtube\.com/@|twitch\.tv/)([A-Za-z0-9._\-]+)", cells[1])
                out.append((cells[0].strip("* "), h.group(1) if h else ""))
    return out


def parse_prose_suppressions(press: str, curators: str, communities: str) -> list:
    """Names and URLs of outlets, curators and communities that state a no-AI position or catalogue AI games."""
    out = []
    in_find = False
    for line in press.splitlines():
        if line.startswith("#"):
            in_find = "ai-policy findings" in line.lower()
            continue
        if in_find:
            m = re.match(r"- ([A-Z][A-Za-z0-9' ]+?)(?:: | discards| says| publish)", line)
            if m and not m.group(1).startswith("Not checked"):
                out.append(("name", m.group(1).strip(), "press.md no-AI finding"))
    sec4 = False
    for line in curators.splitlines():
        if line.startswith("#"):
            sec4 = line.startswith("## 4.")
            continue
        if sec4:
            for m in re.finditer(r"([A-Z][A-Za-z0-9_.?' ]+?) \([\d,]+(?: followers)?, (https?://[^\s)]+|/\d+/)", line):
                out.append(("name", m.group(1).strip(), "curators.md section 4 AI-flag curator"))
            if "stated no-AI intake policy" in line:
                for m in re.finditer(r"([A-Z][A-Za-z0-9' ]+?) \(([^)\s]+)\)", line.split("(skip):", 1)[-1]):
                    out.append(("name", m.group(1).strip(), "curators.md no-AI intake policy"))
    risk = False
    for line in communities.splitlines():
        if line.startswith("#"):
            risk = "ai art risk" in line.lower()
            continue
        if risk:
            for m in re.finditer(r"\br/[A-Za-z0-9_]+", line):
                out.append(("name", m.group(0), "communities.md AI art risk"))
    return out
