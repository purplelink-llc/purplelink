"""The weekly thumbnail-test check: a finished test is reported, and one video that fails to load does not stop the
others. scripts/yt-abtest.py status is driven with a stubbed Studio reader; no browser, no network."""
import contextlib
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


if __name__ == "__main__":
    unittest.main()
