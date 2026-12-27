#!/usr/bin/env python3
"""The photo cells of history["revenueDaily"]: a sale is archived once, and a run without snapshots loses nothing.

    python3 scripts/traffic-dashboard/test_photo_archive.py
"""
import csv
import datetime as dt
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="traffic-test-")
os.environ["PURPLELINK_TRAFFIC_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent))

import traffic_dashboard as td  # noqa: E402

PHOTO, MARKET = "Photo licensing", "Etsy, Gumroad, Payhip"
TODAY = dt.date(2026, 12, 24)
_REAL = td._load_photo_dashboard_module()

# Invented snapshots shaped like December 2026: two Etsy sales of $24.99, and an Alamy rise on the 22nd.
SNAPSHOTS = {
    "2026-12-16": {("etsy", "revenue"): 0.0, ("etsy", "sales"): 0.0, ("alamy", "balance"): 0.0},
    "2026-12-18": {("etsy", "revenue"): 24.99, ("etsy", "sales"): 1.0},
    "2026-12-22": {("alamy", "balance"): 3.75},
    "2026-12-24": {("etsy", "revenue"): 49.98, ("etsy", "sales"): 2.0},
}


def order(day):
    return {"id": f"etsy-{day}", "kind": "order", "product": "photo-print", "gross": 2499, "fee": 262, "net": 2237,
            "refunded": 0, "ts": dt.datetime.fromisoformat(f"{day}T12:00:00").timestamp(), "market": "etsy"}


def adobe(day, cents):
    return {"date": day, "source": PHOTO, "detail": "Adobe Stock", "item": "x", "gross": None, "net": cents}


def no_snapshots():
    """photo-dashboard.load() exits when its own snapshots.csv does not exist, as in the jobs-ro worktree."""
    raise SystemExit("no snapshots yet")


class PhotoCells(unittest.TestCase):
    def render(self, history, orders, itemised=(), load=lambda: SNAPSHOTS):
        """One dashboard run's archive step."""
        module = types.SimpleNamespace(load=load, platform_money_asof=_REAL.platform_money_asof)
        status = {}
        with mock.patch.object(td, "_load_photo_dashboard_module", lambda: module), \
                mock.patch.object(td, "photo_sale_rows", lambda: list(itemised)), \
                mock.patch.object(td, "tiktok_sale_rows", lambda: []):
            rows = td.all_sales_rows(orders, None, None, TODAY, photo_status=status)
        return td.archive_revenue_daily(history, rows, status)

    def photo(self, history):
        return {d: v[PHOTO]["received"] for d, v in history["revenueDaily"].items() if PHOTO in v}

    def total(self, history):
        return sum(c["received"] for v in history["revenueDaily"].values() for c in v.values())

    def test_a_rise_archived_before_its_order_arrived_is_removed_once_the_order_is_listed(self):
        h = {}
        self.render(h, [order("2026-12-17")])
        self.assertEqual(self.photo(h), {"2026-12-22": 375, "2026-12-24": 2237})
        before = self.total(h)
        self.render(h, [order("2026-12-17"), order("2026-12-23")])
        self.assertEqual(self.photo(h), {"2026-12-22": 375})
        self.assertNotIn("2026-12-24", h["revenueDaily"])  # nothing else that day, so no empty day stays
        self.assertEqual(h["revenueDaily"]["2026-12-23"][MARKET]["received"], 2237)
        self.assertEqual(self.total(h), before)            # the sale moved source and is still counted once

    def test_other_sources_on_the_day_stay(self):
        h = {}
        self.render(h, [order("2026-12-17")])
        h["revenueDaily"]["2026-12-24"]["App Store"] = {"received": 100, "estimated": 0}
        self.render(h, [order("2026-12-17"), order("2026-12-23")])
        self.assertEqual(h["revenueDaily"]["2026-12-24"], {"App Store": {"received": 100, "estimated": 0}})

    def test_a_photo_sale_on_the_same_day_as_the_stale_rise_is_kept(self):
        h = {}
        sold = [adobe("2026-12-24", 33)]
        self.render(h, [order("2026-12-17")], sold)
        self.assertEqual(self.photo(h)["2026-12-24"], 2270)
        self.render(h, [order("2026-12-17"), order("2026-12-23")], sold)
        self.assertEqual(self.photo(h)["2026-12-24"], 33)

    def test_days_from_a_photo_file_that_is_missing_this_run_are_kept(self):
        # The snapshots load but Adobe's ledger does not: its days have no fresh rows and no matched rise of that amount,
        # including one that falls on the day of a matched rise.
        h = {}
        both = [order("2026-12-17"), order("2026-12-23")]
        self.render(h, both, [adobe("2026-12-10", 61), adobe("2026-12-24", 33)])
        self.render(h, both)
        self.assertEqual(self.photo(h), {"2026-12-10": 61, "2026-12-22": 375, "2026-12-24": 33})

    def test_a_run_without_snapshots_changes_no_archived_photo_cell(self):
        h = {}
        orders, sold = [order("2026-12-17")], [adobe("2026-12-22", 33)]
        self.render(h, orders, sold)
        self.assertEqual(self.photo(h), {"2026-12-22": 408, "2026-12-24": 2237})

        def broken():
            raise ValueError("unreadable")

        for load in (no_snapshots, broken, dict):
            # The second order has arrived, so 12-24 is stale, but without snapshots this run cannot know that.
            self.render(h, orders + [order("2026-12-23")], sold, load)
            self.assertEqual(self.photo(h), {"2026-12-22": 408, "2026-12-24": 2237})
            self.assertIn(MARKET, h["revenueDaily"]["2026-12-23"])  # the other sources are still archived

    def test_a_run_without_snapshots_adds_a_new_day_and_the_next_good_run_completes_it(self):
        h = {}
        both, sold = [order("2026-12-17"), order("2026-12-23")], [adobe("2026-12-22", 33)]
        self.render(h, both, sold, no_snapshots)
        self.assertEqual(self.photo(h), {"2026-12-22": 33})
        self.render(h, both, sold)
        self.assertEqual(self.photo(h), {"2026-12-22": 408})

    def test_the_csv_follows_the_corrected_archive(self):
        h = {}
        self.render(h, [order("2026-12-17")])
        out = Path(TMP) / "photo_archive.csv"
        td.write_revenue_daily_csv(self.render(h, [order("2026-12-17"), order("2026-12-23")]), out)
        with open(out, newline="") as f:
            got = [(r["date"], r["total"]) for r in csv.DictReader(f) if r["source"] == PHOTO]
        self.assertEqual(got, [("2026-12-22", "3.75")])


if __name__ == "__main__":
    unittest.main()
