"""The collector side of the 2026-12-22 funnel rebuild (site PRs 1425 to 1427): per-event download counts, the consent split,
the daily reconciliation, the synthetic probe, the heartbeat and the launch-to-delivery health rule (shadow). Every network
call is replaced; nothing here touches the site, the real archive or a secret."""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("PURPLELINK_TRAFFIC_DIR", tempfile.mkdtemp(prefix="traffic-test-"))   # never touch the real archive
sys.path.insert(0, str(Path(__file__).parent))
import pytest
import traffic_dashboard as td

D = dt.date


# ---------------------------------------------------------------- app events

def test_app_active_day_is_a_counted_event_and_is_kept():
    assert "app_active_day" in td.APP_COUNT_EVENTS
    h = {}
    td.merge_app_events(h, {"2026-12-23": {"moderntex:app_active_day": 4, "moderntex:app_first_launch": 1}}, today="2026-12-24")
    assert h["appEvents"]["byDay"]["2026-12-23"] == {"moderntex:app_active_day": 4, "moderntex:app_first_launch": 1}
    s = td.app_events_summary(h, "moderntex", days=3, today="2026-12-24")
    assert s["window"]["app_active_day"] == 4


def test_app_event_read_window_is_never_narrower_than_the_late_arrival_window():
    h = {}
    td.merge_app_events(h, {"2026-12-18": {"keyfeel:app_first_launch": 2}}, today="2026-12-24", window_days=3)
    # a 3-day read would have deleted 12-18 as "not in the server's answer"; with the 7-day floor 12-18 is inside the window and replaced
    td.merge_app_events(h, {}, today="2026-12-24", window_days=3)
    assert "2026-12-18" not in h["appEvents"]["byDay"]
    h2 = {}
    td.merge_app_events(h2, {"2026-12-10": {"keyfeel:app_first_launch": 2}}, today="2026-12-12", window_days=1)
    td.merge_app_events(h2, {}, today="2026-12-24", window_days=3)   # window is 7 days: 12-18..12-24, so 12-10 stays
    assert "2026-12-10" in h2["appEvents"]["byDay"]


# ---------------------------------------------------------------- blobs helpers

def _fake_http(monkeypatch, handler):
    monkeypatch.setattr(td, "_netlify_token", lambda: "tok")
    calls = []

    def fake(method, url, headers=None, body=None, timeout=None):
        calls.append((method, url, headers, body))
        return handler(method, url, headers, body)
    monkeypatch.setattr(td, "_http_raw", fake)
    return calls


def test_blobs_keys_follows_the_cursor_and_keeps_only_the_prefix(monkeypatch):
    pages = {"": {"blobs": [{"key": "dl/s/d/public/a/1-x"}], "next_cursor": "c1"},
             "c1": {"blobs": [{"key": "dl/s/d/buyer/a/2-y"}, {"key": "other/zzz"}]}}

    def h(method, url, headers, body):
        cur = url.split("cursor=")[1] if "cursor=" in url else ""
        return 200, json.dumps(pages[cur]).encode()
    calls = _fake_http(monkeypatch, h)
    assert td.blobs_keys("moderntex-stats", "dl/s/d/") == ["dl/s/d/public/a/1-x", "dl/s/d/buyer/a/2-y"]
    assert len(calls) == 2 and "prefix=dl%2Fs%2Fd%2F" in calls[0][1]


def test_blobs_keys_raises_on_a_failed_list_and_on_a_cursor_that_never_ends(monkeypatch):
    _fake_http(monkeypatch, lambda *a: (500, b""))
    with pytest.raises(OSError):
        td.blobs_keys("s", "p/")
    _fake_http(monkeypatch, lambda *a: (200, b'{"blobs": [], "next_cursor": "again"}'))
    with pytest.raises(ValueError):
        td.blobs_keys("s", "p/", max_pages=3)


def test_blobs_json_reads_a_slash_key_and_maps_404_to_none(monkeypatch):
    calls = _fake_http(monkeypatch, lambda m, u, h, b: (404, b"") if "missing" in u else (200, b'{"public": 2}'))
    assert td.blobs_json("s", "dlsum/s/2026-12-23") == {"public": 2}
    assert "/dlsum/s/2026-12-23" in calls[0][1]          # slashes stay slashes (an encoded %2F answers 404)
    assert td.blobs_json("s", "missing/key") is None


def test_the_cookie_id_value_of_a_download_key_is_never_read_as_an_integer(monkeypatch):
    # the keys-only lister does not fetch values, so {"c": "<id>"} cannot reach int()
    _fake_http(monkeypatch, lambda *a: (200, b'{"blobs": [{"key": "dl/s/d/public/f/1-a"}]}'))
    assert td.blobs_keys("s", "dl/s/d/") == ["dl/s/d/public/f/1-a"]


# ---------------------------------------------------------------- per-event downloads

def test_tally_counts_keys_by_kind_and_file():
    p = "dl/moderntex-stats/2026-12-23/"
    t = td.tally_dl_keys([p + "public/A.dmg/1-a", p + "public/A.dmg/2-b", p + "buyer/B.dmg/3-c", p + "weird", p + "other/x/1-a"], ["k1", "k2"], p)
    assert t == {"public": 2, "buyer": 1, "people": 2, "files": {"public": {"A.dmg": 2}, "buyer": {"B.dmg": 1}}}


def test_read_downloads_makes_no_call_before_the_site_goes_live(monkeypatch):
    monkeypatch.setattr(td, "blobs_keys", lambda *a: pytest.fail("listed"))
    monkeypatch.setattr(td, "blobs_json", lambda *a: pytest.fail("read"))
    assert td.read_downloads_v2("s", D(2026, 12, 21)) == {}


def test_read_downloads_prefers_dlsum_for_closed_days_counts_keys_for_open_ones_and_caches(monkeypatch):
    seen = []

    def keys(store, prefix):
        seen.append(prefix)
        if prefix.startswith("dlp/"):
            return ["p1"]
        return [prefix + "public/A.dmg/1-a", prefix + "public/A.dmg/2-b"]
    sums = {"dlsum/s/2026-12-22": {"public": 7, "buyer": 1, "people": 3, "files": {"public": {"A.dmg": 7}, "buyer": {}}}}
    monkeypatch.setattr(td, "blobs_keys", keys)
    monkeypatch.setattr(td, "blobs_json", lambda store, key: sums.get(key))
    cache = {}
    out = td.read_downloads_v2("s", D(2026, 12, 25), cache=cache)
    assert out["2026-12-22"]["public"] == 7 and out["2026-12-22"]["source"] == "dlsum"     # summary wins, no listing for that day
    assert out["2026-12-23"]["source"] == "keys" and out["2026-12-23"]["public"] == 2 and out["2026-12-23"]["people"] == 1
    assert out["2026-12-25"]["source"] == "keys"                                            # today is open: counted, not cached
    assert "dl/s/2026-12-22/" not in seen
    assert "s|2026-12-22" in cache and "s|2026-12-25" not in cache
    n = len(seen)
    td.read_downloads_v2("s", D(2026, 12, 25), cache=cache)
    assert "dl/s/2026-12-22/" not in seen and seen.count("dl/s/2026-12-23/") == 2    # a closed day counted from keys is re-read until it is 3 days old; a dlsum day never
    assert seen.count("dl/s/2026-12-25/") == 2                                         # the open day is read every time


def test_apply_with_no_keys_changes_nothing_and_says_not_live():
    e = {"byDay": {"2026-12-20": {"public": 5, "buyer": 0}}}
    td.apply_downloads_v2(e, {}, D(2026, 12, 21))
    assert e["byDay"] == {"2026-12-20": {"public": 5, "buyer": 0}} and e["v2"]["live"] is False and e["dualWarnings"] == []
    json.dumps(e, sort_keys=True)


def _row(pub=0, buy=0, ppl=0):
    return {"public": pub, "buyer": buy, "people": ppl, "files": {}, "source": "keys"}


def test_apply_keeps_the_cutover_day_replaces_later_days_and_warns_when_v2_is_lower():
    legacy = {"2026-12-22": {"public": 9, "buyer": 0}, "2026-12-23": {"public": 4, "buyer": 1}, "2026-12-24": {"public": 5, "buyer": 0},
              "2026-12-25": {"public": 2, "buyer": 0}}
    e = {"byDay": json.loads(json.dumps(legacy))}
    v2 = {"2026-12-22": _row(3), "2026-12-23": _row(4, 1, 2), "2026-12-24": _row(3), "2026-12-25": _row(2)}
    td.apply_downloads_v2(e, v2, D(2026, 12, 25))
    assert e["v2"]["firstKeyDay"] == "2026-12-22"
    assert e["byDay"]["2026-12-22"] == {"public": 9, "buyer": 0}                 # partial cutover day keeps the legacy count
    assert e["byDay"]["2026-12-23"] == {"public": 4, "buyer": 1, "people": 2}    # replaced by the per-event count
    assert e["byDay"]["2026-12-24"] == {"public": 3, "buyer": 0}                 # lower than legacy: still the per-event count ...
    assert e["dualWarnings"] == ["2026-12-24"] and e["dualWrite"]["2026-12-24"]["ok"] is False   # ... and a warning
    assert e["byDay"]["2026-12-25"] == {"public": 2, "buyer": 0}                 # today is not replaced
    assert e["byDayLegacy"]["2026-12-24"] == {"public": 5, "buyer": 0}
    assert e["dualWrite"]["2026-12-23"]["ok"] is True
    json.dumps(e, sort_keys=True)


def test_apply_a_zero_v2_day_with_legacy_downloads_is_a_warning():
    e = {"byDay": {"2026-12-23": {"public": 3, "buyer": 0}, "2026-12-24": {"public": 2, "buyer": 0}}}
    td.apply_downloads_v2(e, {"2026-12-23": _row(3), "2026-12-24": _row(0)}, D(2026, 12, 26))
    assert e["dualWarnings"] == ["2026-12-24"]


def test_fetch_app_stats_blobs_keeps_the_legacy_entry_when_the_per_event_read_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(td, "DL_V2_CACHE", tmp_path / "c.json")
    monkeypatch.setattr(td, "blobs_read", lambda store, prefix: {"2026-12-20:public": 3} if prefix == "day:" else {})
    monkeypatch.setattr(td, "read_downloads_v2", lambda *a, **k: (_ for _ in ()).throw(KeyError("boom")))
    e = td.fetch_app_stats_blobs("moderntex")
    assert e["byDay"] == {"2026-12-20": {"public": 3, "buyer": 0}} and e["v2Error"] == "KeyError"


# ---------------------------------------------------------------- consent split

def test_consent_split_counts_cookie_visitors_and_hash_visitors_apart():
    recs = [{"type": "pageview", "vid": "a", "cs": "granted", "cid": "C1"},
            {"type": "pageview", "vid": "a", "cs": "granted", "cid": "C1"},
            {"type": "pageview", "vid": "b", "cs": "implied", "cid": "C2"},
            {"type": "pageview", "vid": "c", "cs": "none"},
            {"type": "pageview", "vid": "d", "cs": "declined", "cid": "NOPE"},
            {"type": "pageview", "vid": "e"},                                   # before the build: no cs
            {"type": "pageview", "vid": "f", "meta": "__selftest", "cs": "granted", "cid": "C9"},
            {"type": "trial_download", "vid": "a", "cs": "granted", "cid": "C1"}, None]
    r = td.consent_split_of(recs, "2026-12-23")
    assert r["byCs"]["granted"] == {"pageviews": 2, "dailyHashVisitors": 1}
    assert r["byCs"]["none"]["dailyHashVisitors"] == 1 and r["noCs"] == 1
    assert r["consentedCookieVisitors"] == 2            # C1, C2 only; a declined visitor's id is never counted
    assert "total" not in r and "uniquePeople" not in r
    json.dumps(r, sort_keys=True)


def test_consent_split_reads_closed_days_once_oldest_first_and_not_before_golive():
    h, got = {}, []
    reader = lambda day: got.append(day) or {"day": day}
    td.update_consent_split(h, D(2026, 12, 22), reader=reader)
    assert got == []                                    # nothing closed yet
    td.update_consent_split(h, D(2026, 12, 30), max_new=3, reader=reader)
    assert got == ["2026-12-22", "2026-12-23", "2026-12-24"]
    td.update_consent_split(h, D(2026, 12, 30), max_new=3, reader=reader)
    assert got[3:] == ["2026-12-25", "2026-12-26", "2026-12-27"]


class _Conn:
    """A fake HTTPSConnection: `drops` maps a key to how many times its connection is reset before it answers."""
    opened, drops, statuses = 0, {}, {}

    def __init__(self, host, **kw):
        assert host == "api.netlify.com"
        self.up = False

    def request(self, method, path, headers):
        assert method == "GET" and headers["Authorization"] == "Bearer t"
        self.key = path.rsplit("/", 1)[1]
        if not self.up:
            self.up, _Conn.opened = True, _Conn.opened + 1
        if self.drops.get(self.key, 0) > 0:
            self.drops[self.key] -= 1
            raise ConnectionResetError(54, "Connection reset by peer")

    def getresponse(self):
        r = type("R", (), {})()
        r.status = self.statuses.get(self.key, 200)
        r.read = lambda: json.dumps({"k": self.key}).encode()
        return r

    def close(self):
        self.up = False


def _fake_conn(monkeypatch, drops=None, statuses=None):
    _Conn.opened, _Conn.drops, _Conn.statuses = 0, dict(drops or {}), dict(statuses or {})
    monkeypatch.setattr(td.http.client, "HTTPSConnection", _Conn)
    monkeypatch.setattr(td, "_netlify_token", lambda: "t")
    monkeypatch.setattr(td.time, "sleep", lambda s: None)


def test_many_blobs_are_read_in_order_over_one_connection(monkeypatch):
    _fake_conn(monkeypatch, statuses={"k5": 404})
    got = td.blobs_json_many("analytics", [f"k{i}" for i in range(900)])
    assert _Conn.opened == 1 and len(got) == 900 and got[5] is None and got[899] == {"k": "k899"}


def test_a_dropped_connection_is_reopened_and_a_lasting_fault_fails_the_read(monkeypatch):
    _fake_conn(monkeypatch, drops={"k1": 2})
    assert td.blobs_json_many("analytics", ["k0", "k1", "k2"]) == [{"k": "k0"}, {"k": "k1"}, {"k": "k2"}] and _Conn.opened == 3
    _fake_conn(monkeypatch, drops={"k1": 3})
    with pytest.raises(ConnectionResetError):
        td.blobs_json_many("analytics", ["k0", "k1", "k2"])
    _fake_conn(monkeypatch, statuses={"k1": 500})
    with pytest.raises(OSError, match="HTTP 500"):
        td.blobs_json_many("analytics", ["k0", "k1", "k2"])


def test_a_failed_consent_read_is_named_and_not_called_not_live():
    lines = td.funnel_observations({"funnelHealth": {"consentSplitRead": {"status": "error", "detail": "URLError: reset"}}})
    assert any("consent split could not be read (URLError: reset)" in ln for ln in lines)
    assert not any("not live yet" in ln and "consent split" in ln for ln in lines)


# ---------------------------------------------------------------- reconciliation

NOW = dt.datetime(2026, 12, 24, 12, tzinfo=dt.timezone.utc).timestamp()
T23 = dt.datetime(2026, 12, 23, 10, tzinfo=dt.timezone.utc).timestamp()


def _paid(**rows):
    return {sid: {"id": sid, "kind": "purchase", "gross": 1000, "ts": ts} for sid, ts in rows.items()}


def test_paid_sessions_are_stripe_purchases_only():
    h = {"ledger": {"cs_live_a": {"id": "cs_live_a", "kind": "purchase", "gross": 1000},
                    "cs_live_b": {"id": "cs_live_b", "kind": "purchase", "gross": 0},
                    "in_1": {"id": "in_1", "kind": "renewal", "gross": 500},
                    "etsy:1": {"id": "etsy:1", "kind": "purchase", "gross": 500, "market": "etsy"},
                    "cs_live_c": {"id": "cs_live_c", "kind": "refund", "gross": 100}}}
    assert set(td.paid_stripe_sessions(h)) == {"cs_live_a"}


def test_a_paid_renewal_stands_for_the_checkout_that_started_it():
    renewal = {"kind": "renewal", "gross": 599, "checkout": "cs_live_trial", "checkoutTs": T23}
    h = {"ledger": {"in_1": {"id": "in_1", "ts": T23 + 8 * 86400, **renewal}, "in_2": {"id": "in_2", "ts": T23 + 38 * 86400, **renewal},
                    "in_old": {"id": "in_old", "kind": "renewal", "gross": 599, "ts": T23},
                    "in_free": {"id": "in_free", "ts": T23, **renewal, "gross": 0, "checkout": "cs_live_free"}}}
    paid = td.paid_stripe_sessions(h)
    assert set(paid) == {"cs_live_trial"} and paid["cs_live_trial"]["ts"] == T23
    assert td.reconcile_orders(paid, [], 0, NOW)["missing"] == ["cs_live_trial"]
    # a paid checkout that later renews keeps its own row, whichever comes first in the ledger
    own = {"id": "cs_live_trial", "kind": "purchase", "gross": 599, "ts": T23}
    for rows in ([own, h["ledger"]["in_1"]], [h["ledger"]["in_1"], own]):
        assert td.paid_stripe_sessions({"ledger": {r["id"]: r for r in rows}}) == {"cs_live_trial": own}


def test_reconcile_compares_seconds_with_milliseconds_and_skips_young_and_prelaunch_sessions():
    paid = _paid(cs_live_ok=T23, cs_live_gap=T23 + 60, cs_live_young=NOW - 600, cs_live_old=T23 - 5 * 86400)
    orders = [{"session": "cs_live_ok", "created": T23 * 1000}]
    r = td.reconcile_orders(paid, orders, None, NOW)
    assert r["missing"] == ["cs_live_gap"] and r["preLaunchWithoutRecord"] == 1 and r["writeFailures"] is None
    assert td.reconcile_orders(paid, orders, 2, NOW)["writeFailures"] == 2
    assert td.reconcile_orders(paid, orders, True, NOW)["writeFailures"] is None


def _ledger_http(orders, wf=0, posts=None, post_status=200):
    def h(method, url, headers, body):
        assert headers == {"x-stats-token": "tok"}              # the token travels in a header, never the URL
        assert "tok" not in url
        if method == "GET":
            return 200, json.dumps({"orders": orders, "writeFailures": wf}).encode()
        posts.append(body["sessions"])
        return post_status, json.dumps({"written": body["sessions"], "exists": [], "skipped": []}).encode()
    return h


def test_reconciliation_not_deployed_and_bad_token(monkeypatch):
    _fake_http(monkeypatch, lambda *a: (404, b"<html>"))
    assert td.run_reconciliation({}, "tok", True)["status"] == "not live yet"
    _fake_http(monkeypatch, lambda *a: (401, b"{}"))
    r = td.run_reconciliation({}, "tok", True)
    assert r["status"] == "error" and r["alert"] is True


def test_reconciliation_backfills_missing_sessions_in_chunks_of_50(monkeypatch):
    ids = {f"cs_live_{i:03d}": T23 + i for i in range(120)}
    h = {"ledger": {k: {"id": k, "kind": "purchase", "gross": 500, "ts": v} for k, v in ids.items()}}
    posts = []
    _fake_http(monkeypatch, _ledger_http([], 0, posts))
    r = td.run_reconciliation(h, "tok", True, now_ts=NOW)
    assert [len(p) for p in posts] == [50, 50, 20] and len(r["written"]) == 120 and r["stillMissing"] == [] and r["alert"] is True
    json.dumps(r)


def test_reconciliation_dry_run_posts_nothing_and_a_clean_day_has_no_alert(monkeypatch):
    h = {"ledger": {"cs_live_x": {"id": "cs_live_x", "kind": "purchase", "gross": 500, "ts": T23}}}
    posts = []
    _fake_http(monkeypatch, _ledger_http([], 0, posts))
    r = td.run_reconciliation(h, "tok", False, now_ts=NOW)
    assert posts == [] and r["stillMissing"] == ["cs_live_x"] and r["alert"] is True
    _fake_http(monkeypatch, _ledger_http([{"session": "cs_live_x"}], 0, posts))
    assert td.run_reconciliation(h, "tok", True, now_ts=NOW)["alert"] is False
    _fake_http(monkeypatch, _ledger_http([{"session": "cs_live_x"}], 3, posts))
    assert td.run_reconciliation(h, "tok", True, now_ts=NOW)["alert"] is True          # write failures alone alert
    _fake_http(monkeypatch, _ledger_http([{"session": "cs_live_x"}], None, posts))
    assert td.run_reconciliation(h, "tok", True, now_ts=NOW)["alert"] is False         # unknown is not a failure


def test_a_failed_backfill_post_is_reported_as_still_missing(monkeypatch):
    h = {"ledger": {"cs_live_x": {"id": "cs_live_x", "kind": "purchase", "gross": 500, "ts": T23}}}
    _fake_http(monkeypatch, _ledger_http([], 0, [], post_status=503))
    r = td.run_reconciliation(h, "tok", True, now_ts=NOW)
    assert r["stillMissing"] == ["cs_live_x"] and r["backfill"] == "HTTP 503"


# ---------------------------------------------------------------- probe and heartbeat

SECRET = "probe-secret-0123456789"
EID = "3f2b8c1e-5a47-4d09-9b6e-0c1d2e3f4a5b"


def test_secret_file_is_stripped_and_missing_is_empty(tmp_path):
    f = tmp_path / "s"
    f.write_text(SECRET + "\n")
    assert td.read_synthetic_secret(f) == SECRET
    assert td.read_synthetic_secret(tmp_path / "nope") == ""


def test_probe_never_posts_unless_the_gate_get_answers_404(monkeypatch):
    calls = _fake_http(monkeypatch, lambda m, u, h, b: (405, b""))
    r = td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)
    assert r["status"] == "not live yet" and [c[0] for c in calls] == ["GET"]


def test_probe_writes_reads_back_and_deletes(monkeypatch):
    seq = []

    def h(method, url, headers, body):
        assert headers["x-pl-synthetic"] == SECRET
        seq.append(method)
        if method == "GET":
            return (404, b"") if len(seq) == 1 else (200, json.dumps({"id": EID}).encode())
        return 204, b""
    calls = _fake_http(monkeypatch, h)
    r = td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)
    assert r["status"] == "ok" and seq == ["GET", "POST", "GET", "DELETE"]
    post = [c for c in calls if c[0] == "POST"][0]
    assert post[3]["m"] == "moderntex:0.0.0" and post[3]["id"] == EID and SECRET not in json.dumps(r)


def test_probe_looks_again_when_the_record_is_not_readable_yet(monkeypatch):
    waits, gets = [], []

    def h(method, url, headers, body):
        if method != "GET":
            return 204, b""
        gets.append(1)
        return (200, json.dumps({"id": EID}).encode()) if len(gets) == 3 else (404, b"")
    _fake_http(monkeypatch, h)
    monkeypatch.setattr(td.time, "sleep", waits.append)
    assert td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)["status"] == "ok" and waits == [2]
    gets.extend([1] * 10)          # never readable: still a failure, after the last try
    assert td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)["status"] == "fail" and waits == [2, 2, 5]


def test_probe_deletes_even_when_the_read_back_fails_and_alerts(monkeypatch):
    seq = []

    def h(method, url, headers, body):
        seq.append(method)
        if method == "GET":
            return (404, b"") if len(seq) == 1 else (500, b"")
        return 204, b""
    _fake_http(monkeypatch, h)
    r = td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)
    assert r["status"] == "fail" and r["alert"] is True and seq[-1] == "DELETE"


def test_probe_write_refused_is_a_failure_and_errors_name_only_the_type(monkeypatch):
    def h(method, url, headers, body):
        return (404, b"") if method == "GET" else (400, b"")
    _fake_http(monkeypatch, h)
    assert td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)["status"] == "fail"

    def boom(*a, **k):
        raise ValueError(f"Invalid header value {SECRET!r}")
    monkeypatch.setattr(td, "_http_raw", boom)
    r = td.run_synthetic_probe(SECRET, True, uuid_fn=lambda: EID)
    assert r["status"] == "fail" and SECRET not in json.dumps(r) and "ValueError" in r["detail"]


def test_probe_skips_without_a_secret_and_a_dry_run_only_checks_the_gate(monkeypatch):
    assert td.run_synthetic_probe("", True)["status"] == "skipped"
    calls = _fake_http(monkeypatch, lambda m, u, h, b: (404, b""))
    r = td.run_synthetic_probe(SECRET, False, uuid_fn=lambda: EID)
    assert r["status"] == "skipped" and [c[0] for c in calls] == ["GET"]


def test_heartbeat_statuses(monkeypatch):
    for code, text in ((204, "sent"), (404, "not live yet"), (401, "token not accepted"), (503, "HTTP 503")):
        calls = _fake_http(monkeypatch, lambda m, u, h, b, c=code: (c, b""))
        assert td.send_heartbeat("tok") == text
        assert calls[0][0] == "POST" and calls[0][2] == {"x-stats-token": "tok"} and "tok" not in calls[0][1]
    monkeypatch.setattr(td, "_http_raw", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    assert td.send_heartbeat("tok") == "failed: OSError"


def test_a_dry_run_never_sends_outward(monkeypatch):
    assert td.outward_writes_allowed() is False          # the test archive is a temp folder, not ~/.purplelink/traffic


# ---------------------------------------------------------------- launch-to-delivery health

def test_nbinom_fallback_matches_scipy_and_works_without_it(monkeypatch):
    scipy_stats = pytest.importorskip("scipy.stats")
    for k, r, p in ((0, 5.5, 0.5), (10, 40.5, 0.7), (150, 300.5, 0.62), (700, 800.5, 0.55)):
        assert td.nbinom_cdf_py(k, r, p) == pytest.approx(float(scipy_stats.nbinom.cdf(k, r, p)), rel=1e-6, abs=1e-12)
    assert td.nbinom_cdf_py(-1, 2.5, 0.5) == 0.0 and td.nbinom_cdf_py(3, 2.5, 1.0) == 1.0
    monkeypatch.setitem(sys.modules, "scipy", None)           # an import of scipy now raises ImportError
    monkeypatch.setitem(sys.modules, "scipy.stats", None)
    assert td.nbinom_cdf(10, 40.5, 0.7) == td.nbinom_cdf_py(10, 40.5, 0.7)


def _hist(app, dl_by_day, launch_by_day, first="2026-12-22"):
    return {"appStats": {app: {"byDay": {d: {"public": n, "buyer": 0} for d, n in dl_by_day.items()}}},
            "appEvents": {"byDay": {d: {f"{app}:app_first_launch": n} for d, n in launch_by_day.items()}, "firstEvent": {app: first}}}


def _days(start, n):
    d = D.fromisoformat(start)
    return [(d + dt.timedelta(days=i)).isoformat() for i in range(n)]


TODAY = D(2027, 4, 1)       # current 28d end 2027-03-25, begins 2027-02-26; baseline 2026-12-31 .. 2027-02-25


def test_launch_health_is_suppressed_while_the_baseline_is_short_and_says_why():
    h = _hist("moderntex", {"2026-12-30": 500}, {"2026-12-30": 100})
    r = td.launch_delivery_check("moderntex", h, D(2026, 12, 31))
    assert r["suppressed"] and r["breached"] is False and "baseline not established" in r["reason"]
    assert td.launch_delivery_check("keyfeel", {}, TODAY)["reason"] == "app is not sending launch counts yet"


def test_launch_health_breach_needs_both_the_ratio_and_the_statistics():
    base, cur = _days("2026-12-31", 56), _days("2027-02-26", 28)
    h = _hist("moderntex", {d: 10 for d in base + cur}, {**{d: 3 for d in base}, **{d: 1 for d in cur}})   # rate 0.30 -> 0.10: ratio 0.33
    r = td.launch_delivery_check("moderntex", h, TODAY)
    assert not r["suppressed"] and r["ratio"] == pytest.approx(0.333, abs=0.001) and r["breached"] is True and r["p"] < 0.01
    ok = _hist("moderntex", {d: 10 for d in base + cur}, {**{d: 3 for d in base}, **{d: 3 for d in cur}})
    assert td.launch_delivery_check("moderntex", ok, TODAY)["breached"] is False
    # a low ratio on thin counts is not significant: the p-value gate holds it back
    thin = td.launch_delivery_check("moderntex", h, TODAY, cdf=lambda k, r, p: 0.5)
    assert thin["ratio"] <= 0.7 and thin["breached"] is False


def test_launch_health_baseline_starts_at_the_tracking_break():
    base = _days("2026-12-01", 30)           # before the 12-22 break: must not count
    h = _hist("moderntex", {d: 50 for d in base}, {d: 20 for d in base})
    r = td.launch_delivery_check("moderntex", h, TODAY)
    assert r["baselineDeliveries"] == 0 and r["suppressed"]


def test_zero_first_launches_after_enough_deliveries_is_flagged_once_the_app_was_sending():
    mature = _days("2027-03-19", 7)          # 7 mature days ending 2027-03-25
    h = _hist("moderntex", {d: 5 for d in mature}, {"2027-01-05": 4})
    assert td.launch_delivery_check("moderntex", h, TODAY)["zeroLaunches"] is True
    h2 = _hist("moderntex", {d: 5 for d in mature}, {"2027-01-05": 4}, first="2027-03-20")   # coverage not established yet
    assert td.launch_delivery_check("moderntex", h2, TODAY)["zeroLaunches"] is False


def test_streak_and_cooldown_are_kept_per_utc_day_and_nothing_is_sent():
    base, cur = _days("2026-12-31", 56), _days("2027-02-26", 28)
    h = _hist("moderntex", {d: 10 for d in base + cur}, {**{d: 3 for d in base}, **{d: 1 for d in cur}})
    t = TODAY
    for i, expect in enumerate((False, False, True)):
        td.update_launch_health(h, t + dt.timedelta(days=i))
        td.update_launch_health(h, t + dt.timedelta(days=i))                      # a second run the same day does not count again
        assert h["funnelHealth"]["launchToDelivery"]["moderntex"]["wouldAlert"] is expect
    assert h["funnelHealth"]["p7State"]["moderntex"]["streak"] == 3
    td.update_launch_health(h, t + dt.timedelta(days=3))                         # inside the 7-day cooldown
    assert h["funnelHealth"]["launchToDelivery"]["moderntex"]["wouldAlert"] is False
    json.dumps(h, sort_keys=True)


# ---------------------------------------------------------------- the step and its lines

def test_funnel_step_survives_every_block_failing_and_stays_json_safe(monkeypatch):
    for name in ("update_consent_split", "run_reconciliation", "run_synthetic_probe", "update_launch_health"):
        monkeypatch.setattr(td, name, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    h = {}
    fh = td.funnel_step(h, {td.SALES_TOKEN_ENV: "tok"}, D(2026, 12, 23), post_ok=False)
    assert fh["reconcile"]["status"] == "error" and fh["probe"]["status"] == "error"
    json.dumps(h, sort_keys=True)
    assert isinstance(fh["lines"], list)


def test_the_order_check_and_probe_run_before_the_heavy_event_read(monkeypatch):
    # 2026-12-23 and 2026-12-25: the event read ended in a connection reset and the next calls were refused
    ran = []

    def fake(name):
        def run(*a, **k):
            ran.append(name)
            if name != "events" and "events" in ran:
                raise OSError("connection refused")
            if name == "events":
                raise OSError("connection reset")
            return {"status": "ok"}
        return run

    monkeypatch.setattr(td, "update_consent_split", fake("events"))
    monkeypatch.setattr(td, "run_reconciliation", fake("orders"))
    monkeypatch.setattr(td, "run_synthetic_probe", fake("probe"))
    fh = td.funnel_step({}, {td.SALES_TOKEN_ENV: "tok"}, D(2026, 12, 25), post_ok=False)
    assert ran == ["orders", "probe", "events"]
    assert fh["reconcile"]["status"] == fh["probe"]["status"] == "ok" and fh["consentSplitRead"]["status"] == "error"


def test_funnel_step_before_the_site_is_live_says_not_live_yet_and_does_not_fail(monkeypatch):
    # the site as deployed today: order-ledger and heartbeat do not exist (404); /track answers a GET with 405
    monkeypatch.setattr(td, "_http_raw", lambda m, u, *a, **k: (405, b"") if "/track" in u else (404, b""))
    monkeypatch.setattr(td, "read_synthetic_secret", lambda *a: SECRET)
    h = {}
    fh = td.funnel_step(h, {td.SALES_TOKEN_ENV: "tok"}, D(2026, 12, 21), post_ok=True)
    assert fh["reconcile"]["status"] == "not live yet" and fh["probe"]["status"] == "not live yet"
    line = [ln for ln in fh["lines"] if ln.startswith("Funnel integrity, not live yet")][0]
    assert "order ledger" in line and "synthetic probe" in line and "per-event download counts" in line
    assert any(ln.startswith("Launch-to-delivery health (shadow, no alerts)") for ln in fh["lines"])
    json.dumps(h, sort_keys=True)


def test_observations_surface_alerts_dual_write_warnings_telemetry_and_the_consent_split():
    h = {"funnelHealth": {"reconcile": {"status": "ok", "missing": ["cs_live_a"], "written": [], "stillMissing": ["cs_live_a"], "backfill": "HTTP 503",
                                         "writeFailures": 2, "since": "2026-12-23", "paid": 4},
                          "probe": {"status": "fail", "detail": "write answered 503"}},
         "appStats": {"moderntex": {"v2": {"live": True}, "dualWarnings": ["2026-12-24"],
                                    "dualWrite": {"2026-12-24": {"v2": {"public": 3, "buyer": 0}, "legacy": {"public": 5, "buyer": 0}}}}},
         "appEventTelemetry": {"legacy": 30, "instrumented": 10, "instrumentedShare": 0.25},
         "consentSplit": {"2026-12-24": {"day": "2026-12-24", "byCs": {"granted": {"dailyHashVisitors": 7}, "none": {"dailyHashVisitors": 5}}, "consentedCookieVisitors": 6}}}
    text = "\n".join(td.funnel_observations(h))
    assert "1 paid Stripe session(s) had no order record" in text and "2 write failure(s)" in text
    assert "synthetic probe failed" in text and "ModernTex 2026-12-24" in text and "legacy counter" in text
    assert "25% of the window" in text and "granted 7, none 5" in text and "consented cookie visitors 6" in text and "not added together" in text
