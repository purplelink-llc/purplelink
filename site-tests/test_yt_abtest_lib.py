"""Parsing and profile-lock helpers of scripts/yt-abtest.py: fixture text only, no browser, no network."""
import importlib.util, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("yt_abtest_lib", os.path.join(ROOT, "scripts", "yt_abtest_lib.py"))
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "yt-abtest")


def fx(name):
    return open(os.path.join(FIX, name)).read()


class ParseReport(unittest.TestCase):
    def test_inconclusive(self):
        r = lib.parse_report(fx("report-inconclusive.txt"))
        self.assertEqual((r["state"], r["result"], r["winner"]), ("finished", "inconclusive", None))
        self.assertEqual(r["shares"], {"A": None, "B": None, "C": None})
        self.assertEqual((r["ran_from"], r["ran_to"]), ("2026-10-14", "2026-10-28"))
        self.assertEqual(r["options"][0]["badge"], "Now visible to all viewers")

    def test_stopped(self):
        r = lib.parse_report(fx("report-stopped.txt"))
        self.assertEqual((r["state"], r["result"], r["winner"]), ("stopped", "stopped", None))
        self.assertEqual(r["ran_from"], "2026-11-06")

    def test_winner_and_shares(self):
        r = lib.parse_report(fx("report-winner.txt"))
        self.assertEqual((r["state"], r["result"], r["winner"]), ("finished", "winner", "B"))
        self.assertEqual(r["shares"], {"A": 42.1, "B": 47.9, "C": 10.0})

    def test_slots_decide_letters(self):
        r = lib.parse_report(fx("report-winner.txt"), slots=[3, 1, 2])
        self.assertEqual(r["winner"], "A")
        self.assertEqual(r["shares"], {"C": 42.1, "A": 47.9, "B": 10.0})

    def test_running(self):
        r = lib.parse_report(fx("report-running.txt"))
        self.assertEqual((r["state"], r["result"], r["winner"]), ("running", None, None))
        self.assertEqual(r["remaining"], "8 hours 17 minutes")

    def test_not_a_report(self):
        self.assertEqual(lib.parse_report("")["state"], "unknown")
        self.assertIsNone(lib.parse_report("Oops, something went wrong.")["result"])

    def test_panel(self):
        self.assertEqual(lib.parse_panel("Thumbnail\nRunning…\nGet suggestions"), "running")
        self.assertEqual(lib.parse_panel("Thumbnail\nResults ready"), "results")
        self.assertEqual(lib.parse_panel("Thumbnail\nSet a thumbnail"), "none")


class MatchEntry(unittest.TestCase):
    def test_by_date(self):
        es = [{"started": "2026-10-14"}, {"started": "2026-12-01"}]
        self.assertEqual(lib.match_entry(es, {"ran_from": "2026-12-01"}), es[1])
        self.assertEqual(lib.match_entry(es, {"ran_from": "2026-10-15"}), es[0])
        self.assertIsNone(lib.match_entry(es, {"ran_from": "2026-11-20"}))
        self.assertIsNone(lib.match_entry(es, {"ran_from": None}))

    def test_single_without_date(self):
        es = [{"started": "2026-10-14"}]
        self.assertEqual(lib.match_entry(es, {"ran_from": None}), es[0])


class StaleLock(unittest.TestCase):
    def _profile(self, d):
        for n in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
            os.symlink("Other-host-1234", os.path.join(d, n))
        open(os.path.join(d, "Cookies"), "w").write("keep")

    def test_removes_links_only_when_not_in_use(self):
        with tempfile.TemporaryDirectory() as d:
            self._profile(d)
            self.assertFalse(lib.clear_stale_profile_lock(d, lambda: True))
            self.assertTrue(os.path.islink(os.path.join(d, "SingletonLock")))
            self.assertTrue(lib.clear_stale_profile_lock(d, lambda: False))
            self.assertEqual(os.listdir(d), ["Cookies"])
            self.assertFalse(lib.clear_stale_profile_lock(d, lambda: False))


if __name__ == "__main__":
    unittest.main()
