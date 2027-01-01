"""Alamy sales collector: the rounded "Sales to date" header must never become money (B-35, 2026-12-07).

On 2026-12-05 the itemized "(N item(s) totalling $X)" line did not render, the collector fell back to the header,
which rounds to whole dollars, and wrote $16 against an exact $15.92. Net revenue rose and fell by 8 cents.
"""
import importlib.util
import sys
import unittest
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


class SeqPage(FakePage):
    """A page whose text changes between reads; the last text stays."""
    def __init__(self, *bodies):
        super().__init__(bodies[0])
        self.bodies = list(bodies)

    def inner_text(self, _sel, **_k):
        return self.bodies.pop(0) if len(self.bodies) > 1 else self.bodies[0]


TILES = "DOWNLOADS\n{}\nEARNINGS\n{}\nAVAILABLE EARNINGS\n$4.31\n"
ADOBE_DONE = {"downloads": 6, "balance": 4.31, "available_earnings": 4.31}


def _adobe(sc, page):
    return sc.settled_read(page, sc.adobe_tiles, lambda t: "downloads" in t and "balance" in t, "x didn't render")


class PhotoReads(unittest.TestCase):
    def test_itemized_line_gives_exact_money(self):
        sc = _load()
        out = sc.collect_alamy_sales(FakePage("Sales history Sales to date: $16 (3 item(s) totalling $15.92)"))
        assert out == {"sales_count": 3, "lifetime_sales_amount": 15.92}

    def test_rounded_header_is_not_money(self):
        sc = _load()
        out = sc.collect_alamy_sales(FakePage("Sales history Sales to date: $16"))
        assert "lifetime_sales_amount" not in out
        assert out == {"sales_to_date_rounded": 16}

    def test_empty_sales_page_is_a_failed_read(self):
        """2026-12-26 and 12-27: neither figure was on the page, and the day was still marked ok with no sales."""
        sc = _load()
        with self.assertRaisesRegex(RuntimeError, "didn't render") as e:
            sc.collect_alamy_sales(FakePage("Sales history"))
        assert sc._is_transient(str(e.exception))

    def test_late_sales_figures_are_waited_for(self):
        sc = _load()
        full = "Sales history Sales to date: $16 (3 item(s) totalling $15.92)"
        assert sc.collect_alamy_sales(SeqPage("Sales history", "Sales history", full)) == {
            "sales_count": 3, "lifetime_sales_amount": 15.92}

    def test_adobe_half_loaded_tiles_are_waited_for(self):
        """2026-12-27: 2 downloads and no earnings were recorded as a good read."""
        sc = _load()
        page = SeqPage(TILES.format(2, ""), TILES.format(4, "$2.80"), TILES.format(6, "$4.31"))
        assert _adobe(sc, page) == ADOBE_DONE

    def test_adobe_without_earnings_is_a_failed_read(self):
        sc = _load()
        with self.assertRaisesRegex(RuntimeError, "didn't render"):
            _adobe(sc, FakePage(TILES.format(2, "")))

    def test_adobe_dash_is_a_real_zero(self):
        sc = _load()
        assert _adobe(sc, FakePage("DOWNLOADS\n-\nEARNINGS\n-\n")) == {"downloads": 0, "balance": 0.0}

    def test_adobe_reads_the_lifetime_figures(self):
        """2027-01-01: the page opens on "This year", which went blank on January 1, and the day's sweep failed."""
        sc = _load()

        class Year(FakePage):
            chosen = None

            def select_option(self, selector, label=None):  # the signature of CdpPage, which the sweep uses
                self.chosen = (selector, label)
                self.body = TILES.format(6, "$4.31")

        page = Year(TILES.format("-", "-") + "My Portfolio\nDOWNLOADS\n2\n")
        assert sc.collect_adobe(page).items() >= ADOBE_DONE.items()
        assert page.chosen == ("select[name=timeFrameSelect]", "Lifetime")

    def test_adobe_without_the_lifetime_choice_is_a_failed_read(self):
        sc = _load()

        class NoChoice(FakePage):
            def select_option(self, *a, **k):
                raise TimeoutError("no such element")

        with self.assertRaisesRegex(RuntimeError, "didn't render"):
            sc.collect_adobe(NoChoice(TILES.format(1, "$0.33")))


if __name__ == "__main__":
    unittest.main()
