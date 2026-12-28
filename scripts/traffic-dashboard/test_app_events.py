"""In-app trial counts from stats.mjs appEventsByDay: stored per day, a missing field is no reading, an app that never
sent is "not sending yet" (not zeros), and the server's window replaces stored days."""
import os, sys, tempfile
os.environ.setdefault("PURPLELINK_TRAFFIC_DIR", tempfile.mkdtemp(prefix="traffic-test-"))   # never touch the real archive
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import traffic_dashboard as td


def test_missing_field_is_no_reading():
    h = {}
    assert td.merge_app_events(h, None, today="2026-12-20") is None
    assert "appEvents" not in h


def test_events_are_kept_per_day_and_first_event_per_app():
    h = {}
    td.merge_app_events(h, {"2026-12-19": {"modernpaper:app_first_launch": 2, "modernpaper:app_buy_click": 1},
                            "2026-12-20": {"keyfeel:app_first_launch": 1, "rubblefront:whatever": 3}}, today="2026-12-20")
    ev = h["appEvents"]
    assert ev["byDay"]["2026-12-19"] == {"modernpaper:app_first_launch": 2, "modernpaper:app_buy_click": 1}
    assert ev["firstEvent"] == {"modernpaper": "2026-12-19", "keyfeel": "2026-12-20"}
    assert ev["coveredFrom"] == "2026-11-21" and ev["lastRead"] == "2026-12-20"


def test_window_replaces_stored_days_and_keeps_older_ones():
    h = {}
    td.merge_app_events(h, {"2026-11-01": {"tapefolio:app_first_launch": 4}}, today="2026-11-01", window_days=1)
    td.merge_app_events(h, {"2026-12-19": {"tapefolio:app_first_launch": 1}}, today="2026-12-20", window_days=3)
    td.merge_app_events(h, {}, today="2026-12-20", window_days=3)   # the server now has nothing for 12-19
    assert h["appEvents"]["byDay"] == {"2026-11-01": {"tapefolio:app_first_launch": 4}}
    assert h["appEvents"]["firstEvent"]["tapefolio"] == "2026-11-01"


def test_summary_says_not_sending_until_the_first_event():
    h = {}
    td.merge_app_events(h, {"2026-12-15": {"legroom:app_first_launch": 3, "legroom:app_locked": 1},
                            "2026-12-19": {"legroom:app_first_launch": 1, "legroom:app_buy_click": 2}}, today="2026-12-20")
    lg = td.app_events_summary(h, "legroom", days=3, today="2026-12-20")
    assert lg["sending"] and lg["since"] == "2026-12-15"
    assert lg["window"]["app_first_launch"] == 1 and lg["window"]["app_buy_click"] == 2 and lg["window"]["app_locked"] == 0
    assert lg["all"]["app_first_launch"] == 4 and lg["all"]["app_locked"] == 1
    ov = td.app_events_summary(h, "outbound-veil", today="2026-12-20")
    assert ov["sending"] is False and ov["since"] is None
