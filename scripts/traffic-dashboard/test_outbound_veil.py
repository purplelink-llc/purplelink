"""Penpause must be its own product line in the dashboard, not fall into "Paper Review & tools"."""
import sys, time
import os, tempfile
os.environ.setdefault("PURPLELINK_TRAFFIC_DIR", tempfile.mkdtemp(prefix="traffic-test-"))   # never touch the real archive
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import traffic_dashboard as td


def _row(product="outbound-veil", gross=2900, net=2816):
    return {"id": "cs_x", "kind": "purchase", "product": product, "site": "purplelink",
            "gross": gross, "net": net, "ts": time.time(), "refunded": 0}


def test_group_and_label():
    assert td.product_group(_row()) == "Penpause"
    assert td.PRODUCT_LABELS["outbound-veil"] == "Penpause"
    assert td.product_group(_row("moderntex")) == "ModernTex"


def test_weekly_chart_and_profit_line_have_it():
    assert "Penpause" in [g for g, _c in td.PRODUCT_GROUPS]
    assert "Penpause" in td.PROFIT_LINES
    pv = td.profit_view({"ledger": {"cs_x": _row()}}, {}, 7)
    line = next(r for r in pv["rows"] if r["line"] == "Penpause")
    assert line["orders"] == 1 and round(line["revenue"], 2) == 28.16


def test_checkout_rate_denominator_counts_its_page():
    purplelink = next(s for s in td.SITES if s["key"] == "purplelink")
    assert "/penpause/" in purplelink["product_paths"]
    assert "/outbound-veil/" in purplelink["product_paths"]      # its address before the rename
    assert {"/penpause", "/outbound-veil"} <= td.PRODUCT_PAGE_PATHS
    assert "ovTrialDownloads" in [k for k, _ in purplelink["secondaries"]]


def test_funnel_adds_views_from_the_address_before_the_rename():
    top = [{"key": "/outbound-veil/", "count": 40}, {"key": "/penpause/", "count": 3},
           {"key": "/outbound-veil/start/", "count": 5}, {"key": "/legroom/", "count": 9}]
    old = {"key": "https://purplelink.llc/outbound-veil/", "count": 2}
    new = {"key": "https://purplelink.llc/penpause/", "count": 1}
    site = {"latest": {"topPaths": top}, "byDay": {}, "gsc": {"pages": [old]}}
    r = td.outbound_veil_report({"sites": {"purplelink": site}})
    assert r["views"] == {"/penpause/": 43, "/penpause/start/": 5}
    assert r["gsc"] is old
    site["gsc"]["pages"].append(new)
    assert td.outbound_veil_report({"sites": {"purplelink": site}})["gsc"] is new


def test_legroom_page_and_trial_downloads_are_tracked():
    purplelink = next(s for s in td.SITES if s["key"] == "purplelink")
    assert "/legroom/" in purplelink["product_paths"]
    assert "lgTrialDownloads" in [k for k, _ in purplelink["secondaries"]]


def test_keyfeel_page_and_trial_downloads_are_tracked():
    purplelink = next(s for s in td.SITES if s["key"] == "purplelink")
    assert "/keyfeel/" in purplelink["product_paths"]
    assert "kfTrialDownloads" in [k for k, _ in purplelink["secondaries"]]


def test_keyfeel_is_its_own_profit_line():
    assert td.product_group(_row("keyfeel", 999, 940)) == "Keyfeel"
    assert "Keyfeel" in [g for g, _c in td.PRODUCT_GROUPS] and "Keyfeel" in td.PROFIT_LINES
    pv = td.profit_view({"ledger": {"cs_x": _row("keyfeel", 999, 940)}}, {}, 7)
    assert any(r["line"] == "Keyfeel" and r["orders"] == 1 for r in pv["rows"])


def test_tapefolio_page_and_trial_downloads_are_tracked():
    purplelink = next(s for s in td.SITES if s["key"] == "purplelink")
    assert "/tapefolio/" in purplelink["product_paths"]
    assert "tfTrialDownloads" in [k for k, _ in purplelink["secondaries"]]
    assert "/tapefolio" in td.PRODUCT_PAGE_PATHS


def test_tapefolio_is_its_own_profit_line():
    assert td.product_group(_row("tapefolio", 2999, 2880)) == "Tapefolio"
    assert "Tapefolio" in [g for g, _c in td.PRODUCT_GROUPS] and "Tapefolio" in td.PROFIT_LINES
    assert td.PRODUCT_LABELS["tapefolio"] == "Tapefolio"
    pv = td.profit_view({"ledger": {"cs_x": _row("tapefolio", 2999, 2880)}}, {}, 7)
    assert any(r["line"] == "Tapefolio" and r["orders"] == 1 for r in pv["rows"])


def test_legroom_is_its_own_line_under_either_name():
    assert td.product_group(_row("legroom", 900, 871)) == "Legroom"
    assert td.product_group(_row("freeboard", 900, 871)) == "Legroom"
    assert "Legroom" in [g for g, _c in td.PRODUCT_GROUPS] and "Legroom" in td.PROFIT_LINES
    pv = td.profit_view({"ledger": {"cs_x": _row("legroom", 900, 871)}}, {}, 7)
    assert any(r["line"] == "Legroom" and r["orders"] == 1 for r in pv["rows"])


def test_mac_suite_is_its_own_line():
    assert td.product_group(_row("app-suite", 4900, 4758)) == "Mac Suite"
    assert td.PRODUCT_LABELS["app-suite"] == "Mac Suite"
    assert "Mac Suite" in [g for g, _c in td.PRODUCT_GROUPS] and "Mac Suite" in td.PROFIT_LINES
    pv = td.profit_view({"ledger": {"cs_x": _row("app-suite", 4900, 4758)}}, {}, 7)
    assert any(r["line"] == "Mac Suite" and r["orders"] == 1 for r in pv["rows"])


def test_panely_and_summonly_are_tracked_like_the_other_apps():
    purplelink = next(s for s in td.SITES if s["key"] == "purplelink")
    for slug, key, line in (("panely", "pnTrialDownloads", "Panely"), ("summonly", "smTrialDownloads", "Summonly")):
        assert f"/{slug}/" in purplelink["product_paths"]
        assert key in [k for k, _ in purplelink["secondaries"]]
        assert f"/{slug}" in td.PRODUCT_PAGE_PATHS
        assert line in [g for g, _c in td.PRODUCT_GROUPS] and line in td.PROFIT_LINES
        pv = td.profit_view({"ledger": {"cs_x": _row(slug, 999, 940)}}, {}, 7)
        assert any(r["line"] == line and r["orders"] == 1 for r in pv["rows"])



def test_lenses_trial_downloads_are_shown_in_the_dashboard():
    purplelink = next(s for s in td.SITES if s["key"] == "purplelink")
    assert ("lensesTrialDownloads", "Lenses trial downloads") in purplelink["secondaries"]
    assert td.SITE_DOWNLOAD_METRICS["lenses"] == "lensesTrialDownloads"
    assert ("mpTrialDownloads", "ModernPaper trial downloads") in purplelink["secondaries"]
    assert td.SITE_DOWNLOAD_METRICS["modernpaper"] == "mpTrialDownloads"
    assert td.SITE_DOWNLOAD_METRICS["lenscrib"] == "lcbTrialDownloads"
