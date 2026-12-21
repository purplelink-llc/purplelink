"""Routing and ownership for the office (Delphi round 1, plan item 4).

One capability registry, built from the role files, and one validator used by every path that hands work to a worker:
the idea router (autopilot.parse_routing), approved proposals (Office.proposal_action) and ASK/HANDOFF lines.

The registry is derived, not hand-kept. Per worker it holds an id, a name, aliases (name, id, title words), a `can`
list (keywords from the title, brief, shifts and queue jobs, plus an optional `can:` frontmatter line) and a `never`
list of outward actions the worker must not do (an optional `never:` frontmatter line, phrases such as "never upload,
post or send" in the brief, and the draft-only HIRE_LIMITS block). A task that needs an action on a worker's `never`
list is never given to that worker, however well the words match: the never-list beats similarity.

Pure Python, stdlib only, no I/O: Office passes in the roles and projects it already loaded.
"""
import re

# Outward actions a worker can be barred from. Each maps to the imperative verbs that ask for it.
CAPS = {
    "upload": r"upload|re-?upload",
    "post": r"post|tweet|cross-?post",
    "send": r"send|email|e-mail|dm|mail",
    "publish": r"publish|release|go live",
    "merge": r"merge",
    "signup": r"sign up|sign-up|signup|register|create an account",
    "spend": r"spend|buy|purchase|pay",
}
# What the draft-only HIRE_LIMITS block rules out for every worker that carries it.
DRAFT_NEVER = ("post", "publish", "send", "signup", "spend", "merge")

_VERB = {c: re.compile(rf"\b(?:{p})\b", re.I) for c, p in CAPS.items()}
# A clause that starts with the verb is an instruction to do it ("Upload the 3 videos"); "the upload checklist" or
# "a post-mortem" is not.
_LEAD = {c: re.compile(rf"^(?:please\s+|then\s+|also\s+)?(?:{p})(?![\w-])", re.I) for c, p in CAPS.items()}
_NEG = re.compile(r"\b(?:never|do not|don't|doesn't|does not|must not|cannot|can't|not|no|nothing|without|nor|instead of)\b",
                  re.I)
_NEVER_PHRASE = re.compile(r"\b(?:never|do not|don't|must not|cannot|can't|not allowed to)\b([^.;\n]*)", re.I)
_SPLIT_CLAUSE = re.compile(r",|\band\b|\bthen\b|\bbut\b|\bafter that\b", re.I)
_SPLIT_SENT = re.compile(r"[.;!?:\n]")
_WORD = re.compile(r"[a-z][a-z0-9+-]{2,}")
STOP = frozenset("""the and for with that this from are was will one all any not but you your its their they them our
into out about over under onto each more most some such than then when what which who how why can could should would
may might must shall has have had does did doing done make made making use used using work works worker workers task
tasks own role roles never always only also just like per via new old get got set see look looks write wrote draft drafts
drafting draft-only only notes note file files folder page pages branch branches ben ask asks team office daily weekly
monthly day week month year time times first next last long short high low open close before after while until
""".split())


def words(text):
    return [w for w in _WORD.findall(str(text or "").lower()) if w not in STOP]


def _caps_in(text):
    return {c for c, rx in _VERB.items() if rx.search(text)}


def derive_never(brief):
    """The outward actions a brief rules out: 'never upload, post or send ...', plus the draft-only limits."""
    brief = str(brief or "")
    out = set()
    if re.search(r"hard limits|draft[- ]only|draft only|nothing is posted", brief, re.I):
        out.update(DRAFT_NEVER)
    for m in _NEVER_PHRASE.finditer(brief):
        tail = m.group(1)
        if re.search(r"\bunless\b|\bwithout (?:asking|approval|ben)\b", tail, re.I):
            continue                               # a conditional rule, not a ban
        out |= _caps_in(tail)
    return out


def _listed(v):
    return [x.strip().lower() for x in re.split(r"[,|]", str(v or "")) if x.strip()]


def _canon(items):
    """Names in a can:/never: line -> canonical capability keys (unknown words are kept as plain keywords)."""
    out = set()
    for it in items:
        hit = next((c for c, rx in _VERB.items() if rx.fullmatch(it)), None)
        out.add(hit or it)
    return out


def build_registry(roles, projects=None):
    """roles: Office.roles ({id: parsed role}). -> {id: {id, name, title, aliases, can, never, projects, owns}}."""
    reg = {}
    for rid, r in (roles or {}).items():
        title = str(r.get("title") or "")
        never = derive_never(r.get("brief")) | _canon(_listed(r.get("never")))
        can_front = _canon(_listed(r.get("can")))
        never -= {c for c in can_front if c in CAPS and c not in _canon(_listed(r.get("never")))}
        kw = set(words(" ".join([title, r.get("name") or "", " ".join(r.get("shifts") or []),
                                 " ".join(r.get("queue_jobs") or []), str(r.get("brief") or "")[:1500]])))
        kw -= set(CAPS)
        aliases = {str(rid).lower(), str(r.get("name") or "").lower()} | {w for w in words(title) if len(w) > 3}
        aliases.discard("")
        mine = [p for p in (projects or {}).values() if rid in (p.get("members") or [])]
        reg[rid] = {"id": rid, "name": r.get("name") or rid, "title": title, "aliases": sorted(aliases),
                    "can": sorted(can_front), "never": sorted(never), "keywords": sorted(kw | can_front),
                    "projects": [p["id"] for p in mine],
                    "owns": [p["id"] for p in mine if str(p.get("owner") or "").lower() == str(rid).lower()]}
    return reg


def task_caps(text):
    """Outward actions the text asks a worker to carry out. Only an instruction counts (a clause that opens with the
    verb); a clause after never / do not / without, in the same sentence, is a ban, not a request, and sending
    something to Ben for review is the normal way a worker hands over."""
    out = set()
    for sent in _SPLIT_SENT.split(str(text or "")):
        neg = _NEG.search(sent)
        pos = 0
        for part in _SPLIT_CLAUSE.split(sent):
            start = sent.find(part, pos)
            pos = start + len(part)
            clause = part.strip(" \t-*()\"'`")
            if not clause or (neg and start >= neg.start()):
                continue
            for c, rx in _LEAD.items():
                if rx.match(clause):
                    if c == "send" and re.search(r"\b(?:ben|ceo|me)\b", clause, re.I):
                        continue
                    out.add(c)
    return out


def blocked(reg, rid, text):
    """Capabilities the text needs that this worker's never list rules out (empty = eligible)."""
    w = reg.get(rid)
    if not w:
        return ["not a worker"]
    return sorted(task_caps(text) & set(w["never"]))


def eligible(reg, rid, text):
    return rid in reg and not blocked(reg, rid, text)


def score(reg, rid, text):
    """How many of the worker's own keywords and aliases the text uses (similarity, used only among eligible workers)."""
    w = reg.get(rid)
    if not w:
        return 0
    have = set(words(text)) | {t for t in re.findall(r"[a-z0-9]+", str(text or "").lower())}
    n = len(have & set(w["keywords"])) + 2 * len(have & set(a for a in w["aliases"] if " " not in a))
    return n


def candidates(reg, text, exclude=()):
    """Eligible workers with a nonzero match, best first: [(score, rid)]."""
    out = [(score(reg, rid, text), rid) for rid in reg if rid not in exclude and eligible(reg, rid, text)]
    return sorted([x for x in out if x[0] > 0], key=lambda x: (-x[0], x[1]))


def unique_match(reg, text, exclude=()):
    """The one clear best eligible worker, or None when there is none or it is a toss-up."""
    c = candidates(reg, text, exclude)
    if c and c[0][0] >= 2 and (len(c) == 1 or c[0][0] > c[1][0]):
        return c[0][1]
    return None


def project_for(projects, text):
    """The one project whose name or id the text mentions, or None."""
    t = str(text or "").lower()
    hits = [p for p in (projects or {}).values()
            if str(p.get("id") or "").lower() in t or (p.get("name") and str(p["name"]).lower() in t)]
    return hits[0] if len(hits) == 1 else None


def resolve_owner(reg, text, *, pick=None, proposer=None, recipient=None, projects=None):
    """Who owns an approved proposal. Precedence: Ben's explicit pick (if eligible); the project owner; the proposed
    recipient (when the proposer named one); a unique registry match; otherwise nobody, and the card says to pick.
    The proposer gets no preference for having had the idea. -> {owner, why, by, options, error?}"""
    options = [rid for _, rid in candidates(reg, text)][:5]
    if pick:
        if pick not in reg:
            return {"owner": None, "why": f"no worker {pick!r}", "by": "invalid", "options": options,
                    "error": f"no worker {pick!r}"}
        b = blocked(reg, pick, text)
        if b:
            msg = f"{reg[pick]['name']} cannot take this: it needs {', '.join(b)}, which is on their never list"
            return {"owner": None, "why": msg, "by": "invalid", "options": options, "error": msg}
        return {"owner": pick, "why": "picked by Ben", "by": "ben", "options": options}
    pr = project_for(projects, text)
    if pr and pr.get("owner") in reg and eligible(reg, pr["owner"], text):
        return {"owner": pr["owner"], "why": f"owns the {pr.get('name') or pr['id']} project", "by": "project",
                "options": options}
    if recipient and recipient in reg and eligible(reg, recipient, text):
        return {"owner": recipient, "why": "named by the proposer and able to take it", "by": "recipient",
                "options": options}
    u = unique_match(reg, text)
    if u:
        return {"owner": u, "why": "the only worker whose role fits", "by": "match", "options": options}
    return {"owner": None, "why": "pick an owner", "by": "none", "options": options}


def validate_routes(reg, routes):
    """Keep the assignments whose worker can take the task. -> (kept, [(role, reason)])."""
    kept, rejected = [], []
    for r in routes:
        b = blocked(reg, r["role"], r["task"])
        if b:
            rejected.append((r["role"], f"{reg[r['role']]['name']} must never {'/'.join(b)}; "
                                        f"this task asks for it, so it was not assigned"))
        else:
            kept.append(r)
    return kept, rejected


def check_link(reg, target, text, kind="handoff"):
    """ASK/HANDOFF target check. -> ("ok", rid) | ("unknown", why) | ("blocked", why). Targets are ids, names or
    aliases that name exactly one worker; 'manager' and 'game-designer' name nobody."""
    t = str(target or "").strip().lower()
    hits = [rid for rid, w in reg.items() if t in (rid.lower(), str(w["name"]).lower())]
    if not hits:
        hits = [rid for rid, w in reg.items() if t in w["aliases"]]
    if len(hits) != 1:
        return "unknown", (f"no worker called {target!r}" if not hits else f"{target!r} names more than one worker")
    rid = hits[0]
    if kind == "handoff":
        b = blocked(reg, rid, text)
        if b:
            return "blocked", f"{reg[rid]['name']} must never {'/'.join(b)}; the handoff asks for it"
    return "ok", rid
