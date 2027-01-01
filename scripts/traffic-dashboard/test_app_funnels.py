"""Legroom and Vitae get the same funnel block Penpause has: views, downloads, buy clicks, orders."""
import sys, time
import os, tempfile
os.environ.setdefault("PURPLELINK_TRAFFIC_DIR", tempfile.mkdtemp(prefix="traffic-test-"))   # never touch the real archive
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import traffic_dashboard as td
import datetime as dt


def _history(ledger=None, metric="lgTrialDownloads", n=3):
    today = dt.date.today()
    by_day = {(today - dt.timedelta(days=i)).isoformat(): {metric: 1} for i in range(1, n + 1)}
    latest = {"topPaths": [{"key": "/legroom/", "count": 40}, {"key": "/vitae/", "count": 90}, {"key": "/vitae/plus/", "count": 7}],
              "checkoutByProduct": [{"key": "legroom", "count": 2}, {"key": "vitae-plus-annual", "count": 1}]}
    return {"sites": {"purplelink": {"latest": latest, "byDay": by_day}}, "ledger": ledger or {}}


def _row(product, kind="purchase", ts=None):
    return {"product": product, "kind": kind, "gross": 900, "net": 871, "ts": ts or time.time()}


def test_legroom_counts_its_own_orders_and_reports_suite_apart():
    h = _history({"a": _row("legroom"), "b": _row("freeboard"), "c": _row("app-suite")})
    r = td.legroom_report(h)
    assert r["ordersAll"] == 2 and r["suiteOrders"] == 1 and r["clicks"] == 2
    assert r["views"]["/legroom/"] == 40


def test_vitae_conversion_is_the_one_time_purchase_not_the_download():
    h = _history({"a": _row("vitae"), "b": _row("vitae", kind="refund"), "c": _row("moderntex"), "d": _row("vitae-plus-monthly")},
                 metric="vitaeDownloads")
    h["sites"]["purplelink"]["latest"]["checkoutByProduct"].append({"key": "vitae", "count": 4})
    r = td.vitae_report(h)
    assert r["ordersAll"] == 2 and r["clicks"] == 5  # a new "vitae" order and an old Vitae Plus one both count; the refund does not
    assert r["viewsTotal"] == 97  # /vitae/ and /vitae/plus/


def test_vitae_one_time_orders_have_their_own_family_and_label(capsys):
    assert td.product_group({"product": "vitae", "site": "purplelink"}) == "Vitae"
    assert td.product_group({"product": "vitae-plus-annual", "site": "purplelink"}) == "Subscriptions"
    assert "Vitae" in [g for g, _ in td.PRODUCT_GROUPS] and "Vitae" in td.PROFIT_LINES
    td.print_vitae(td.vitae_report(_history({"a": _row("vitae")}, metric="vitaeDownloads")))
    out = capsys.readouterr().out
    assert "$24.99 once" in out and "Plus" not in out


def test_outbound_veil_report_unchanged_for_its_keys():
    r = td.outbound_veil_report(_history())
    assert {"views", "dl7", "dlToday", "dlAll", "dlSince", "clicks", "orders30", "ordersAll", "gsc"} <= set(r)


def test_print_says_when_there_are_no_downloads(capsys):
    td.print_legroom(td.legroom_report(_history(metric="other", n=0)))
    assert "no downloads yet" in capsys.readouterr().out


# --- Panely and Summonly --------------------------------------------------------------------

def _two_apps_history(ledger=None):
    today = dt.date.today()
    by_day = {(today - dt.timedelta(days=i)).isoformat(): {"pnTrialDownloads": 2, "smTrialDownloads": 1} for i in range(1, 4)}
    latest = {"topPaths": [{"key": "/panely/", "count": 30}, {"key": "/summonly/", "count": 50}, {"key": "/summonly/success/", "count": 2}],
              "checkoutByProduct": [{"key": "panely", "count": 3}, {"key": "summonly", "count": 5}, {"key": "app-suite", "count": 1}]}
    return {"sites": {"purplelink": {"latest": latest, "byDay": by_day}}, "ledger": ledger or {}}


def test_panely_and_summonly_count_their_own_orders_and_report_suite_apart():
    h = _two_apps_history({"a": _row("panely"), "b": _row("summonly"), "c": _row("summonly"), "d": _row("app-suite"), "e": _row("legroom")})
    p, s = td.panely_report(h), td.summonly_report(h)
    assert p["ordersAll"] == 1 and s["ordersAll"] == 2 and p["suiteOrders"] == s["suiteOrders"] == 1
    assert p["clicks"] == 3 and s["clicks"] == 5
    assert p["views"]["/panely/"] == 30 and s["viewsTotal"] == 52
    assert p["dl7"] == 6 and s["dl7"] == 3          # three complete days each, own metric each


def test_app_server_counts_sum_public_buyer_and_updates_by_version():
    today = dt.date.today()
    entry = {"updates": {"Panely-1.0.1.dmg": 2, "Panely-1.0.0.dmg": 5},
             "public": {"Panely-1.0.0.dmg": 7, "Panely-1.0.1.dmg": 3}, "buyer": {"Panely-1.0.0.dmg": 4},
             "byDay": {(today - dt.timedelta(days=1)).isoformat(): {"public": 6, "buyer": 1},
                       (today - dt.timedelta(days=30)).isoformat(): {"public": 4, "buyer": 3},
                       today.isoformat(): {"public": 2, "buyer": 0}}}
    sv = td.app_stats_summary(entry)
    assert (sv["publicAll"], sv["buyerAll"], sv["updatesAll"]) == (10, 4, 7)
    assert (sv["public7"], sv["buyer7"], sv["publicToday"]) == (6, 1, 2)      # today and day 30 are outside the 7 complete days
    assert list(sv["updates"]) == ["Panely-1.0.0.dmg", "Panely-1.0.1.dmg"]    # oldest version first
    assert td.app_stats_summary(None) is None


def test_print_panely_and_summonly_say_what_is_and_is_not_measured(capsys):
    h = _two_apps_history({"a": _row("panely")})
    h["appStats"] = {"panely": {"updates": {"Panely-1.0.0.dmg": 3}, "public": {"Panely-1.0.0.dmg": 5}, "buyer": {}, "byDay": {}}}
    td.print_panely(td.panely_report(h))
    out = capsys.readouterr().out
    assert "Panely (Mac app, $9.99" in out and "5 public (trial)" in out and "Panely-1.0.0 x3" in out and "trials started" in out
    td.print_summonly(td.summonly_report(h))
    assert "not available this run" in capsys.readouterr().out      # no counters archived for Summonly yet


def test_summonly_update_rows_never_show_under_outbound_veil(capsys):
    # The Penpause block has no update counter. Summonly's update rows stay with Summonly, and any file that is
    # not Summonly's (a Panely or Penpause DMG in the same store) is dropped from Summonly's own list.
    h = _two_apps_history({"a": _row("summonly")})
    h["appStats"] = {"summonly": {"updates": {"Summonly-1.3.1.dmg": 1, "Summonly-1.4.0.dmg": 3, "Panely-1.0.0.dmg": 9},
                                  "public": {}, "buyer": {}, "byDay": {}}}
    td.print_outbound_veil(td.outbound_veil_report(h))
    ov = capsys.readouterr().out
    assert "Summonly" not in ov and "In-app updates installed" not in ov
    sv = td.summonly_report(h)["server"]
    assert list(sv["updates"]) == ["Summonly-1.3.1.dmg", "Summonly-1.4.0.dmg"] and sv["updatesAll"] == 4
    td.print_summonly(td.summonly_report(h))
    out = capsys.readouterr().out
    assert "Summonly-1.4.0 x3" in out and "Panely" not in out
    assert td.own_update_rows({"A-1.dmg": 1}, None) == {"A-1.dmg": 1}


def test_every_paid_app_download_store_is_read_and_labelled():
    # Every paid app's download function keeps the same counters since 2026-12-02; the collector reads them all.
    for key in ("moderntex", "outbound-veil", "legroom", "keyfeel", "tapefolio", "lenscrib", "lenses", "nee",
                "modernpaper", "barroom", "panely", "summonly"):
        assert td.APP_STATS_STORES[key] == f"{key}-stats"
        assert key in td.APP_LABELS


def test_outbound_veil_update_rows_match_its_dmg_name():
    rows = {"OutboundVeil-3.1.0.dmg": 4, "OutboundVeil-Trial-3.0.0.dmg": 1, "Legroom-1.0.0.dmg": 9}
    assert td.own_update_rows(rows, "outbound-veil") == {"OutboundVeil-3.1.0.dmg": 4, "OutboundVeil-Trial-3.0.0.dmg": 1}
    assert td.own_update_rows({"ModernPaper-1.0.1.dmg": 2}, "modernpaper") == {"ModernPaper-1.0.1.dmg": 2}
    assert td.own_update_rows({"Nee-1.2.0.dmg": 3}, "nee") == {"Nee-1.2.0.dmg": 3}


def test_outbound_veil_and_legroom_show_server_counts(capsys):
    h = _two_apps_history({"a": _row("outbound-veil"), "b": _row("legroom")})
    h["appStats"] = {"outbound-veil": {"updates": {"OutboundVeil-3.1.0.dmg": 2}, "public": {"OutboundVeil-3.1.0.dmg": 6},
                                       "buyer": {"OutboundVeil-3.1.0.dmg": 1}, "byDay": {}},
                     "legroom": {"updates": {}, "public": {"Legroom-1.10.0.dmg": 4}, "buyer": {}, "byDay": {}}}
    td.print_outbound_veil(td.outbound_veil_report(h))
    out = capsys.readouterr().out
    assert "6 public (trial), 1 to buyers" in out and "OutboundVeil-3.1.0 x2" in out and "no counter" not in out
    td.print_legroom(td.legroom_report(h))
    out = capsys.readouterr().out
    assert "4 public (trial)" in out and "In-app updates installed: none yet" in out


def test_server_download_table_keeps_updates_apart(capsys):
    today = dt.date.today()
    yday = (today - dt.timedelta(days=1)).isoformat()
    h = {"appStats": {"keyfeel": {"updates": {"Keyfeel-2.0.0.dmg": 50}, "public": {"Keyfeel-2.0.0.dmg": 3},
                                  "buyer": {"Keyfeel-2.0.0.dmg": 1}, "byDay": {yday: {"public": 3, "buyer": 1}}},
                      "barroom": {"updates": {"Barroom-1.0.1.dmg": 2}, "public": {}, "buyer": {}, "byDay": {}}}}
    rows = {r["app"]: r for r in td.server_download_rows(h, today)}
    assert set(rows) == {"Keyfeel", "Barroom"}
    k = rows["Keyfeel"]
    assert (k["public7"], k["publicAll"], k["buyer7"], k["updatesAll"]) == (3, 3, 1, 50)
    assert (rows["Barroom"]["publicAll"], rows["Barroom"]["updatesAll"]) == (0, 2)
    td.print_server_download_counts(h)
    out = capsys.readouterr().out
    assert "Keyfeel" in out and "trial   3 last 7 days (3 all time)" in out and "in-app updates 50 all time" in out
    td.print_server_download_counts({})
    assert capsys.readouterr().out == ""


def test_vitae_is_compared_with_the_other_apps_by_clicks_not_files_served(capsys, monkeypatch):
    """Until 2026-12-30 its row held files served, a broader count than the clicks shown for every other app."""
    assert td.SITE_DOWNLOAD_METRICS["vitae"] == "vtTrialDownloads"
    assert all(m.endswith("rialDownloads") for m in td.SITE_DOWNLOAD_METRICS.values())
    def day(vt, **more):
        return {"vtTrialDownloads": vt, "vitaeDownloads": 50, "smTrialDownloads": 2, **more}
    by_day = {f"2026-12-{d}": {"smTrialDownloads": 0} for d in range(24, 30)}      # Vitae had no counter yet
    by_day |= {"2026-12-30": day(9), "2026-12-31": day(0), "2027-01-01": day(1)}   # 12-30 is before the first whole day
    h = {"sites": {"purplelink": {"byDay": by_day}}}

    def rows(today):
        return {r["app"]: r for r in td.downloads_all_sources(h, today)}
    first = rows(dt.date(2026, 12, 31))      # the week before the counter: not measured, which is not zero
    assert first["Vitae"]["site7"] is None and first["Vitae"]["siteDays"] == 0
    zero = rows(dt.date(2027, 1, 1))         # one collected day with no click is a real zero
    assert zero["Vitae"]["site7"] == 0 and zero["Vitae"]["siteDays"] == 1
    part = rows(dt.date(2027, 1, 2))
    assert part["Vitae"]["site7"] == 1 and part["Vitae"]["siteDays"] == 2 and part["Vitae"]["siteFrom"] == "2026-12-31"
    assert part["Summonly"]["site7"] == 6 and not {"siteFrom", "siteDays"} & set(part["Summonly"])

    for d in ("2027-01-02", "2027-01-03", "2027-01-04", "2027-01-06"):
        by_day[d] = day(0)
    gap = rows(dt.date(2027, 1, 7))          # 01-05 was never collected: the week is not whole
    assert gap["Vitae"]["site7"] == 1 and gap["Vitae"]["siteDays"] == gap["Summonly"]["siteDays"] == 6     # an outage shows on every app
    by_day["2027-01-05"] = {"smTrialDownloads": 2}      # collected without this counter: still not measured
    only = rows(dt.date(2027, 1, 7))
    assert only["Vitae"]["siteDays"] == 6 and "siteDays" not in only["Summonly"]
    by_day["2027-01-05"] = day(0)
    assert rows(dt.date(2027, 1, 7))["Vitae"]["site7"] == 1 and not {"siteFrom", "siteDays"} & set(rows(dt.date(2027, 1, 7))["Vitae"])
    by_day["2027-01-01"] = day(0)
    assert rows(dt.date(2027, 1, 7))["Vitae"]["site7"] == 0 and "siteDays" not in rows(dt.date(2027, 1, 7))["Vitae"]   # seven real zeros

    def printed(r):
        monkeypatch.setattr(td, "downloads_all_sources", lambda _h: [r["Vitae"], r["Summonly"]])
        td.print_downloads_all_sources(h)
        monkeypatch.undo()
        return [ln.strip() for ln in capsys.readouterr().out.splitlines() if ln.strip().startswith(("Vitae", "Summonly", "Mac apps"))]
    vitae, summonly, total = printed(part)
    assert vitae.endswith("our site   1 (2 of 7 days measured; clicks counted from 2026-12-31)") and summonly.endswith("our site   6")
    assert "7 from our site, 0 from MacUpdate (where readings allow; Vitae measured on 2 of 7 days)" in total
    vitae, _summonly, total = printed(first)
    assert vitae.endswith("our site n/a (0 of 7 days measured; clicks counted from 2026-12-31)") and "Vitae measured on 0 of 7 days" in total
    _v, summonly, total = printed(gap)
    assert summonly.endswith("(6 of 7 days measured)") and "; every app measured on 6 of 7 days)" in total
    by_day.clear()
    vitae, summonly, total = printed(rows(dt.date(2027, 1, 7)))     # no archive at all: nothing is a zero, the total included
    assert "our site n/a (0 of 7 days measured" in vitae and "our site n/a (0 of 7 days measured)" in summonly
    assert "Mac apps incl. Vitae: n/a from our site" in total


def test_porchlight_trial_clicks_count_from_its_first_whole_day():
    by_day = {"2027-01-01": {"porchTrialDownloads": 9}, "2027-01-02": {"porchTrialDownloads": 2}, "2027-01-03": {"porchTrialDownloads": 1}}
    h = {"sites": {"purplelink": {"byDay": by_day}}}
    row = {r["app"]: r for r in td.downloads_all_sources(h, dt.date(2027, 1, 4))}["Porchlight Security"]
    assert row["site7"] == 3 and row["siteFrom"] == "2027-01-02"
