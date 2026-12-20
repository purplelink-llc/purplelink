"""Alamy sales collector: the rounded "Sales to date" header must never become money (B-35, 2026-12-07).

On 2026-12-05 the itemized "(N item(s) totalling $X)" line did not render, the collector fell back to the header,
which rounds to whole dollars, and wrote $16 against an exact $15.92. Net revenue rose and fell by 8 cents.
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


class FakePage:
    def __init__(self, body):
        self.url = "https://www.alamy.com/alamycontributorreports/Reports.aspx?Rep=0"
        self.body = body

    def goto(self, *a, **k):
        pass

    def wait_for_timeout(self, *a):
        pass

    def select_option(self, *a, **k):
        pass

    def inner_text(self, _sel):
        return self.body


def test_itemized_line_gives_exact_money():
    sc = _load()
    out = sc.collect_alamy_sales(FakePage("Sales history Sales to date: $16 (3 item(s) totalling $15.92)"))
    assert out == {"sales_count": 3, "lifetime_sales_amount": 15.92}


def test_rounded_header_is_not_money():
    sc = _load()
    out = sc.collect_alamy_sales(FakePage("Sales history Sales to date: $16"))
    assert "lifetime_sales_amount" not in out
    assert out == {"sales_to_date_rounded": 16}
