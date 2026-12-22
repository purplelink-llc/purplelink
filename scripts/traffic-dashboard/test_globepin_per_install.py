"""Revenue per GlobePin install divides GlobePin's own proceeds by GlobePin installs.

The App Store day also carries `otherApps` proceeds. They belong in the net totals, not in a per-install figure whose
installs are GlobePin's alone.
"""
import datetime as dt

import pytest

import traffic_dashboard as td


def _history(other: float) -> dict:
    day = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    row = {"downloads": 10, "proUnits": 1, "proceeds": {"USD": 2.0}}
    if other:
        row["otherApps"] = {"RubbleFront": {"units": 1, "proceeds": {"USD": other}}}
    return {"appstore": {"days": {day: row}}}


def _ads() -> dict:
    return {"appleSearchAds": {"asOf": dt.date.today().isoformat(),
                               "campaigns": [{"name": "t", "spend": 5.0, "installs": 5}]}}


def test_other_apps_do_not_raise_globepin_revenue_per_install():
    alone, mixed = (td.revenue_metrics(_history(o), [], _ads()) for o in (0.0, 6.0))
    for m in (alone, mixed):
        assert m["globepin"]["revenuePerInstall"] == pytest.approx(0.2)
        assert [a["worth"] for a in m["acquisition"]] == [pytest.approx(0.2)]


def test_other_apps_still_count_in_the_net_total():
    alone, mixed = (td.revenue_metrics(_history(o), [], {}) for o in (0.0, 6.0))
    assert mixed["netCur"] - alone["netCur"] == pytest.approx(6.0)
