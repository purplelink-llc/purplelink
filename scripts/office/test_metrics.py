"""Tests for metrics.py (the offline accounting report) and the fresh-session experiment in office.py."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics  # noqa: E402
import office  # noqa: E402
import test_office as T  # noqa: E402

NOW = 1_800_000_000.0


def ev(ev_, role, dt=0, **kw):
    return dict(ev=ev_, role=role, t=NOW - 100 + dt, **kw)


class ClassifyTests(unittest.TestCase):
    def test_kinds(self):
        c = metrics.classify
        self.assertEqual(c("WAITING: the CSV has not arrived"), "waiting")
        self.assertEqual(c("Checked. Still waiting on Mabel."), "waiting")
        self.assertEqual(c("done\nNEEDS BEN: which colour?"), "needs_ben")
        self.assertEqual(c("boom", ok=False), "failed")
        self.assertEqual(c("NOTHING TO DO today"), "nothing")
        self.assertEqual(c("The build is running; I'll report when it ends."), "status")
        self.assertEqual(c("It is running.\nBRANCH: office/x/y\nWORKTREE: /w"), "delivered")
        self.assertEqual(c("I am blocked on the token."), "blocked")
        self.assertEqual(c("Added the page and the test."), "delivered")
        self.assertEqual(c(None), "delivered")
        self.assertEqual(c("WAITING: x\nNEEDS BEN: y"), "waiting")     # waiting beats the question
        self.assertEqual(c("NEEDS BEN: y", ok=False), "needs_ben")


class ReportTests(unittest.TestCase):
    def build(self, events, roles=("rook", "idle"), hours=72):
        return metrics.build(events, roles, hours, now=NOW)

    def test_every_role_appears_even_with_no_activity(self):
        rows = self.build([])
        self.assertEqual(set(rows), {"rook", "idle"})
        self.assertEqual(rows["idle"]["starts_top"], 0)
        self.assertIsNone(rows["idle"]["median_run_s"])
        self.assertIsNone(rows["idle"]["median_run_in"])

    def test_swarm_members_do_not_inflate_the_lead(self):
        events = []
        for i in range(68):
            events += [ev("start", "rook", i, top=True), ev("result", "rook", i + .1, ok=True, top=True, ms=2000, run_in=100)]
            events += [ev("done", "rook", i + .2, id=f"d{i}", top=True, kind="delivered", ok=True)]
        for i in range(5):       # swarm members: their starts, results and done lines are counted apart
            events += [ev("start", "rook", 100 + i, top=False), ev("result", "rook", 100 + i + .1, ok=True, top=False, ms=500),
                       ev("done", "rook", 100 + i + .2, id=f"s{i}", top=False, kind="delivered", ok=True)]
        r = self.build(events)["rook"]
        self.assertEqual((r["starts_top"], r["starts_swarm"], r["results_swarm"], r["ok"]), (68, 5, 5, 68))
        self.assertEqual(r["kinds"]["delivered"], 68)

    def test_legacy_lines_without_top_are_paired_by_their_swarm_field(self):
        events = [ev("start", "rook", 0, origin="ben"), ev("result", "rook", 1, ok=True, swarm="abc", ms=900, run_out=0),
                  ev("done", "rook", 1, id="x", ok=True, line="changed a.txt"),
                  ev("start", "rook", 5, origin="ben"), ev("result", "rook", 6, ok=True, swarm=None, ms=3000)]
        r = self.build(events)["rook"]
        self.assertEqual((r["starts_top"], r["starts_swarm"], r["results_swarm"], r["ok"]), (1, 1, 1, 1))
        self.assertEqual(sum(r["kinds"].values()), 0)           # the swarm member's done line is not the lead's

    def test_duplicates_count_once(self):
        d = ev("done", "rook", 1, id="same", top=True, kind="needs_ben", ok=True)
        s = ev("result", "rook", 1, top=True, ok=False, ms=10, session="s1")
        r = self.build([d, dict(d), s, dict(s)])["rook"]
        self.assertEqual((r["needs_ben"], r["failed"], r["results_top"]), (1, 1, 1))

    def test_missing_fields_stay_unknown_and_instant_failures_need_zero_output(self):
        events = [ev("result", "rook", 1, ok=False, top=True, ms=300, run_out=0),
                  ev("result", "rook", 2, ok=False, top=True, ms=300, run_out=50),
                  ev("result", "rook", 3, ok=True, top=True)]                   # no ms, no tokens at all
        r = self.build(events)["rook"]
        self.assertEqual((r["instant_fail"], r["failed"], r["ok"]), (1, 2, 1))
        self.assertEqual(r["median_run_s"], 0.3)
        self.assertIsNone(r["median_run_in"])

    def test_medians_waiting_unchanged_pushes_and_window(self):
        events = [ev("result", "rook", i, top=True, ok=True, ms=ms, run_in=n)
                  for i, (ms, n) in enumerate([(1000, 10), (3000, 30), (9000, 20)])]
        events += [ev("done", "rook", 4, id="w", top=True, kind="waiting", ok=True), ev("wait-unchanged", "rook", 5),
                   ev("push", "rook", 6, ok=True), ev("push", "rook", 7, ok=True),
                   dict(ev("result", "rook", 0, top=True, ok=True, ms=99000), t=NOW - 80 * 3600)]   # outside 72 h
        r = self.build(events)["rook"]
        self.assertEqual((r["median_run_s"], r["median_run_in"]), (3.0, 20))
        self.assertEqual((r["waiting"], r["unchanged"], r["pushes"]), (1, 1, 2))
        self.assertEqual(r["results_top"], 3)

    def test_cli_reads_a_log_and_role_files(self):
        d = Path(tempfile.mkdtemp(prefix="metrics-"))
        (d / "roles").mkdir()
        (d / "roles" / "a.md").write_text("---\nid: alpha\nname: A\n---\nBrief\n")
        (d / "roles" / "b.md").write_text("---\nname: B\n---\nBrief\n")     # no id: the file name
        (d / "log.jsonl").write_text("not json\n" + json.dumps(ev("push", "alpha", 0, ok=True) | {"t": __import__("time").time()}) + "\n")
        self.assertEqual(metrics.role_ids([d / "roles"]), ["alpha", "b"])
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(metrics.main(["--hours", "72", "--log", str(d / "log.jsonl"), "--roles", str(d / "roles"), "--json"]), 0)
        rows = json.loads(buf.getvalue())
        self.assertEqual((rows["alpha"]["pushes"], rows["b"]["pushes"]), (1, 0))
        self.assertIn("alpha", metrics.render(rows, 72))
        self.assertEqual(metrics.read_log(d / "missing.jsonl"), [])


class LogFieldTests(T.Base):
    def log(self):
        return [json.loads(x) for x in (self.o.home / "log.jsonl").read_text().splitlines()]

    def run_task(self, text, rid="alpha"):
        w = self.o.workers[rid]
        n = w.runs
        self.o.assign(rid, text)
        self.assertTrue(T.wait(lambda: w.runs > n and w.last_result and not w.running and not w.inbox))
        return w

    def test_start_result_and_done_lines_carry_top_kind_and_fresh(self):
        w = self.run_task("plain work")
        log = self.log()
        st = next(e for e in log if e["ev"] == "start")
        self.assertEqual((st["top"], st["fresh"]), (True, False))
        rs = next(e for e in log if e["ev"] == "result")
        self.assertEqual((rs["top"], rs["kind"]), (True, "delivered"))
        dn = next(e for e in log if e["ev"] == "done")
        self.assertEqual((dn["top"], dn["kind"]), (True, "delivered"))
        self.run_task("QUESTIONME please")
        self.assertEqual([e["kind"] for e in self.log() if e["ev"] == "done"][-1], "needs_ben")
        self.assertEqual(w.last_kind, "needs_ben")

    def test_failed_and_waiting_kinds(self):
        self.run_task("SAY[WAITING: the CSV]SAY")
        self.assertEqual([e["kind"] for e in self.log() if e["ev"] == "done"][-1], "waiting")


class ScorecardTests(unittest.TestCase):
    def test_this_week_beside_the_one_before(self):
        day = 86400
        e = [ev("start", "a", origin="self"), ev("start", "a", dt=-3 * day), ev("start", "a", dt=-10 * day),
             ev("result", "a", run_cost=3.0, kind="delivered"), ev("result", "a", run_cost=1.0, kind="waiting"),
             ev("done", "a", kind="delivered"), ev("done", "a", dt=1, kind="delivered"),
             ev("manager-review", None, job="1", state="push"), ev("manager-review", None, job="2", state="rejected"),
             ev("manager-review", None, job="3", state="blocked"), ev("manager-precheck", None, job="4"),
             ev("manager-pr", None, job="1", state="blocked", why="merge conflict with main"),
             ev("manager-pr", None, job="1", state="merged", why=""), ev("manager-pr", None, job="1", state="merged", why=""),
             ev("manager-pr", None, job="9", state="merged", why="was blocked", by="reread"),
             ev("result", "a", dt=-8 * day, run_cost=5.0, kind="waiting")]
        c = metrics.scorecard(e, now=NOW)
        n, b = c["now"], c["before"]
        self.assertEqual((n["runs"], n["usage"], n["delivered"], n["merged"], n["usage_per_delivered"], n["nothing_new_pct"]),
                         (2, 4.0, 2, 1, 2.0, 25))
        self.assertEqual((n["reviews"], n["rejected"], n["returned_unreviewed"], n["conflicts"], n["conflicts_merged"], n["self_starts"]),
                         (2, 1, 1, 1, 1, 1))
        self.assertAlmostEqual(n["longest_quiet_h"], 96, delta=0.5)
        self.assertEqual((b["nothing_new_pct"], b["usage_per_delivered"]), (100, None))
        card = metrics.render_card(c)
        self.assertIn("| PRs merged | 1 | 0 |", card)
        self.assertIn("| Usage per delivered task | 2 | - |", card)
        metrics.render_card(metrics.scorecard([], now=NOW))        # an empty log still renders


class SessionSizeTests(T.Base):
    WAIT = "Publish it once the audit closes"

    def setUp(self):
        super().setUp()
        self.w = self.o.workers["alpha"]
        self.addCleanup(os.environ.pop, "FAKE_CTX", None)
        self.addCleanup(os.environ.pop, "FAKE_WAIT_REPLY", None)

    def run_task(self, text, ctx=None):
        os.environ["FAKE_CTX"] = str(ctx or 1000)
        n = self.w.runs
        self.o.assign("alpha", text)
        self.assertTrue(T.wait(lambda: self.w.runs > n and not self.w.running and not self.w.inbox))
        return self.w.session_id

    def check(self, reply):
        """Run a waiting item's check the way the scheduler does."""
        os.environ["FAKE_WAIT_REPLY"], os.environ["FAKE_CTX"] = reply, "2000"
        it = {"id": "w1", "text": self.WAIT, "src": "backlog", "t": 1, "wait": 1}
        n = self.w.runs
        with self.o.lock:
            self.o._start(self.w, office.WAIT_CHECK.format(cond="the audit closes", task=self.WAIT), "backlog", it)
        self.assertTrue(T.wait(lambda: self.w.runs > n and not self.w.running))

    def test_a_session_past_the_cap_ends_at_the_next_new_task(self):
        sid = self.run_task("SAY[Built the red door.]SAY", 149999)
        self.assertEqual(self.w.ctx, 149999)                       # the subagent's own context did not count
        self.assertEqual(self.run_task("two", 150000), sid)        # under the cap at its start: resumed
        self.assertEqual(self.run_task("Message from Ben (CEO): and the blue one?", 150000), sid)
        new = self.run_task("three")
        self.assertNotEqual(new, sid)
        self.assertEqual(self.w.ctx, 1000)
        think = " ".join(str(e.get("text")) for e in self.w.events)
        self.assertIn("This is a new session", think)
        self.assertEqual(self.run_task("four"), new)

    def test_a_session_whose_transcript_is_gone_starts_again_with_a_handoff(self):
        sid = self.run_task("SAY[Built the red door.]SAY")
        os.environ["FAKE_LOST_SESSION"] = sid
        self.addCleanup(os.environ.pop, "FAKE_LOST_SESSION", None)
        done = len(self.o.done)
        self.o.assign("alpha", "SAY[Painted it.]SAY")
        self.assertTrue(T.wait(lambda: (self.w.last_result or {}).get("text") == "Painted it." and not self.w.running))
        self.assertNotEqual(self.w.session_id, sid)
        self.assertEqual(len(self.o.done), done + 1)               # no failed task on the page
        self.assertIn("Built the red door.", str([e for e in self.w.events][-6:]))
        self.assertFalse(self.w.lost)
        self.assertIsNone(self.o.signed_out)

    def test_the_handoff_is_short_and_dated(self):
        for i in range(5):
            self.run_task(f"SAY[result {i} {'x' * 2500}]SAY")
        h = self.o._handoff("alpha")
        self.assertLess(len(h), 4500)
        self.assertNotIn("result 1 ", h)
        self.assertIn("result 4 ", h)
        self.assertRegex(h, r"- 20\d\d-\d\d-\d\d \d\d:\d\d: ")

    def test_zero_switches_both_off(self):
        self.o.cfg.update(session_max_tokens=0, wait_side_tokens=0)
        sid = self.run_task("one", 900000)
        self.assertEqual(self.run_task("two", 900000), sid)
        self.check("WAITING: the audit")
        self.assertEqual(self.w.session_id, sid)

    def test_a_wait_check_leaves_the_long_session_alone(self):
        sid = self.run_task("one", 100000)
        self.check("WAITING: the audit")
        self.assertEqual((self.w.session_id, self.w.ctx, self.w.side), (sid, 100000, None))
        starts = [json.loads(x) for x in Path(self.o.log_path).read_text().splitlines() if '"ev": "start"' in x]
        self.assertEqual((starts[-1]["side"], starts[-1]["ctx"], starts[-1]["session"]), (True, 100000, None))
        st = json.loads(self.o._state_path().read_text())["workers"]["alpha"]
        self.assertEqual((st["session_id"], st["ctx"]), (sid, 100000))

    def test_a_met_condition_keeps_the_session_that_did_the_work(self):
        sid = self.run_task("one", 100000)
        self.check("The audit closed.\nNEEDS BEN: publish now?")
        self.assertNotEqual(self.w.session_id, sid)                # his answer must reach the session that asked
        self.assertTrue(self.w.waiting_ben)
        self.assertIsNone(self.w.side)

    def test_a_short_session_is_resumed_for_its_wait_check(self):
        sid = self.run_task("one", 20000)
        self.check("WAITING: the audit")
        self.assertEqual(self.w.session_id, sid)


class FreshSessionTests(T.Base):
    def setUp(self):
        super().setUp()
        self.o.cfg["fresh_session_roles"] = ["alpha"]

    def run_task(self, text, **kw):
        w = self.o.workers["alpha"]
        n = w.runs
        self.o.assign("alpha", text, **kw)
        self.assertTrue(T.wait(lambda: w.runs > n and w.last_result and not w.running and not w.inbox))
        return w

    def starts(self):
        return [json.loads(x) for x in (self.o.home / "log.jsonl").read_text().splitlines()
                if json.loads(x)["ev"] == "start"]

    def test_default_is_off(self):
        self.o.cfg["fresh_session_roles"] = []
        w = self.run_task("one")
        sid = w.session_id
        self.run_task("two")
        self.assertEqual(w.session_id, sid)
        self.assertFalse(any(s["fresh"] for s in self.starts()))

    def test_a_new_independent_task_starts_fresh(self):
        w = self.run_task("one")
        sid = w.session_id
        self.run_task("two, a new job")
        self.assertNotEqual(w.session_id, sid)
        self.assertEqual([s["fresh"] for s in self.starts()], [False, True])    # the first run had nothing to drop

    def test_an_answer_to_its_own_ask_resumes(self):
        w = self.run_task("QUESTIONME first")
        self.assertTrue(w.waiting_ben)
        sid = w.session_id
        self.o.message("alpha", "blue")                       # Ben answers: the same session carries on
        self.assertTrue(T.wait(lambda: w.last_result and w.last_result["text"] == "did it" and not w.running))
        self.assertEqual(w.session_id, sid)
        self.assertFalse(self.starts()[-1]["fresh"])

    def test_permission_reruns_waits_followups_and_unfinished_runs_resume(self):
        for text in ("Ben granted Bash(ls:*) for good. Carry on with the task it blocked: x",
                     "The office allowed Edit. Carry on",
                     "This backlog item waits on a condition: c. First check only. Task: t",
                     'Follow-up from Ben on your task "x" (your result: "y"): do z',
                     "Ben says done: he ran the commands", "Message from Ben (CEO): yes, the second one"):
            w = self.run_task("seed")
            sid = w.session_id
            w = self.run_task(text)
            self.assertEqual(w.session_id, sid, text)
        w = self.run_task("SAY[The build is running; I'll report.]SAY")
        self.assertEqual(w.last_kind, "status")
        sid = w.session_id
        self.run_task("a different job")                        # unfinished: keeps the session
        self.assertEqual(w.session_id, sid)
        self.assertFalse(self.starts()[-1]["fresh"])

    def test_ci_fix_and_cut_short_items_resume_new_items_do_not(self):
        w = self.run_task("seed")
        sid = w.session_id
        fresh = lambda item: self.o._fresh_start(w, "plain task", item)
        self.assertTrue(fresh({"id": "n1", "key": None}))
        self.assertFalse(fresh({"id": "n2", "key": "ci:https://x/pr/1:abc"}))
        self.assertFalse(fresh({"id": "n3", "key": "stall:t:5"}))
        self.o._resume_items.add("n4")
        self.assertFalse(fresh({"id": "n4"}))
        self.assertEqual(w.session_id, sid)

    def test_other_roles_and_swarm_members_are_not_touched(self):
        w = self.o.workers["beta"]
        self.o.assign("beta", "one")
        self.assertTrue(T.wait(lambda: w.last_result and not w.running))
        self.assertFalse(self.o._fresh_start(w, "next", None))
        self.o.workers["alpha"].swarm = "s1"
        self.assertFalse(self.o._fresh_start(self.o.workers["alpha"], "x", None))
        self.o.workers["alpha"].swarm = None


if __name__ == "__main__":
    unittest.main()
