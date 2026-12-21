#!/usr/bin/env python3
"""Offline tests for approval_queue.py. Run: python3 scripts/queue/test_approval_queue.py"""
import contextlib, datetime as dt, importlib.util, io, os, sys, tempfile
from pathlib import Path

tmp = tempfile.mkdtemp()
os.environ["PURPLELINK_QUEUE"] = tmp + "/q"
spec = importlib.util.spec_from_file_location("aq", Path(__file__).with_name("approval_queue.py"))
aq = importlib.util.module_from_spec(spec); spec.loader.exec_module(aq)

TODAY = dt.date.today()
EXP = (TODAY + dt.timedelta(days=10)).isoformat()


def item(**over):
    fm = {"id": "", "job": "test", "model": "hosted:claude", "kind": "submission", "target": "Product Hunt: ModernTex", "executor": "ben",
          "risk": "low", "effort_minutes": "20", "expires": EXP, "expected_effect": "20-80 visits (estimate)", "ledger": "directory-submissions"}
    fm.update(over)
    body = over.pop("_body", None) if "_body" in over else None
    fm.pop("_body", None)
    b = body or ("## Ask\nSubmit ModernTex to Product Hunt.\n\n## Why now\n- Product Hunt is free (producthunt.com/launch, read 2026-09-29).\n- No listing yet.\n\n"
                 "## Draft\n```\nNative macOS LaTeX editor for journal manuscripts.\n```\n\n## Verify\n- Price: site/llms.txt line 33.\n\n"
                 "## If approved\nBen submits.\n\n## If rejected\nGive a reason code.\n\n## Evidence\nnone\n")
    return aq.join_item(fm, b), fm, b


def write(name, text):
    p = Path(tmp) / name; p.write_text(text); return str(p)


def check(cond, msg):
    if not cond:
        print("FAIL:", msg); sys.exit(1)


aq.main(["init"])

# parse and roundtrip
text, fm, body = item()
fm2, body2 = aq.split_item(text)
check(fm2["target"] == "Product Hunt: ModernTex" and fm2["effort_minutes"] == "20", "roundtrip quoting")
check(aq.parse_scalar("{a: pass, b: fail}") == {"a": "pass", "b": "fail"}, "inline map")

# good item goes pending
r = aq.main(["new", write("a.md", text), "--offline"])
check(r == 0 and len(list((aq.ROOT / "pending").glob("*.md"))) == 1, "good item pending")

# duplicate target within 30 days
r = aq.main(["new", write("b.md", item()[0]), "--offline"])
check(r == 3 and len(list((aq.ROOT / "needs-work").glob("*.md"))) == 1, "duplicate goes to needs-work")

# lint failures
for label, kw in [("em dash", {"_body": "## Ask\nx\n\n## Why now\n- a\n\n## Draft\n```\nHello — there\n```\n\n## Verify\n- site/llms.txt line 1\n\n## If approved\nx\n\n## If rejected\nx\n\n## Evidence\nx\n"}),
                  ("auto outward", {"executor": "auto", "target": "Uneed"}),
                  ("reddit not ben", {"kind": "post", "target": "r/LaTeX thread", "executor": "claude-chrome"}),
                  ("banned phrase", {"target": "X1", "_body": "## Ask\nx\n\n## Why now\n- a\n\n## Draft\n```\nA game-changer for LaTeX\n```\n\n## Verify\n- site/llms.txt line 1\n\n## If approved\nx\n\n## If rejected\nx\n\n## Evidence\nx\n"}),
                  ("unverified", {"target": "X2", "_body": "## Ask\nx\n\n## Why now\n- a\n\n## Draft\n```\nok\n```\n\n## Verify\nUNVERIFIED price\n\n## If approved\nx\n\n## If rejected\nx\n\n## Evidence\nx\n"}),
                  ("glp1 dosing", {"target": "X3", "_body": "## Ask\nx\n\n## Why now\n- a\n\n## Draft\n```\nTake 2.5 mg of semaglutide weekly\n```\n\n## Verify\n- site/llms.txt line 1\n\n## If approved\nx\n\n## If rejected\nx\n\n## Evidence\nx\n"}),
                  ("early low risk", {"kind": "spend", "target": "X4", "executor": "ben", "n_conversions": "2", "risk": "low"}),
                  ("expired", {"target": "X5", "expires": (TODAY - dt.timedelta(days=1)).isoformat()}),
                  ("word cap", {"kind": "email", "target": "X6", "_body": "## Ask\nx\n\n## Why now\n- a\n\n## Draft\n```\n" + "word " * 200 + "\n```\n\n## Verify\n- site/llms.txt line 1\n\n## If approved\nx\n\n## If rejected\nx\n\n## Evidence\nx\n"})]:
    t, f, b = item(**kw)
    checks, problems = aq.lint(f, b, offline=True, others=aq.all_items())
    check(problems, f"lint should flag: {label}")

# rate limit: second self-promo to same subreddit
_, f1, b1 = item(kind="post", target="r/macapps App Pile reply", executor="ben")
_, _, plain = item(kind="post", target="tmp")
promo = plain.replace("Native macOS LaTeX editor for journal manuscripts.",
                      "Native macOS LaTeX editor: https://purplelink.llc/moderntex/?utm_source=reddit&utm_content=t-1")
aq.main(["new", write("c.md", aq.join_item(f1, promo)), "--offline"])
_, f2, b2 = item(kind="post", target="r/macapps main feed post", executor="ben")
c, p = aq.lint(f2, promo, offline=True, others=aq.all_items())
check(c["rate_limit"] == "fail", "subreddit rate limit")
# a plain-help comment with no site link does not count as self-promotion (Ben 2026-12-11)
c, p = aq.lint(f2, b2, offline=True, others=aq.all_items())
check(c["rate_limit"] == "pass", "no-link help comment is outside the self-promotion limit")

# quotes from evidence
(aq.ROOT / "evidence" / "src.md").write_text("The quick brown fox jumps over the lazy dog while the small quiet cat sleeps on the warm windowsill today")
_, f3, b3 = item(target="X7", _body="## Ask\nx\n\n## Why now\n- a\n\n## Draft\n```\nthe quick brown fox jumps over the lazy dog while the small quiet cat sleeps on the warm windowsill today\n```\n\n## Verify\n- site/llms.txt line 1\n\n## If approved\nx\n\n## If rejected\nx\n\n## Evidence\nx\n")
c, p = aq.lint(f3, b3, offline=True, others=aq.all_items())
check(c["untrusted_quotes"] == "fail", "long quote from evidence flagged")

# decisions
pend = sorted((aq.ROOT / "pending").glob("*.md"))
ident = aq.split_item(pend[0].read_text())[0]["id"]
aq.main(["approve", ident, "--note", "ok"])
check(any(aq.split_item(p.read_text())[0]["id"] == ident for p in (aq.ROOT / "approved").glob("*.md")), "approve moves file")
aq.main(["done", ident, "--result", "https://example.com/x"])
check(len(list((aq.ROOT / "done").glob("*.md"))) == 1, "done")
ident2 = aq.split_item(next((aq.ROOT / "pending").glob("*.md")).read_text())[0]["id"]
aq.main(["reject", ident2, "--reason", "tone", "--text", "too salesy"])
check(len(list((aq.ROOT / "rejected").glob("*.md"))) == 1, "reject")
try:
    aq.main(["reject", "nope", "--reason", "bad"]); check(False, "bad reason should exit")
except SystemExit:
    pass

# stats and digest cap
s = aq.stats(30)
check(s["approved"] == 1 and s["rejected"] == 1 and s["acceptance_pct"] == 50 and s["reasons"] == {"tone": 1}, f"stats {s}")
for n in range(10):
    _, fx, bx = item(target=f"Target {n}", effort_minutes=str(5 + n), value=str(1 + n % 5))
    aq.main(["new", write(f"n{n}.md", aq.join_item(fx, bx)), "--offline"])
txt = aq.digest_text(7)
check(txt.count("-> approve") == 7 and "more pending" in txt, "digest caps at 7")

# expire sweep
_, fe, be = item(target="Old")
fe["expires"] = (TODAY - dt.timedelta(days=1)).isoformat(); fe["id"] = "q-old-001"; fe["status"] = "pending"
(aq.ROOT / "pending" / "old.md").write_text(aq.join_item(fe, be))
_, fw, bw = item(target="Old needs-work")
fw["expires"] = (TODAY - dt.timedelta(days=1)).isoformat(); fw["id"] = "q-old-002"; fw["status"] = "needs-work"
(aq.ROOT / "needs-work" / "oldnw.md").write_text(aq.join_item(fw, bw))
_, fk, bk = item(target="Live needs-work")
fk["id"] = "q-live-003"; fk["status"] = "needs-work"
(aq.ROOT / "needs-work" / "livenw.md").write_text(aq.join_item(fk, bk))
aq.main(["expire"])
check((aq.ROOT / "expired" / "old.md").exists(), "expire sweep")
check((aq.ROOT / "expired" / "oldnw.md").exists(), "expire sweep covers needs-work past its date")
check((aq.ROOT / "needs-work" / "livenw.md").exists(), "expire sweep keeps needs-work that has not expired")
check("Approval queue" in txt and Path(aq.ROOT / "queue.json").exists(), "index written")
check("waiting" in txt or "new today" in txt, "digest shows how long an item has waited")

# placement tags (marketing hub): from 2026-10-24, links to the site carry utm_source and a unique utm_content
LATER = aq.PLACEMENT_TAGS_SINCE + dt.timedelta(days=1)
def tagged(link, **over):
    t, f, b = item(created=LATER.isoformat() + "T08:00:00-04:00", target="Some Directory", **over)
    return f, b.replace("Native macOS LaTeX editor for journal manuscripts.", f"Native macOS LaTeX editor. {link}")
f, b = tagged("https://purplelink.llc/moderntex/")
c, p = aq.lint(f, b, offline=True, others=[], today=LATER)
check(c.get("placement_tags") == "fail" and any("utm_content" in x for x in p), f"untagged link fails {p}")
f, b = tagged("https://purplelink.llc/moderntex/?utm_source=somedir&utm_content=moderntex-directory-261025")
c, p = aq.lint(f, b, offline=True, others=[], today=LATER)
check(c.get("placement_tags") == "pass", f"tagged link passes {p}")
other = {"fm": {"id": "q-other"}, "folder": "done", "body": "## Draft\nhttps://purplelink.llc/moderntex/?utm_source=x&utm_content=moderntex-directory-261025\n"}
c, p = aq.lint(f, b, offline=True, others=[other], today=LATER)
check(c.get("placement_tags") == "fail" and any("already used" in x for x in p), f"reused utm_content fails {p}")
f, b = tagged("https://purplelink.llc/moderntex/")
f["created"] = (aq.PLACEMENT_TAGS_SINCE - dt.timedelta(days=1)).isoformat()
c, p = aq.lint(f, b, offline=True, others=[], today=LATER)
check("placement_tags" not in c, "items created before the rule are not re-linted")

# done --url records where and when the placement went live
_, fd, bd = item(target="Done With Url")
aq.main(["new", write("du.md", aq.join_item(fd, bd)), "--offline"])
du = [i for i in aq.all_items() if i["fm"].get("target") == "Done With Url"][0]["fm"]["id"]
aq.main(["approve", du])
aq.main(["done", du, "--result", "listed", "--url", "https://dir.example/moderntex"])
dfm = aq.find_item(du)["fm"]
check(dfm.get("placement_url") == "https://dir.example/moderntex" and dfm.get("live") == TODAY.isoformat(), f"done --url {dfm}")
# a bad --url is refused on an approved item, and the item stays approved
_, fb, bb = item(target="Done With Bad Url")
aq.main(["new", write("db.md", aq.join_item(fb, bb)), "--offline"])
db = [i for i in aq.all_items() if i["fm"].get("target") == "Done With Bad Url"][0]["fm"]["id"]
aq.main(["approve", db])
try:
    aq.main(["done", db, "--url", "not a url"]); check(False, "bad --url should exit")
except SystemExit as e:
    check("http" in str(e), f"bad --url message {e}")
check(aq.find_item(db)["folder"] == "approved", "a refused done leaves the item approved")

# placement tags: more edges of the rule
f, b = tagged("https://purplelink.llc/keyfeel/?utm_source=somedir")
c, p = aq.lint(f, b, offline=True, others=[], today=LATER)
check(c.get("placement_tags") == "fail", f"utm_source without utm_content fails {p}")
f, b = tagged("https://example.com/somewhere and https://www.purplelink.llc/keyfeel/?utm_source=x&utm_content=keyfeel-directory-261025")
c, p = aq.lint(f, b, offline=True, others=[], today=LATER)
check(c.get("placement_tags") == "pass", f"links to other sites are not linted; www.purplelink.llc is {p}")
rejected = {"fm": {"id": "q-rej"}, "folder": "rejected", "body": "## Draft\nhttps://purplelink.llc/moderntex/?utm_source=x&utm_content=moderntex-directory-261025\n"}
f, b = tagged("https://purplelink.llc/moderntex/?utm_source=somedir&utm_content=moderntex-directory-261025")
c, p = aq.lint(f, b, offline=True, others=[rejected], today=LATER)
check(c.get("placement_tags") == "pass", f"a rejected item's tag can be reused {p}")
f, b = tagged("https://purplelink.llc/moderntex/", kind="pr")
c, p = aq.lint(f, b, offline=True, others=[], today=LATER)
check("placement_tags" not in c, "non-outward kinds (pr) are not linted for tags")

# needs_ben: the daily dispatcher (no --by-ben) cannot approve; Ben's own yes (--by-ben) can
_, fn, bn = item(kind="post", target="studio note needs ben", executor="ben", needs_ben="true")
aq.main(["new", write("nb.md", aq.join_item(fn, bn)), "--offline"])
nid = [aq.split_item(p.read_text())[0]["id"] for p in (aq.ROOT / "pending").glob("*.md") if "needs_ben" in p.read_text()]
check(nid, "needs_ben item is pending")
try:
    aq.main(["approve", nid[0], "--note", "standing approval"]); check(False, "approve without --by-ben should exit")
except SystemExit as e:
    check("needs Ben" in str(e.code), f"needs_ben refusal message {e.code}")
check(any(nid[0] in p.read_text() for p in (aq.ROOT / "pending").glob("*.md")), "still pending after refusal")
aq.main(["approve", nid[0], "--by-ben", "--note", "Ben said yes in chat"])
check(any(nid[0] in p.read_text() for p in (aq.ROOT / "approved").glob("*.md")), "--by-ben approves")
# Scalars written by fmt_scalar (json.dumps) must read back unchanged.
for s in ['searches for "check pdf redaction" (est: 5)', 'C:\\path\\x', 'a \\"b\\" c',
          'trailing\\', 'key: value', '"fully quoted"']:
    check(aq.parse_scalar(aq.fmt_scalar(s)) == s, f"scalar round trip: {s!r}")
    fm, body = aq.split_item(aq.join_item({"id": "q-rt", "expected_effect": s}, "body\n"))
    check(fm["expected_effect"] == s, f"item round trip: {s!r}")

# An item that cannot be parsed is named on stderr, not skipped silently.
broken = aq.ROOT / "pending" / "broken.md"
broken.write_text("no front matter")
err = io.StringIO()
with contextlib.redirect_stderr(err):
    aq.all_items()
broken.unlink()
check("broken.md" in err.getvalue(), "all_items warns about an unparseable file")

# replaces: approving the new item retires a still-pending original, warns on an approved or done one, list shows the pair
def replaces_pair(target, **over):
    ot, _, _ = item(target=target)
    aq.main(["new", write(f"{target}-o.md", ot), "--offline"])
    oid = [aq.split_item(q.read_text())[0]["id"] for q in (aq.ROOT / "pending").glob("*.md") if target in q.read_text()][0]
    nt, _, _ = item(target=target, replaces=oid, **over)
    r = aq.main(["new", write(f"{target}-n.md", nt), "--offline"])
    nid = [aq.split_item(q.read_text())[0]["id"] for q in (aq.ROOT / "pending").glob("*.md") if "replaces" in q.read_text() and target in q.read_text()]
    return oid, nid, r


def folder_of(ident):
    return aq.find_item(ident)["folder"]


# 1. a replacement of the same target is not blocked as a duplicate; list shows it under the original
oid, nid, r = replaces_pair("REPL-A")
check(r == 0 and len(nid) == 1, f"replacement with the same target goes pending ({r})")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    aq.main(["list", "--status", "pending"])
lines = [l for l in out.getvalue().splitlines() if "REPL-A" in l]
check(len(lines) == 2 and oid in lines[0] and "replaced by" in lines[1] and nid[0] in lines[1], f"list shows the pair together {lines}")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    aq.main(["list", "--json"])
check(f'"replaces": "{oid}"' in out.getvalue(), "list --json carries replaces")
# 2. approving it rejects the pending original as wrong-fact
aq.main(["approve", nid[0], "--note", "ok"])
check(folder_of(nid[0]) == "approved" and folder_of(oid) == "rejected", "approve moves a pending original to rejected")
ofm = aq.find_item(oid)["fm"]
check(ofm["reason"] == "wrong-fact" and ofm["replaced_by"] == nid[0], f"original rejected as wrong-fact {ofm}")
# 3. an original that is already approved is left alone, with a warning
oid, nid, _ = replaces_pair("REPL-B")
aq.main(["approve", oid])
err = io.StringIO()
with contextlib.redirect_stderr(err):
    aq.main(["approve", nid[0]])
check(folder_of(oid) == "approved" and folder_of(nid[0]) == "approved", "an approved original stays approved")
check("already approved" in err.getvalue() and oid in err.getvalue(), f"warning for an approved original {err.getvalue()!r}")
# 4. the same for done
oid, nid, _ = replaces_pair("REPL-C")
aq.main(["approve", oid]); aq.main(["done", oid, "--result", "sent"])
err = io.StringIO()
with contextlib.redirect_stderr(err):
    aq.main(["approve", nid[0]])
check(folder_of(oid) == "done" and "already done" in err.getvalue(), "a done original stays done, with a warning")
# 5. a snoozed original counts as still open
oid, nid, _ = replaces_pair("REPL-D")
aq.main(["snooze", oid, (TODAY + dt.timedelta(days=3)).isoformat()])
aq.main(["approve", nid[0]])
check(folder_of(oid) == "rejected", "a snoozed original is rejected too")
# 6. lint: unknown or self-referencing replaces
t6, _, _ = item(target="REPL-E", replaces="q-does-not-exist")
aq.main(["new", write("e.md", t6), "--offline"])
check(any("REPL-E" in q.read_text() for q in (aq.ROOT / "needs-work").glob("*.md")), "unknown replaces goes to needs-work")
f6 = {"id": "q-self", "replaces": "q-self"}
_, pr = aq.lint(dict(item()[1], **f6), item()[2], offline=True, others=[])
check(any("cannot replace itself" in x for x in pr), "an item cannot replace itself")
# 7. an item without replaces approves exactly as before (no extra output, nothing else moves)
t7, _, _ = item(target="REPL-F")
aq.main(["new", write("f.md", t7), "--offline"])
fid = [aq.split_item(q.read_text())[0]["id"] for q in (aq.ROOT / "pending").glob("*.md") if "REPL-F" in q.read_text()][0]
before = {q.name for q in (aq.ROOT / "rejected").glob("*.md")}
aq.main(["approve", fid])
check({q.name for q in (aq.ROOT / "rejected").glob("*.md")} == before, "no replaces, nothing rejected")

print("approval queue tests ok")
