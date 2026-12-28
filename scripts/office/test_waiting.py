"""Deterministic waiting (office-delphi, plan item 1): waits are parsed into a kind and woken only by their own news.
Replay of the real cases from the 72 h log: Remy '04:33 on 2026-12-15', Mabel's Stripe CSV, Iris's allowlist, Nell's
tester handoff, Juno's unanswered question to Mika. No model call is made by any check here."""
import json
import os
import time
import unittest
from pathlib import Path

import test_office as T
import office
import quiet as qt

ROLES = {"tester": "Tester", "mika": "Mika", "iris": "Iris", "remy": "Remy", "mabel": "Mabel", "nell": "Nell",
         "juno": "Juno", "other": "Other"}
REMY = "Check the nightly export run after 04:33 on 2026-12-15, then summarise it"
MABEL = "Reconcile November once a Stripe balance-transactions CSV and payout export are in"
IRIS = "Finish the rollout once the allowlist change for Iris is confirmed applied"
NELL = "List the box once the tester's handoff and the trademark result are recorded"
JUNO = "Update the page once Mika answers about released"


def roles_dir():
    d = T.TMP / "roles-waiting"
    d.mkdir(exist_ok=True)
    partners = {"nell": "tester", "tester": "nell", "juno": "mika", "mika": "juno"}
    for k, (rid, name) in enumerate(ROLES.items()):
        room = ("hq", "game", "marketing")[k % 3]
        extra = f"partners: {partners[rid]}\n" if rid in partners else ""
        (d / f"{rid}.md").write_text(f"---\nid: {rid}\nname: {name}\ntitle: T {rid}\nhue: 100\ncwd: {T.TMP}\n"
                                     f"tools: Read, Bash(ls:*)\n{extra}room: {room}\n---\nBrief {rid}.\n")
    return d


class Pure(unittest.TestCase):
    def spec(self, text, me="x"):
        return qt.parse_wait(qt.condition(text) or text, ROLES, me)

    def test_real_cases_parse_to_their_kinds(self):
        r = self.spec(REMY, "remy")
        self.assertEqual(r["kind"], "time")
        import datetime as dt
        self.assertEqual(dt.datetime.fromtimestamp(r["at"]), dt.datetime(2026, 12, 15, 4, 33))
        self.assertEqual(self.spec(MABEL, "mabel")["kind"], "ben")
        i = self.spec(IRIS, "iris")
        self.assertEqual((i["kind"], i["roles"]), ("ben", []))          # "Iris" is the waiting role itself
        n = self.spec(NELL, "nell")
        self.assertEqual((n["kind"], n["roles"]), ("handoff", ["tester"]))
        j = self.spec(JUNO, "juno")
        self.assertEqual((j["kind"], j["roles"], j["words"]), ("handoff", ["mika"], ["released"]))
        self.assertEqual(self.spec("Write it once the audit closes", "x")["kind"], "unknown")
        self.assertEqual(self.spec("Post it once `out/result.json` exists", "x")["kind"], "file")

    def test_time_forms_and_a_merely_mentioned_date(self):
        for c in ("on or after 2027-01-22", "04:33 on 2026-12-15", "2026-12-15T04:33:00", "after 2026-12-15 04:33"):
            self.assertIsNotNone(qt.time_of(c), c)
        self.assertIsNone(qt.time_of("the file shows it ended 2026-12-14 04:36"))
        self.assertIsNone(qt.time_of("Ben confirms the flat"))

    def test_ready_rules_by_kind(self):
        t0 = 1_800_000_000.0
        it = {"text": "x", "wait": t0, "t": t0}
        ben = {"kind": "ben", "at": None, "ben": True, "roles": [], "paths": [], "words": []}
        for days in (1, 10, 100):
            self.assertFalse(qt.ready(ben, it, t0 + days * 86400))     # never re-checked on a clock
        self.assertTrue(qt.ready(ben, dict(it, woke="1"), t0 + 5))
        unk = dict(ben, kind="unknown", ben=False)
        self.assertFalse(qt.ready(unk, it, t0 + 6 * 3600 - 1))
        self.assertTrue(qt.ready(unk, it, t0 + 6 * 3600))
        self.assertFalse(qt.ready(unk, dict(it, wn="1"), t0 + 23 * 3600))
        self.assertTrue(qt.ready(unk, dict(it, wn="1"), t0 + 24 * 3600))
        self.assertFalse(qt.ready(unk, dict(it, wn="2"), t0 + 71 * 3600))
        self.assertTrue(qt.ready(unk, dict(it, wn="2"), t0 + 72 * 3600))

    def test_third_unchanged_check_parks_and_only_an_edit_or_wake_frees_it(self):
        unk = {"kind": "unknown", "at": None, "ben": False, "roles": [], "paths": [], "words": []}
        it = {"text": "Write it once the audit closes", "wait": 0, "t": 0}
        flags = []
        for _ in range(3):
            u = qt.unchanged(unk, it)
            flags.append(u["park"])
            it["wn"] = str(u["wn"])
        self.assertEqual(flags, [False, False, True])
        it["wpark"] = qt.sig(it["text"])
        self.assertFalse(qt.ready(unk, it, 1e12))
        self.assertTrue(qt.ready(unk, dict(it, woke="1"), 1e12))
        self.assertTrue(qt.ready(unk, dict(it, text="Write it once the audit is closed"), 1e12))   # edited: unparked

    def test_time_wait_first_check_is_free_then_six_hours(self):
        t0 = 1_800_000_000.0
        sp = {"kind": "time", "at": t0, "ben": False, "roles": [], "paths": [], "words": []}
        it = {"text": "x", "wait": t0 - 100, "t": t0 - 100}
        self.assertFalse(qt.ready(sp, it, t0 - 1))
        self.assertTrue(qt.ready(sp, it, t0))
        self.assertEqual(qt.unchanged(sp, it)["wn"], 0)
        it2 = {"text": "x", "wait": t0 + 10, "wn": "0"}
        self.assertFalse(qt.ready(sp, it2, t0 + 10 + 6 * 3600 - 1))
        self.assertTrue(qt.ready(sp, it2, t0 + 10 + 6 * 3600))

    def test_wake_rules(self):
        t = 1_800_000_000.0
        ben = qt.parse_wait("the allowlist change is confirmed", ROLES, "iris")
        self.assertTrue(qt.wakes(ben, "ben", now_ts=t))
        for src in ("handoff", "trigger", "result"):
            self.assertFalse(qt.wakes(ben, src, frm="tester", text="allowlist change confirmed", now_ts=t))
        timed = qt.parse_wait("after 2099-01-01", ROLES, "x")
        self.assertFalse(qt.wakes(timed, "ben", now_ts=t))
        nell = qt.parse_wait("the tester's handoff and the trademark result", ROLES, "nell")
        self.assertFalse(qt.wakes(nell, "ben", now_ts=t))
        self.assertFalse(qt.wakes(nell, "handoff", frm="mika", now_ts=t))
        self.assertTrue(qt.wakes(nell, "handoff", frm="tester", now_ts=t))
        self.assertFalse(qt.wakes(nell, "result", frm="tester", text="did some other thing", now_ts=t))
        self.assertTrue(qt.wakes(nell, "result", frm="tester", text="The trademark search is clean", now_ts=t))


class Replay(T.Base):
    def setUp(self):
        T.write_fake()
        os.environ.pop("FAKE_SRC", None)
        self.home = T.TMP / f"home-waiting-{self._testMethodName}"
        self.o = office.Office(office.load_roles(roles_dir()), home=self.home)
        self.o.cfg["self_start"] = False
        T.gate_open(self.o, 10.0)

    def evs(self, name):
        p = Path(self.o.log_path)
        return [json.loads(x) for x in p.read_text().splitlines() if f'"ev": "{name}"' in x] if p.exists() else []

    def item(self, rid, text, **kw):
        it = self.o.backlog_add(rid, text, **kw)
        self.assertIsNotNone(it)
        return it

    def fresh(self, rid, iid):
        return next(x for x in self.o.backlog(rid) if x["id"] == iid)

    def age(self, rid, iid, secs):
        o = self.o
        items = o.backlog(rid)
        for x in items:
            if x["id"] == iid:
                x["wait"] = int(time.time() - secs)
        o._backlog_write(rid, items)

    def test_nothing_waiting_ever_dispatches_on_the_clock_or_on_an_unrelated_finish(self):
        o = self.o
        ids = {"mabel": self.item("mabel", MABEL)["id"], "iris": self.item("iris", IRIS)["id"],
               "nell": self.item("nell", NELL)["id"], "juno": self.item("juno", JUNO)["id"],
               "remy": self.item("remy", "Check the nightly export run after 04:33 on 2099-12-15, then summarise")["id"]}
        for rid, iid in ids.items():
            self.age(rid, iid, 30 * 86400)                          # elapsed days change nothing
        o.assign("other", r"SAY[All done: allowlist confirmed, CSV in, handoff recorded, released, trademark clear]SAY")
        self.assertTrue(T.wait(lambda: not o.workers["other"].running and o.workers["other"].runs == 1))
        o.schedule()
        time.sleep(0.4)
        for rid, iid in ids.items():
            self.assertEqual(o.workers[rid].runs, 0, rid)           # zero dispatches
            self.assertFalse(o._ready(rid, self.fresh(rid, iid)), rid)
        self.assertEqual(self.evs("backlog-wake"), [])

    def test_ben_waits_wake_on_ben_only_and_duplicate_events_wake_once(self):
        o = self.o
        m = self.item("mabel", MABEL)
        i = self.item("iris", IRIS)
        self.assertEqual(o.wake("mabel", "x", source="handoff", frm="tester", event="e0"), 0)
        self.assertEqual(o.wake("mabel", "x", source="trigger", event="e1"), 0)
        self.assertEqual(o.wake("mabel", "a message from Ben", source="ben", event="ben:1"), 1)
        self.assertTrue(o._ready("mabel", self.fresh("mabel", m["id"])))
        self.assertEqual(o.wake("mabel", "dup", source="ben", event="ben:1"), 0)   # already woke: nothing again
        self.assertFalse(o._ready("iris", self.fresh("iris", i["id"])))
        # the item is checked, found waiting, and the same event again does not wake it
        it = {k: v for k, v in self.fresh("mabel", m["id"]).items() if k != "woke"}
        it["wait"] = int(time.time())
        o.backlog_put("mabel", it)
        self.assertEqual(o.wake("mabel", "dup", source="ben", event="ben:1"), 0)
        self.assertFalse(o._ready("mabel", self.fresh("mabel", m["id"])))
        self.assertEqual(o.wake("mabel", "again", source="ben", event="ben:2"), 1)

    def test_a_real_message_from_ben_wakes_the_item_and_it_runs_its_check(self):
        o = self.o
        os.environ["FAKE_WAIT_REPLY"] = "WAITING: the payout export is still missing"
        self.addCleanup(os.environ.pop, "FAKE_WAIT_REPLY", None)
        m = self.item("mabel", MABEL)
        o.message("mabel", "I saved the CSV")
        self.assertTrue(T.wait(lambda: self.evs("still-waiting")))    # his message ran, woke it, the check ran once
        self.assertTrue(T.wait(lambda: not o.workers["mabel"].running))
        un = self.evs("wait-unchanged")
        self.assertEqual((un[-1]["kind"], un[-1]["n"]), ("ben", 1))
        back = self.fresh("mabel", m["id"])
        self.assertFalse(o._ready("mabel", back))                     # never a re-check every few minutes
        self.age("mabel", m["id"], 5 * 86400)
        self.assertFalse(o._ready("mabel", self.fresh("mabel", m["id"])))
        n = o.workers["mabel"].runs
        o.schedule()
        time.sleep(0.3)
        self.assertEqual(o.workers["mabel"].runs, n)

    def test_handoff_waits_wake_on_the_named_role_and_its_matching_result(self):
        o = self.o
        n = self.item("nell", NELL)
        self.assertEqual(o.wake("nell", "x", source="ben", event="b"), 0)           # Ben's words are not its news
        o.backlog_put("nell", {"id": "pm1", "text": "ASK from Other: hi", "src": "ask", "t": time.time(), "frm": "other"})
        self.assertFalse(o._ready("nell", self.fresh("nell", n["id"])))           # another role's ask: no wake
        o._wake_related("other", "trademark handoff recorded")
        self.assertFalse(o._ready("nell", self.fresh("nell", n["id"])))
        o._wake_related("tester", "Cleaned the bench.")                            # tester finished, nothing on topic
        self.assertFalse(o._ready("nell", self.fresh("nell", n["id"])))
        o._wake_related("tester", "The trademark search is clean.")
        self.assertTrue(o._ready("nell", self.fresh("nell", n["id"])))
        self.assertEqual(self.evs("backlog-wake")[-1]["why"], "Tester finished a task")
        # duplicate delivery of the same result: consumed once
        it = {k: v for k, v in self.fresh("nell", n["id"]).items() if k != "woke"}
        o.backlog_put("nell", it)
        o._wake_related("tester", "The trademark search is clean.")
        self.assertFalse(o._ready("nell", self.fresh("nell", n["id"])))

    def test_juno_wakes_when_mika_replies_with_a_handoff_or_ask(self):
        o = self.o
        j = self.item("juno", JUNO)
        o.backlog_put("juno", {"id": "r1", "text": "ASK from Nell: x", "src": "ask", "t": time.time(), "frm": "nell"})
        self.assertFalse(o._ready("juno", self.fresh("juno", j["id"])))
        o.backlog_put("juno", {"id": "r2", "text": "Reply from Mika: released", "src": "reply", "t": time.time(),
                               "frm": "mika"}, top=True)
        self.assertTrue(o._ready("juno", self.fresh("juno", j["id"])))

    def test_time_wait_ignores_wakes_files_and_ben_until_its_moment(self):
        o = self.o
        t = self.item("remy", "Check the export once the nightly run after 04:33 on 2099-12-15 has finished")
        self.assertEqual(o.wake("remy", "x"), 0)
        self.assertEqual(o.wake("remy", "x", source="ben", event="e"), 0)
        self.assertFalse(o._ready("remy", self.fresh("remy", t["id"])))
        spec = o._wait_spec("remy", t)
        self.assertEqual(spec["kind"], "time")
        past = dict(self.fresh("remy", t["id"]), text="Check the export on or after 2020-01-01", wait=0, t=0)
        self.assertTrue(o._ready("remy", past))                                    # its moment passed: the first check

    def test_unknown_wait_backs_off_then_parks_visibly_and_survives_a_restart(self):
        o = self.o
        u = self.item("other", "Write the note once the audit closes")
        os.environ["FAKE_WAIT_REPLY"] = "WAITING: audit open"
        self.addCleanup(os.environ.pop, "FAKE_WAIT_REPLY", None)
        self.assertFalse(o._ready("other", self.fresh("other", u["id"])))
        self.age("other", u["id"], 6 * 3600 + 5)
        self.assertTrue(o._ready("other", self.fresh("other", u["id"])))
        for n, slot in ((1, 24), (2, 72), (3, None)):
            o.schedule()
            self.assertTrue(T.wait(lambda: len(self.evs("wait-unchanged")) == n and not o.workers["other"].running))
            self.assertFalse(o._ready("other", self.fresh("other", u["id"])))
            if slot:
                self.age("other", u["id"], slot * 3600 + 5)
                self.assertTrue(o._ready("other", self.fresh("other", u["id"])))
                o.workers["other"].last_end = 0
                o.cool.clear()
        self.assertEqual(len(self.evs("wait-park")), 1)
        self.age("other", u["id"], 400 * 86400)
        self.assertFalse(o._ready("other", self.fresh("other", u["id"])))
        snap = next(x for x in o.snapshot()["workers"] if x["id"] == "other")["backlog"][0]
        self.assertTrue(snap["parked"])
        self.assertEqual(snap["wait_kind"], "unknown")
        o2 = office.Office(office.load_roles(roles_dir()), home=self.home)         # restart: still parked, still quiet
        self.assertFalse(o2._ready("other", next(x for x in o2.backlog("other") if x["id"] == u["id"])))
        self.assertEqual(o2.wake("other", "a message from Ben", source="ben", event="ben:9"), 1)
        self.assertTrue(o2._ready("other", next(x for x in o2.backlog("other") if x["id"] == u["id"])))

    def test_a_named_file_wakes_on_a_changed_fingerprint_not_on_a_clock(self):
        o = self.o
        f = T.TMP / f"waiting-flag-{self._testMethodName}.json"
        f.unlink(missing_ok=True)
        it = self.item("other", f"Publish the numbers once `{f.name}` is updated")
        self.age("other", it["id"], 3 * 86400)
        self.assertFalse(o._ready("other", self.fresh("other", it["id"])))
        f.write_text("{}")
        self.assertTrue(o._ready("other", self.fresh("other", it["id"])))
        self.assertEqual(o._wait_spec("other", it)["kind"], "file")

    def test_a_named_folder_ignores_the_offices_own_files(self):
        o, d = self.o, self.home / "other"
        d.mkdir(parents=True, exist_ok=True)
        it = self.item("other", f"Reconcile once the export is in `{d}/`")
        self.assertEqual(o._wait_spec("other", it)["paths"], [f"{d}/"])
        self.age("other", it["id"], 3600)                             # the backlog file itself is newer than the check
        (d / "notes.md").write_text("checked, nothing yet")
        self.assertFalse(o._ready("other", self.fresh("other", it["id"])))
        waiting = self.fresh("other", it["id"])
        o._wait_unchanged("other", waiting, "the export")              # the baseline is taken
        o.backlog_put("other", dict(waiting, wait=int(time.time() - 3600)))
        o._backlog_write("other", [dict(waiting, wait=int(time.time() - 3600))])
        (d / "notes.md").write_text("checked again")
        self.assertFalse(o._ready("other", self.fresh("other", it["id"])))
        (d / "export.csv").write_text("a,b")                           # what it waits for
        self.assertTrue(o._ready("other", self.fresh("other", it["id"])))

    def test_a_file_that_keeps_changing_wakes_once_a_day_after_five_empty_checks(self):
        spec = {"kind": "ben", "at": None, "ben": True, "roles": [], "paths": ["x.csv"], "words": []}
        t0 = 1_800_000_000.0
        it = {"text": "x", "wait": t0, "wn": "4"}
        self.assertTrue(qt.ready(spec, it, t0 + qt.FILE_GAP_S, True))
        it["wn"] = "5"
        self.assertFalse(qt.ready(spec, it, t0 + 23 * 3600, True))
        self.assertTrue(qt.ready(spec, it, t0 + 24 * 3600, True))
        self.assertTrue(qt.ready(spec, dict(it, woke="1"), t0 + 60))   # Ben's message still wakes it at once

    def test_only_a_workers_own_old_items_are_archived_and_they_come_back(self):
        o, day = self.o, 86400
        old = time.time() - 15 * day
        rows = [("n1", "next", "Tidy the map", old), ("n2", "next", "Tidy the door", time.time() - 13 * day),
                ("b1", "backlog", "Ben asked for this", old), ("t1", "trigger", "CI failed on a branch", old),
                ("h1", "handoff", "Mika sent this", old), ("n3", "next", "Read the numbers on or after 2099-01-22", old),
                ("n4", "next", "Write it once the audit closes", old)]
        o._backlog_write("other", [{"id": i, "src": s, "text": x, "t": t} for i, s, x, t in rows])
        ids = lambda: [x["id"] for x in o.backlog("other")]
        self.assertEqual(o.archive_tick(), 2)
        self.assertEqual(ids(), ["n2", "b1", "t1", "h1", "n3"])
        self.assertEqual(o.archive_tick(), 0)
        self.assertIn("other n1: Tidy the map", o.digest_tick(force=True))
        self.assertEqual(o.backlog_restore("other", "n4"), {"restored": "n4"})
        self.assertEqual(ids()[-1], "n4")
        o.backlog_restore("other", "n4")                              # twice adds it once
        self.assertEqual(ids().count("n4"), 1)
        self.assertEqual(o.archive_tick(), 0)                         # restored: its 14 days start again
        with self.assertRaises(KeyError):
            o.backlog_restore("other", "nope")
        o.cfg["archive_days"] = 0
        o._backlog_write("other", [{"id": "n9", "src": "next", "text": "Old", "t": old}])
        self.assertEqual(o.archive_tick(), 0)

    def test_goals_reach_a_self_start_only_when_ben_wrote_them(self):
        self.assertEqual(self.o._goals(), "")
        (self.home / "goals.md").write_text("1. Ship the map\n")
        self.assertIn("1. Ship the map", self.o._goals())
        self.assertIn("GOAL:", self.o._goals())

    def test_switch_off_keeps_the_legacy_wakes(self):
        o = self.o
        o.cfg["wait_structured"] = False
        m = self.item("mabel", MABEL)
        o._wake_related("other", "anything")                          # legacy: only a role named in the text wakes it
        self.assertFalse(o._ready("mabel", self.fresh("mabel", m["id"])))
        n = self.item("nell", NELL)
        o._wake_related("tester", "Cleaned the bench.")
        self.assertTrue(o._ready("nell", self.fresh("nell", n["id"])))   # the old rule: any finish of a named role
        self.age("mabel", m["id"], 2 * 86400)
        self.assertTrue(o._ready("mabel", self.fresh("mabel", m["id"])))  # and the daily re-check

    def test_dict_wait_is_read_as_given(self):
        o = self.o
        it = {"id": "d1", "text": "Do it once ready", "t": time.time(), "wait": {"kind": "ben", "ben": True}}
        self.assertEqual(o._wait_spec("other", it)["kind"], "ben")


if __name__ == "__main__":
    unittest.main()
