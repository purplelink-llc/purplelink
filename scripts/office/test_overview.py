"""Tests for the Overview tab's data (overview.py) and its pure page helpers (web/overview.js).
Fixtures are plain snapshot dicts, the shape Office.snapshot() returns; nothing here touches a real office home.
Run: python3 -m pytest -q scripts/office/test_overview.py
"""
import copy
import json
import shutil
import subprocess
import unittest

import test_office as T          # sets the temp OFFICE_HOME etc. before office is imported
import office
import overview as ov

HERE = T.HERE
T0 = 1_800_000_000.0
NAMES = {"website": "Remy", "support": "Mabel", "security": "Iris", "appdev": "Nell", "ops": "Juno", "design": "Pia"}


def worker(rid, **kw):
    w = {"id": rid, "name": NAMES.get(rid, rid), "status": "idle", "pose": "idle", "label": "at the lounge", "task": None,
         "inbox": [], "held": False, "held_why": None, "needs_ben": None, "last_result": None, "error": None,
         "queue": [], "backlog": [], "cooldown_until": None, "perm_request": None, "recommend": None, "started": None}
    w.update(kw)
    return w


def snap(workers=None, **kw):
    s = {"t": T0, "cap": 4, "running": 0, "paused": False, "draining": False, "swarms": [],
         "workers": workers if workers is not None else [worker(r) for r in ("website", "support", "security", "appdev")],
         "unassigned_queue": [], "queue_total": 0,
         "usage": {"pct": 40.0, "limit": 80, "error": None, "resets_at": None, "pace": None},
         "signed_out": None, "out_of_usage": None, "gate": {"open": True, "why": ""}, "done": [], "proposals": [],
         "manager_busy": False}
    s.update(kw)
    return s


def item(i, text="Do the thing", **kw):
    return {"id": f"b{i}", "text": text, "src": "backlog", "t": T0 - 100, "waits": None, "ready": True} | kw


def codes(o):
    return [r["code"] for r in o["idle_reasons"]]


class FixtureTests(unittest.TestCase):
    def test_empty(self):
        o = ov.build(snap())
        self.assertEqual(o["needs_ben"]["total"], 0)
        self.assertEqual(o["running"], {"busy": 0, "cap": 4, "workers": []})
        self.assertEqual(codes(o), ["nothing_queued"])
        self.assertEqual((o["ready"]["n"], o["blocked"]["n"], o["held"]["n"]), (0, 0, 0))
        self.assertTrue(o["health"]["ok"])
        self.assertEqual(o["delivered_since"], [])
        self.assertIn("40% used of 80% allowed", o["plan"]["line"])

    def test_fully_occupied(self):
        ws = [worker(r, status="working", task=f"task {r}", started=T0 - 60) for r in ("website", "support", "security", "appdev")]
        o = ov.build(snap(ws, running=4))
        self.assertEqual(o["idle_reasons"], [])                      # every desk is busy: nothing to explain
        self.assertEqual([w["name"] for w in o["running"]["workers"]], ["Remy", "Mabel", "Iris", "Nell"])
        self.assertEqual(o["running"]["busy"], 4)

    def test_budget_held(self):
        ws = [worker("website", backlog=[item(1), item(2)]), worker("support", backlog=[item(3)]), worker("security"), worker("appdev")]
        gate = {"open": False, "why": "pacing: 1.0% left for today, used 1.3%; back at midnight"}
        o = ov.build(snap(ws, gate=gate, usage={"pct": 61.0, "limit": 80, "error": None, "resets_at": None,
                                                "pace": {"budget": 1.0, "used": 1.3, "reset": T0 + 86400}}))
        self.assertEqual(codes(o), ["gate"])
        self.assertIn("Your own tasks still run", o["idle_reasons"][0]["text"])
        self.assertEqual(o["ready"]["n"], 3)                          # ready work exists; the gate is the reason
        self.assertEqual([r["name"] for r in o["ready"]["roles"]], ["Remy", "Mabel"])
        self.assertFalse(o["plan"]["gate_open"])
        self.assertIn("pacing gate closed", o["plan"]["line"])

    def test_shared_outage_is_one_incident(self):
        ids = ["website", "support", "security", "appdev", "ops", "design"]
        fail = {"ok": False, "t": T0 - 30, "text": "claude: launcher failed"}
        ws = [worker(r, last_result=fail, error="launcher failed") for r in ids]
        inc = [{"id": "i1", "text": "Claude launcher fails at start", "since": T0 - 90, "workers": ids}]
        o = ov.build(snap(ws, incidents=inc))
        self.assertEqual(len(o["health"]["incidents"]), 1)
        self.assertEqual(len(o["health"]["incidents"][0]["workers"]), 6)
        self.assertEqual(o["health"]["unhealthy"], [])                # six workers, one incident, no per-worker rows
        self.assertEqual(codes(o), ["incident"])
        self.assertIn("6 workers affected", o["idle_reasons"][0]["text"])
        self.assertFalse(o["health"]["ok"])

    def test_closed_incident_is_ignored_and_dict_shape_read(self):
        inc = {"a": {"id": "a", "text": "old", "closed": True}, "b": {"id": "b", "text": "live", "workers": ["website"]}}
        o = ov.build(snap(incidents=inc))
        self.assertEqual([i["id"] for i in o["health"]["incidents"]], ["b"])

    def test_nine_pending_items(self):
        ws = [worker("website", needs_ben="Which colour?", recommend="blue", queue=[
                  {"id": "q1", "kind": "email", "target": "a@x.org", "ask": "Reply to A", "risk": "low", "role": "website"},
                  {"id": "q2", "kind": "email", "target": "b@x.org", "ask": "Reply to B", "role": "website"},
                  {"id": "q3", "kind": "instagram-comment", "target": "post 9", "ask": "Comment", "risk": "medium", "role": "website"}]),
              worker("support", needs_ben="Refund?"),
              worker("security", perm_request={"id": "p9", "patterns": ["Bash(npm:*)"], "t": T0 - 500}),
              worker("appdev")]
        done = [{"id": "d1", "role": "appdev", "task": "Fix crash", "text": "Fixed it.", "ok": True, "status": "new", "t": T0 - 4000,
                 "pr": {"url": "u", "number": 12}},
                {"id": "d2", "role": "support", "task": "Reply", "text": "x", "ok": True, "status": "new", "t": T0 - 100,
                 "needs_ben": "Refund?"}]       # the same question as the open ask: one row, not two
        props = [{"id": "pr1", "from_role": "appdev", "title": "Try X", "t": T0 - 9000}]
        un = [{"id": "q4", "kind": "email", "target": "c@x.org", "ask": "Reply to C", "role": None}]
        o = ov.build(snap(ws, done=done, proposals=props, unassigned_queue=un))
        nb = o["needs_ben"]
        # 2 asks + 1 PR review + 1 idea = 4 decisions; 4 drafts; 1 permission
        self.assertEqual((nb["decisions_n"], nb["drafts_n"], nb["perms_n"], nb["inputs_n"]), (4, 4, 1, 0))
        self.assertEqual(nb["total"], 9)
        self.assertEqual(list(nb["drafts_by_channel"]), ["email", "instagram-comment"])    # biggest channel first
        self.assertEqual(nb["drafts_by_channel"]["email"]["count"], 3)
        self.assertEqual([d["key"] for d in nb["decisions"]][:2], ["p-pr1", "d-d1"])         # oldest first
        self.assertEqual({d["key"] for d in nb["decisions"]}, {"p-pr1", "d-d1", "ask-website", "ask-support"})
        ask = next(d for d in nb["decisions"] if d["key"] == "ask-website")
        self.assertEqual((ask["rec"], ask["open"]), ("blue", {"kind": "dog", "id": "website"}))
        self.assertEqual(nb["drafts_by_channel"]["email"]["items"][0]["open"], {"kind": "inbox", "key": "q-q1"})
        self.assertEqual(nb["perms"][0]["key"], "perm-security-p9")

    def test_mixed_blockers(self):
        ws = [worker("website", cooldown_until=T0 + 3700, backlog=[item(1)]),
              worker("support", backlog=[item(2, waits="the tester hands off a build", ready=False, wait=int(T0)),
                                         item(3, waits="Ben confirms the price", ready=False),
                                         item(4, wait={"kind": "ben", "what": "the Stripe key"}, ready=True)]),
              worker("security", held=True, held_why="denials", error="three denials in a row", inbox=[{"id": "x"}]),
              worker("appdev")]
        o = ov.build(snap(ws, paused=True))
        self.assertEqual(codes(o), ["paused", "cooldown", "held"])             # several causes shown together
        self.assertIn("1 h 1 min left", o["idle_reasons"][1]["text"])
        self.assertEqual((o["ready"]["n"], o["blocked"]["n"], o["held"]["n"]), (0, 3, 2))
        self.assertEqual(o["held"]["roles"][0]["n"] + o["held"]["roles"][1]["n"], 2)
        self.assertEqual({r["kind"] for r in o["blocked"]["items"]}, {"condition", "ben"})
        self.assertEqual(o["needs_ben"]["inputs_n"], 1)                # one row per worker
        row = o["needs_ben"]["inputs"][0]
        self.assertEqual((row["n"], row["lines"], row["note"]),        # the legacy "Ben confirms" and the structured wait
                         (2, ["Ben confirms the price", "the Stripe key"], "2 tasks wait, 1 other thing"))
        self.assertEqual(o["needs_ben"]["inputs"][0]["open"]["kind"], "dog")
        un = o["health"]["unhealthy"]
        self.assertEqual([(u["role"], u["kind"]) for u in un], [("security", "held")])

    def test_stop_causes(self):
        o = ov.build(snap(signed_out={"since": T0, "text": "Signed out."}))
        self.assertEqual(codes(o), ["signed_out"])
        o = ov.build(snap(out_of_usage={"since": T0, "text": "No plan left until Fri."}, draining=True))
        self.assertEqual(codes(o), ["draining", "out_of_usage"])
        o = ov.build(snap(swarms=[{"id": "s1", "state": "waiting", "desks": 3, "why": "waiting for 3 free desks"}]))
        self.assertEqual(codes(o), ["swarm"])
        self.assertIn("holding 3 desks", o["idle_reasons"][0]["text"])

    def test_every_backlog_waiting(self):
        ws = [worker("website", backlog=[item(1, waits="a file appears", ready=False)]), worker("support")]
        o = ov.build(snap(ws))
        self.assertEqual(codes(o), ["backlogs_waiting"])
        self.assertEqual(o["blocked"]["n"], 1)

    def test_ready_work_with_no_other_cause_says_so(self):
        o = ov.build(snap([worker("website", backlog=[item(1)])]))
        self.assertEqual(codes(o), ["starting"])

    def test_shared_sign_out_folds_held_workers(self):
        ws = [worker("website", held=True, held_why="signed-out", error="refused"), worker("support", held=True, held_why="ben")]
        o = ov.build(snap(ws, signed_out={"since": T0, "text": "Signed out."}))
        self.assertEqual([u["role"] for u in o["health"]["unhealthy"]], ["support"])      # Ben's hold stays visible

    def test_help_desk_and_quarantine(self):
        ws = [worker("website", last_result={"ok": False, "t": T0 - 5, "text": "Tests failed in step 3"}),
              worker("support", status="working", last_result={"ok": False, "t": T0 - 5})]
        o = ov.build(snap(ws + [worker("security")], quarantine={"security": {"why": "same startup error 3 times"}}))
        self.assertEqual([(u["role"], u["kind"]) for u in o["health"]["unhealthy"]],
                         [("website", "help desk"), ("security", "quarantined")])
        self.assertEqual(o["health"]["unhealthy"][0]["line"], "Tests failed in step 3")

    def test_delivered_since_last_twelve(self):
        done = [{"id": f"d{i}", "role": "website", "task": f"Task {i}", "text": f"NEXT: more\n**Shipped item {i}**", "ok": i != 2,
                 "status": "auto", "t": T0 - i * 60} for i in range(15)]
        o = ov.build(snap(done=done))
        self.assertEqual(len(o["delivered_since"]), 12)
        self.assertEqual(o["delivered_since"][0]["line"], "Shipped item 0")
        self.assertFalse(o["delivered_since"][2]["ok"])
        self.assertEqual(o["delivered_since"][0]["name"], "Remy")

    def test_plan_line_reset_and_unread(self):
        u = {"pct": 63.4, "limit": 80, "error": None, "resets_at": "2026-12-20T15:00:00+00:00", "pace": None}
        reset = ov._epoch(u["resets_at"])
        o = ov.build(snap(usage=u, t=reset - 3 * 86400 - 4 * 3600))
        self.assertEqual(o["plan"]["line"], "Weekly plan 63% used of 80% allowed, resets in 3 d 4 h")
        o = ov.build(snap(usage={"pct": None, "error": "stale", "limit": 80}))
        self.assertIn("not read yet (stale)", o["plan"]["line"])

    def test_total_function_and_deterministic(self):
        for s in ({}, {"workers": None}, {"workers": [{"id": "x"}]}, snap(incidents="bad", quarantine=None)):
            try:
                o = ov.build(s)
            except Exception as ex:   # noqa: BLE001
                self.fail(f"build raised {ex!r} for {s!r}")
            json.dumps(o)
        s = snap([worker("website", needs_ben="Q?", backlog=[item(1)])], done=[{"id": "d", "role": "website", "status": "new", "t": 1}])
        before = copy.deepcopy(s)
        self.assertEqual(ov.build(s), ov.build(s))
        self.assertEqual(s, before)                                     # the snapshot is never changed

    def test_lists_are_capped_but_counted(self):
        done = [{"id": f"d{i}", "role": "website", "task": "t", "status": "new", "ok": True, "t": i} for i in range(45)]
        nb = ov.build(snap(done=done))["needs_ben"]
        self.assertEqual((len(nb["decisions"]), nb["decisions_n"], nb["total"]), (ov.CAP_LIST, 45, 45))


class OfficeIntegrationTests(T.Base):
    def test_snapshot_carries_overview(self):
        s = self.o.snapshot()
        self.assertIn("overview", s)
        self.assertEqual(s["overview"]["running"]["cap"], s["cap"])
        self.assertEqual(set(s["overview"]) >= {"needs_ben", "running", "idle_reasons", "ready", "blocked", "held",
                                                "health", "plan", "delivered_since"}, True)
        json.dumps(s)
        for w in s["workers"]:
            self.assertIn("held_why", w)

    def test_switch_off_and_failure_never_break_state(self):
        self.o.cfg["overview"] = False
        self.assertNotIn("overview", self.o.snapshot())
        self.o.cfg["overview"] = True
        real = office.ov.build
        office.ov.build = lambda *a, **k: 1 / 0
        try:
            s = self.o.snapshot()
        finally:
            office.ov.build = real
        self.assertIn("ZeroDivisionError", s["overview"]["error"])
        self.assertIn("workers", s)

    def test_real_backlog_and_held_worker_show_up(self):
        rid = next(iter(self.o.roles))
        self.o.backlog_add(rid, "Write the release note")
        self.o.workers[rid].held, self.o.workers[rid].held_why = True, "ben"
        s = self.o.snapshot()
        self.assertEqual(s["overview"]["held"]["n"], 1)
        self.assertEqual(s["overview"]["health"]["unhealthy"][0]["kind"], "held")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PageHelperTests(unittest.TestCase):
    def test_helpers(self):
        script = r"""
        require(process.argv[1]);
        const O = globalThis.Overview;
        const nb = { total: 9, decisions_n: 4, decisions: [{ key: "a" }], inputs_n: 0, perms_n: 1, perms: [{ key: "p" }], drafts_n: 4,
          drafts_by_channel: { email: { count: 3, items: [{ key: "q1" }] }, "instagram-comment": { count: 1, items: [] }, other: { count: 0, items: [] } } };
        const d = [{ id: 1, t: 100 }, { id: 2, t: 50 }, { id: 3 }];
        console.log(JSON.stringify({
          line: O.draftsLine(nb.drafts_by_channel), one: O.word("email", 1), odd: O.word("some_kind", 2),
          sec: O.sections(nb).map((s) => [s.id, s.n]), groups: O.sections(nb)[1].groups.map((g) => g.title),
          age: [O.ageText(null, 1000), O.ageText(990, 1000), O.ageText(1000 - 600, 1000), O.ageText(1000 - 7300, 1000), O.ageText(1000 - 200000, 1000)],
          split: [O.delivered(d, 60).fresh.map((x) => x.id), O.delivered(d, 60).older.map((x) => x.id), O.delivered(d, 0).fresh.map((x) => x.id)],
          head: [O.headline({ running: { busy: 4, cap: 4 } }), O.headline({ running: { busy: 3, cap: 4 } }), O.headline({ running: { busy: 0, cap: 4 } }), O.headline(null)],
          need: [O.needCount({ needs_ben: { total: 9 } }), O.needCount(null)],
          pct: [O.planPct({ pct: 140 }), O.planPct({ pct: null }), O.planPct({ pct: 40.5 })] }));
        """
        r = subprocess.run(["node", "-e", script, str(HERE / "web" / "overview.js")], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {
            "line": "3 emails · 1 comment", "one": "1 email", "odd": "2 some kinds",
            "sec": [["decisions", 4], ["drafts", 4], ["perms", 1]], "groups": ["3 emails", "1 comment"],
            "age": ["", "just now", "10 min ago", "2 h ago", "2 d ago"],
            "split": [[1], [2, 3], [1, 2]], "head": ["All desks busy", "1 desk idle", "4 desks idle", "No desks"],
            "need": [9, 0], "pct": [100, None, 40.5]})

    def test_page_wiring(self):
        html = (HERE / "web" / "index.html").read_text()
        self.assertLess(html.index("overview.js"), html.index("office.js"))
        self.assertIn("/static/overview.css", html)
        self.assertIn('id="overview"', html)
        self.assertIn("/static/overview.js", office.FILES)
        self.assertIn("/static/overview.css", office.FILES)
        js = (HERE / "web" / "office.js").read_text()
        for needle in ("goOverview", "#overview", "Overview.render", "openInbox(o.key)"):
            self.assertIn(needle, js)
        css = (HERE / "web" / "overview.css").read_text()
        self.assertNotIn("style=", (HERE / "web" / "overview.js").read_text())
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("min-width: 1024px", css)
        self.assertIn("13fr", css)


if __name__ == "__main__":
    unittest.main()


class InputDedupeAndPlanLine(unittest.TestCase):
    def test_same_missing_input_twice_is_one_row_and_plan_hides_an_off_limit(self):
        snap = {"workers": [{"id": "tester", "name": "Hugo", "backlog": [
                    {"id": "a", "text": "Once Ben prints the first coupon plate, measure it", "waits": "Ben prints the first coupon plate", "wait": {"kind": "ben"}},
                    {"id": "b", "text": "After Ben prints the first coupon plate, log it", "waits": "Ben prints the first coupon plate.", "wait": {"kind": "ben"}}]}],
                "usage": {"pct": 59, "limit": 101}}
        out = ov.build(snap, now=1797440000)
        self.assertEqual(out["needs_ben"]["inputs_n"], 1)
        self.assertEqual(out["needs_ben"]["inputs"][0].get("n"), 2)
        self.assertNotIn("allowed", out["plan"]["line"])
