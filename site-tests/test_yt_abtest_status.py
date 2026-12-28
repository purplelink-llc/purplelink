"""The weekly thumbnail-test check: a finished test is reported, and one video that fails to load does not stop the
others. scripts/yt-abtest.py status is driven with a stubbed Studio reader; no browser, no network."""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "yt-abtest.py"
FIX = Path(__file__).resolve().parent / "fixtures" / "yt-abtest"


def _load(log_path):
    with mock.patch.dict(os.environ, {"YT_ABTEST_LOG": str(log_path)}):
        spec = importlib.util.spec_from_file_location("yt_abtest_under_test", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.LOG = str(log_path)
    return mod


class StatusCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "ab-tests.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_report_is_captured_and_one_failure_does_not_drop_the_rest(self):
        self.log.write_text(json.dumps([{"video": v, "started": "2026-10-14", "status": "Running…"}
                                        for v in ("vidDONE", "vidFAIL", "vidRUN")]))
        mod = _load(self.log)
        done = (FIX / "report-winner.txt").read_text().replace("December 1, 2026", "October 14, 2026")
        studio = {"vidDONE": ("Thumbnail Results ready", done, [1, 2, 3]),
                  "vidRUN": ("Thumbnail Running…", (FIX / "report-running.txt").read_text(), [1, 2, 3])}

        def read_studio(vid):
            if vid == "vidFAIL":
                raise TimeoutError("document.querySelectorAll('#textbox').length >= 2")
            return studio[vid]

        mod.read_studio = read_studio
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
            mod.status([])
        self.assertEqual(exit_.exception.code, 1)
        self.assertIn("RESULT vidDONE", out.getvalue())
        self.assertIn("winner=B", out.getvalue())
        self.assertIn("open vidRUN", out.getvalue())
        self.assertIn("ERROR vidFAIL: TimeoutError", err.getvalue())
        saved = {x["video"]: x for x in json.loads(self.log.read_text())}
        self.assertEqual((saved["vidDONE"]["result"], saved["vidDONE"]["winner"]), ("winner", "B"))
        self.assertEqual(saved["vidDONE"]["shares"], {"A": 42.1, "B": 47.9, "C": 10.0})
        self.assertEqual(saved["vidRUN"]["result_state"], "running")
        self.assertNotIn("result", saved["vidRUN"])
        self.assertEqual(saved["vidFAIL"]["status"], "Running…")    # unread, still checked next week

    def test_a_captured_result_is_not_checked_again(self):
        self.log.write_text(json.dumps([{"video": "vidDONE", "started": "2026-10-14", "result_state": "finished",
                                         "result": "inconclusive"}]))
        mod = _load(self.log)

        def read_studio(vid):
            raise AssertionError("a finished test was opened again")

        mod.read_studio = read_studio
        with contextlib.redirect_stdout(io.StringIO()):
            mod.status([])

    def test_a_report_that_does_not_open_is_an_error(self):
        self.log.write_text(json.dumps([{"video": "vidRUN", "started": "2026-12-17", "status": "Running…"}]))
        mod = _load(self.log)
        mod.read_studio = lambda vid: ("Thumbnail Running…", "", [])
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            mod.status([])
        self.assertIn("report did not open", err.getvalue())
        self.assertNotIn("result_state", json.loads(self.log.read_text())[0])


class FakeTab:
    def __init__(self, pos):
        self.pos, self.events = pos, []

    def eval(self, js):
        return self.pos

    def send(self, method, **kw):
        self.events.append(kw.get("type"))

    def tap(self, x, y, pause=0):
        self.events.append("tap")


class StartCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "ab-tests.json"
        self.mod = _load(self.log)
        self.mod.WEEKLY_LOG = str(self.log)
        self.mod.time = mock.Mock()
        self.thumbs = [str(Path(self.tmp.name) / f"{k}.jpg") for k in "ABC"]
        for p in self.thumbs:
            Path(p).write_bytes(b"x")
        self.mod.ytt = mock.Mock()      # any thumbnail change would be recorded here
        self.mod.read_studio = lambda vid: ("Thumbnail Running…", (FIX / "report-running.txt").read_text(), [1, 2, 3])

    def _start(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.start("vid", *self.thumbs)

    def test_a_running_test_is_recorded_and_left_alone(self):
        self.mod.slot_match = lambda vid, paths: {1: "A", 2: "B", 3: "C"}
        self._start()
        self._start()       # a second run adds nothing
        saved = json.loads(self.log.read_text())
        self.assertEqual([x["video"] for x in saved], ["vid"])
        self.mod.ytt.apply.assert_not_called()

    def test_a_running_test_with_other_thumbnails_is_refused(self):
        self.mod.slot_match = lambda vid, paths: {1: "A", 2: "C", 3: "B"}
        with self.assertRaises(SystemExit):
            self._start()
        self.assertFalse(self.log.exists())
        self.mod.ytt.apply.assert_not_called()

    def test_a_click_outside_the_page_is_an_error(self):
        tab = FakeTab([self.mod.VIEWPORT[0] + 5, 300])
        with self.assertRaisesRegex(LookupError, "outside the page"):
            self.mod._tap(tab, "", "Select")
        self.assertEqual(tab.events, [])

    def test_hover_moves_the_pointer_before_the_click(self):
        tab = FakeTab([100, 100])
        self.mod._tap(tab, "", "Options", hover=True)
        self.assertEqual(tab.events, ["mouseMoved"] * 3 + ["tap"])


class RemainingCase(unittest.TestCase):
    def test_start_date_from_time_remaining(self):
        lib = _load(Path("/nonexistent")).lib
        now = dt.datetime(2026, 12, 23, 9, 0)
        self.assertEqual(lib.started_from_remaining("Estimated time remaining: 11 days 3 hours…", now), "2026-12-20")
        self.assertEqual(lib.started_from_remaining("Estimated time remaining: 8 hours 17 minutes…", now), "2026-12-09")
        self.assertIsNone(lib.started_from_remaining("Test running…", now))


if __name__ == "__main__":
    unittest.main()
