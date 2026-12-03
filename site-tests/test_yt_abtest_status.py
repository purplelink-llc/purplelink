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

    def test_results_ready_is_a_result_and_one_failure_does_not_drop_the_rest(self):
        self.log.write_text(json.dumps([{"video": v, "status": "Running…"} for v in ("vidDONE", "vidFAIL", "vidRUN")]))
        mod = _load(self.log)
        studio = {"vidDONE": "Thumbnail Learn more Results ready Get suggestions",
                  "vidRUN": "Thumbnail Learn more Running… Get suggestions"}

        def status_of(vid):
            if vid == "vidFAIL":
                raise TimeoutError("document.querySelectorAll('#textbox').length >= 2")
            return studio[vid]

        mod.status_of = status_of
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
            mod.status([])
        self.assertEqual(exit_.exception.code, 1)
        self.assertIn("RESULT vidDONE", out.getvalue())
        self.assertIn("open vidRUN", out.getvalue())
        self.assertIn("ERROR vidFAIL: TimeoutError", err.getvalue())
        saved = {x["video"]: x["status"] for x in json.loads(self.log.read_text())}
        self.assertIn("Results ready", saved["vidDONE"])
        self.assertIn("Running", saved["vidRUN"])
        self.assertEqual(saved["vidFAIL"], "Running…")    # unread, still checked next week

    def test_a_reported_result_is_not_checked_again(self):
        self.log.write_text(json.dumps([{"video": "vidDONE", "status": "Results ready"}]))
        mod = _load(self.log)

        def status_of(vid):
            raise AssertionError("a finished test was opened again")

        mod.status_of = status_of
        with contextlib.redirect_stdout(io.StringIO()):
            mod.status([])


if __name__ == "__main__":
    unittest.main()
