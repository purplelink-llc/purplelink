"""The monthly newsletter scripts (scripts/newsletter/newsletter.py) and their approval-queue rules.

Offline: a temp queue folder, no network. Run: python3 -m unittest site-tests/test_newsletter_scripts.py
"""
import contextlib
import datetime as dt
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
TMP = tempfile.mkdtemp()
os.environ["PURPLELINK_QUEUE"] = TMP + "/q"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


aq = load("aq_nl", REPO / "scripts/queue/approval_queue.py")
nl = load("nl", REPO / "scripts/newsletter/newsletter.py")

LINK = "https://purplelink.llc/moderntex/?utm_source=newsletter&utm_medium=email&utm_campaign=nl-2027-01&utm_content=nl-2027-01-mtx"
LINK2 = LINK.replace("nl-2027-01-mtx", "nl-2027-01-suite").replace("/moderntex/", "/suite/")
# Same shape as a real issue: headings, lists, links, a closing line after the last heading.
BODY = ("Hi,\n\nThis is the January issue. ModernPaper 1.2.0 came out on December 7.\n\n### What's new\n\n"
        + " ".join(["It reads PDFs and keeps the notes on your Mac."] * 25)
        + f"\n\n- [ModernTex]({LINK})\n\n### Offer\n\nAny two parts are 25% off. [Pick yours]({LINK2}).\n\nBen")


def make(item_id="q-20261215-901", month="2027-01", body=BODY):
    return nl.make_item("Purplelink in January", body, month, "/tmp/facts.md", 0, item_id, today=dt.date(2026, 12, 15))


def queued(item_id, folder, **fm_over):
    aq.ensure_root()
    fm, body = aq.split_item(make(item_id))
    fm.update({"created": "2026-12-15T10:00:00-05:00", "status": folder if folder != "approved" else "approved"})
    fm.update(fm_over)
    p = aq.ROOT / folder / f"{item_id}.md"
    p.write_text(aq.join_item(fm, body))
    return p


class QueueRules(unittest.TestCase):
    def test_issue_item_passes_offline_lint_despite_its_length(self):
        fm, body = aq.split_item(make())
        fm.update(created="2026-12-15T10:00:00-05:00", status="pending")  # as cmd_new fills them
        self.assertGreater(len(aq.words(BODY)), aq.WORD_CAPS["email"])
        checks, problems = aq.lint(fm, body, offline=True, others=[], today=dt.date(2026, 12, 15))
        self.assertEqual(problems, [])
        self.assertEqual(fm["needs_ben"], "true")
        self.assertEqual(fm["kind"], "email")

    def test_other_email_items_keep_the_150_word_cap(self):
        fm, body = aq.split_item(make())
        fm.update(job="outreach", created="2026-12-15T10:00:00-05:00")
        _, problems = aq.lint(fm, body, offline=True, others=[], today=dt.date(2026, 12, 15))
        self.assertTrue(any("draft over 150 words" in p for p in problems))

    def test_issue_cap_still_applies(self):
        fm, body = aq.split_item(make(body=" ".join(["word"] * (aq.NEWSLETTER_WORD_CAP + 5))))
        fm["created"] = "2026-12-15T10:00:00-05:00"
        _, problems = aq.lint(fm, body, offline=True, others=[], today=dt.date(2026, 12, 15))
        self.assertTrue(any(f"draft over {aq.NEWSLETTER_WORD_CAP} words" in p for p in problems))

    def test_untagged_link_fails_the_placement_lint(self):
        fm, body = aq.split_item(make(body=BODY.replace(LINK, "https://purplelink.llc/moderntex/")))
        fm["created"] = "2026-12-15T10:00:00-05:00"
        _, problems = aq.lint(fm, body, offline=True, others=[], today=dt.date(2026, 12, 15))
        self.assertTrue(any("utm_content" in p for p in problems))

    def test_approve_needs_by_ben_and_records_it(self):
        queued("q-20261215-902", "pending", status="pending")
        with self.assertRaises(SystemExit):
            aq.cmd_approve(SimpleNamespace(item="q-20261215-902", by_ben=False, note=None))
        with contextlib.redirect_stdout(io.StringIO()):
            aq.cmd_approve(SimpleNamespace(item="q-20261215-902", by_ben=True, note="yes in chat"))
        it = aq.find_item("q-20261215-902")
        self.assertEqual(it["folder"], "approved")
        self.assertEqual(it["fm"].get("by_ben"), "true")


class SendGate(unittest.TestCase):
    def refused(self, item_id):
        with self.assertRaises(SystemExit) as cm:
            nl.approved_issue(item_id, aq)
        self.assertIn("Nothing was sent", str(cm.exception))

    def test_pending_item_is_refused(self):
        queued("q-20261215-911", "pending", status="pending")
        self.refused("q-20261215-911")

    def test_approved_without_bens_own_yes_is_refused(self):
        queued("q-20261215-912", "approved")
        self.refused("q-20261215-912")

    def test_other_jobs_are_refused(self):
        queued("q-20261215-913", "approved", by_ben="true", job="outreach")
        self.refused("q-20261215-913")

    def test_edited_after_approval_is_refused(self):
        queued("q-20261215-914", "approved", by_ben="true", status="edited")
        self.refused("q-20261215-914")

    def test_approved_by_ben_gives_subject_and_rendered_body(self):
        queued("q-20261215-915", "approved", by_ben="true")
        issue_id, subject, text, html = nl.approved_issue("q-20261215-915", aq)
        self.assertEqual(issue_id, "q-20261215-915")
        self.assertEqual(subject, "Purplelink in January")
        self.assertIn("ModernPaper 1.2.0", text)
        self.assertIn(f'<a href="{LINK.replace("&", "&amp;")}">ModernTex</a>', html)
        self.assertIn("<h2>Offer</h2>", html)
        self.assertIn(LINK2.replace("&", "&amp;"), html)
        self.assertTrue(text.rstrip().endswith("Ben"))

    def test_the_whole_issue_stays_in_the_draft_section(self):
        fm, body = aq.split_item(make())
        draft = aq.sections(body)["Draft"]
        self.assertIn(LINK, draft)
        self.assertIn(LINK2, draft)
        self.assertEqual(set(aq.sections(body)), set(aq.REQUIRED_SECTIONS))

    def test_top_level_headings_are_refused_in_an_issue(self):
        self.assertIsNone(nl.body_problem(BODY))
        self.assertIn("### ", nl.body_problem("Hi\n\n## What's new\n\nx"))
        self.assertIn("### ", nl.body_problem("# Title\n\nx"))
        self.assertIn("```", nl.body_problem("x\n```\ny"))


class Facts(unittest.TestCase):
    LLMS = """## Products — available now

### ModernPaper (macOS)
- **Status:** Shipping, version 1.2.0 (released 2026-12-07)

### GlobePin (iOS)
- **Status:** Version 1.0 released on the App Store 2026-09-03; current version 1.5.1 (2026-10-31).

### Buddy (macOS)
- **Status:** Version 0.13.2 (2026-12-09): fixes. 0.13.1 (2026-11-25): more fixes.

### Keyfeel (macOS)
- **Status:** Shipping, version 1.11.0 (December 9, 2026); 1.10.0 earlier.

## Pages
- 9.9.9 (2026-12-01) is not a product line
"""

    def test_releases_in_month(self):
        got = [(p, v, d) for p, v, d, _ in nl.releases_in(self.LLMS, dt.date(2026, 12, 1), dt.date(2027, 1, 1))]
        self.assertEqual(got, [("ModernPaper", "1.2.0", "2026-12-07"), ("Buddy", "0.13.2", "2026-12-09"),
                               ("Keyfeel", "1.11.0", "2026-12-09")])

    def test_catalog_rows(self):
        js = ('export const PRODUCT_CATALOG = {\n'
              '  "moderntex": { amount: 1999, name: "ModernTex for macOS", successPath: "/x/" },\n'
              '  "kit-social": { amount: 3900, name: "The Playbook", openEnv: "KIT_SOCIAL_OPEN" },\n'
              '};\n"outside": { amount: 1, name: "no" },\n')
        self.assertEqual(nl.catalog(js), {"moderntex": ("ModernTex for macOS", 1999, False), "kit-social": ("The Playbook", 3900, True)})

    def test_month_helpers(self):
        self.assertEqual(nl.month_range("2026-12"), (dt.date(2026, 12, 1), dt.date(2027, 1, 1)))
        self.assertEqual(nl.last_month(dt.date(2027, 1, 1)), "2026-12")

    def test_expiry_leaves_time_to_approve(self):
        fm, _ = aq.split_item(make())
        self.assertEqual(fm["expires"], "2027-01-12")
        self.assertEqual(fm["target"], "purplelink-newsletter 2027-01")


if __name__ == "__main__":
    unittest.main()
