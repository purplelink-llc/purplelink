"""Steam sales: the report parser, the merge, and how a sale reaches the revenue figures."""
import json

import pytest

import record_steam as rs
import traffic_dashboard as td

HEAD = ("sep=,\nSteam Sales data for Example: {lo} - {hi}\n\n"
        "Date, Bundle(ID#),Bundle Name,Product(ID#),Product Name,Type,Game,Platform,Country Code,Country,Region,"
        "Gross Units Sold,Chargeback/Returns,Net Units Sold,Base Price,Sale Price,Currency,Gross Steam Sales (USD),"
        "Chargeback/Returns (USD),VAT/Tax (USD),Net Steam Sales (USD),Tag\n")
LO, HI = "2026-12-25", "2026-12-31"


def row(day, units=1, back=0, gross=5.39, ret=0.0, tax=0.40, net=4.99, game="RubbleFront", kind="Steam"):
    return (f'{day},-1,Direct Package Sale,1967740,"{game}",{kind},"{game}",Mac,US,"Korea, Republic of",Asia,'
            f'{units},{-back},{units - back},4.99,4.99,USD,{gross:.4f},{-ret:.4f},{-tax:.4f},{net:.4f},""\n')


def report(*rows):
    return HEAD.format(lo=LO, hi=HI) + "".join(rows)


def test_one_sale_keeps_70_percent_after_tax():
    d = rs.parse_report(report(row(LO)), LO, HI)["RubbleFront"][LO]
    assert (d["units"], d["returned"], d["netUsd"], d["taxUsd"], d["keptCents"]) == (1, 0, 4.99, 0.40, 349)


def test_rows_of_one_day_are_added_before_rounding():
    d = rs.parse_report(report(row(LO), row(LO), row(LO)), LO, HI)["RubbleFront"][LO]
    assert d["units"] == 3 and d["keptCents"] == 1048   # 14.97 x 0.7 = 10.479; three rounded sales would be 1047


def test_a_free_key_is_not_a_copy_sold():
    key = row(LO, gross=0, tax=0, net=0, kind="Retail")
    days = rs.parse_report(report(row(LO), key, key, row(HI, gross=0, tax=0, net=0, kind="Retail")), LO, HI)["RubbleFront"]
    assert (days[LO]["units"], days[LO]["keys"], days[LO]["keptCents"]) == (1, 2, 349)
    assert (days[HI]["units"], days[HI]["keys"], days[HI]["keptCents"]) == (0, 1, 0)


def test_a_return_on_a_later_day_is_negative_that_day():
    d = rs.parse_report(report(row("2026-12-27", 0, 1, 0, 5.39, 0, -4.99)), LO, HI)["RubbleFront"]["2026-12-27"]
    assert (d["units"], d["returned"], d["keptCents"]) == (0, 1, -349)


@pytest.mark.parametrize("text", ["<html>Sign in</html>", "", report(row("2026-12-24")), report(row(LO, game="Other")),
                                  report(row(LO, kind="Mystery")),
                                  report(row(LO)).replace("VAT/Tax (USD)", "Tax"),
                                  report(row(LO)).replace(f"{LO} - {HI}", f"{LO} - {LO}")])
def test_bad_reports_are_refused(text):
    with pytest.raises(ValueError):
        rs.parse_report(text, LO, HI)


def test_merge_replaces_the_range_and_keeps_the_rest():
    day = {"units": 2, "returned": 0, "grossUsd": 10, "returnedUsd": 0, "taxUsd": 0, "netUsd": 9.98, "keptCents": 699}
    old = {"through": "2026-12-26", "games": {"RubbleFront": {"2026-12-20": day, "2026-12-26": day}}}
    new = rs.merge(old, rs.parse_report(report(row(LO)), LO, HI), LO, HI, "now")["games"]["RubbleFront"]
    assert new["2026-12-20"] == day and new[LO]["keptCents"] == 349
    assert new["2026-12-26"]["keptCents"] == 0      # Steam took the sale back: zero, not stale and not missing


def test_a_refused_report_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "PATH", tmp_path / "steam_sales.json")
    f = tmp_path / "r.csv"
    f.write_text("<html>Sign in</html>")
    assert rs.main([str(f), "--from", LO, "--to", HI]) == 1 and not rs.PATH.exists()
    f.write_text(report(row(LO)))
    assert rs.main([str(f), "--from", LO, "--to", HI]) == 0 and json.loads(rs.PATH.read_text())["through"] == HI


@pytest.fixture
def sold(tmp_path, monkeypatch):
    p = tmp_path / "steam_sales.json"
    p.write_text(json.dumps(rs.merge({}, rs.parse_report(report(row(LO)), LO, HI), LO, HI, "now")))
    monkeypatch.setattr(td, "STEAM_SALES_PATH", p)
    return p


def test_a_sale_reaches_the_list_the_archive_and_the_month(sold):
    rows = td.all_sales_rows([], None)
    assert [(r["date"], r["source"], r["detail"], r["item"], r["gross"], r["net"]) for r in rows
            if r["source"] == "Steam"] == [(LO, "Steam", "RubbleFront", "1 copy", 499, 349)]
    hist = {}
    assert td.archive_revenue_daily(hist, rows)[LO]["Steam"] == {"received": 349, "estimated": 0}
    assert td.revenue_series(None, None, [], None, ["2026-11", "2026-12"])["steam"] == {"2026-11": 0.0, "2026-12": 3.49}
    # a sale Steam later removes comes out of the archive
    sold.write_text(json.dumps(rs.merge(json.loads(sold.read_text()), {}, LO, HI, "later")))
    assert td.archive_revenue_daily(hist, td.all_sales_rows([], None))[LO]["Steam"]["received"] == 0


def test_no_file_means_no_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(td, "STEAM_SALES_PATH", tmp_path / "none.json")
    assert td.steam_sale_rows() == []


def test_profit_counts_steam_and_photo_sales_once_and_leaves_estimates_out(monkeypatch):
    monkeypatch.setattr(td, "load_costs", lambda: [])
    now, today = td.dt.datetime.now(), td.dt.date.today()
    day = lambda n: (today - td.dt.timedelta(days=n)).isoformat()
    hist = {"ledger": {"cs_x": {"id": "cs_x", "kind": "purchase", "product": "legroom", "site": "purplelink", "ts": now.timestamp() - 3600,
                                "gross": 900, "net": 871, "fee": 29}}}
    r = lambda d, source, detail, net, **kw: {"date": d, "source": source, "detail": detail, "item": "x", "gross": None, "net": net, **kw}
    rows = [r(day(1), "Steam", "RubbleFront", 349), r(day(1), "Steam", "Another Game", 100), r(day(9), "Steam", "RubbleFront", 5000),
            r(day(2), "Photo licensing", "Adobe Stock", 33), r(day(3), "Photo licensing", "Getty / iStock", 375),
            r(day(2), "Photo licensing", "Getty / iStock (estimate)", 900, estimate=True),
            r(day(0), "Card sales (Stripe)", "purplelink.llc", 871), r(day(1), "TikTok rewards", "NL", 50)]
    without, p = td.profit_view(hist, {}), td.profit_view(hist, {}, sale_rows=rows)
    line = {x["line"]: x["revenue"] for x in p["rows"]}
    assert line["RubbleFront"] == pytest.approx(3.49) and line["Photo licensing"] == pytest.approx(4.08)
    assert line["Company"] == pytest.approx(1.00)
    assert p["total"]["profit"] - without["total"]["profit"] == pytest.approx(8.57)
