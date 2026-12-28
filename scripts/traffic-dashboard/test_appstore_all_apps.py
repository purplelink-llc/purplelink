"""Every App Store app on the account, not only GlobePin (2026-12-21: RubbleFront's first sale on 12-19 was dropped by
the GlobePin-only filter and never reached revenue). Rows for other apps are kept per SKU, paid downloads and in-app
purchases carry proceeds, Mac App Store types (F1, F7, FI1) are read, and the money reaches every revenue view."""
import os, sys, tempfile
os.environ.setdefault("PURPLELINK_TRAFFIC_DIR", tempfile.mkdtemp(prefix="traffic-test-"))   # never touch the real archive
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import traffic_dashboard as td


def row(**kw):
    base = {"Apple Identifier": "", "SKU": "", "Parent Identifier": " ", "Title": "", "Product Type Identifier": "1",
            "Units": "1", "Developer Proceeds": "0", "Currency of Proceeds": "USD", "Promo Code": " ", "Device": "iPhone"}
    base.update(kw)
    return base


def other_apps(rows):
    apps = {}
    for r in rows:
        td._asc_other_app_row(apps, r)
    return apps


def test_kinds_cover_ios_and_mac_types():
    assert [td._asc_kind(t) for t in ("1", "1F", "1T", "F1", "3F", "F3", "7", "F7", "IA1", "IAY", "FI1")] == [
        "download", "download", "download", "download", "redownload", "redownload", "update", "update", "iap", "iap", "iap"]


def test_paid_download_is_a_sale_with_proceeds():
    apps = other_apps([row(**{"Apple Identifier": "6826648494", "SKU": "rubblefront-ios", "Title": "RubbleFront",
                              "Developer Proceeds": "4.24"})])
    a = apps["rubblefront-ios"]
    assert (a["title"], a["downloads"], a["paidUnits"], a["proceeds"]) == ("RubbleFront", 1, 1, {"USD": 4.24})


def test_free_download_is_not_a_sale():
    a = other_apps([row(SKU="circledhoops-ios", Title="Circled Hoops", Units="3")])["circledhoops-ios"]
    assert (a["downloads"], a["paidUnits"], a["proceeds"]) == (3, 0, {})


def test_mac_app_and_its_in_app_purchase_share_one_record():
    a = other_apps([row(SKU="vitae-mac", Title="Vitae", **{"Product Type Identifier": "F1", "Device": "Desktop"}),
                    row(SKU="vitae.pro", Title="Vitae Pro", **{"Parent Identifier": "vitae-mac",
                        "Product Type Identifier": "FI1", "Developer Proceeds": "7.00"})])
    assert list(a) == ["vitae-mac"]
    v = a["vitae-mac"]
    assert (v["title"], v["downloads"], v["iapUnits"], v["proceeds"]) == ("Vitae", 1, 1, {"USD": 7.0})


def test_refund_and_promo_are_counted_apart():
    a = other_apps([row(SKU="x", Title="X", Units="-1", **{"Developer Proceeds": "4.24"}),
                    row(SKU="x", Title="X", **{"Developer Proceeds": "4.24", "Promo Code": "ABC"})])["x"]
    assert (a["refunds"], a["promo"], a["paidUnits"], a["proceeds"]) == (1, 1, 0, {"USD": -4.24})


def _app():
    other = {"rubblefront-ios": {"title": "RubbleFront", "downloads": 1, "redownloads": 0, "updates": 0,
                                 "paidUnits": 1, "iapUnits": 0, "promo": 0, "refunds": 0, "proceeds": {"USD": 4.24}}}
    return {"label": "GlobePin", "days": {
        "2026-12-19": {"downloads": 3, "proceeds": {"USD": 1.0}, "proUnits": 1, "otherApps": other}}}


def test_money_reaches_month_total_and_sales_rows():
    app = _app()
    assert round(td.appstore_revenue_by_month(app, ["2026-12"])["2026-12"], 2) == 5.24
    rows = [r for r in td.all_sales_rows([], app) if r["source"] == "App Store"]
    assert sorted((r["detail"], r["net"]) for r in rows) == [("GlobePin", 100), ("RubbleFront", 424)]


def test_new_sale_raises_an_event_but_backfill_does_not():
    app = _app()
    assert td.appstore_events({"2026-12-19": {"downloads": 3, "proUnits": 1}}, app["days"]) == []   # first read: backfill
    before = {"2026-12-19": {"downloads": 3, "proUnits": 1, "otherApps": {}}}
    ev = td.appstore_events(before, app["days"])
    assert [(e["kind"], e["app"], e["count"]) for e in ev] == [("appstore-sale", "RubbleFront", 1)]
    assert "RubbleFront sold ×1" in td._event_text(ev[0])


def test_panel_lists_other_apps():
    html = td.appstore_block(_app())
    assert "Other apps on the account" in html and "RubbleFront" in html and "$4.24 proceeds" in html


def test_group_mapping():
    assert td.appstore_group("RubbleFront") == "RubbleFront"
    assert td.appstore_group("Vitae") == "Vitae"
    assert td.appstore_group("Circled Hoops") == "Other App Store apps"
