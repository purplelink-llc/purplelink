"""Photo revenue when the dashboard runs from a worktree without photo-licensing-workspace (jobs-ro, 2026-12-24)."""
import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import traffic_dashboard as td

REAL_SCRIPT = Path(__file__).resolve().parents[1] / "photo-dashboard.py"
SNAPSHOTS = """snapshot_date,platform,metric,value
2026-11-30,adobe_stock,balance,1.00
2026-11-30,fineartamerica,balance,0
2026-12-20,adobe_stock,balance,4.00
2026-12-20,fineartamerica,balance,0
"""
FAA = "sale_date,product,total\n2026-12-10,Canvas print,44.00\n"
MONTHS = ["2026-11", "2026-12"]


class PhotoDataPath(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.worktree = Path(tmp.name) / "worktree"
        self.shared = Path(tmp.name) / "shared" / "photo-licensing-workspace" / "analytics"
        (self.worktree / "scripts").mkdir(parents=True)
        self.shared.mkdir(parents=True)
        script = self.worktree / "scripts" / "photo-dashboard.py"
        shutil.copy(REAL_SCRIPT, script)
        for name, value in (("_PHOTO_DASHBOARD_CANDIDATES", [script]), ("PHOTO_AN", self.shared), ("_photo_warned", False)):
            patcher = mock.patch.object(td, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, folder, snapshots=SNAPSHOTS):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "snapshots.csv").write_text(snapshots)
        (folder / "faa-sales.csv").write_text(FAA)

    def run_quietly(self, fn):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return fn(), err.getvalue()

    def test_a_worktree_without_photo_data_reads_the_shared_checkout(self):
        self.write(self.shared)
        got, err = self.run_quietly(lambda: td.photo_revenue_by_month(MONTHS))
        self.assertEqual(got, {"2026-11": 1.0, "2026-12": 47.0})   # Adobe's $3.00 rise plus the $44.00 print order
        self.assertEqual(err, "")   # the normal jobs-ro state, nothing to warn about
        self.assertEqual([(r["date"], r["detail"], r["net"]) for r in td.photo_balance_rows(td.photo_sale_rows())
                          if r["date"] >= "2026-12"], [("2026-12-20", "Adobe Stock", 300)])

    def test_every_data_path_moves_and_the_code_stays_in_the_worktree(self):
        self.write(self.shared)
        pd = td._load_photo_dashboard_module()
        self.assertEqual({p.parent for p in (pd.SNAPSHOTS, pd.FAA_LEDGER, pd.PAGE, pd.SUMMARY)} | {pd.AN}, {self.shared})
        self.assertEqual(Path(pd.__file__), self.worktree / "scripts" / "photo-dashboard.py")
        self.assertEqual(pd.faa_orders(), [("2026-12-10", 44.0)])

    def test_a_checkout_with_its_own_photo_data_keeps_it(self):
        self.write(self.shared)
        own = self.worktree / "photo-licensing-workspace" / "analytics"
        self.write(own, SNAPSHOTS.replace("4.00", "9.00"))
        self.assertEqual(td._load_photo_dashboard_module().SNAPSHOTS.resolve(), (own / "snapshots.csv").resolve())
        self.assertEqual(td.photo_revenue_by_month(MONTHS)["2026-12"], 52.0)

    def test_no_photo_data_anywhere_warns_once_and_uses_the_ledgers(self):
        (self.shared / "faa-sales.csv").write_text(FAA)

        def render():
            return td.photo_revenue_by_month(MONTHS), td.photo_balance_rows([]), td.photo_totals_only_note([])

        got, err = self.run_quietly(render)
        self.assertEqual(got, ({"2026-11": 0.0, "2026-12": 44.0}, [], ""))
        self.assertEqual(err.count("photo balances unavailable"), 1)
        self.assertIn(str(self.shared / "snapshots.csv"), err)

    def test_an_empty_snapshot_file_warns_instead_of_crashing(self):
        self.write(self.shared, "snapshot_date,platform,metric,value\n")
        got, err = self.run_quietly(lambda: td.photo_revenue_by_month(MONTHS))
        self.assertEqual(got["2026-12"], 44.0)
        self.assertIn("snapshots.csv has no rows", err)


if __name__ == "__main__":
    unittest.main()
