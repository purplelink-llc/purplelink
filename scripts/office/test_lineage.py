"""Tests for chain budgets (lineage.py and its hooks in office.py). A small fake `claude` stands in for the CLI.
Run: python3 -m pytest -q scripts/office/test_lineage.py
"""
import json
import os
import stat
import threading
import time
import unittest
from pathlib import Path

import test_office as T      # sets the temp OFFICE_* environment before office is imported, whatever the test order

office, ap, qt = T.office, T.ap, T.qt
import lineage as ln  # noqa: E402

wait, gate_open, TMP = T.wait, T.gate_open, T.TMP

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "email": "ben@example.com"}))
    sys.exit(0)
sid = "sess-" + str(os.getpid())
def out(e): print(json.dumps(e), flush=True)
out({"type": "system", "subtype": "init", "session_id": sid, "apiKeySource": "none", "model": "fake"})
role = os.environ.get("PURPLELINK_OFFICE_ROLE", "")
for line in sys.stdin:
    msg = json.loads(line)["message"]["content"]
    cnt = os.environ.get("LIN_COUNT")
    n = 0
    if cnt:
        n = int(open(cnt).read() or 0) + 1 if os.path.exists(cnt) else 1
        open(cnt, "w").write(str(n))
    reply = os.environ.get("LIN_REPLY_" + role.upper(), os.environ.get("LIN_REPLY", "did it"))
    for sub, rep in json.loads(os.environ.get("LIN_RULES", "[]")):
        if sub in msg:
            reply = rep
    if msg.startswith("Self-start"):
        reply = os.environ.get("LIN_SELF", reply)
    time.sleep(float(os.environ.get("LIN_SLEEP", "0")))
    out({"type": "result", "subtype": "success", "is_error": False, "result": reply.replace("{n}", str(n)),
         "session_id": sid, "num_turns": 1, "duration_ms": 5, "usage": {"output_tokens": 3}, "total_cost_usd": 0.01})
'''

ENV = ("LIN_COUNT", "LIN_REPLY", "LIN_REPLY_ALPHA", "LIN_REPLY_BETA", "LIN_REPLY_GAMMA", "LIN_RULES", "LIN_SELF",
       "LIN_SLEEP")


def write_fake():
    p = TMP / "fake-lineage-claude"
    tmp = TMP / f"fake-lineage.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(FAKE)
    tmp.chmod(tmp.stat().st_mode | stat.S_IEXEC)
    os.replace(tmp, p)
    office.CLAUDE = str(p)


class LineagePureTests(unittest.TestCase):
    def test_allowances_by_source_and_first_run_is_free(self):
        lin = ln.Lineage()
        self.assertEqual({k: lin.allow[k] for k in ("ben", "trigger", "self", "proposal", "legacy")},
                         {"ben": 6, "trigger": 3, "self": 2, "proposal": 3, "legacy": 2})
        rid, kind = lin.start(None, "trigger", "alpha", "x")
        self.assertEqual(kind, "free")
        self.assertEqual(lin.get(rid)["used"], 0)
        kinds = [lin.start(rid, "legacy")[1] for _ in range(4)]
        self.assertEqual(kinds, ["paid", "paid", "paid", None])         # 3 follow-ups, the fourth is refused
        self.assertEqual(lin.get(rid)["used"], 3)
        self.assertFalse(lin.can_run(rid))
        self.assertTrue(lin.can_run(None))
        self.assertTrue(lin.can_run("unknown-root"))

    def test_unrun_root_first_dispatch_is_free_then_paid(self):
        lin = ln.Lineage()
        rid = lin.new_root("trigger", "alpha", "x")
        self.assertEqual(lin.remaining(rid), 4)
        self.assertEqual(lin.start(rid, "legacy")[1], "free")
        self.assertEqual(lin.start(rid, "legacy")[1], "paid")
        self.assertEqual(lin.remaining(rid), 2)

    def test_unknown_root_gets_a_lazy_root_with_its_id(self):
        lin = ln.Lineage()
        rid, kind = lin.start("old1", "legacy", "alpha", "x")
        self.assertEqual((rid, kind), ("old1", "free"))
        self.assertEqual(lin.get("old1")["allow"], 2)

    def test_refund_gives_the_claim_back(self):
        lin = ln.Lineage()
        rid, _ = lin.start(None, "self")
        _, kind = lin.start(rid, "self")
        self.assertEqual(lin.get(rid)["used"], 1)
        lin.refund(rid, kind)
        self.assertEqual(lin.get(rid)["used"], 0)
        r2 = lin.new_root("trigger")
        _, k2 = lin.start(r2, "trigger")
        lin.refund(r2, k2)
        self.assertEqual(lin.start(r2, "trigger")[1], "free")           # the free run was never used

    def test_admit_refuses_an_exhausted_chain_and_keeps_the_text(self):
        lin = ln.Lineage()
        rid, _ = lin.start(None, "self")
        lin.start(rid, "self"), lin.start(rid, "self")
        self.assertTrue(lin.exhausted(rid))
        self.assertFalse(lin.admit(rid, "next", "alpha", "Draft the FAQ"))
        self.assertEqual(lin.get(rid)["parked"][0]["text"], "Draft the FAQ")
        self.assertTrue(lin.first_exhaustion(rid))
        self.assertFalse(lin.first_exhaustion(rid))                       # logged once
        self.assertTrue(lin.admit("nope", "next"))
        self.assertTrue(lin.admit(None, "next"))

    def test_four_concurrent_claims_on_one_remaining_allowance(self):
        lin = ln.Lineage()
        rid, _ = lin.start(None, "self")
        lin.start(rid, "self")                                            # 1 of 2 used
        results, gate = [], threading.Barrier(4)

        def go():
            gate.wait()
            results.append(lin.start(rid, "self")[1])

        ts = [threading.Thread(target=go) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(results, key=str), [None, None, None, "paid"])
        self.assertEqual(lin.get(rid)["used"], 2)

    def test_reserve_is_all_or_nothing_and_a_ben_root_always_grants(self):
        lin = ln.Lineage()
        rid = lin.new_root("self", "alpha", "x")                          # allow 2, first run free
        self.assertFalse(lin.reserve(rid, 4))                             # 1 free + 3 paid > 2
        self.assertEqual(lin.get(rid)["used"], 0)
        self.assertTrue(lin.reserve(rid, 3))                              # 1 free + 2 paid
        self.assertEqual(lin.get(rid)["used"], 2)
        self.assertFalse(lin.can_run(rid))
        ben = lin.new_root("ben", "alpha", "x")
        self.assertTrue(lin.reserve(ben, 9))

    def test_self_count_near_dup_gc_and_roundtrip(self):
        lin = ln.Lineage()
        a = lin.new_root("self", "alpha", "Draft the pricing FAQ docs page", ran=True)
        lin.new_root("self", "beta", "other", ran=True, t=time.time() - 2 * 86400)
        self.assertEqual(lin.self_count(), 1)
        self.assertEqual(lin.self_count(role="beta"), 0)
        self.assertEqual(lin.near_dup_root("Draft the pricing FAQ docs page"), a)
        self.assertIsNone(lin.near_dup_root("Draft the pricing FAQ docs page", exclude=a))
        self.assertIsNone(lin.near_dup_root("Fix the website footer links"))
        old = lin.new_root("trigger", "alpha", "x", t=time.time() - 9 * 86400)
        kept = lin.new_root("trigger", "alpha", "y", t=time.time() - 9 * 86400)
        self.assertEqual(lin.gc({kept}), 1)                               # beta's 2-day root is young: it stays
        self.assertIn(kept, lin.roots)
        self.assertNotIn(old, lin.roots)
        lin2 = ln.Lineage()
        lin2.load(json.loads(json.dumps(lin.dump())))
        self.assertEqual(lin2.roots, lin.roots)


class Base(unittest.TestCase):
    roles = staticmethod(T.partner_roles)

    def setUp(self):
        write_fake()
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["LIN_COUNT"] = str(TMP / f"count-{type(self).__name__}-{self._testMethodName}")
        Path(os.environ["LIN_COUNT"]).unlink(missing_ok=True)
        self.short = qt.SHORT_S
        qt.SHORT_S = 0                      # the fake answers at once: no cooldown for that
        self.hops = office.MAX_HOPS
        self.home = TMP / f"home-lin-{self._testMethodName}"
        self.o = office.Office(office.load_roles(self.roles()), home=self.home)
        self.o.cfg.update(self_start=False, daily_cap=500, pace_enabled=False)
        gate_open(self.o)

    def tearDown(self):
        qt.SHORT_S = self.short
        office.MAX_HOPS = self.hops
        for k in ENV:
            os.environ.pop(k, None)
        for w in self.o.workers.values():
            if w.running:
                w.proc.kill()

    def log(self, ev=None):
        f = self.o.home / "log.jsonl"
        rows = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
        return [e for e in rows if ev is None or e["ev"] == ev]

    def settle(self, rounds=80, strict=True):
        """Schedule until nothing new starts."""
        for _ in range(rounds):
            before = len(self.log("start"))
            self.o.schedule()
            self.assertTrue(wait(lambda: self.o.running_count() == 0, 15))
            time.sleep(0.05)
            self.o.schedule()
            self.assertTrue(wait(lambda: self.o.running_count() == 0, 15))
            if len(self.log("start")) == before:
                return
        if strict:
            self.fail("the office never settled")

    def starts(self, root):
        return [e for e in self.log("start") if e.get("root") == root]


class ChainTests(Base):
    def test_recursive_next_chain_stops_at_the_allowance(self):
        os.environ["LIN_REPLY"] = "Done.\nNEXT: continue the audit part {n}\nNEXT: also check item {n}b\nNEXT: and write note {n}c"
        o = self.o
        o.assign("alpha", "start the audit")
        self.settle()
        starts = self.log("start")
        root = starts[0]["root"]
        self.assertTrue(all(e["root"] == root for e in starts))           # every descendant shares one root
        self.assertEqual(len(starts), 1 + 6)                              # Ben's run is free, then 6 continuations
        r = o.lin.get(root)
        self.assertEqual((r["src"], r["used"], r["allow"]), ("ben", 6, 6))
        self.assertEqual(len(self.log("root-exhausted")), 1)               # once, however many were held back
        left = o.backlog("alpha")
        self.assertTrue(left and all(i["root"] == root for i in left))      # parked, not dropped
        self.assertEqual(self.log("push"), [])
        o.schedule()
        self.assertEqual(o.running_count(), 0)                             # and they stay parked

    def test_parked_items_do_not_fill_the_next_queue_of_a_new_chain(self):
        os.environ["LIN_REPLY"] = "Done.\nNEXT: continue the audit part {n}\nNEXT: also check item {n}b\nNEXT: and write note {n}c"
        o = self.o
        o.assign("alpha", "start the audit")
        self.settle()
        parked = len(o.backlog("alpha"))
        self.assertGreater(parked, 0)
        os.environ["LIN_REPLY"] = "Done.\nNEXT: a brand new job {n}"
        o.assign("alpha", "something else entirely")                     # Ben: a fresh root
        self.settle()
        new = [e for e in self.log("start") if e["task"].startswith("a brand new job")]
        self.assertTrue(new)                                               # the new chain could still queue its NEXT

    def test_a_to_b_to_a_handoffs_stop_at_the_allowance(self):
        office.MAX_HOPS = 99                                               # the hop limit is separate; test the budget
        os.environ["LIN_REPLY_ALPHA"] = "Handed over.\nHANDOFF beta: do the next piece, step {n}"
        os.environ["LIN_REPLY_BETA"] = "Handed back.\nHANDOFF alpha: do the next piece, step {n}"
        o = self.o
        o.backlog_add("alpha", "begin the kit", src="trigger", key="ev1")  # a trigger root: allowance 3
        root = o.backlog("alpha")[0]["root"]
        self.assertEqual(o.lin.get(root)["allow"], 3)
        self.settle()
        starts = self.starts(root)
        self.assertEqual(len(starts), 4)                                   # free + 3
        self.assertEqual([e["role"] for e in starts], ["alpha", "beta", "alpha", "beta"])
        refused = [t for t in o.links if t["state"] == "refused"]
        self.assertEqual(len(refused), 1)
        self.assertIn("budget", refused[0]["why"])
        self.assertEqual(len(self.log("root-exhausted")), 1)
        self.assertEqual(o.backlog("alpha") + o.backlog("beta"), [])       # the refused handoff was never queued
        self.assertEqual(o.lin.get(root)["parked"][0]["src"], "handoff")

    def test_next_to_proposal_to_approval_keeps_the_root(self):
        os.environ["LIN_RULES"] = json.dumps([["start the plan", "Planned.\nNEXT: draft section {n}"],
                                              ["draft section", "Drafted.\nPROPOSE [beta]: Docs page :: write the docs page"]])
        o = self.o
        o.assign("alpha", "start the plan")
        self.settle()
        root = self.log("start")[0]["root"]
        p = next(x for x in o.proposals if x["title"] == "Docs page")
        self.assertEqual((p["status"], p["root"]), ("pending", root))
        n_roots = len(o.lin.roots)
        used = o.lin.get(root)["used"]
        o.proposal_action("approve", p["id"])
        self.assertTrue(wait(lambda: o.workers["beta"].last_result and not o.workers["beta"].running))
        self.assertEqual(len(o.lin.roots), n_roots)                         # approval minted no root
        self.assertEqual(o.lin.get(root)["used"], used + 1)                 # it counts against the same chain
        self.assertEqual(self.starts(root)[-1]["origin"], "proposal")

    def test_approving_a_proposal_of_a_used_up_chain_starts_a_new_chain(self):
        o = self.o
        root = o.lin.new_root("trigger", "alpha", "x", ran=True)
        o.lin.roots[root]["used"] = 3
        o.proposals.append({"id": "p0", "from_role": "alpha", "role": "beta", "title": "T0", "text": "t", "t": 1,
                            "status": "pending", "root": root})
        o.proposal_action("approve", "p0")
        self.assertEqual(o.proposals[-1]["status"], "approved")
        self.assertTrue(wait(lambda: o.workers["beta"].last_result and not o.workers["beta"].running))
        new = self.log("start")[-1]["root"]
        self.assertNotEqual(new, root)                                      # Ben's click: a chain of its own
        self.assertEqual(o.lin.get(new)["src"], "proposal")
        self.assertEqual(o.lin.get(root)["used"], 3)                        # the old chain gains nothing

    def test_an_approved_proposal_parks_when_its_chain_runs_out_before_it_starts(self):
        o = self.o
        root = o.lin.new_root("trigger", "alpha", "x", ran=True)
        o.proposals.append({"id": "p1", "from_role": "alpha", "role": "beta", "title": "T", "text": "t", "t": 1,
                            "status": "pending", "root": root})
        # an approved proposal that is already in the inbox when the chain runs out goes back to pending
        o.lin.roots[root]["used"] = 2
        o.workers["beta"].held = True
        o.proposal_action("approve", "p1")
        self.assertEqual(o.workers["beta"].inbox[0]["root"], root)
        o.lin.roots[root]["used"] = 3
        o.workers["beta"].held = False
        o.schedule()
        self.assertEqual(o.running_count(), 0)
        self.assertEqual(o.proposals[-1]["status"], "pending")
        self.assertIn("budget", o.proposals[-1]["held_why"])
        self.assertEqual(len(o.workers["beta"].inbox), 0)

    def test_a_standalone_proposal_gets_its_own_root_of_three(self):
        o = self.o
        o.proposals.append({"id": "p2", "from_role": "alpha", "role": "beta", "title": "Old one", "text": "t", "t": 1,
                            "status": "pending"})                          # saved before roots existed
        o.proposal_action("approve", "p2")
        self.assertTrue(wait(lambda: o.workers["beta"].last_result and not o.workers["beta"].running))
        root = self.log("start")[-1]["root"]
        r = o.lin.get(root)
        self.assertEqual((r["src"], r["allow"], r["ran"], r["used"]), ("proposal", 3, True, 0))


class SelfStartTests(Base):
    def test_self_start_root_one_at_a_time_and_daily_max(self):
        o = self.o
        o.cfg.update(self_start=True, self_start_gap_min=0, selfstart_daily_max=1)
        os.environ["LIN_SLEEP"] = "0.6"
        os.environ["LIN_SELF"] = "Wrote notes about thing {n}."
        o.schedule()
        self.assertEqual(o.running_count(), 1)
        o.schedule()                                                        # a second desk is free, but one at a time
        self.assertEqual(o.running_count(), 1)
        self.assertTrue(wait(lambda: o.running_count() == 0, 10))
        self.assertEqual(o.lin.self_count(), 1)
        r = next(iter(o.lin.roots.values()))
        self.assertEqual((r["src"], r["allow"], r["ran"]), ("self", 2, True))
        os.environ["LIN_SLEEP"] = "0"

        def again():
            for rid in o.self_last:
                o.self_last[rid] = 0
            o.self_any = 0
            o.schedule()
            self.assertTrue(wait(lambda: o.running_count() == 0, 10))
            time.sleep(0.2)

        again()
        self.assertEqual(len([e for e in self.log("start") if e["origin"] == "self"]), 1)   # the daily maximum holds
        o.cfg["selfstart_daily_max"] = 2
        again()
        self.assertGreaterEqual(len([e for e in self.log("start") if e["origin"] == "self"]), 2)
        self.assertEqual(o.lin.self_count(), 2)

    def test_self_start_is_fair_across_roles(self):
        o = self.o
        o.cfg.update(self_start=True, self_start_gap_min=0, selfstart_daily_max=4)
        for rid in ("alpha", "beta"):
            o.lin.new_root("self", rid, f"old {rid}", ran=True)
        o.lin.new_root("self", "alpha", "another", ran=True)
        o.schedule()
        self.assertTrue(wait(lambda: o.running_count() == 0, 10))
        who = [e["role"] for e in self.log("start") if e["origin"] == "self"]
        self.assertEqual(len(who), 1)
        self.assertIn(who[0], ("gamma", "delta"))                           # alpha and beta already have roots today

    def test_self_start_near_duplicate_of_a_used_up_root_inherits_it(self):
        o = self.o
        o.cfg.update(self_start=True, self_start_gap_min=0)
        o.cfg["selfstart_daily_max"] = 1
        old = o.lin.new_root("trigger", "alpha", "Draft the pricing FAQ docs page", ran=True)
        o.lin.roots[old]["used"] = 3
        os.environ["LIN_SELF"] = "Draft the pricing FAQ docs page\nNEXT: polish the pricing FAQ page now"
        o.schedule()
        self.assertTrue(wait(lambda: o.running_count() == 0, 10))
        dup = self.log("self-dup")
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0]["of"], old)
        self.assertEqual(self.log("backlog-add"), [])                       # its NEXT went to the used-up root: refused
        self.assertEqual(o.lin.get(old)["parked"][0]["src"], "next")
        self.assertEqual(len(self.log("root-exhausted")), 1)

    def test_self_start_prompt_names_objectives_to_avoid(self):
        o = self.o
        o.cfg.update(self_start=True, self_start_gap_min=0)
        os.environ["LIN_COUNT"] = ""
        old = o.lin.new_root("trigger", "alpha", "Rebuild the sitemap index", ran=True)
        o.lin.roots[old]["used"] = 3
        prompts = []
        orig = office.Office._start
        office.Office._start = lambda self, w, task=None, origin=office.BEN, item=None: prompts.append(task)
        try:
            o.schedule()
        finally:
            office.Office._start = orig
        self.assertIn("Rebuild the sitemap index", prompts[0])


class SwarmTests(Base):
    def test_swarm_members_are_claimed_together_from_the_root(self):
        o = self.o
        root = o.lin.new_root("self", "alpha", "x", ran=True)               # allow 2
        with o.lock:
            s = {"id": "s1", "shape": "fanout", "size": 3, "lead": "alpha", "task": "t", "state": "waiting", "why": "",
                 "t": time.time(), "t_launch": None, "t_end": None, "members": ["alpha"], "desks": 1,
                 "est": {"x": 1}, "runs": 0, "cost": 0.0, "models": {}, "color": 0, "wts": {}, "tries": [], "jobs": [],
                 "kept": [], "blocked": [], "judge": None, "board": None, "items": 3, "pushed": False, "root": root}
            o.swarms.append(s)
        o._swarm_end = lambda s, state, why: s.update(state=state, why=why)
        o.lin.roots[root]["used"] = 2
        o._swarm_launch()
        self.assertEqual(s["state"], "stopped")
        self.assertIn("budget", s["why"])
        self.assertEqual(len(self.log("root-exhausted")), 1)
        self.assertEqual(o.running_count(), 0)

    def test_reserve_counts_best_of_n_members(self):
        o = self.o
        root = o.lin.new_root("self", "alpha", "x", ran=True)
        self.assertFalse(o.lin.reserve(root, 3))                            # three members cost 3; the chain has 2
        self.assertTrue(o.lin.reserve(root, 2))
        self.assertEqual(o.lin.get(root)["used"], 2)

    def test_ben_swarm_gets_a_ben_root_and_the_lead_run_uses_it(self):
        o = self.o
        o.swarm_start("alpha", "check twelve things", "fanout", 12)
        self.assertEqual(o.lin.get(o.swarms[-1]["root"])["src"], "ben")
        o.schedule()
        self.assertTrue(wait(lambda: o.workers["alpha"].last_result and not o.workers["alpha"].running, 15))
        starts = [e for e in self.log("start") if e["task"].startswith("Fan-out")]
        self.assertEqual(starts[0]["root"], o.swarms[-1]["root"])


class SafetyTests(Base):
    def test_ben_assigning_to_a_worker_with_an_exhausted_chain_runs_at_once(self):
        os.environ["LIN_REPLY"] = "Done.\nNEXT: continue the audit part {n}\nNEXT: also check item {n}b"
        o = self.o
        o.assign("alpha", "start the audit")
        self.settle()
        old = self.log("start")[0]["root"]
        self.assertTrue(o.lin.exhausted(old))
        parked = len(o.backlog("alpha"))
        self.assertGreater(parked, 0)
        os.environ["LIN_REPLY"] = "fine"
        o.assign("alpha", "Ben has a new job")
        self.assertTrue(wait(lambda: o.workers["alpha"].last_result and o.workers["alpha"].last_result["task"] == "Ben has a new job"
                             and not o.workers["alpha"].running, 15))
        new = self.log("start")[-1]
        self.assertNotEqual(new["root"], old)
        self.assertEqual(o.lin.get(new["root"])["src"], "ben")
        self.assertEqual(len(o.backlog("alpha")), parked)                    # the parked items are still parked

    def test_four_desks_claim_one_remaining_unit_and_only_one_runs(self):
        o = self.o
        root = o.lin.new_root("trigger", "alpha", "shared", ran=True)
        o.lin.roots[root]["used"] = 2                                         # 1 left
        for rid in ("alpha", "beta", "gamma", "delta"):
            o.backlog_put(rid, {"id": "i-" + rid, "text": f"{rid} continues", "src": "next", "t": time.time(), "root": root})
        ts = [threading.Thread(target=o.schedule) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.settle()
        self.assertEqual(len(self.starts(root)), 1)
        self.assertEqual(o.lin.get(root)["used"], 3)
        self.assertEqual(sum(len(o.backlog(rid)) for rid in o.workers), 3)    # the other three stay parked
        self.assertEqual(len(self.log("root-exhausted")), 1)

    def test_restart_mid_chain_keeps_the_count_and_never_grants_extra(self):
        o = self.o
        root = o.lin.new_root("trigger", "alpha", "the audit", ran=True)       # allow 3, run 0 done
        o.lin.roots[root]["used"] = 1
        for k in (1, 2):
            o.backlog_put("alpha", {"id": f"c{k}", "text": f"continue the audit part {k}", "src": "next",
                                    "t": time.time(), "root": root})
        os.environ["LIN_SLEEP"] = "3"
        o.schedule()                                                          # c1 runs: claimed (used 2), saved
        self.assertTrue(wait(lambda: o.workers["alpha"].running, 5))
        self.assertEqual(o.lin.get(root)["used"], 2)
        o.save()
        o2 = office.Office(office.load_roles(self.roles()), home=self.home)     # the daemon restarts mid-run
        (self.home / "PAUSE").write_text("")                                    # the old process must start nothing more
        for w in o.workers.values():
            if w.running:
                w.proc.kill()
        self.assertTrue(wait(lambda: o.running_count() == 0, 5))
        time.sleep(0.3)
        (self.home / "PAUSE").unlink()
        self.assertEqual(o2.lin.get(root)["used"], 2)                          # the claim survived the restart
        back = o2.backlog("alpha")
        self.assertEqual({i["id"] for i in back}, {"c1", "c2"})                # the cut-short item is back, still rooted
        self.assertTrue(all(i["root"] == root for i in back))
        o2.cfg.update(self_start=False, daily_cap=500)
        gate_open(o2)
        os.environ["LIN_SLEEP"] = "0"
        for _ in range(6):
            o2.schedule()
            wait(lambda: o2.running_count() == 0, 15)
        r = o2.lin.get(root)
        self.assertEqual((r["used"], r["allow"]), (3, 3))                      # the retry cost one more; never over the cap
        self.assertEqual(len(o2.backlog("alpha")), 1)                          # the last item stays parked
        self.assertEqual(len([e for e in self.log("start") if e.get("root") == root]), 2)
        for w in o2.workers.values():
            if w.running:
                w.proc.kill()

    def test_a_refused_start_gives_the_claim_back(self):
        o = self.o
        root = o.lin.new_root("trigger", "alpha", "x", ran=True)
        o.backlog_put("alpha", {"id": "i1", "text": "go on", "src": "next", "t": time.time(), "root": root})
        o._auth_ok_until = time.time() + 600
        orig = office.subprocess.Popen

        def boom(*a, **k):
            raise OSError("no such file")

        office.subprocess.Popen = boom
        try:
            o.schedule()
        finally:
            office.subprocess.Popen = orig
        self.assertEqual(o.lin.get(root)["used"], 0)
        self.assertEqual(len(o.backlog("alpha")), 1)

    def test_queue_trigger_from_a_recent_run_inherits_its_chain(self):
        o = self.o
        o.seen["seeded"]["queue"] = True
        (o.home / "PAUSE").write_text("")                                      # queue it, run nothing
        root = o.lin.new_root("ben", "alpha", "draft the post", ran=True)
        w = o.workers["alpha"]
        w.root, w.last_end = root, time.time() - 600
        n = len(o.lin.roots)
        o.queue_triggers([{"id": "q1", "role": "alpha", "job": "job-a", "kind": "post", "target": "x"}])
        it = o.backlog("alpha")[0]
        self.assertEqual((it["src"], it["root"]), ("trigger", root))
        self.assertEqual(len(o.lin.roots), n)                                  # no fresh root for the same objective
        o.lin.roots[root]["used"] = 6                                          # now the chain is used up
        o.queue_triggers([{"id": "q2", "role": "alpha", "job": "job-a", "kind": "post", "target": "y"}])
        self.assertEqual(len(o.backlog("alpha")), 1)
        self.assertEqual(len(o.lin.roots), n)

    def test_an_independent_trigger_starts_its_own_root(self):
        o = self.o
        o.backlog_add("alpha", "CI failed on main", src="trigger", key="ci:1")
        o.backlog_add("alpha", "CI failed on dev", src="trigger", key="ci:2")
        roots = {i["root"] for i in o.backlog("alpha")}
        self.assertEqual(len(roots), 2)

    def test_roots_survive_in_the_backlog_file_and_gc_keeps_outstanding_ones(self):
        o = self.o
        r1 = o.lin.new_root("trigger", "alpha", "a", t=time.time() - 9 * 86400)
        r2 = o.lin.new_root("trigger", "beta", "b", t=time.time() - 9 * 86400)
        o.backlog_put("alpha", {"id": "k1", "text": "left over", "src": "next", "t": 1, "root": r1})
        text = (o.home / "alpha" / "backlog.md").read_text()
        self.assertIn(f"root={r1}", text)
        self.assertEqual(o.backlog("alpha")[0]["root"], r1)
        self.assertEqual(o.lineage_tick(), 1)                                    # r2 goes, r1 has an item queued
        self.assertIn(r1, o.lin.roots)
        self.assertNotIn(r2, o.lin.roots)

    def test_switch_off_turns_the_budgets_off(self):
        o = self.o
        o.cfg["lineage"] = False
        os.environ["LIN_REPLY"] = "Done.\nNEXT: continue the audit part {n}\nNEXT: also check item {n}b"
        o.assign("alpha", "start the audit")
        self.settle(rounds=10, strict=False)
        self.assertEqual(o.lin.roots, {})
        self.assertGreater(len(self.log("start")), 7)
        self.assertEqual(self.log("root-exhausted"), [])


if __name__ == "__main__":
    unittest.main()
