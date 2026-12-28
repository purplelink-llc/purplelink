"""Cross-module wiring of the Delphi round-1 workstreams: health -> attention, lineage -> overview, wait check is free."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_office import Base  # noqa: E402,F401  (first: it points OFFICE_HOME and friends at a temp dir)
import autopilot as ap  # noqa: E402
import health as hl  # noqa: E402
import office  # noqa: E402


class WiringTests(Base):
    def setUp(self):
        super().setUp()
        self.pushed, self._push = [], ap.push
        ap.push = lambda t, b, priority="high", click=None: self.pushed.append((t, b, priority, click)) or True

    def tearDown(self):
        ap.push = self._push
        super().tearDown()

    def test_open_incident_is_one_urgent_push_and_shows_in_overview(self):
        o, t = self.o, time.time()
        for rid in ("alpha", "beta"):
            fp = hl.fingerprint("claude", 1, 300, 0, "Invalid API key - please run /login")
            for ev in o.health.note_run(rid, "claude", False, fp, t):
                o.log(**ev)
        self.assertEqual(len(o.health.open), 1)
        o.attn_tick()
        o.attn_tick()
        self.assertEqual(len(self.pushed), 1)
        whys = [json.loads(l).get("why") for l in o.log_path.read_text().splitlines() if '"ev": "push"' in l]
        self.assertEqual(whys, ["urgent:incident"])
        snap = o.snapshot()
        self.assertEqual(len(snap["overview"]["health"]["incidents"]), 1)
        self.assertIn("alpha", snap["overview"]["health"]["incidents"][0]["workers"])

    def test_exhausted_chain_item_is_blocked_in_overview(self):
        o = self.o
        root = o.lin.new_root("trigger", "alpha", "fix the thing", ran=True)
        o.lin.roots[root]["used"] = o.lin.roots[root]["allow"]
        o.backlog_put("alpha", {"id": ap.new_id(), "text": "one more follow-up", "src": "backlog", "t": time.time(),
                                "root": root})
        snap = o.snapshot()
        self.assertIn(root, snap["lineage"]["exhausted"])
        blocked = snap["overview"]["blocked"]["items"]
        self.assertTrue(any(r.get("why") == "chain budget used" for r in blocked), blocked)

    def test_wait_check_claims_no_chain_run(self):
        o = self.o
        w = o.workers["alpha"]
        root = o.lin.new_root("trigger", "alpha", "x", ran=True)
        item = {"id": "i1", "text": "later", "root": root}
        task = office.WAIT_CHECK.format(cond="a file appears", task="later")
        self.assertEqual(o._begin(w, task, "backlog", item), "off")
        self.assertEqual(o.lin.roots[root]["used"], 0)


if __name__ == "__main__":
    unittest.main()
