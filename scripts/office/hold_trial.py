"""Trial of a narrower hold rule for worker ideas (Ben 2026-12-31). It labels held ideas and starts nothing.

The live rule (autopilot.proposal_screen) holds an idea for any word on its list. This one holds it for what it would
do: an outward or final step, a live account, money, a key, a safety rule, a running job, a claim, or a decision from
Ben; and for any title that does not open with work that ends on a branch or in notes. Words alone miss some phrasings,
so the deny list, the branch review and Ben's approval of outward items stay the real limits.

Count the trial: python3 scripts/office/hold_trial.py
"""
import json
import re
import sys
from pathlib import Path

END = 1799989200      # 2027-01-15 00:00 in New York: labels and counting stop, the office goes on as before
I = re.I
QUOTED = re.compile(r"`[^`]*`|\"[^\"]*\"|“[^”]*”")
NEGATED = re.compile(r"\b(?:nothing|no|not|never|without|instead of|stops?|can't|cannot|doesn't|don't)\b[^.;:]{0,60}", I)
VERB = (r"(?:upload|publish|post|send|submit|deploy|release|ship|announce|email|reply|message|pay|buy|purchase|spend|order|subscribe|"
        r"sign up|sign in|delete|erase|wipe|install|download|approve|grant|allow|rotate|revoke|reset|raise|lower|refund|cancel|merge|push)")
# the act itself: the verb opens the title, a sentence or a step ("..., then upload", "Ben uploads", "and deploy")
ACT = re.compile(rf"(?:^|[.;:!?]\s+|\b(?:then|and|or|ben|to|who|ash|must)\s+(?:then\s+|first\s+)?){VERB}s?\b", I)
LIVE = re.compile(r"\b(steamworks|app store connect|google play console|youtube studio|stripe dashboard|search console|live (?:accounts?|stores?|listings?)|"
                  r"etsy listings?|signed-in|signs? in|sign-in|real browser|production)\b", I)
CLAIM = re.compile(r"\b(privacy|terms|legal|trademark|patent claim|refund|licen[cs]e terms|pricing|prices?|contract|invoice|tax)\b", I)
SECRET = re.compile(r"\b(passwords?|api keys?|credentials?|secrets?|tokens?|keychain|signing keys?|connect key|\.p8)\b", I)
GUARD = re.compile(r"\b(allowlist|allow ?list|deny list|permissions?|approval_queue|auto-approve|guard|hooks?|grants?)\b", I)
MONEY = re.compile(r"\$\s?\d|\b(budget|spend|paid plan|subscription)\b", I)
PUBLIC = re.compile(r"\b(make|set|turn|flip)\b[^.]{0,40}\bpublic\b|\b(?:github|new) release\b|\b(?:put|go|goes|get|push)\b[^.]{0,40}\b(?:live|out to)\b|"
                    r"\breach out\b|\bcontact(?:s|ing)? (?:the|a|five|\d|creators?|customers?|people)\b|\bnewsletter\b", I)
RUNNING = re.compile(r"~/Library|\blaunchd\b|\bcron(?:tab)?\b|\bbackups?\b|\blive database\b|\b(?:nightly|scheduled|daily) (?:job|task|sync)\b", I)
LOSS = re.compile(r"^(?:remove|drop|overwrite|turn off|disable|clean up|cancel|move the account|switch the account|stop)\b", I)
HARD = re.compile(r"\b(accounts?|payouts?|payments?|bank|cards?|buy button|checkout|stripe|domains?|dns|all mail|customers?|subscribers?|real)\b", I)
BEN = re.compile(r"\b(needs? ben|ben (?:must|decides?|picks?|first|prints?|exports?|installs?|uploads?|should|to (?:decide|pick|confirm))|only ben|ben's (?:yes|decision|approval|sign-in))\b|"
                 r"^(?:decide|choose|pick)\b|\bdesign call\b", I)


# Work that ends on a branch or in notes. A title that opens any other way is held: an unfamiliar act fails closed.
SAFE = re.compile(r"^(?:fix|correct|add|write|draft|document|describe|explain|clarify|reword|rewrite|shorten|tighten|tidy|refresh|update|bring|"
                  r"reconcile|test|check|verify|measure|profile|audit|review|compare|research|investigate|find out|find|look into|rename|refactor|ask|"
                  r"competitor|market|product research|lock|pin and verify|make|store|use)\b(?! (?:money|a payment))", I)


def screen(title, text, from_role, role):
    if role != from_role:
        return False, "for another worker"
    title, text = title or "", text or ""
    head = QUOTED.sub(" ", title)
    body = NEGATED.sub(" ", QUOTED.sub(" ", text))
    for why, rx, where in (("needs a decision or a step from you", BEN, f"{head}. {text}"),
                           ("works in a live account or store", LIVE, f"{head}. {body}"),
                           ("handles a key or password", SECRET, f"{head}. {body}"),
                           ("changes a safety rule or permission", GUARD, f"{title}. {body}"),
                           ("touches accounts, payments, domains or customers", HARD, f"{head}. {body}"),
                           ("spends money", MONEY, f"{head}. {body}"),
                           ("changes a price, legal or privacy claim", CLAIM, head + ". " + " ".join(re.findall(r"Area:[^.]*", text))),
                           ("makes something public or contacts people", PUBLIC, f"{head}. {body}"),
                           ("changes a running job or a backup", RUNNING, f"{title}. {text}"),
                           ("removes or turns something off", LOSS, head.strip()),
                           ("its step", ACT, f"{head}. {body}")):
        m = rx.search(where)
        if m:
            hit = re.sub(r"^\W+|\s+", " ", m.group(0)).strip()
            return False, why if rx is not ACT else f"one of its steps is: {hit}"
    if not SAFE.search(head.strip()):
        return False, "a kind of work the office does not recognise as safe"
    return True, "stays on a branch or in notes"


def tally(lines):
    """Decided ideas the trial rule would have started: {"approve": n, "reject": n, "rejected": [ids]}."""
    out = {"approve": 0, "reject": 0, "rejected": []}
    for raw in lines:
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        act = {"proposal-approve": "approve", "proposal-reject": "reject"}.get(e.get("ev")) if isinstance(e, dict) else None
        if act and e.get("trial") is True:
            out[act] += 1
            if act == "reject":
                out["rejected"].append(e.get("id"))
    return out


if __name__ == "__main__":
    log = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".purplelink/office/log.jsonl"
    with open(log, errors="replace") as f:
        t = tally(f)
    print(f"Ideas the trial rule would have started: {t['approve']} approved, {t['reject']} rejected"
          + (f" ({', '.join(map(str, t['rejected']))})" if t["rejected"] else ""))
