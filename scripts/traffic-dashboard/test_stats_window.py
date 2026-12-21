"""The window aggregates (topPaths, checkoutByProduct, ...) must cover FETCH_DAYS even on an ET backfill day.

2026-12-09/10: the collector asked stats.mjs for 92 days to backfill ET rows and stored that read's top pages,
referrers and checkout counts as the "30-day" figures; the checkout rate read 1.7% (30-day clicks over 92-day views).
"""
import datetime as dt

import traffic_dashboard as td


def test_window_payload_takes_daily_rows_from_long_and_aggregates_from_short():
    long = {"byDay": {"2026-09-25": {"pageviews": 5}}, "byDayET": {"2026-09-25": {"pageviews": 5}},
            "topPaths": [{"key": "/moderntex/", "count": 1641}], "totals": {"pageviews": 11234}}
    short = {"byDay": {"2026-12-01": {"pageviews": 9}}, "topPaths": [{"key": "/moderntex/", "count": 300}],
             "checkoutByProduct": [{"key": "moderntex", "count": 20}], "totals": {"pageviews": 4870}}
    out = td.window_payload(long, short, 92)
    assert out["topPaths"] == short["topPaths"]
    assert out["totals"]["pageviews"] == 4870
    assert out["checkoutByProduct"] == short["checkoutByProduct"]
    assert out["byDay"] == long["byDay"] and out["byDayET"] == long["byDayET"]
    assert out["windowDays"] == td.FETCH_DAYS


def test_window_payload_labels_the_long_window_when_the_short_read_failed():
    long = {"topPaths": [{"key": "/", "count": 900}]}
    out = td.window_payload(long, None, 92)
    assert out["windowDays"] == 92 and out["topPaths"] == long["topPaths"]


def test_backfill_stops_once_a_long_read_finds_no_older_et_day():
    today = dt.date(2026, 12, 10)
    et = {(dt.date(2026, 9, 25) + dt.timedelta(days=i)).isoformat(): {"pageviews": 1} for i in range(77)}
    entry = {"byDayET": dict(et), "byDay": {"2026-07-14": {"pageviews": 3}, **et}}
    assert td.et_fetch_days(entry, today) > td.FETCH_DAYS          # still backfilling
    td.note_et_backfill(entry, {"byDayET": dict(et)})                # the long read returned nothing older
    assert entry["etBackfillDone"] == "2026-09-25"
    assert td.et_fetch_days(entry, today) == td.FETCH_DAYS


def test_backfill_continues_while_older_et_days_arrive():
    entry = {"byDayET": {"2026-10-01": {}}}
    td.note_et_backfill(entry, {"byDayET": {"2026-09-20": {}, "2026-10-01": {}}})
    assert "etBackfillDone" not in entry


def test_checkout_rate_reports_its_window():
    ck = td.checkout_rate([{"key": "/moderntex/", "count": 200}], ["/moderntex/"], 10, 30)
    assert ck == {"views": 200, "clicks": 10, "pct": 5.0, "days": 30}


def test_ai_trend_skips_long_window_snapshots():
    ref = [{"key": "chatgpt.com", "count": 10}, {"key": "google.com", "count": 90}]
    snaps = {f"2026-12-0{i}": {"topReferrers": ref, "topUtm": []} for i in range(1, 6)}
    snaps["2026-12-06"] = {"topReferrers": ref * 3, "topUtm": [], "windowDays": 92}
    pts = td.ai_referrer_trend({"snapshots": snaps})
    assert [p["day"] for p in pts] == [f"2026-12-0{i}" for i in range(1, 6)]


def _hist(n):
    return {"sites": {"purplelink": {"byDay": {"2026-11-12": {"trialDownloads": n, "pageviews": 50}}, "snapshots": {}}}}


def test_clean_read_replaces_a_finished_day():
    h = _hist(7)
    td.merge_history(h, "purplelink", {"byDay": {"2026-11-12": {"trialDownloads": 1, "pageviews": 50}}})
    assert h["sites"]["purplelink"]["byDay"]["2026-11-12"]["trialDownloads"] == 1


def test_read_with_errors_never_shrinks_a_day():
    h = _hist(7)
    td.merge_history(h, "purplelink", {"readErrors": {"days": 0, "records": 3},
                                       "byDay": {"2026-11-12": {"trialDownloads": 1, "pageviews": 40}}})
    assert h["sites"]["purplelink"]["byDay"]["2026-11-12"] == {"trialDownloads": 7, "pageviews": 50}


def test_today_never_shrinks():
    t = td._utc_today()
    h = {"sites": {"purplelink": {"byDay": {t: {"pageviews": 30}}, "snapshots": {}}}}
    td.merge_history(h, "purplelink", {"byDay": {t: {"pageviews": 20}}})
    assert h["sites"]["purplelink"]["byDay"][t]["pageviews"] == 30


def test_channel_revenue_one_lower_bound():
    import traffic_dashboard as td
    led = {"a": {"ts": 100, "market": True, "net": 500, "gross": 500, "product": "x"},          # before own tracking
           "b": {"ts": 200, "attr": {"first": {"src": "google"}}, "net": 900, "gross": 900, "product": "x"},
           "c": {"ts": 300, "market": True, "attr": {"first": {"src": "mas"}}, "net": 100, "gross": 100, "product": "x"}}
    out = td.channel_revenue({"ledger": led})
    assert out["orders"] == 2 and out["untaggedBefore"] == 1


def test_forecast_fit_spreads_admob_month_total():
    import datetime as dt
    import traffic_dashboard as td
    seen = []
    orig = td.forecast_series
    td.forecast_series = lambda y, *a, **k: seen.append(list(y)) or None
    try:
        arch = {"2026-11-01": {"Stripe": {"received": 100, "estimated": 0}},
                "2026-11-10": {td.SRC_ADS: {"received": 0, "estimated": 1000}}}
        td.revenue_chart_data(arch, dt.date(2026, 11, 12))
    finally:
        td.forecast_series = orig
    allv = seen[0]
    assert abs(sum(allv) - 1100) < 1e-6          # money kept
    assert max(allv) < 1000                      # no one-day spike
    assert allv[0] == 100 + 100                  # Nov 1 gets its tenth of the total
