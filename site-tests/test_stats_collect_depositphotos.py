"""Depositphotos collector: earnings come from the Sold table, never the header balance (2026-12-09).

The "Balance: $0.00" in Depositphotos' page header is the buyer credit balance. The collector read it as contributor
earnings, so the balance stayed $0.00 through four sales (2026-10-28 to 2026-12-01) and the dashboard, which counts
balance rises as sales, showed none of them.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("stats_collect", ROOT / "scripts" / "stats-collect.py")
    mod = importlib.util.module_from_spec(spec)
    argv = sys.argv
    sys.argv = ["stats-collect.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = argv
    return mod


HEADER = "Sign Out Balance: $0.00 Live Chat Seller's Menu Online 525 Pending 0 Unfinished 0 Rejected 58 Deactivated 0"
ROWS = [
    ["", "-", "RSM Subscription", "Dec.01, 2026", "-", "Subscription Plan", "$0.062", "$0 (0%)", "$0.062"],
    ["", "909949280", "DSC_6223.jpeg", "Nov.18, 2026", "L", "Subscription Plan", "$0.150", "$0 (0%)", "$0.150"],
    ["", "909948324", "DSC_5737-Pano.jpeg", "Nov.13, 2026", "XL", "Subscription Plan", "$0.250", "$0 (0%)", "$0.250"],
    ["", "909948324", "DSC_5737-Pano.jpeg", "Oct.28, 2026", "XL", "Subscription Plan", "$0.150", "$0 (0%)", "$0.150"],
]


class FakePage:
    def __init__(self, rows, earned="$0.65"):
        self.rows = rows
        self.earned = earned

    def goto(self, *a, **k):
        pass

    def wait_for_timeout(self, *a):
        pass

    def evaluate(self, _js):
        return {"files_url": "https://depositphotos.com/files.html", "files": HEADER,
                "sales_url": "https://depositphotos.com/sales.html", "sales": "", "rows": self.rows,
                "earned": self.earned}


def test_balance_is_the_sum_of_net_earned_not_the_buyer_header():
    out = _load().collect_depositphotos(FakePage(ROWS))
    assert out["sales"] == 4
    assert out["balance"] == 0.612
    assert out["online"] == 525


def test_no_sales_is_a_real_zero():
    out = _load().collect_depositphotos(FakePage([]))
    assert out["sales"] == 0
    assert out["balance"] == 0


def test_account_bar_total_is_kept_and_small_gap_is_not_flagged():
    out = _load().collect_depositphotos(FakePage(ROWS))
    assert out["earned_total"] == 0.65
    assert "rows_gap" not in out


def test_rows_hidden_behind_load_more_are_flagged():
    out = _load().collect_depositphotos(FakePage(ROWS[:2], earned="$0.65"))
    assert out["balance"] == 0.212
    assert out["rows_gap"] == 0.438


def test_missing_account_bar_leaves_no_total():
    out = _load().collect_depositphotos(FakePage(ROWS, earned=""))
    assert "earned_total" not in out and "rows_gap" not in out
