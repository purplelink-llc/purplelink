"""Inbox decision workflow: section order, outward grouping, the keyboard rules (node, against web/inbox.js) and the
server's refusal of a stale approval (python). The fixture is the live nine-item inbox of 2026-12-16: one Ash question,
three Instagram paste-by-hand comments, five cold emails, written in the real queue-file format.
Run: python3 -m pytest -q scripts/office/test_inbox.py
"""
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import hold_trial
import test_office as to
from test_office import Base

office = to.office
HERE = Path(__file__).resolve().parent


def ig(n, user, post, text):
    return (f"---\nid: q-20261216-{n:03d}\njob: meta-comment-drafts-daily\nkind: post\n"
            f'target: "IG comment on @{user} {post} from circledhoops"\nexecutor: ben\nrisk: low\nexpires: 2026-12-19\n'
            f"needs_ben: true\nchannel: instagram\n---\n\n## Ask\nPaste the comment below on https://www.instagram.com/p/{post}/ "
            f"from **Circled Hoops (@circledhoops)**, by hand. Or reject.\n\n## Draft\n```\n{text}\n```\n\n"
            "## If approved\nBen pastes it from Circled Hoops (@circledhoops).\n")


def mail(n, who, addr, subject):
    return (f"---\nid: q-20261216-{n:03d}\njob: company-outreach-email-weekly\nkind: email\ntarget: \"{who}: pitch\"\n"
            f'executor: claude-code\nrisk: low\nexpires: 2026-12-23\nneeds_ben: true\nchannel: email\nrecipient: "{addr}"\n---\n\n'
            f"## Ask\nApprove one cold email to {addr} ({who}).\n\n## Draft\n```\nTo: {addr}\nSubject: {subject}\n\nHello,\n\n"
            "This is a cold email.\n\nBenjamin Ampel\n```\n\n## If approved\nSend through Mail.app as "
            '"Ben from Purplelink LLC <ben@purplelink.llc>", one at a time.\n')


FILES = {
    "q-20261216-007": ig(7, "statmuse", "Dg-e7kDBZRo", "Dec 14 had him at a 33.1 Game Score."),
    "q-20261216-008": ig(8, "tonypestanba", "Dg-ykygtst4", "Second comment text."),
    "q-20261216-009": ig(9, "195to1", "Dg-yj-9r9dn", "Third comment text."),
    "q-20261216-010": mail(10, "Dickinson College", "a@dickinson.example", "A free latexdiff tool"),
    "q-20261216-011": mail(11, "Purdue Graduate School", "b@purdue.example", "LaTeX thesis tools"),
    "q-20261216-012": mail(12, "TidBITS", "ace@tidbits.example", "PITCH: ModernTex - LaTeX editor"),
    "q-20261216-013": mail(13, "Harvard Library", "c@harvard.example", "A free latexdiff tool"),
    "q-20261216-014": mail(14, "82games", "d@82games.example", "Circled Hoops"),
}


class InboxBase(Base):
    def setUp(self):
        super().setUp()
        self.qdir = Path(tempfile.mkdtemp(prefix="inbox-queue-", dir=to.TMP))
        (self.qdir / "pending").mkdir()
        for qid, text in FILES.items():
            (self.qdir / "pending" / f"{qid}.md").write_text(text)
        p = mock.patch.object(office, "QUEUE_DIR", self.qdir)
        p.start()
        self.addCleanup(p.stop)
        self.o.scan_queue()


class StaleApprovalTests(InboxBase):
    def items(self):
        return {q["id"]: q for q in self.o.queue_items}

    def test_snapshot_carries_content_and_version(self):
        q = self.items()["q-20261216-007"]
        self.assertEqual((q["channel"], len(q["rev"])), ("instagram", 64))
        self.assertIn("Dec 14 had him at a 33.1 Game Score.", q["body"])
        self.assertEqual(self.items()["q-20261216-012"]["recipient"], "ace@tidbits.example")

    def _approve(self, qid, **kw):
        calls = []
        ok = subprocess.CompletedProcess([], 0, stdout="approved", stderr="")
        with mock.patch.object(office.subprocess, "run", side_effect=lambda cmd, **k: calls.append(cmd) or ok):
            out = self.o.queue_action("approve", qid, **kw)
        return out, calls

    def test_matching_version_goes_through(self):
        qid = "q-20261216-012"
        out, calls = self._approve(qid, rev=self.items()[qid]["rev"])
        self.assertTrue(out["ok"])
        self.assertEqual(len(calls), 1)
        self.assertIn("--by-ben", calls[0])

    def test_edited_draft_is_refused_and_never_runs_the_cli(self):
        qid = "q-20261216-012"
        seen = self.items()[qid]["rev"]
        f = self.qdir / "pending" / f"{qid}.md"
        f.write_text(f.read_text().replace("Hello,", "Hello again,"))        # an edit after Ben opened it
        out, calls = self._approve(qid, rev=seen)
        self.assertEqual((out["ok"], out.get("stale"), calls), (False, True, []))
        self.assertIn("stale", out["output"])
        self.assertNotEqual(self.items()[qid]["rev"], seen)                   # the page gets the new version to review
        out, calls = self._approve(qid, rev=self.items()[qid]["rev"])
        self.assertTrue(out["ok"])

    def test_outward_item_without_a_version_fails_closed(self):
        for qid in ("q-20261216-007", "q-20261216-010"):
            out, calls = self._approve(qid)
            self.assertEqual((out["ok"], calls), (False, []), qid)
            self.assertIn("stale", out["output"])

    def test_item_that_left_the_queue_is_refused(self):
        out, calls = self._approve("q-20261216-099", rev="0" * 64)
        self.assertEqual((out["ok"], calls), (False, []))

    def test_reject_needs_no_version(self):
        calls = []
        ok = subprocess.CompletedProcess([], 0, stdout="rejected", stderr="")
        with mock.patch.object(office.subprocess, "run", side_effect=lambda cmd, **k: calls.append(cmd) or ok):
            self.assertTrue(self.o.queue_action("reject", "q-20261216-007", "tone")["ok"])
        self.assertEqual(len(calls), 1)

    def test_non_outward_item_without_a_version_still_works(self):
        (self.qdir / "pending" / "q-1.md").write_text("---\nid: q-1\njob: j\nkind: decision\ntarget: t\n---\nbody\n")
        self.o.scan_queue()
        out, calls = self._approve("q-1")
        self.assertTrue(out["ok"])

    def test_http_endpoint_passes_the_version_through(self):
        src = (HERE / "office.py").read_text()
        self.assertIn('office.queue_action("approve", body.get("id"), rev=body.get("rev"))', src)


class InboxRuleTests(InboxBase):
    @staticmethod
    def run_node(script, payload):
        r = subprocess.run(["node", "-e", script, str(HERE / "web" / "inbox.js"), json.dumps(payload)],
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    def fixture(self):
        """The nine items as the page builds them: Ash's ask first in the data, then the queue items."""
        items = [{"key": "ask-appdev", "type": "ask", "w": {"id": "appdev", "name": "Ash"},
                  "line": "Which of the two builds should I ship to testers?", "say": "Ship build 702", "rec": "send"}]
        for q in self.o.queue_items:
            items.append({"key": f"q-{q['id']}", "type": "queue", "q": q, "line": q.get("ask") or q["id"],
                          "rec": "approve", "group": "q:job"})
        return items

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_sections_grouping_and_labels(self):
        script = r"""
        require(process.argv[1]); const I = globalThis.Inbox, items = JSON.parse(process.argv[2]);
        const lay = I.layout(items.slice().reverse());           // the order they arrive in must not matter
        const v = (it) => I.draftView(it.q);
        console.log(JSON.stringify({
          decisions: lay.decisions.map((x) => x.key), missing: lay.missing.length,
          drafts: lay.drafts.map((g) => [g.channel, g.items.length]),
          flat: I.flat(lay).map((x) => x.key),
          ig: lay.drafts[1].items.map((x) => { const d = v(x); return [d.approveLabel, d.copyLabel, d.openLabel, d.url, d.account, d.destination]; }),
          mail: lay.drafts[0].items.map((x) => { const d = v(x); return [d.approveLabel, d.copyLabel, d.openLabel, d.account, d.destination]; }),
          content: lay.drafts[1].items.map((x) => v(x).content).sort(), mailContent: v(lay.drafts[0].items[0]).content.split("\n")[0],
          enter: items.map((x) => I.enterAccepts(x)),
          bulk: [I.bulkAllowed(lay.drafts[0].items), I.bulkAllowed([lay.drafts[0].items[0]]), I.bulkAllowed([lay.decisions[0], lay.decisions[0]])],
        }));
        """
        out = self.run_node(script, self.fixture())
        self.assertEqual(out["decisions"], ["ask-appdev"])                    # Ash first
        self.assertEqual(out["missing"], 0)
        self.assertEqual(out["drafts"], [["Email", 5], ["Instagram", 3]])     # grouped by channel, counts shown
        self.assertEqual(out["flat"][0], "ask-appdev")
        self.assertEqual(len(out["flat"]), 9)
        for label, copy_, open_, url, account, dest in out["ig"]:
            self.assertEqual((label, copy_, open_), ("Approve, I'll paste it", "Copy comment", "Open post"))
            self.assertTrue(url.startswith("https://www.instagram.com/p/"))
            self.assertEqual(account, "Circled Hoops (@circledhoops)")
            self.assertEqual(dest, url)
        for label, copy_, open_, account, dest in out["mail"]:
            self.assertEqual((label, copy_, open_), ("Approve send", None, None))
            self.assertEqual(account, "Ben from Purplelink LLC <ben@purplelink.llc>")
            self.assertIn("@", dest)
        self.assertEqual(out["content"], ["Dec 14 had him at a 33.1 Game Score.", "Second comment text.", "Third comment text."])   # the full text, no fence
        self.assertTrue(out["mailContent"].startswith("To: "))
        self.assertEqual(out["enter"][0], True)                               # Enter: the worker's decision only
        self.assertEqual(set(out["enter"][1:]), {False})
        self.assertEqual(out["bulk"], [False, True, True])                    # no bulk outward approval

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_only_https_links_open_and_missing_inputs_split_out(self):
        script = r"""
        require(process.argv[1]); const I = globalThis.Inbox;
        const q = (ask) => ({ channel: "instagram", kind: "post", target: "IG comment", body: `## Ask\n${ask}\n\n## Draft\n\`\`\`\nhi\n\`\`\`` });
        const asks = [{ type: "ask", key: "a", line: "Pick A or B?" }, { type: "ask", key: "b", line: "I need you to sign in to Reddit for me" },
                      { type: "perm", key: "p" }, { type: "idea", key: "i" }];
        const lay = I.layout(asks);
        console.log(JSON.stringify({
          http: I.draftView(q("Paste on http://example.com/p/1, by hand.")).url,
          js: I.draftView(q("Paste on javascript:alert(1) by hand")).url,
          https: I.draftView(q("Paste on https://example.com/p/1, by hand.")).url,
          plain: I.draftView({ channel: "instagram", kind: "post", target: "t", body: "## Ask\nPost it.\n\n## Draft\n```\nhi\n```" }).paste,
          dec: lay.decisions.map((x) => x.key), miss: lay.missing.map((x) => x.key) }));
        """
        out = self.run_node(script, None)
        self.assertEqual((out["http"], out["js"]), (None, None))
        self.assertEqual(out["https"], "https://example.com/p/1")
        self.assertFalse(out["plain"])
        self.assertEqual((out["dec"], out["miss"]), (["a", "p", "i"], ["b"]))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_keyboard_rules(self):
        script = r"""
        require(process.argv[1]); const I = globalThis.Inbox, items = JSON.parse(process.argv[2]);
        const draft = items.find((x) => x.type === "queue"), ask = items[0];
        const seen = I.seenTracker(), keys = I.keyGuard(), key = "k";
        const st = (now, over) => Object.assign({ now, seenSince: seen.since(key), repeat: false, armed: keys.armed() }, over || {});
        const r = [];
        r.push(I.approveGate(draft, st(1000)).ok);                 // never shown: refused
        seen.show(key, 1000);
        r.push(I.approveGate(draft, st(1599)).ok);                 // 599 ms in view: refused
        r.push(I.approveGate(draft, st(1600)).ok);                 // 600 ms: allowed
        r.push(I.approveGate(draft, st(5000, { repeat: true })).ok);   // a repeated keydown: refused
        keys.spent();                                              // the approve went through
        r.push(I.approveGate(draft, st(5000)).ok);                 // A pressed again without releasing: refused
        keys.up("x"); r.push(keys.armed());                        // another key's keyup does not re-arm
        keys.up("a"); r.push(I.approveGate(draft, st(5000)).ok);   // released and pressed again: allowed
        seen.hide(key); r.push(I.approveGate(draft, st(9000)).ok); // scrolled away: refused
        const clipped = JSON.parse(JSON.stringify(draft)); clipped.q.body_clipped = true; seen.show(key, 0);
        r.push(I.approveGate(clipped, st(9000)).ok);               // too long to have been read here: refused
        r.push(I.approveGate(ask, { now: 0, seenSince: null, repeat: false, armed: true }).ok);   // a worker ask has no dwell
        console.log(JSON.stringify(r));
        """
        self.assertEqual(self.run_node(script, self.fixture()),
                         [False, False, True, False, False, False, True, False, False, True])

    def test_page_wiring(self):
        js = (HERE / "web" / "office.js").read_text()
        for needle in ('"Decisions"', '"Missing inputs"', '"Outward drafts"', '"History"', "Inbox.approveGate", "keys.spent()",
                       "Inbox.bulkAllowed", "Inbox.enterAccepts", "rev: item.q.rev", "if (PermQ.held(e.key, e.repeat))", "Inbox.isOutward(item)) return draftRow"):
            self.assertIn(needle, js)
        self.assertIn('noopener noreferrer" }, v.openLabel', js)


class DeckTests(InboxBase):
    """One card at a time on a phone (Ben 2026-12-31)."""

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_deck_rules(self):
        script = """
require(process.argv[1]); const I = globalThis.Inbox;
const keys = (l) => l.map((i) => i.key);
const items = [{key:'p-1',type:'idea',p:{}},{key:'ask-a',type:'ask',w:{id:'a'},line:'x'},{key:'perm-a-1',type:'perm'},
  {key:'d-1',type:'done',d:{ok:true}},{key:'q-1',type:'queue',q:{channel:'email',kind:'email'}}];
const perms = [{key:'card-x',type:'permcard'}];
const gone = new Set(['ask-a|old','ask-a|new','pq:a|Bash(jq:*)','pq:b|Bash(ls:*)','p-1']);
I.prune(gone, new Set(['ask-a|new','pq:b|Bash(ls:*)']));
console.log(JSON.stringify({
  order: keys(I.deck(items, perms, null, [])),
  pinned: keys(I.deck(items, perms, 'q-1', ['ask-a'])),
  skipped: keys(I.deck(items, perms, null, ['card-x','ask-a'])),
  owner: [I.ownerOf({p:{}}), I.ownerOf({p:{owner_suggest:'s'}}), I.ownerOf({p:{owner:'o',owner_suggest:'s'}}), I.ownerOf({p:{owner:'o'},runBy:'r'})],
  gone: [...gone], settled: [I.settled(1000, 1200), I.settled(1000, 1400)],
  axis: [I.axis(8, 2), I.axis(40, 10), I.axis(-40, 10), I.axis(40, 30), I.axis(5, 40)],
  edge: [I.fromEdge(10, 375), I.fromEdge(180, 375), I.fromEdge(365, 375)],
  right: [I.swiped(160, 343, 0), I.swiped(120, 343, 3), I.swiped(160, 343, -0.5)],
  left: [I.swiped(-130, 343, 0), I.swiped(-100, 343, -3), I.swiped(-100, 343, -3, true), I.swiped(-100, 343, -0.2, true), I.swiped(-130, 343, 0.5)] }));
"""
        self.assertEqual(InboxRuleTests.run_node(script, None), {
            "order": ["ask-a", "card-x", "d-1", "p-1", "q-1"],
            "pinned": ["q-1", "card-x", "d-1", "p-1", "ask-a"],
            "skipped": ["d-1", "p-1", "q-1", "card-x", "ask-a"],
            "owner": [None, "s", "o", "r"],
            "gone": ["ask-a|new", "pq:b|Bash(ls:*)", "p-1"], "settled": [False, True],
            "axis": [None, "x", "x", "y", "y"], "edge": [True, False, True],
            "right": [1, 0, 0],                      # the full distance, never a flick, and pulling back cancels
            "left": [-1, 0, -1, 0, 0]})              # only "Later" can be flicked

    def test_an_answer_never_lands_on_a_newer_question(self):
        w = self.o.workers["alpha"]
        w.waiting_ben = "Keep the old page?"
        seen = next(x for x in self.o.snapshot()["workers"] if x["id"] == "alpha")["needs_ben"]
        w.waiting_ben = "Delete the old page?"
        with mock.patch.object(self.o, "assign") as sent:
            with self.assertRaises(ValueError):
                self.o.message("alpha", "Yes", ask=seen)
            sent.assert_not_called()
            w.waiting_ben = seen
            self.o.message("alpha", "Yes", ask=seen)
            sent.assert_called_once()

    def test_an_idea_nobody_owns_offers_its_proposer_but_still_needs_a_pick(self):
        p = {"id": "x1", "from_role": "alpha", "role": "alpha", "role_explicit": False, "title": "Zzz qqq",
             "text": "Zzz qqq", "t": time.time(), "status": "pending", "root": None}
        self.o.proposals.append(p)
        v = next(x for x in self.o.snapshot()["proposals"] if x["id"] == "x1")
        self.assertEqual((v["owner"], v["owner_suggest"]), (None, "alpha"))
        with self.assertRaises(ValueError):
            self.o.proposal_action("approve", "x1")
        self.assertEqual(p["status"], "pending")
        self.o.proposal_action("approve", "x1", role="alpha")
        self.assertEqual((p["status"], p["role"]), ("approved", "alpha"))

    def _idea(self, pid, title, text=None, frm="alpha", to="alpha", **kw):
        p = {"id": pid, "from_role": frm, "role": to, "title": title, "text": text or title, "t": time.time(),
             "status": "pending", "root": None, **kw}
        self.o.proposals.append(p)
        return p

    def test_the_hold_trial_labels_and_counts_but_starts_nothing(self):
        o = self.o
        free = self._idea("t1", "Fix the order of the export columns")
        kept = self._idea("t2", "Upload the clip", "Upload the clip to the channel")
        self._idea("t3", "Fix the order of the export columns", to="beta")           # another worker's: no say
        self._idea("t4", "Tidy the notes")                                           # the live rule starts it anyway
        self._idea("t5", "Fix the order of the export columns", owner="beta")
        view = {x["id"]: x["trial"] for x in o.snapshot()["proposals"]}
        self.assertEqual(view, {"t1": True, "t2": False, "t3": None, "t4": None, "t5": None})
        self.assertFalse(o._proposal_auto(free))
        self.assertEqual((free["status"], o.backlog("alpha")), ("pending", []))
        o.proposal_action("reject", "t1")
        o.proposal_action("reject", "t2")
        self.assertEqual(kept["status"], "rejected")
        lines = Path(o.log_path).read_text().splitlines()
        self.assertEqual(hold_trial.tally(lines), {"approve": 0, "reject": 1, "rejected": ["t1"]})
        self._idea("t6", "Fix the order of the export columns")
        o.proposal_action("approve", "t6", role="beta")                              # judged before the pick moves it
        self.assertEqual(hold_trial.tally(Path(o.log_path).read_text().splitlines())["approve"], 1)
        late = self._idea("t7", "Fix the order of the export columns")
        with mock.patch.object(hold_trial, "END", 0):
            self.assertIsNone(o._hold_trial(late))

    def test_the_trial_rule_judges_steps_not_words(self):
        ok = lambda t, x=None: hold_trial.screen(t, x or t, "alpha", "alpha")[0]
        for good in ("Add a list of shortcuts to the help page", "Write a test for the delete confirmation",
                     "Document the release checklist", "Explain the order of steps in the setup guide"):
            self.assertTrue(ok(good), good)
        self.assertTrue(ok("Draft the help page", "Draft the help page. Nothing is posted without Ben."))
        for bad in ("Delete the old drafts", "Update the payout account", "Draft the page, then publish it",
                    "Find the old exports and delete them", "Update the privacy page", "Boost the best clip",
                    "Decide which of the two names to keep", "Fix the nightly job", "Rotate the signing keys"):
            self.assertFalse(ok(bad), bad)
        self.assertFalse(hold_trial.screen("Fix the page", "Fix the page", "alpha", "beta")[0])

