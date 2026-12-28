"""Vitae downloads merged from per-request events (2026-12-20): bursts and re-downloads count once."""
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="traffic-test-")
os.environ["PURPLELINK_TRAFFIC_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent))
import traffic_dashboard as td  # noqa: E402


def ms(iso):
    return int(dt.datetime.fromisoformat(iso).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


def ev(iso, vid, counted=True):
    return {"ts": ms(iso), "vid": vid, "counted": counted, "file": "Vitae-1.15.0.dmg", "cls": "browser"}


def test_a_burst_from_rotating_addresses_is_one_download():
    # 2026-12-18 18:39: three addresses, 18 s apart, no page views
    events = [ev("2026-12-18T18:39:18", "a"), ev("2026-12-18T18:39:36", "b"), ev("2026-12-18T18:39:54", "c")]
    merged, raw = td.vitae_downloads_merged(events)
    assert merged == {"2026-12-18": 1} and raw == {"2026-12-18": 3}


def test_the_same_visitor_within_an_hour_counts_once_and_others_count():
    events = [ev("2026-12-19T14:16:54", "r"), ev("2026-12-19T14:35:17", "r"), ev("2026-12-19T14:45:16", "r"),
              ev("2026-12-19T15:14:30", "s"), ev("2026-12-19T21:31:31", "t"), ev("2026-12-19T22:20:00", "t")]
    merged, raw = td.vitae_downloads_merged(events)
    assert merged == {"2026-12-19": 3} and raw == {"2026-12-19": 6}


def test_uncounted_requests_take_no_part():
    # a crawler request between two real ones must not chain them into one burst, nor count
    events = [ev("2026-12-20T10:00:00", "a"), ev("2026-12-20T10:00:40", "bot", counted=False), ev("2026-12-20T10:01:30", "b")]
    merged, _ = td.vitae_downloads_merged(events)
    assert merged == {"2026-12-20": 2}


def test_days_before_the_events_keep_the_counter_and_later_days_use_events():
    by_day = {"2026-10-24": 4, "2026-10-25": 3, "2026-10-26": 5, "2026-10-27": 1}
    events = [ev("2026-10-25T20:00:00", "a"),                     # first event day: partial, counter kept
              ev("2026-10-26T09:00:00", "a"), ev("2026-10-26T09:00:20", "b"), ev("2026-10-26T12:00:00", "c"),
              ev("2026-10-28T08:00:00", "d")]                     # a day the counter missed
    out, removed = td.vitae_merge_into(by_day, events)
    assert out == {"2026-10-24": 4, "2026-10-25": 3, "2026-10-26": 2, "2026-10-27": 0, "2026-10-28": 1}
    assert removed == 1                                           # 3 GETs on Oct 26 became 2 downloads


def test_no_events_keeps_the_counter():
    assert td.vitae_merge_into({"2026-12-01": 7}, None) == ({"2026-12-01": 7}, 0)
