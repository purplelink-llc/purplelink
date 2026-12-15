#!/usr/bin/env python3
"""The monthly Purplelink customer newsletter. Runbook: docs/newsletter.md. Stdlib only.

    newsletter.py facts [--month 2026-12] [--out FILE]
        Gather what happened in a month (default: last month) from the repo: releases named in site/llms.txt,
        products added to checkout.mjs's PRODUCT_CATALOG, new site pages, standing offers, and the month's commits.
        Read-only. The issue is written from this, by hand or by the newsletter-monthly-draft scheduled task.

    newsletter.py item --issue ISSUE.md --send-month 2027-01 --facts FACTS.md [--out ITEM.md]
        Wrap a written issue (first line "Subject: ...", then a blank line, then the body in light markdown) into an
        approval-queue item: kind email, needs_ben: true, job newsletter-monthly. Prints the item; pipe it to
        `approval_queue.py new -`. needs_ben keeps the 07:30 auto-approve from releasing it: only Ben's yes does.

    newsletter.py count
    newsletter.py send --item ID [--test-to ADDRESS | --send --count N]
        Send an issue. Refuses unless the item is in the queue's approved/ folder, is a newsletter-monthly email,
        and carries by_ben: true (approval_queue.py approve {item_id} --by-ben, run only after Ben said yes in chat).
        Without --test-to or --send it is a dry run that prints the recipient count. --send needs --count equal to
        the live count. Resumable: rerun the same command and recipients already sent are skipped (the server keys
        everything by the item id). When the run completes, the item is marked done.

Env: NEWSLETTER_BROADCAST_SECRET (or the file ~/.purplelink/newsletter/broadcast.env with
NEWSLETTER_BROADCAST_SECRET=...), NEWSLETTER_BASE_URL (default https://purplelink.llc).
Addresses are never printed.
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
QUEUE_CLI = REPO / "scripts" / "queue" / "approval_queue.py"
JOB = "newsletter-monthly"
SECRET_FILE = Path.home() / ".purplelink" / "newsletter" / "broadcast.env"
BASE = os.environ.get("NEWSLETTER_BASE_URL", "https://purplelink.llc").rstrip("/")
ENDPOINT = f"{BASE}/.netlify/functions/newsletter-broadcast"
POSTAL = "Purplelink LLC, 8735 Dunwoody Place #12398, Atlanta, GA 30350"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def queue():
    return _load("approval_queue", QUEUE_CLI)


def rf_broadcast():
    """The RubbleFront broadcast script: the same markdown renderer and TLS fallback, so both lists render alike."""
    return _load("rf_broadcast", REPO / "scripts" / "rubblefront-broadcast.py")


# ---------------------------------------------------------------- facts
def month_range(month: str):
    start = dt.date.fromisoformat(f"{month}-01")
    end = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return start, end


def last_month(today=None):
    today = today or dt.date.today()
    first = today.replace(day=1)
    return (first - dt.timedelta(days=1)).strftime("%Y-%m")


VERSION_DATE = re.compile(r"(?:[Vv]ersion\s+)?(\d+\.\d+(?:\.\d+)?)\s*\((?:released\s+)?(\d{4}-\d{2}-\d{2})\)")
LONG_DATE = re.compile(r"[Vv]ersion\s+(\d+\.\d+(?:\.\d+)?)\s*\(([A-Z][a-z]+ \d{1,2}, \d{4})\)")
RELEASED_ON = re.compile(r"(?:[Vv]ersion|current version)\s+(\d+\.\d+(?:\.\d+)?)\s+released\s+(?:on\s+)?(?:the App Store\s+)?(\d{4}-\d{2}-\d{2})")


def releases_in(llms_text: str, start: dt.date, end: dt.date):
    """[(product, version, date, line_no)] for every dated version in llms.txt that falls in [start, end)."""
    out, product = [], None
    for n, line in enumerate(llms_text.splitlines(), 1):
        h = re.match(r"###\s+(.+?)\s*(?:\(|$)", line)
        if h:
            product = h.group(1).strip()
            continue
        if line.startswith("## "):
            product = None
        if not product:
            continue
        seen = set()
        for rx in (VERSION_DATE, RELEASED_ON, LONG_DATE):
            for ver, day in rx.findall(line):
                try:
                    d = dt.date.fromisoformat(day) if rx is not LONG_DATE else dt.datetime.strptime(day, "%B %d, %Y").date()
                except ValueError:
                    continue
                day = d.isoformat()
                if start <= d < end and (ver, day) not in seen:
                    seen.add((ver, day))
                    out.append((product, ver, day, n))
    return out


CATALOG_ROW = re.compile(r'^\s*"([a-z0-9-]+)":\s*\{(.*)\},?\s*$')


def catalog(js_text: str):
    """{key: (name, amount_cents, gated)} from PRODUCT_CATALOG rows written on one line."""
    out, inside = {}, False
    for line in js_text.splitlines():
        if line.startswith("export const PRODUCT_CATALOG"):
            inside = True
            continue
        if inside and line.startswith("};"):
            break
        m = CATALOG_ROW.match(line) if inside else None
        if not m:
            continue
        body = m.group(2)
        name = re.search(r'name:\s*"([^"]+)"', body)
        amount = re.search(r"amount:\s*(\d+)", body)
        out[m.group(1)] = (name.group(1) if name else m.group(1), int(amount.group(1)) if amount else None, "openEnv" in body)
    return out


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=False).stdout


def rev_at(ref: str, day: dt.date):
    return git("rev-list", "-1", f"--before={day.isoformat()}T00:00:00", ref).strip()


def facts(month: str, ref: str = "origin/main") -> str:
    start, end = month_range(month)
    llms = git("show", f"{ref}:site/llms.txt")
    lines = [f"# Newsletter facts for {month} ({start} to {end - dt.timedelta(days=1)}), from {ref}", ""]

    lines += ["## Releases dated this month (site/llms.txt)", ""]
    rel = releases_in(llms, start, end)
    lines += [f"- {p} {v} ({d}), site/llms.txt line {n}" for p, v, d, n in rel] or ["- none found"]

    lines += ["", "## Products added to checkout (netlify/functions/checkout.mjs PRODUCT_CATALOG)", ""]
    before = rev_at(ref, start)
    after = rev_at(ref, end) or git("rev-parse", ref).strip()
    old = catalog(git("show", f"{before}:netlify/functions/checkout.mjs")) if before else {}
    new = catalog(git("show", f"{after}:netlify/functions/checkout.mjs"))
    added = [k for k in new if k not in old]
    for k in added:
        name, cents, gated = new[k]
        price = f"${cents / 100:.2f}" if cents else "price n/a"
        lines.append(f"- {name} ({k}), {price}{', GATED: not on sale until its openEnv flag is set, check before mentioning' if gated else ''}")
    if not added:
        lines.append("- none")

    lines += ["", "## New site pages (index.html added this month)", ""]
    paths = git("log", ref, f"--since={start}T00:00:00", f"--until={end}T00:00:00", "--diff-filter=A",
                "--name-only", "--format=", "--", "site/*index.html").split()
    pages = sorted({p for p in paths if p.endswith("/index.html")})
    groups = {}
    for p in pages:
        url = "https://purplelink.llc/" + p[len("site/"):-len("index.html")]
        groups.setdefault(p.split("/")[1], []).append(url)
    for g in sorted(groups):
        lines.append(f"- {g} ({len(groups[g])}): " + ", ".join(groups[g][:12]) + (" ..." if len(groups[g]) > 12 else ""))
    if not groups:
        lines.append("- none")

    lines += ["", "## Standing offers and discounts (site/llms.txt; check the live page before quoting)", ""]
    offers = [(n, l.strip()) for n, l in enumerate(llms.splitlines(), 1)
              if re.search(r"% off|free trial|\bon sale\b|\bdiscount", l, re.I) and len(l) < 400
              and not re.search(r"purplelink\.llc/(de|fr|pt-br|ja|zh-cn|es|ko)/", l)]
    lines += [f"- line {n}: {l}" for n, l in offers[:12]] or ["- none found"]

    lines += ["", "## Commits on main this month (subjects; pick only what a customer would care about)", ""]
    log = git("log", ref, f"--since={start}T00:00:00", f"--until={end}T00:00:00", "--no-merges", "--format=%ad %s",
              "--date=short").splitlines()
    noise = re.compile(r"^(\S+ )(Office|office|rf-outreach|Dashboard|dashboard|tests?|CI|ci|chore|Merge|Revert|jobs?)\b")
    keep = [l for l in log if not noise.match(l)]
    lines += [f"- {l}" for l in keep[:150]]
    if len(keep) > 150:
        lines.append(f"- ... {len(keep) - 150} more")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- queue item
def read_issue(path: Path):
    text = path.read_text(encoding="utf-8").strip()
    first, _, rest = text.partition("\n")
    m = re.match(r"Subject:\s*(.+)", first)
    if not m or not rest.strip():
        sys.exit("The issue file must start with 'Subject: ...', a blank line, then the body.")
    return m.group(1).strip(), rest.strip()


def body_problem(body: str):
    """Why a body cannot go into a queue item, or None. The queue splits items on '## ' lines even inside a fence,
    so issue headings use '### ' (the renderer makes the same heading)."""
    if "```" in body:
        return "The body cannot contain ``` (it is fenced in the queue item)."
    if re.search(r"^#{1,2}\s", body, re.M):
        return "Use '### ' for headings in the issue: '# ' and '## ' lines would split the queue item."
    return None


def make_item(subject: str, body: str, send_month: str, facts_path: str, count, item_id: str, today=None) -> str:
    today = today or dt.date.today()
    start, _ = month_range(send_month)
    expires = max(start + dt.timedelta(days=11), today + dt.timedelta(days=7))
    label = start.strftime("%B %Y")
    count_line = (f"Recipients at drafting time: {count}." if count is not None
                  else "Recipient count not read at drafting time; `newsletter.py count` reads it.")
    return f"""---
id: {item_id}
job: {JOB}
model: "hosted:claude"
kind: email
target: "purplelink-newsletter {send_month}"
executor: claude-code
risk: medium
effort_minutes: 10
expires: {expires.isoformat()}
expected_effect: "estimate: visits and orders tagged utm_source newsletter from existing customers; no precedent yet (first issues)"
ledger: newsletter
needs_ben: true
channel: newsletter
assets: "newsletter {send_month}"
---

## Ask
Approve the {label} issue of the Purplelink newsletter, exactly as written under Draft. It goes to every address on the newsletter list that has not unsubscribed. {count_line}

## Why now
Monthly issue for {label}: what shipped last month, updates and any offers. Drafted from {facts_path}.

## Draft
Subject: {subject}

```text
{body}
```

## Verify
- Facts and their sources (site/llms.txt lines, netlify/functions/checkout.mjs, site pages): {facts_path}
- Each purplelink.llc link carries its own utm_content (scripts/hub/hub.py utm); the queue lint fetches every URL.
- Footer, unsubscribe link, List-Unsubscribe headers and the postal address ({POSTAL}) are added per reader by netlify/functions/newsletter-broadcast.mjs.

## If approved
Only after Ben says yes in chat for this item:
1. `python3 scripts/queue/approval_queue.py approve {item_id} --by-ben --note "Ben's yes in chat <date>"`
2. `python3 scripts/newsletter/newsletter.py send --item {item_id}` (dry run: prints the count, sends nothing)
3. `python3 scripts/newsletter/newsletter.py send --item {item_id} --send --count N` with N from step 2. Rerun the same command if it stops; nobody gets it twice. It marks the item done when the list is finished.

## If rejected
Nothing is sent. Note the reason; the next monthly run starts from fresh facts.

## Evidence
- {facts_path}
- {count_line}
"""


# ---------------------------------------------------------------- send
def secret():
    s = os.environ.get("NEWSLETTER_BROADCAST_SECRET", "")
    if not s and SECRET_FILE.exists():
        for line in SECRET_FILE.read_text().splitlines():
            if line.startswith("NEWSLETTER_BROADCAST_SECRET="):
                s = line.split("=", 1)[1].strip()
    if not s:
        sys.exit(f"NEWSLETTER_BROADCAST_SECRET is not set (env or {SECRET_FILE}).")
    return s


def call(payload):
    rf = rf_broadcast()
    req = rf.urllib.request.Request(
        ENDPOINT, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret()}"},
    )
    try:
        with rf.open_url(req) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except rf.urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


def approved_issue(item_id: str, aq=None):
    """(issue_id, subject, text, html) for an item Ben approved; exits with the reason otherwise."""
    aq = aq or queue()
    match = None
    for folder in aq.FOLDERS:
        for p in (aq.ROOT / folder).glob("*.md") if (aq.ROOT / folder).exists() else []:
            try:
                fm, body = aq.split_item(p.read_text())
            except ValueError:
                continue
            if str(fm.get("id", "")) == item_id:
                match = (folder, fm, body)
    if not match:
        sys.exit(f"{item_id}: no such queue item.")
    folder, fm, body = match
    if folder != "approved" or fm.get("status") != "approved":
        sys.exit(f"{item_id} is in {folder} (status {fm.get('status')}), not approved. Nothing was sent.")
    if fm.get("job") != JOB or fm.get("kind") != "email":
        sys.exit(f"{item_id} is not a {JOB} email item. Nothing was sent.")
    if str(fm.get("needs_ben", "")).lower() not in ("true", "yes", "1") or str(fm.get("by_ben", "")).lower() != "true":
        sys.exit(f"{item_id} was not approved with Ben's own yes (approve --by-ben). Nothing was sent.")
    draft = aq.sections(body).get("Draft", "")
    m = re.search(r"^Subject:\s*(.+)$", draft, re.M)
    blocks = aq.drafts_of(draft)
    if not m or len(blocks) != 1:
        sys.exit(f"{item_id}: the Draft needs one 'Subject:' line and one fenced body. Nothing was sent.")
    text, html = rf_broadcast().render(blocks[0])
    return item_id.lower(), m.group(1).strip(), text, html


def cmd_send(a):
    issue_id, subject, text, html = approved_issue(a.item)
    message = {"subject": subject, "text": text, "html": html}
    status, data = call({"action": "count"})
    if status != 200:
        sys.exit(f"Could not read the count (HTTP {status}).")
    count = data["count"]
    print(f"Issue {issue_id}: {subject!r}. Recipients now: {count}")
    if a.test_to:
        status, _ = call({"action": "test", "to": a.test_to, **message})
        print("Test copy sent." if status == 200 else f"Test failed (HTTP {status}).")
        return 0 if status == 200 else 1
    if not a.send:
        print("Dry run. Nothing was sent.")
        return 0
    if a.count != count:
        sys.exit(f"--count {a.count} does not match the live count {count}. Nothing was sent.")
    expect, total = count, 0
    while True:
        payload = {"action": "send", "issueId": issue_id, **message}
        if expect is not None:
            payload["expect"] = expect
        status, data = call(payload)
        if status == 409 and data.get("error") == "count_changed" and total == 0 and expect is not None:
            sys.exit(f"The list changed to {data.get('count')} since the dry run. Nothing was sent.")
        expect = None
        if status != 200:
            print(f"Stopped (HTTP {status} {data.get('error', '')}). Sent this run: {total}. Rerun the same command.")
            return 1
        total += data["sent"]
        print(f"Sent {total}, remaining {data['remaining']}")
        if data["remaining"] == 0:
            break
    subprocess.run([sys.executable, str(QUEUE_CLI), "done", a.item, "--result", f"sent to {data['total']} (this run {total})"],
                   check=False)
    print("Done.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("facts")
    f.add_argument("--month", default=None, help="YYYY-MM (default: last month)")
    f.add_argument("--ref", default="origin/main")
    f.add_argument("--out")
    i = sub.add_parser("item")
    i.add_argument("--issue", required=True)
    i.add_argument("--send-month", required=True, help="YYYY-MM the issue goes out in")
    i.add_argument("--facts", required=True)
    i.add_argument("--count", type=int, default=None, help="recipient count read at drafting time")
    i.add_argument("--out")
    sub.add_parser("count")
    s = sub.add_parser("send")
    s.add_argument("--item", required=True)
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--test-to", metavar="ADDRESS")
    mode.add_argument("--send", action="store_true")
    s.add_argument("--count", type=int, default=None)
    a = ap.parse_args(argv)

    if a.cmd == "facts":
        month = a.month or last_month()
        if not re.fullmatch(r"\d{4}-\d{2}", month):
            sys.exit("--month must be YYYY-MM")
        out = facts(month, a.ref)
        if a.out:
            Path(a.out).write_text(out)
            print(a.out)
        else:
            print(out, end="")
        return 0
    if a.cmd == "item":
        if not re.fullmatch(r"\d{4}-\d{2}", a.send_month):
            sys.exit("--send-month must be YYYY-MM")
        subject, body = read_issue(Path(a.issue))
        problem = body_problem(body)
        if problem:
            sys.exit(problem)
        item = make_item(subject, body, a.send_month, a.facts, a.count, queue().next_id())
        if a.out:
            Path(a.out).write_text(item)
            print(a.out)
        else:
            print(item, end="")
        return 0
    if a.cmd == "count":
        status, data = call({"action": "count"})
        if status != 200:
            sys.exit(f"Could not read the count (HTTP {status}).")
        print(data["count"])
        return 0
    if a.send and a.count is None:
        sys.exit("--send needs --count N (the count from the dry run).")
    return cmd_send(a)


if __name__ == "__main__":
    sys.exit(main())
