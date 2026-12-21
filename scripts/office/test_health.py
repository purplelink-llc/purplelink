"""Tests for the shared outage breaker (health.py) and its call sites in office.py."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_office  # noqa: E402,F401  (sets the OFFICE_* temp-home env before office is imported, same as its tests)
import health as hl  # noqa: E402
import office  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="office-health-test-"))

# The 2026-12-15 outage, from the live log (t, role, ok, ms, out_tokens, exit code): every run ended in about 0.3 s
# with no output. Nova (Codex) is not in that window of the log; her line is added with the same failure.
OUTAGE = [(1797195312, 'gamedev', 463), (1797195313, 'gamedev', 335), (1797195313, 'finance', 307),
          (1797195316, 'gamedev', 291), (1797195318, 'gamedev', 281), (1797195656, 'quinn', 367),
          (1797195656, 'iris', 379), (1797195656, 'gamedev', 401), (1797195656, 'ada', 367),
          (1797196294, 'iris', 342), (1797196294, 'scholar', 393), (1797196294, 'quinn', 395),
          (1797196295, 'gamedev', 14605), (1797196585, 'scholar', 376), (1797196585, 'iris', 340),
          (1797196585, 'ada', 324), (1797196585, 'quinn', 337), (1797196892, 'ada', 318), (1797196892, 'scholar', 391),
          (1797196892, 'gamedev', 347), (1797196892, 'iris', 317), (1797197206, 'scholar', 8591),
          (1797197206, 'iris', 341), (1797197206, 'quinn', 325), (1797197206, 'ada', 329), (1797197505, 'scholar', 443),
          (1797197505, 'ada', 344), (1797197506, 'quinn', 366), (1797197506, 'gamedev', 401)]
TEXT = "Invalid API key - please run /login"


def fail(h, rid, t, engine="claude", text=TEXT, ms=300, code=1):
    fp = hl.fingerprint(engine, code, ms, 0, text)
    return h.note_run(rid, engine, False, fp, t)


class FingerprintTests(unittest.TestCase):
    def test_noise_is_stripped(self):
        a = hl.fingerprint("claude", 1, 300, 0, "Error 2026-12-15T05:16:01.123Z session 1774b743-fb13-4ceb-9aee-f6f56e661d41 "
                           "cwd /Volumes/Extreme SSD/RubbleFront failed at 05:16:01 (pid 58953)")
        b = hl.fingerprint("claude", 1, 900, 0, "Error 2026-12-16T11:02:44Z session 4a1ee989-a11c-47c8-ae2d-4ea3fe66323d "
                           "cwd /Users/x/Tapefolio failed at 11:02:44 (pid 60304)")
        self.assertEqual(a["key"], b["key"])

    def test_different_code_or_text_differs(self):
        base = hl.fingerprint("claude", 1, 300, 0, TEXT)["key"]
        self.assertNotEqual(base, hl.fingerprint("claude", 2, 300, 0, TEXT)["key"])
        self.assertNotEqual(base, hl.fingerprint("claude", 1, 300, 0, "role file missing")["key"])

    def test_only_instant_silent_failures(self):
        self.assertIsNone(hl.fingerprint("claude", 1, 1000, 0, TEXT))
        self.assertIsNone(hl.fingerprint("claude", 1, 300, 5, TEXT))
        self.assertIsNone(hl.fingerprint("claude", 0, 300, 0, TEXT, ok=True))


class IncidentTests(unittest.TestCase):
    def test_two_workers_open_one_incident(self):
        h = hl.Health()
        self.assertEqual(fail(h, "ada", 1000), [])
        ev = fail(h, "quinn", 1050)
        self.assertEqual([e["ev"] for e in ev], ["incident-open"])
        self.assertEqual(ev[0]["roles"], ["ada", "quinn"])
        self.assertEqual(len(h.open), 1)
        self.assertEqual(fail(h, "iris", 1060), [])           # a third victim joins, no second incident
        self.assertEqual(len(h.open), 1)
        self.assertIn("iris", h.open[0]["roles"])

    def test_same_worker_twice_is_not_an_incident(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        fail(h, "ada", 1010)
        self.assertEqual(h.open, [])

    def test_slow_pair_is_not_an_incident(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        self.assertEqual(fail(h, "quinn", 1000 + hl.WINDOW_S + 5), [])
        self.assertEqual(h.open, [])

    def test_pause_probe_backoff_and_close(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        fail(h, "quinn", 1010)
        self.assertTrue(h.blocked("claude", 1500))
        self.assertEqual(h.admit("iris", "claude", None, True, 1500), (False, []))
        ok, ev = h.admit("iris", "claude", None, True, 1010 + 600)        # pause over: one probe
        self.assertTrue(ok)
        self.assertEqual([e["ev"] for e in ev], ["incident-probe"])
        self.assertFalse(h.admit("ada", "claude", None, True, 1700)[0])  # a second start waits for the probe
        ev = fail(h, "iris", 1625)
        self.assertEqual(ev[0]["ev"], "incident-backoff")
        self.assertEqual(h.open[0]["paused_until"], 1625 + 1200)
        for want, t0 in ((2400, 3000), (3600, 6000), (3600, 12000)):    # 20, then 40, 60, 60 minutes
            self.assertTrue(h.admit("iris", "claude", None, True, h.open[0]["paused_until"] + 1)[0])
            fail(h, "iris", t0)
            self.assertEqual(h.open[0]["paused_until"], t0 + want)
        self.assertTrue(h.admit("iris", "claude", None, True, h.open[0]["paused_until"] + 1)[0])
        ev = h.note_run("iris", "claude", True, None, 20000)
        self.assertEqual([e["ev"] for e in ev], ["incident-close"])
        self.assertEqual(h.open, [])
        self.assertTrue(h.admit("ada", "claude", None, True, 20001)[0])

    def test_clean_run_by_anyone_closes(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        fail(h, "quinn", 1010)
        self.assertEqual(h.note_run("scholar", "claude", True, None, 1100)[0]["ev"], "incident-close")

    def test_released_probe_frees_the_slot(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        fail(h, "quinn", 1010)
        t = 1700
        self.assertTrue(h.admit("iris", "claude", None, True, t)[0])
        h.release("claude", "iris")
        self.assertTrue(h.admit("ada", "claude", None, True, t + 1)[0])

    def test_stale_probe_stops_blocking(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        fail(h, "quinn", 1010)
        self.assertTrue(h.admit("iris", "claude", None, True, 1700)[0])
        self.assertTrue(h.blocked("claude", 1700 + hl.PROBE_STALE_S - 1))
        self.assertFalse(h.blocked("claude", 1700 + hl.PROBE_STALE_S + 1))

    def test_usage_reset_time_is_respected(self):
        h = hl.Health()
        fp = hl.fingerprint("claude", 1, 300, 0, TEXT)
        h.note_run("ada", "claude", False, fp, 1000)
        h.note_run("quinn", "claude", False, fp, 1010, reset_at=1010 + 7200)
        self.assertEqual(h.open[0]["paused_until"], 1010 + 7200)
        h2 = hl.Health()
        h2.note_run("ada", "claude", False, fp, 1000)
        h2.note_run("quinn", "claude", False, fp, 1010, reset_at=1010 + 30 * 86400)   # not a usage reset
        self.assertEqual(h2.open[0]["paused_until"], 1010 + 600)

    def test_engines_are_independent(self):
        h = hl.Health()
        fail(h, "ada", 1000)
        fail(h, "quinn", 1010)
        self.assertTrue(h.blocked("claude", 1100))
        self.assertFalse(h.blocked("codex", 1100))
        self.assertTrue(h.admit("nova", "codex", None, True, 1100)[0])
        # and a clean Codex run does not close a Claude incident
        self.assertEqual(h.note_run("nova", "codex", True, None, 1200), [])
        self.assertTrue(h.blocked("claude", 1300))
        # a Codex-only outage leaves Claude alone
        g = hl.Health()
        fail(g, "nova", 1000, "codex", "bridge failed")
        fail(g, "mira", 1010, "codex", "bridge failed")
        self.assertTrue(g.blocked("codex", 1100))
        self.assertFalse(g.blocked("claude", 1100))

    def test_common_launcher_failure_covers_both_engines(self):
        h = hl.Health()
        fail(h, "ada", 1000, "claude", "launcher broke")
        fail(h, "nova", 1010, "codex", "launcher broke")
        self.assertEqual(h.open[0]["engines"], ["claude", "codex"])
        self.assertTrue(h.blocked("claude", 1100) and h.blocked("codex", 1100))

    def test_unrelated_failures_do_not_make_an_incident(self):
        h = hl.Health()
        fail(h, "ada", 1000, text="role file bad")
        fail(h, "quinn", 1010, text="disk full")
        self.assertEqual(h.open, [])


class QuarantineTests(unittest.TestCase):
    def test_isolated_bad_role_quarantines_after_three(self):
        h = hl.Health()
        self.assertEqual(fail(h, "ada", 1000, text="bad role config"), [])
        self.assertEqual(fail(h, "ada", 1300, text="bad role config"), [])
        ev = fail(h, "ada", 1600, text="bad role config")
        self.assertEqual([e["ev"] for e in ev], ["quarantine"])
        self.assertEqual(h.open, [])
        self.assertFalse(h.admit("ada", "claude", None, True, 1700)[0])
        self.assertTrue(h.admit("quinn", "claude", None, True, 1700)[0])      # others untouched

    def test_other_worker_failing_prevents_quarantine(self):
        h = hl.Health()
        fail(h, "ada", 1000, text="x a")
        fail(h, "quinn", 1100, text="y b")
        fail(h, "ada", 1300, text="x a")
        self.assertEqual(fail(h, "ada", 1600, text="x a"), [])
        self.assertEqual(h.quarantine, {})

    def test_a_different_failure_restarts_the_count(self):
        h = hl.Health()
        fail(h, "ada", 1000, text="one")
        fail(h, "ada", 1300, text="one")
        fail(h, "ada", 1600, text="two")
        self.assertEqual(h.quarantine, {})

    def test_lifted_by_clean_run_ben_message_and_role_change(self):
        for how in ("clean", "ben", "mtime"):
            h = hl.Health()
            for t in (1000, 1300, 1600):
                fail(h, "ada", t, text="bad")
            h.quarantine["ada"]["mtime"] = 50.0
            if how == "clean":
                ev = h.note_run("ada", "claude", True, None, 2000)
            elif how == "ben":
                ev = h.unquarantine("ada", "ben-message", 2000)
            else:
                self.assertFalse(h.admit("ada", "claude", 50.0, True, 2000)[0])
                ok, ev = h.admit("ada", "claude", 99.0, True, 2000)
                self.assertTrue(ok)
            self.assertIn("unquarantine", [e["ev"] for e in ev], how)
            self.assertEqual(h.quarantine, {})


class ReplayTests(unittest.TestCase):
    def test_replay(self):
        h = hl.Health()
        evs = []
        for t, rid, ms in sorted(OUTAGE + [(1797195317, "nova", 300)]):
            engine = "codex" if rid == "nova" else "claude"
            evs += h.note_run(rid, engine, False, hl.fingerprint(engine, 1, ms, 0, ""), t)
        names = [e["ev"] for e in evs]
        self.assertEqual(names.count("incident-open"), 1, names)
        self.assertEqual(h.quarantine, {})
        self.assertNotIn("quarantine", names)
        inc = h.open[0]
        for rid in ("ada", "quinn", "iris", "gamedev", "scholar", "nova", "finance"):
            self.assertIn(rid, inc["roles"])
        self.assertEqual(inc["engines"], ["claude", "codex"])

    def test_replay_with_probes_is_bounded_and_recovers(self):
        h = hl.Health()
        fail_ = lambda rid, t, ms: h.note_run(rid, "claude", False, hl.fingerprint("claude", 1, ms, 0, ""), t)
        starts = 0
        probes = 0
        order = sorted(OUTAGE)
        # what the daemon does: each retry tick asks admit() before starting; only a start that is let through runs
        for t, rid, ms in order:
            if h.open or t == order[0][0]:
                if h.open:
                    ok, ev = h.admit(rid, "claude", None, True, t)
                    probes += sum(e["ev"] == "incident-probe" for e in ev)
                    if not ok:
                        continue
            starts += 1
            fail_(rid, t, ms)
        self.assertLess(starts, len(order))
        self.assertEqual(len(h.open), 1)
        self.assertEqual(h.quarantine, {})
        self.assertLessEqual(probes, 4)
        end = max(t for t, _, _ in order) + 4000
        ok, ev = h.admit("ada", "claude", None, True, end)
        self.assertTrue(ok)
        evs = h.note_run("ada", "claude", True, None, end + 5)
        self.assertEqual([e["ev"] for e in evs], ["incident-close"])
        self.assertEqual(h.open, [])


class PersistenceTests(unittest.TestCase):
    def test_export_load_roundtrip_keeps_state_and_clears_probe(self):
        h = hl.Health()
        for t in (100, 400, 700):
            fail(h, "iris", t, text="other bad")
        fail(h, "ada", 1000)
        fail(h, "quinn", 1010)
        h.admit("scholar", "claude", None, True, 1700)
        inc, q = json.loads(json.dumps(h.export()))
        h2 = hl.Health(inc, q)
        self.assertEqual(len(h2.open), 1)
        self.assertEqual(h2.open[0]["roles"], h.open[0]["roles"])
        self.assertFalse(h2.open[0]["probing"])
        self.assertIn("iris", h2.quarantine)
        self.assertEqual(hl.Health({}, None).open, [])
        self.assertEqual(hl.Health(None, None).quarantine, {})


def make_office(name, **cfg):
    d = TMP / f"roles-{name}"
    d.mkdir(exist_ok=True)
    for rid, extra in (("alpha", ""), ("beta", ""), ("gamma", "engine: codex\nmodel: codex\n")):
        (d / f"{rid}.md").write_text(f"---\nid: {rid}\nname: {rid.title()}\ntitle: T {rid}\nhue: 100\ncwd: {TMP}\n"
                                     f"tools: Read\nshifts: S {rid}\nqueue_jobs: j-{rid}\n{extra}---\nBrief {rid}.\n")
    o = office.Office(office.load_roles(d), home=TMP / f"home-{name}")
    o.cfg.update(self_start=False, **cfg)
    return o


def run_exit(o, rid, code, ms, text="", ok=False, out=0):
    w = o.workers[rid]
    w.started = time.time() - 1
    w.hruns = [{"ok": ok, "ms": ms, "out": out, "text": text}]
    with o.lock:
        o._health_exit(w, code, False)


class OfficeTests(unittest.TestCase):
    def test_exit_hook_opens_one_incident_and_logs_it(self):
        o = make_office("hook")
        run_exit(o, "alpha", 1, 300, TEXT)
        run_exit(o, "beta", 1, 320, TEXT)
        self.assertEqual(len(o.health.open), 1)
        evs = [json.loads(x) for x in o.log_path.read_text().splitlines()]
        opened = [e for e in evs if e["ev"] == "incident-open"]
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0]["roles"], ["alpha", "beta"])
        self.assertTrue(opened[0]["fingerprint"])
        self.assertEqual([e for e in evs if e["ev"] == "quarantine"], [])

    def test_starts_pause_on_the_engine_but_not_bens_tasks_or_other_engines(self):
        o = make_office("gate")
        run_exit(o, "alpha", 1, 300, TEXT)
        run_exit(o, "beta", 1, 320, TEXT)
        started = []
        o._start = lambda w, task=None, origin=office.BEN, item=None: started.append((w.role["id"], origin))
        o.gate = lambda: {"open": True}
        for rid in ("alpha", "gamma"):
            o.backlog_add(rid, f"work for {rid}")
        o.schedule()
        self.assertEqual([s[0] for s in started], ["gamma"])           # Codex worker runs; Claude workers wait
        self.assertEqual(len(o.backlog("alpha")), 1)                    # nothing lost
        o.assign("beta", "Ben asks")                                    # Ben's own task is never held back
        self.assertIn(("beta", office.BEN), started)

    def test_probe_after_pause_is_single(self):
        o = make_office("probe")
        run_exit(o, "alpha", 1, 300, TEXT)
        run_exit(o, "beta", 1, 320, TEXT)
        o.health.open[0]["paused_until"] = time.time() - 1
        started = []
        o._start = lambda w, task=None, origin=office.BEN, item=None: started.append(w.role["id"])
        o.gate = lambda: {"open": True}
        o.backlog_add("alpha", "a")
        o.backlog_add("beta", "b")
        o.schedule()
        self.assertEqual(len(started), 1)
        self.assertTrue(o.health.open[0]["probing"])

    def test_isolated_bad_config_quarantines_and_keeps_backlog(self):
        o = make_office("quar")
        for _ in range(3):
            run_exit(o, "alpha", 2, 200, "role file is broken")
        self.assertIn("alpha", o.health.quarantine)
        self.assertEqual(o.health.open, [])
        started = []
        o._start = lambda w, task=None, origin=office.BEN, item=None: started.append(w.role["id"])
        o.gate = lambda: {"open": True}
        o.backlog_add("alpha", "kept")
        o.backlog_add("beta", "go")
        o.schedule()
        self.assertEqual(started, ["beta"])
        self.assertEqual([i["text"] for i in o.backlog("alpha")], ["kept"])
        o.assign("alpha", "Ben says hi")                                # Ben's message lifts it
        self.assertNotIn("alpha", o.health.quarantine)

    def test_restart_keeps_state(self):
        o = make_office("restart")
        run_exit(o, "alpha", 1, 300, TEXT)
        run_exit(o, "beta", 1, 320, TEXT)
        for _ in range(3):
            run_exit(o, "gamma", 2, 200, "bridge config bad")
        o.save()
        o2 = office.Office(o.roles, home=o.home)
        self.assertEqual(len(o2.health.open), 1)
        self.assertEqual(o2.health.open[0]["roles"], ["alpha", "beta"])
        self.assertIn("gamma", o2.health.quarantine)
        api = o2.health.snapshot()
        self.assertEqual(api["incidents"][0]["state"], "open")

    def test_switch_off(self):
        o = make_office("off", health_breaker=False)
        run_exit(o, "alpha", 1, 300, TEXT)
        run_exit(o, "beta", 1, 320, TEXT)
        self.assertEqual(o.health.open, [])
        self.assertTrue(o._health_admit(o.workers["alpha"]))

    def test_died_before_any_result_counts_as_a_failed_run(self):
        o = make_office("early")
        for rid in ("alpha", "beta"):
            w = o.workers[rid]
            w.started = time.time() - 0.2
            w.hruns = []
            with o.lock:
                o._health_exit(w, 1, True)
        self.assertEqual(len(o.health.open), 1)

    def test_clean_run_closes_incident(self):
        o = make_office("close")
        run_exit(o, "alpha", 1, 300, TEXT)
        run_exit(o, "beta", 1, 320, TEXT)
        run_exit(o, "beta", 0, 5000, "done", ok=True, out=40)
        self.assertEqual(o.health.open, [])
        names = [json.loads(x)["ev"] for x in o.log_path.read_text().splitlines()]
        self.assertIn("incident-close", names)


if __name__ == "__main__":
    unittest.main()
