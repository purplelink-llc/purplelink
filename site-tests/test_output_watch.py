"""scripts/output-watch.py (2026-12-01): alarm when a company output goes quiet.

All probes are faked (fixture RSS and Bluesky JSON, a fixed clock, a canned launchctl listing). No test touches the
network, ntfy or the real state under ~/.purplelink."""
import datetime as dt
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ow", ROOT / "scripts" / "output-watch.py")
ow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ow)

NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)


def rss(*dates):
    entries = "".join(f"<entry><published>{d}T15:00:00+00:00</published></entry>" for d in dates)
    return (f'<feed xmlns="http://www.w3.org/2005/Atom"><published>2020-01-01T00:00:00+00:00</published>'
            f"{entries}</feed>").encode()


YT = {"key": "yt:purplelink", "kind": "youtube", "channel_id": "UCUv28P5SUzT4RLQOmi3EK8w", "label": "YT", "max_hours": 48}


class OutputWatch(unittest.TestCase):
    def test_registry_is_valid(self):
        reg = json.loads((ROOT / "scripts" / "output-watch-registry.json").read_text())
        keys = [c["key"] for c in reg["checks"]]
        self.assertEqual(len(keys), len(set(keys)))
        for c in reg["checks"]:
            self.assertIn(c["kind"], ow.CHECKS)
            if c["kind"] != "launchd":
                self.assertGreater(c["max_hours"], 0)
        self.assertNotIn("UCHqlOYuiec8rfIfwxihxR-Q", json.dumps(reg))  # the wrong Pixel Hearth

    def test_real_gap_flags(self):
        # The 2026-11-26 incident: newest upload Nov 25, checked Dec 1.
        rows = ow.run_checks({"checks": [YT]}, NOW, fetch=lambda u: rss("2026-11-25", "2026-11-24"))
        self.assertEqual(rows[0]["status"], "stale")
        self.assertIn("5.9 days", rows[0]["detail"])

    def test_healthy_channel_passes(self):
        rows = ow.run_checks({"checks": [YT]}, NOW, fetch=lambda u: rss("2026-11-30", "2026-11-29"))
        self.assertEqual(rows[0]["status"], "ok")

    def test_fetch_failure_is_unchecked_not_ok(self):
        def boom(u):
            raise OSError("network down")
        rows = ow.run_checks({"checks": [YT]}, NOW, fetch=boom)
        self.assertEqual(rows[0]["status"], "unchecked")

    def test_http_get_retries_a_503_then_succeeds(self):
        import urllib.error
        calls, waits = [], []

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"ok"

        def opener(req, timeout):
            calls.append(req.full_url)
            if len(calls) < 3:
                raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", {}, None)
            return Resp()
        real = ow.urllib.request.urlopen
        ow.urllib.request.urlopen = opener
        try:
            self.assertEqual(ow.http_get("https://example.invalid/x", sleep=waits.append), b"ok")
        finally:
            ow.urllib.request.urlopen = real
        self.assertEqual(len(calls), 3)
        self.assertEqual(waits, list(ow.RETRY_DELAYS))

    def test_http_get_does_not_retry_a_404(self):
        import urllib.error
        calls = []

        def opener(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        real = ow.urllib.request.urlopen
        ow.urllib.request.urlopen = opener
        try:
            with self.assertRaises(urllib.error.HTTPError):
                ow.http_get("https://example.invalid/x", sleep=lambda s: self.fail("slept on a 404"))
        finally:
            ow.urllib.request.urlopen = real
        self.assertEqual(len(calls), 1)

    def test_youtube_falls_back_to_the_uploads_playlist(self):
        import urllib.error

        def fetch(u):
            if "channel_id=" in u:
                raise urllib.error.HTTPError(u, 503, "Service Unavailable", {}, None)
            self.assertIn("playlist_id=UUUv28P5SUzT4RLQOmi3EK8w", u)
            return rss("2026-11-30")
        rows = ow.run_checks({"checks": [YT]}, NOW, fetch=fetch)
        self.assertEqual(rows[0]["status"], "ok")

    def offsite(self, files, now, uploaded=lambda paths: True):
        """files: {name: size}. One readable cloud folder and one that does not exist."""
        with tempfile.TemporaryDirectory() as d:
            for name, size in files.items():
                (Path(d) / name).write_bytes(b"x" * size)
            c = {"key": "backup:offsite", "kind": "cloud_backup", "folders": [d, d + "/missing"], "label": "B", "max_hours": 52}
            return ow.check_cloud_backup(c, now, uploaded=uploaded)

    def test_offsite_backup(self):
        now = dt.datetime(2026, 12, 25, 12, 0).astimezone()
        full = "home-full-essentials-2026-12-%s.tar.gz"
        self.assertEqual(self.offsite({full % 25: 5}, now)["status"], "ok")
        self.assertEqual(self.offsite({full % 20: 5, "home-delta-2026-12-24.tar.gz": 3}, now)["status"], "ok")
        self.assertEqual(self.offsite({full % 22: 5}, now)["status"], "stale")
        # what really happened: fresh bulk archives and orphan deltas, no essentials
        real = {"home-full-bulk-2026-12-23.tar.gz.paaa": 9, "home-full-bulk-2026-12-23.tar.gz.paab": 4, "home-delta-2026-12-25.tar.gz": 3}
        r = self.offsite(real, now)
        self.assertEqual(r["status"], "unchecked")   # the other folder could not be read
        with tempfile.TemporaryDirectory() as d:
            for n in real:
                (Path(d) / n).write_bytes(b"x")
            r = ow.check_cloud_backup({"key": "k", "folders": [d], "max_hours": 52}, now, uploaded=lambda p: True)
            self.assertEqual(r["status"], "stale")

    def test_offsite_backup_incomplete_or_not_uploaded(self):
        now = dt.datetime(2026, 12, 25, 12, 0).astimezone()
        p = "home-full-essentials-2026-12-25.tar.gz.p"
        old = {"home-full-essentials-2026-12-20.tar.gz": 5}
        self.assertEqual(self.offsite({p + "aaa": 9, p + "aab": 9, p + "aac": 4}, now)["status"], "ok")
        for broken in ({p + "aaa": 9}, {p + "aaa": 9, p + "aac": 4}, {p + "aab": 4}, {p + "aaa": 9, p + "aab": 9}):   # a part is missing
            self.assertEqual(self.offsite({**old, **broken}, now)["status"], "stale", broken)
        full25 = "home-full-essentials-2026-12-25.tar.gz"
        self.assertEqual(self.offsite({**old, full25: 4}, now)["status"], "ok")
        not_up = lambda paths: not any("12-25" in x.name for x in paths)
        self.assertEqual(self.offsite({**old, full25: 4}, now, not_up)["status"], "stale")

    def test_file_age(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "state.json"
            c = {"key": "local:x", "kind": "file_age", "path": str(p), "label": "X", "max_hours": 2}
            self.assertEqual(ow.run_checks({"checks": [c]}, NOW)[0]["status"], "stale")  # missing
            p.write_text("{}")
            import os
            for hours, want in ((1, "ok"), (3, "stale")):
                t = NOW.timestamp() - hours * 3600
                os.utime(p, (t, t))
                self.assertEqual(ow.run_checks({"checks": [c]}, NOW)[0]["status"], want)

    def test_registry_watches_every_daily_video_channel(self):
        # Lift While You Lose missed four days in December 2026 and nothing noticed: it was not in the registry.
        reg = json.loads((ROOT / "scripts" / "output-watch-registry.json").read_text())
        keys = {c["key"] for c in reg["checks"]}
        self.assertLessEqual({"yt:liftwhileyoulose", "yt:longdiagonal", "local:storage-check"}, keys)

    def test_registry_does_not_track_aita(self):
        # AITA was killed (2026-12-17); the live registry dropped it, so the repo copy must not bring it back.
        reg = (ROOT / "scripts" / "output-watch-registry.json").read_text().lower()
        self.assertNotIn("aita", reg)

    def test_bluesky_ignores_reposts(self):
        feed = {"feed": [
            {"post": {"record": {"createdAt": "2026-12-01T10:00:00Z"}}, "reason": {"$type": "repost"}},
            {"post": {"record": {"createdAt": "2026-11-26T10:00:00Z"}}}]}
        c = {"key": "bsky", "kind": "bluesky", "actor": "x", "label": "B", "max_hours": 48}
        rows = ow.run_checks({"checks": [c]}, NOW, fetch=lambda u: json.dumps(feed).encode())
        self.assertEqual(rows[0]["status"], "stale")

    def test_paused_is_not_a_problem(self):
        with tempfile.NamedTemporaryFile() as f:
            c = dict(YT, paused_if=f.name)
            rows = ow.run_checks({"checks": [c]}, NOW, fetch=lambda u: rss("2026-11-01"))
        self.assertEqual(rows[0]["status"], "paused")

    def test_ack_mutes_until_date(self):
        rows = [ow.row(YT, "stale", "old")]
        ow.apply_acks(rows, {"yt:purplelink": {"until": "2026-12-05", "reason": "sign-in"}}, NOW)
        self.assertEqual(rows[0]["status"], "acked")
        rows = [ow.row(YT, "stale", "old")]
        ow.apply_acks(rows, {"yt:purplelink": {"until": "2026-11-30", "reason": "expired"}}, NOW)
        self.assertEqual(rows[0]["status"], "stale")

    def test_launchd_running_jobs_and_clean_exits_pass(self):
        listing = ("PID\tStatus\tLabel\n123\t-15\tcom.purplelink.xarb-live\n-\t0\tcom.purplelink.ok\n"
                   "-\t2\tcom.purplelink.rubblefront-daily\n-\t1\tcom.apple.other\n-\t75\tcom.purplelink.allowed\n")
        c = {"key": "launchd", "kind": "launchd", "label": "Jobs", "prefixes": ["com.purplelink."],
             "ok_codes": {"com.purplelink.allowed": [75]}}
        rows = ow.check_launchd(c, NOW, listing=listing)
        self.assertEqual([r["key"] for r in rows], ["launchd:com.purplelink.rubblefront-daily"])

    def test_launchd_failure_carries_the_jobs_block_reason(self):
        import plistlib
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            log = d / "job.log"
            log.write_text("=== run\n[rf-daily] youtube: exit 0\n"
                           "[rf-daily] BLOCK: no meta-page.json; Ben runs video/rf-daily/meta_install.py once\n"
                           "[rf-daily] facebook: exit 2\n")
            (d / "com.purplelink.rubblefront-daily.plist").write_bytes(plistlib.dumps({"StandardOutPath": str(log)}))
            (d / "com.purplelink.quiet.plist").write_bytes(plistlib.dumps({"StandardOutPath": str(d / "missing.log")}))
            listing = "PID\tStatus\tLabel\n-\t2\tcom.purplelink.rubblefront-daily\n-\t1\tcom.purplelink.quiet\n"
            c = {"key": "launchd", "kind": "launchd", "label": "Jobs", "prefixes": ["com.purplelink."]}
            rows = {r["key"]: r["detail"] for r in ow.check_launchd(c, NOW, listing=listing, agents_dir=d)}
        self.assertEqual(rows["launchd:com.purplelink.rubblefront-daily"],
                         "last run exited 2; BLOCK: no meta-page.json; Ben runs video/rf-daily/meta_install.py once")
        self.assertEqual(rows["launchd:com.purplelink.quiet"], "last run exited 1")

    def test_push_schedule_new_then_daily_then_fixed(self):
        stale = [ow.row(YT, "stale", "last upload 5 days ago")]
        alarms, fixed, st = ow.plan_pushes(stale, {}, NOW)
        self.assertEqual(len(alarms), 1)
        self.assertIn("(new)", alarms[0])
        later = NOW + dt.timedelta(hours=4)
        alarms, _, st2 = ow.plan_pushes(stale, st, later)
        self.assertEqual(alarms, [])  # no repeat within the day
        nextday = NOW + dt.timedelta(hours=25)
        alarms, _, st3 = ow.plan_pushes(stale, st2, nextday)
        self.assertIn("(day 2)", alarms[0])
        ok = [ow.row(YT, "ok", "fine")]
        alarms, fixed, st4 = ow.plan_pushes(ok, st3, nextday)
        self.assertEqual(alarms, [])
        self.assertEqual(len(fixed), 1)
        self.assertEqual(st4, {})

    def test_repush_at_20h_reads_day_2(self):
        stale = [ow.row(YT, "stale", "old")]
        _, _, st = ow.plan_pushes(stale, {}, NOW)
        alarms, _, _ = ow.plan_pushes(stale, st, NOW + dt.timedelta(hours=20))
        self.assertIn("(day 2)", alarms[0])

    def test_unchecked_waits_a_day_before_pushing(self):
        bad = [ow.row(YT, "unchecked", "check failed")]
        alarms, _, st = ow.plan_pushes(bad, {}, NOW)
        self.assertEqual(alarms, [])
        alarms, _, _ = ow.plan_pushes(bad, st, NOW + dt.timedelta(hours=25))
        self.assertEqual(len(alarms), 1)

    def test_unchecked_fails_the_run_only_after_a_day(self):
        bad = [ow.row(YT, "unchecked", "check failed")]
        _, _, st = ow.plan_pushes(bad, {}, NOW)
        self.assertEqual(ow.failing(bad, {}, NOW), [])
        self.assertEqual(ow.failing(bad, st, NOW + dt.timedelta(hours=23)), [])
        self.assertEqual(ow.failing(bad, st, NOW + dt.timedelta(hours=25)), bad)

    def test_stale_fails_the_run_at_once(self):
        rows = [ow.row(YT, "stale", "old"), ow.row(YT, "ok", "fine"), ow.row(YT, "acked", "muted")]
        self.assertEqual(ow.failing(rows, {}, NOW), rows[:1])


if __name__ == "__main__":
    unittest.main()
